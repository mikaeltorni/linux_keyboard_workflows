"""Uncommitted-diff size for a project's tagged repository.

Project tags may carry a repository path (``ProjectEntry.path``). The sibling
indicators summarise *committed* state — the unpushed-commit count
(:mod:`project_unpushed`) and the seconds since the last commit
(:mod:`project_commits`). Neither answers the question the user asks while
work is still in flight: *how much uncommitted code is sitting in this
checkout right now?*

This module answers it with a single ``git diff --numstat HEAD`` read, which
counts both staged and unstaged edits — everything that would be lost if the
checkout were reset — and reports it as an added/removed line pair rendered as
``+60/-24``. Nothing but ``git diff`` is consulted: no ``status``, no
``ls-files``, no network. Untracked files are therefore *not* counted, exactly
matching what ``git diff`` shows.

Binary files report ``-`` for both columns in ``--numstat`` output; those rows
contribute no line counts (a binary blob has no meaningful "+3 lines") but do
not invalidate the rest of the diff.

:class:`ProjectDiffStatCache` gives the read the same TTL/background-refresh
shape as the other per-project indicators so the evdev render thread never
blocks on Git. Its TTL is short because a working tree changes with every save,
and a stale ``+0/-0`` would read as "clean" while the user is typing.

A project is rarely one checkout, though: the task worktrees under the shared
``.worktrees`` store hold the edits that are actively being written. The
indicator therefore reports the *project* total — the main checkout plus every
linked worktree summed together — and keeps the per-worktree breakdown so the
UI can show how many checkouts are dirty and, on demand, which ones.

Components:
    - DiffStat: Added/removed line counts for one checkout.
    - working_tree_diff_stat: Best-effort ``git diff --numstat`` for one path.
    - WorktreeDiff: One checkout's diff size plus its identity (path/branch).
    - ProjectDiffSummary: Project-wide total plus the per-worktree breakdown.
    - project_diff_summary: Sum the diff across a repo and its worktrees.
    - ProjectDiffStatCache: TTL cache of that summary, keyed by repo path.
"""

from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from ..debug_logger import DebugLogger
from .project_commits import _resolve_repo_dir, _run_git
from .project_worktrees import list_worktree_records

# How long a diff-size lookup stays fresh. Working trees change on every file
# save, so this is deliberately much shorter than the commit-age TTL (60s):
# long enough to collapse per-keystroke renders into one Git call, short enough
# that the number tracks an active editing session.
_DIFF_STAT_TTL_SECONDS = 10.0
# Upper bound on linked worktrees scanned for one project. A pathological repo
# with hundreds of stale checkouts must not turn one render into hundreds of
# Git calls; beyond this the summary is flagged partial.
_MAX_SCANNED_WORKTREES = 256
# How long the *worktree sweep* stays fresh. Sweeping a repository family with
# hundreds of task checkouts costs one Git pair per checkout, far too much to
# repeat on the diff TTL; the main checkout (where the user is typing right
# now) keeps the short TTL and is re-summed into the cached sweep in between.
_SWEEP_TTL_SECONDS = 45.0


@dataclass(frozen=True)
class DiffStat:
    """Line counts of the uncommitted diff in one checkout.

    Attributes:
        added: Total added lines across all changed text files.
        removed: Total removed lines across all changed text files.
    """

    added: int
    removed: int

    @property
    def is_empty(self) -> bool:
        """Return ``True`` when the checkout has no counted line changes."""
        return self.added == 0 and self.removed == 0


def _parse_numstat(output: str) -> DiffStat:
    """Sum the added/removed columns of ``git diff --numstat`` output.

    Each line is ``<added>\\t<removed>\\t<path>``. Binary files use ``-`` in
    both count columns and are skipped; malformed lines are ignored rather than
    aborting the whole read, keeping the indicator best-effort.

    Args:
        output: Raw stdout from ``git diff --numstat``.

    Returns:
        The summed :class:`DiffStat` (``0/0`` for empty or unparsable output).
    """
    added = 0
    removed = 0
    for line in output.splitlines():
        fields = line.split("\t")
        if len(fields) < 3:
            continue
        try:
            added += int(fields[0])
            removed += int(fields[1])
        except ValueError:
            # Binary file ("-\t-\tpath") or garbage: no line counts to add.
            continue
    return DiffStat(added=added, removed=removed)


