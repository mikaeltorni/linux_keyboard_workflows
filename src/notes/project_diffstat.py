"""Uncommitted lines of a project and its linked worktrees."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .. import native
from .refresh_cache import RefreshCache

# Lines change while the user types, so this is shorter than for the other project facts.
_DIFF_STAT_TTL_SECONDS = 10.0


@dataclass(frozen=True)
class DiffStat:
    """Added and removed lines."""

    added: int
    removed: int


@dataclass(frozen=True)
class WorktreeDiff:
    """Uncommitted lines of one checkout. The branch is None when detached or not read yet."""

    path: str
    label: str
    branch: str | None
    is_main: bool
    stat: DiffStat

    @property
    def total(self) -> int:
        """Add up both counts.

        Parameters: self - checkout.
        Returns: added plus removed lines.
        """
        # No trace: every indicator redraw reads this once per checkout.
        return self.stat.added + self.stat.removed


@dataclass(frozen=True)
class ProjectDiffSummary:
    """Uncommitted lines of a project, most changed checkout first."""

    stat: DiffStat
    entries: tuple[WorktreeDiff, ...] = ()
    # Whether some worktrees are not counted, because there are too many or not yet.
    partial: bool = False

    @property
    def dirty_count(self) -> int:
        """Count the checkouts with uncommitted lines.

        Parameters: self - summary.
        Returns: number of changed checkouts.
        """
        # No trace: every indicator redraw reads this once per project.
        return sum(entry.total > 0 for entry in self.entries)


def read_diff_summary(repo_path: str | Path | None, *, quick: bool = False) -> ProjectDiffSummary | None:
    """Count the uncommitted lines of a project.

    Parameters: repo_path - project path; quick - leave out the linked worktrees.
    Returns: the counts, or None when the path is not a Git checkout.
    """
    print(f"repo_path={repo_path} quick={quick}", file=sys.stderr)
    counted = native.call("project_changes", path=str(repo_path or ""), quick=quick)
    result = None
    if counted is not None:
        entries = tuple(
            WorktreeDiff(stat=DiffStat(entry.pop("added"), entry.pop("removed")), **entry)
            for entry in counted["entries"]
        )
        total = DiffStat(sum(entry.stat.added for entry in entries), sum(entry.stat.removed for entry in entries))
        result = ProjectDiffSummary(total, entries, counted["partial"])
    print(f"stat={result and result.stat}", file=sys.stderr)
    return result


class ProjectDiffStatCache(RefreshCache):
    """Uncommitted lines per project."""

    def __init__(
        self,
        load: Callable[..., ProjectDiffSummary | None] = read_diff_summary,
        *,
        ttl_seconds: float = _DIFF_STAT_TTL_SECONDS,
        **options: Any,
    ) -> None:
        """Create an empty cache.

        Parameters: self - cache; load - counts a project and accepts `quick`; ttl_seconds -
            how long counts stay fresh; options - other `RefreshCache` settings.
        Returns: None.
        """
        print(f"ttl_seconds={ttl_seconds}", file=sys.stderr)
        super().__init__(load, ttl_seconds=ttl_seconds, **options)
        print(None, file=sys.stderr)

    def get_summary(self, repo_path: str | Path | None) -> ProjectDiffSummary | None:
        """Return the counts, reading the project's own checkout at once when nothing is known.

        Parameters: self - cache; repo_path - project path.
        Returns: the counts; linked worktrees may follow after a background refresh.
        """
        # No trace: the input thread calls this and must never wait for output.
        result = self.peek(repo_path)
        if result is None and str(repo_path or "").strip():
            result = self._load(repo_path, quick=True)
            if result is not None:
                self.put(repo_path, result, fresh=False)
        self.prime([repo_path])
        return result
