"""Recent commits of a project, and how long ago the newest one was made."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .. import native
from .refresh_cache import RefreshCache

# Ages count in minutes, so one read per minute and project is enough.
_COMMIT_AGE_TTL_SECONDS = 60.0


@dataclass(frozen=True)
class RecentCommit:
    """One commit: short id, subject, Unix time, and whether the remote branch has it."""

    sha: str
    subject: str
    timestamp: int
    pushed: bool


@dataclass(frozen=True)
class RecentCommitLog:
    """Newest commits of a branch. Without an upstream no commit counts as pushed."""

    branch: str
    upstream: str | None
    commits: tuple[RecentCommit, ...]

    @property
    def unpushed_count(self) -> int:
        """Count the listed commits that the remote branch lacks.

        Parameters: self - commit list.
        Returns: number of commits.
        """
        # No trace: every redraw of the commit list reads this.
        return sum(not commit.pushed for commit in self.commits)


def list_recent_commits(repo_path: str | Path | None, *, limit: int = 30) -> RecentCommitLog | None:
    """List the newest commits on a project's checked-out branch.

    Parameters: repo_path - project path; limit - most commits to list.
    Returns: the log, newest first, or None without a readable checkout.
    """
    print(f"repo_path={repo_path} limit={limit}", file=sys.stderr)
    log = native.call("recent_commits", path=str(repo_path or ""), limit=max(limit, 1))
    result = log and RecentCommitLog(
        log["branch"], log["upstream"], tuple(RecentCommit(**commit) for commit in log["commits"])
    )
    print(f"commits={len(result.commits) if result else None}", file=sys.stderr)
    return result


class ProjectCommitAgeCache(RefreshCache):
    """Seconds since each project's newest commit, counting on between refreshes."""

    def __init__(
        self,
        load: Callable[[str], Any] = lambda key: native.call("newest_commit", path=key),
        *,
        ttl_seconds: float = _COMMIT_AGE_TTL_SECONDS,
        **options: Any,
    ) -> None:
        """Create an empty cache.

        Parameters: self - cache; load - reads a commit time; ttl_seconds - how long it stays
            fresh; options - other `RefreshCache` settings.
        Returns: None.
        """
        print(f"ttl_seconds={ttl_seconds}", file=sys.stderr)
        super().__init__(load, ttl_seconds=ttl_seconds, **options)
        print(None, file=sys.stderr)

    def peek(self, repo_path: str | Path | None) -> float | None:
        """Return the age of the newest known commit without starting any work.

        Parameters: self - cache; repo_path - project path.
        Returns: seconds, never negative, or None when nothing is known.
        """
        # No trace: every indicator redraw calls this once per project.
        timestamp = self._known(repo_path)
        return None if timestamp is None else max(time.time() - timestamp, 0.0)