def working_tree_diff_stat(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> DiffStat | None:
    """Return the uncommitted diff size for ``repo_path``, or ``None``.

    Runs ``git diff --numstat HEAD`` so staged and unstaged edits are both
    counted. A repository with no commits yet has no ``HEAD`` to diff against;
    there the plain ``git diff --numstat`` (unstaged only) is used as the
    fallback so a fresh repo still reports something instead of nothing.

    Args:
        repo_path: Project-tagged repository path, or ``None``.
        runner: Subprocess runner (injectable for tests).

    Returns:
        A :class:`DiffStat`, or ``None`` when the path is pathless, not a Git
        checkout, or Git could not be read at all.
    """
    repo_dir = _resolve_repo_dir(repo_path)
    if repo_dir is None:
        return None
    has_head = bool(_run_git(runner, repo_dir, ["rev-parse", "--verify", "HEAD"]))
    args = ["diff", "--numstat", "HEAD"] if has_head else ["diff", "--numstat"]
    output = _run_git(runner, repo_dir, args)
    if not output:
        # Empty stdout means "clean tree" (exit 0, nothing to report) as well as
        # "Git failed"; both are indistinguishable here and both render as no
        # pending diff, which is the safe reading for an advisory indicator.
        return DiffStat(added=0, removed=0)
    return _parse_numstat(output)


def _same_checkout(left: str | Path, right: str | Path) -> bool:
    """Return ``True`` when two paths name the same checkout directory.

    Git prints worktree paths already resolved, but the project tag may carry a
    symlinked or ``~``-relative spelling of the main checkout; comparing the
    resolved forms keeps the main worktree from being counted twice.

    Args:
        left: First candidate path.
        right: Second candidate path.

    Returns:
        ``True`` when both resolve to the same location.
    """
    try:
        return Path(left).expanduser().resolve(strict=False) == Path(
            right
        ).expanduser().resolve(strict=False)
    except OSError:
        return str(left) == str(right)


@dataclass(frozen=True)
class WorktreeDiff:
    """Uncommitted diff size of one checkout belonging to a project.

    Attributes:
        path: Resolved checkout directory.
        label: Directory name, used as the row label in the breakdown menu.
        branch: Short branch name, or ``None`` when detached/unknown.
        is_main: ``True`` for the project's primary checkout, ``False`` for a
            linked worktree.
        stat: The checkout's added/removed line counts.
    """

    path: str
    label: str
    branch: str | None
    is_main: bool
    stat: DiffStat

    @property
    def total(self) -> int:
        """Return the churn size (added plus removed lines) of this checkout."""
        return self.stat.added + self.stat.removed


@dataclass(frozen=True)
class ProjectDiffSummary:
    """Project-wide uncommitted diff: the total plus its per-checkout parts.

    Attributes:
        stat: Added/removed lines summed across every scanned checkout.
        entries: One :class:`WorktreeDiff` per scanned checkout, largest diff
            first (the main checkout wins ties), including clean ones.
        partial: ``True`` when the scan was cut short — either capped at
            :data:`_MAX_SCANNED_WORKTREES` or filled from the main checkout
            alone while the full scan runs in the background — so the total is
            a lower bound.
    """

    stat: DiffStat
    entries: tuple[WorktreeDiff, ...] = ()
    partial: bool = False

    @property
    def dirty_entries(self) -> tuple[WorktreeDiff, ...]:
        """Return only the checkouts that currently hold uncommitted changes."""
        return tuple(entry for entry in self.entries if entry.total > 0)

    @property
    def dirty_count(self) -> int:
        """Return how many checkouts of this project are being written to."""
        return len(self.dirty_entries)

    def with_main(self, stat: DiffStat) -> ProjectDiffSummary:
        """Return a copy whose main checkout carries ``stat``, totals re-summed.

        Lets the cache refresh the checkout the user is actively editing
        (two Git calls) without re-sweeping every linked worktree.

        Args:
            stat: Fresh diff size for the project's main checkout.

        Returns:
            An updated :class:`ProjectDiffSummary`; identity is preserved when
            no main entry is known.
        """
        entries = [
            (
                WorktreeDiff(
                    path=entry.path,
                    label=entry.label,
                    branch=entry.branch,
                    is_main=True,
                    stat=stat,
                )
                if entry.is_main
                else entry
            )
            for entry in self.entries
        ]
        if not any(entry.is_main for entry in entries):
            return self
        entries.sort(key=lambda entry: (-entry.total, not entry.is_main, entry.label))
        return ProjectDiffSummary(
            stat=DiffStat(
                added=sum(entry.stat.added for entry in entries),
                removed=sum(entry.stat.removed for entry in entries),
            ),
            entries=tuple(entries),
            partial=self.partial,
        )


def project_diff_summary(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    max_worktrees: int = _MAX_SCANNED_WORKTREES,
) -> ProjectDiffSummary | None:
    """Return the project's summed uncommitted diff and its per-worktree parts.

    Reads ``git diff --numstat`` in the main checkout and in every linked
    worktree reported by ``git worktree list --porcelain``, so the number the
    UI shows covers the whole project rather than the one checkout the tag
    points at. Unreadable worktrees (pruned, on another filesystem, mid-delete)
    are skipped instead of failing the whole summary.

    Args:
        repo_path: Project-tagged repository path, or ``None``.
        runner: Subprocess runner (injectable for tests).
        max_worktrees: Cap on linked worktrees scanned; the rest are ignored
            and the result is flagged ``partial``.

    Returns:
        A :class:`ProjectDiffSummary`, or ``None`` when the path is pathless,
        not a Git checkout, or Git could not be read at all.
    """
    main_dir = _resolve_repo_dir(repo_path)
    if main_dir is None:
        return None
    main_stat = working_tree_diff_stat(main_dir, runner=runner)
    if main_stat is None:
        return None
    records = list_worktree_records(main_dir, runner=runner)
    main_branch = next(
        (
            record.branch
            for record in records
            if _same_checkout(record.path, main_dir)
        ),
        None,
    )
    entries = [
        WorktreeDiff(
            path=main_dir,
            label=Path(main_dir).name,
            branch=main_branch,
            is_main=True,
            stat=main_stat,
        )
    ]
    added = main_stat.added
    removed = main_stat.removed
    scanned = 0
    truncated = False
    for record in records:
        if _same_checkout(record.path, main_dir):
            continue
        if scanned >= max_worktrees:
            truncated = True
            break
        scanned += 1
        worktree_dir = _resolve_repo_dir(record.path)
        if worktree_dir is None:
            # Pruned or half-removed worktree: skip rather than drop the total.
            continue
        stat = working_tree_diff_stat(worktree_dir, runner=runner)
        if stat is None:
            continue
        entries.append(
            WorktreeDiff(
                path=worktree_dir,
                label=Path(worktree_dir).name,
                branch=record.branch,
                is_main=False,
                stat=stat,
            )
        )
        added += stat.added
        removed += stat.removed
    entries.sort(key=lambda entry: (-entry.total, not entry.is_main, entry.label))
    return ProjectDiffSummary(
        stat=DiffStat(added=added, removed=removed),
        entries=tuple(entries),
        partial=truncated,
    )


def main_checkout_diff_summary(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> ProjectDiffSummary | None:
    """Return a partial summary covering the main checkout only.

    Used for the cold-cache fill: one repository's ``git diff`` is cheap enough
    to run on the render thread, while the full worktree sweep (which can be
    dozens of Git calls) happens on the background refresh. The result is
    flagged ``partial`` so the cache always schedules that upgrade.

    Args:
        repo_path: Project-tagged repository path, or ``None``.
        runner: Subprocess runner (injectable for tests).

    Returns:
        A partial :class:`ProjectDiffSummary`, or ``None`` when unavailable.
    """
    main_dir = _resolve_repo_dir(repo_path)
    if main_dir is None:
        return None
    stat = working_tree_diff_stat(main_dir, runner=runner)
    if stat is None:
        return None
    return ProjectDiffSummary(
        stat=stat,
        entries=(
            WorktreeDiff(
                path=main_dir,
                label=Path(main_dir).name,
                branch=None,
                is_main=True,
                stat=stat,
            ),
        ),
        partial=True,
    )


class ProjectDiffStatCache:
    """TTL cache of the uncommitted diff size, keyed by repository path.

    Mirrors the access shape of the sibling per-project indicators
    (:class:`project_commits.ProjectCommitAgeCache` and friends) so the
    renderer treats them identically: a cold miss computes once synchronously
    so the first paint carries a number, fresh entries return with no work, and
    a stale entry returns the last known value while a daemon thread refreshes
    it. That keeps Git off the evdev thread for every key repeat.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _DIFF_STAT_TTL_SECONDS,
        sweep_ttl_seconds: float = _SWEEP_TTL_SECONDS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Create an empty cache.

        Args:
            ttl_seconds: How long the main checkout's diff size stays fresh.
            sweep_ttl_seconds: How long the linked-worktree sweep stays fresh.
                Clamped to at least ``ttl_seconds``.
            runner: Subprocess runner passed to Git (injectable for tests).
            logger: Centralized debug logger; defaults to a private instance.
            on_update: Optional callback after a background refresh changes a
                stored summary, so the overlay can repaint.
            thread_factory: Starts a background worker for a zero-argument
                callable. Defaults to a daemon thread; tests pass
                ``lambda target: None`` to schedule without running Git.
        """
        self._ttl = max(float(ttl_seconds), 0.0)
        self._sweep_ttl = max(float(sweep_ttl_seconds), self._ttl)
        self._runner = runner
        self._logger = logger or DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory
        self._lock = threading.Lock()
        # path -> (summary_or_None, swept_at, main_at, refresh_in_flight)
        self._entries: dict[
            str, tuple[ProjectDiffSummary | None, float, float, bool]
        ] = {}

    @staticmethod
    def _key(repo_path: str | Path | None) -> str | None:
        """Return the resolved cache key for ``repo_path``, or ``None``.

        Mirrors the other project caches: pathless projects, blank paths, and
        unresolvable paths are uncacheable rather than errors.
        """
        if repo_path is None:
            return None
        path_text = str(repo_path).strip()
        if not path_text:
            return None
        try:
            return str(Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return None

    def get(self, repo_path: str | Path | None) -> DiffStat | None:
        """Return the project-wide uncommitted diff size for ``repo_path``.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            A :class:`DiffStat` summed across the checkout and its worktrees,
            or ``None`` when unavailable (pathless or not a Git checkout).
        """
        summary = self.get_summary(repo_path)
        return None if summary is None else summary.stat

    def get_summary(self, repo_path: str | Path | None) -> ProjectDiffSummary | None:
        """Return the project's diff summary, refreshing it in the background.

        A cold miss fills from the main checkout alone so the first paint
        carries a number without a multi-worktree Git sweep on the render
        thread; that entry is marked ``partial`` and immediately upgraded by a
        daemon thread. Fresh complete entries return with no work; stale ones
        return the last value while the refresh runs.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            The :class:`ProjectDiffSummary`, or ``None`` when unavailable.
        """
        key = self._key(repo_path)
        if key is None:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                summary, swept_at, main_at, in_flight = entry
                needs_sweep = (
                    summary is None
                    or summary.partial
                    or (now - swept_at) > self._sweep_ttl
                )
                needs_main = (now - main_at) > self._ttl
                if (needs_sweep or needs_main) and not in_flight:
                    self._entries[key] = (summary, swept_at, main_at, True)
                    self._spawn_refresh(key, sweep=needs_sweep)
                    self._logger.log_entry(
                        "project_diffstat.py:diff_stat_cache_stale_refresh",
                        path=key,
                        sweep=needs_sweep,
                        staleness=round(now - main_at, 3),
                    )
                return summary
        # Cold path (no lock held during Git): main checkout only, then upgrade.
        summary = main_checkout_diff_summary(key, runner=self._runner)
        captured = time.monotonic()
        with self._lock:
            self._entries[key] = (summary, captured, captured, summary is not None)
            if summary is not None:
                self._spawn_refresh(key, sweep=True)
        self._logger.log_entry(
            "project_diffstat.py:diff_stat_cache_cold_fill",
            path=key,
            added=None if summary is None else summary.stat.added,
            removed=None if summary is None else summary.stat.removed,
            partial=summary is not None,
        )
        return summary

    def peek(self, repo_path: str | Path | None) -> DiffStat | None:
        """Return the cached diff size without scheduling a refresh.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            The last known :class:`DiffStat`, or ``None`` when nothing is
            cached for the path.
        """
        summary = self.peek_summary(repo_path)
        return None if summary is None else summary.stat

    def peek_summary(
        self, repo_path: str | Path | None
    ) -> ProjectDiffSummary | None:
        """Return the cached summary without scheduling a refresh.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            The last known :class:`ProjectDiffSummary`, or ``None`` when
            nothing is cached for the path.
        """
        key = self._key(repo_path)
        if key is None:
            return None
        with self._lock:
            entry = self._entries.get(key)
            return None if entry is None else entry[0]

    def prime(self, repo_paths: Iterable[str | Path | None]) -> None:
        """Schedule background refreshes for missing or stale paths.

        Returns immediately; Git never runs on the caller thread. Cold paths
        are filled with a full worktree sweep off-thread rather than the
        synchronous main-checkout fill :meth:`get_summary` still uses.

        Args:
            repo_paths: Project-tagged paths about to be drawn.
        """
        now = time.monotonic()
        stale: list[tuple[str, bool]] = []
        with self._lock:
            for repo_path in repo_paths:
                key = self._key(repo_path)
                if key is None:
                    continue
                entry = self._entries.get(key)
                if entry is None:
                    self._entries[key] = (None, 0.0, 0.0, True)
                    stale.append((key, True))
                    continue
                summary, swept_at, main_at, in_flight = entry
                if in_flight:
                    continue
                needs_sweep = (
                    summary is None
                    or summary.partial
                    or (now - swept_at) > self._sweep_ttl
                )
                needs_main = (now - main_at) > self._ttl
                if not (needs_sweep or needs_main):
                    continue
                self._entries[key] = (summary, swept_at, main_at, True)
                stale.append((key, needs_sweep))
        if stale:
            self._logger.log_entry(
                "project_diffstat.py:cache_prime",
                path_count=len(stale),
            )
        for key, sweep in stale:
            self._spawn_refresh(key, sweep=sweep)

    def _spawn_refresh(self, key: str, *, sweep: bool) -> None:
        """Start a daemon worker that recomputes ``key`` and stores the result.

        Args:
            key: Resolved repository path to refresh.
            sweep: ``True`` to re-scan every linked worktree, ``False`` to
                refresh only the main checkout and re-sum the cached sweep.
        """
        if self._thread_factory is not None:
            self._thread_factory(lambda: self._refresh_one(key, sweep=sweep))
            return
        worker = threading.Thread(
            target=self._refresh_one,
            args=(key,),
            kwargs={"sweep": sweep},
            name=f"diff-stat-{Path(key).name}",
            daemon=True,
        )
        worker.start()

    def _refresh_one(self, key: str, *, sweep: bool = True) -> None:
        """Recompute ``key``'s summary and store it.

        Args:
            key: Resolved repository path to refresh.
            sweep: ``True`` to re-scan every linked worktree; ``False`` to
                refresh the main checkout only, folding it into the cached
                sweep so hundreds of checkouts are not re-read on every TTL.
        """
        summary: ProjectDiffSummary | None
        if sweep:
            summary = project_diff_summary(key, runner=self._runner)
        else:
            stat = working_tree_diff_stat(key, runner=self._runner)
            with self._lock:
                cached = self._entries.get(key)
            previous = None if cached is None else cached[0]
            if previous is None or stat is None:
                # Nothing to fold into: fall back to a full sweep next access.
                summary = previous
            else:
                summary = previous.with_main(stat)
        now = time.monotonic()
        with self._lock:
            cached = self._entries.get(key)
            previous = None if cached is None else cached[0]
            swept_at = now if sweep or cached is None else cached[1]
            self._entries[key] = (summary, swept_at, now, False)
        changed = previous != summary
        self._logger.log_entry(
            "project_diffstat.py:diff_stat_cache_refreshed",
            path=key,
            added=None if summary is None else summary.stat.added,
            removed=None if summary is None else summary.stat.removed,
            checkouts=0 if summary is None else len(summary.entries),
            dirty=0 if summary is None else summary.dirty_count,
            sweep=sweep,
            changed=changed,
        )
        if changed and self._on_update is not None:
            try:
                self._on_update()
            except Exception as error:  # pragma: no cover - defensive UI boundary
                self._logger.log_entry(
                    "project_diffstat.py:cache_on_update_failed",
                    path=key,
                    error=str(error),
                )


__all__ = [
    "DiffStat",
    "ProjectDiffStatCache",
    "ProjectDiffSummary",
    "WorktreeDiff",
    "main_checkout_diff_summary",
    "project_diff_summary",
    "working_tree_diff_stat",
]
