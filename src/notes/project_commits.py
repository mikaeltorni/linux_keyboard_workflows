"""Recent-commit history for a project's tagged repository.

Project tags may carry a repository path (``ProjectEntry.path``). The projects
submenu already summarises that checkout numerically through the
unpushed-commit count (:mod:`project_unpushed`). That answers *how much* work is
outstanding but never *what* the work is.

This module supplies the missing detail: the last N commits on the checked-out
branch, newest first, each flagged with whether it has already reached the
branch's upstream. The projects submenu renders that as a scrollable log where
a simple per-row indicator separates pushed history from local-only work:

    ``● 24c4787  Add commit log view``   (local only — not on the upstream)
    ``✓ 53ac210  Fix badge alignment``   (already pushed)

Only local Git plumbing runs (``log`` / ``rev-parse``) — there is no fetch and
no network wait, so the pushed/unpushed split reflects the last known state of
the remote-tracking ref, exactly the same constraint as the unpushed counter.
When the branch has no upstream at all nothing can be proven pushed, so every
row stays local-only and :attr:`RecentCommitLog.upstream` is ``None`` for the
view to say so explicitly.

The same plumbing answers a cheaper question the menus ask constantly: *how
long since anyone committed here?* :func:`last_commit_age_seconds` reads only
``git log -1 --format=%ct``, and :class:`ProjectCommitAgeCache` gives that read
the same TTL/background-refresh shape as the other per-project indicators so
the evdev render thread never blocks on Git.

The same ``git log`` also feeds the completion footer's GitHub-style activity
graph: :func:`commit_day_counts` reduces a window of history to one integer per
calendar day, and :class:`ProjectCommitDaysCache` gives that read the same
TTL/background-refresh contract so drawing the graph never puts Git on the
render thread.

Components:
    - RecentCommit: One commit row (sha, subject, timestamp, pushed flag).
    - RecentCommitLog: Branch/upstream context plus the commit rows.
    - list_recent_commits: Best-effort log for one repository path.
    - last_commit_age_seconds: Seconds since the newest commit on HEAD.
    - ProjectCommitAgeCache: TTL cache of that age, keyed by repo path.
    - commit_day_counts: Commits per calendar day over a recent window.
    - ProjectCommitDaysCache: TTL cache of those per-day counts.
"""

from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from ..debug_logger import DebugLogger

# How long a commit-age lookup stays fresh. Commit times change on the order of
# minutes at best, so a minute of staleness is invisible to the user while
# collapsing per-keystroke Git calls to roughly one per project per minute.
_COMMIT_AGE_TTL_SECONDS = 60.0

# Cap a single Git lookup so a stuck subprocess cannot freeze the worker.
_GIT_TIMEOUT_SECONDS = 1.0
# How long a per-day commit histogram stays fresh. Longer than the commit-age
# TTL because the graph answers "what did the last three months look like?" --
# one more commit today moves a single cell by one shade, so a few minutes of
# staleness is invisible while the longer TTL keeps the heavier ``git log`` walk
# (hundreds of lines, not one) rare.
_COMMIT_DAYS_TTL_SECONDS = 300.0
# Default history window for the activity graph: 84 days fills all 12 week
# columns now reserved beside the compact completion-footer status panel.
_COMMIT_GRAPH_DAYS = 84
# Default number of commits fetched for the menu view. Deep enough to cover a
# normal working session, shallow enough that the log stays a glance.
_RECENT_COMMIT_LIMIT = 30


def _run_git(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    repo_dir: str,
    args: list[str],
    *,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> str:
    """Run a Git command in ``repo_dir`` and return stripped stdout, or ``""``.

    Any failure (non-zero exit, timeout, missing repo, exception) resolves to
    an empty string so the commit log is strictly best-effort.

    Args:
        runner: Subprocess runner (injectable for tests).
        repo_dir: Working directory for the Git command.
        args: Git arguments after the ``git`` executable.
        timeout: Seconds before abandoning the subprocess.

    Returns:
        Stripped stdout on success, otherwise an empty string.
    """
    try:
        result = runner(
            ["git", *args],
            cwd=repo_dir,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception:
        return ""
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def _resolve_repo_dir(repo_path: str | Path | None) -> str | None:
    """Return a resolved checkout directory holding ``.git``, or ``None``.

    Args:
        repo_path: Candidate repository path from the project tag.

    Returns:
        The resolved absolute directory, or ``None`` when the path is empty,
        unreadable, not a directory, or not a Git checkout.
    """
    if repo_path is None:
        return None
    path_text = str(repo_path).strip()
    if not path_text:
        return None
    repo = Path(path_text).expanduser()
    try:
        resolved = Path(repo.resolve(strict=False))
    except OSError:
        return None
    if not resolved.is_dir():
        return None
    # Fast reject: no .git entry means not a checkout we can query. Linked
    # worktrees carry a .git *file*, so existence (not is_dir) is the test.
    if not (resolved / ".git").exists():
        return None
    return str(resolved)


@dataclass(frozen=True)
class RecentCommit:
    """One commit on the checked-out branch.

    Attributes:
        sha: Short object name as abbreviated by ``git log`` (e.g. ``24c4787``).
        subject: First line of the commit message (may be empty).
        timestamp: Author commit time as a Unix epoch second, or ``0`` when
            Git returned something unparseable.
        pushed: True when the commit is already contained in the branch's
            upstream. False for local-only commits *and* for every commit when
            no upstream is configured (nothing can be proven pushed then).
    """

    sha: str
    subject: str
    timestamp: int
    pushed: bool


@dataclass(frozen=True)
class RecentCommitLog:
    """Recent history of one checkout plus the context needed to read it.

    Attributes:
        branch: Checked-out branch name, or ``"HEAD"`` when detached.
        upstream: Upstream ref (e.g. ``origin/main``), or ``None`` when the
            branch has no tracking ref — in which case no row is ``pushed``.
        commits: Commit rows, newest first, capped by the caller's limit.
    """

    branch: str
    upstream: str | None
    commits: tuple[RecentCommit, ...]

    @property
    def unpushed_count(self) -> int:
        """Return how many listed commits are not yet on the upstream."""
        return sum(1 for commit in self.commits if not commit.pushed)


def _parse_log_lines(output: str) -> list[tuple[str, int, str]]:
    """Parse ``%h\\t%ct\\t%s`` log output into ``(sha, timestamp, subject)``.

    Args:
        output: Raw stdout from ``git log``.

    Returns:
        One tuple per readable line, preserving Git's newest-first order.
        Lines without a usable sha are dropped; an unparseable timestamp
        degrades to ``0`` rather than dropping the commit.
    """
    rows: list[tuple[str, int, str]] = []
    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t", 2)
        sha = parts[0].strip()
        if not sha:
            continue
        try:
            timestamp = int(parts[1].strip()) if len(parts) > 1 else 0
        except ValueError:
            timestamp = 0
        subject = parts[2].strip() if len(parts) > 2 else ""
        rows.append((sha, timestamp, subject))
    return rows


def list_recent_commits(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
    limit: int = _RECENT_COMMIT_LIMIT,
) -> RecentCommitLog | None:
    """Return the checkout's recent commits with pushed/unpushed flags.

    Runs three local Git reads: the current branch name, the upstream ref, and
    the log itself. The pushed flag comes from a fourth read listing the shas
    in ``@{upstream}..HEAD`` — abbreviations are compared against the same
    ``%h`` form so the widths always match within one repository.

    Args:
        repo_path: Local git checkout path from the project tag.
        runner: Subprocess runner (injectable for tests).
        timeout: Per-command Git timeout in seconds.
        limit: Maximum number of commits to return (newest first).

    Returns:
        A :class:`RecentCommitLog`, or ``None`` when the path is not a
        readable checkout or Git produced no usable branch/log output. An
        empty-but-valid repository (no commits yet) yields a log with an empty
        ``commits`` tuple rather than ``None``.
    """
    resolved = _resolve_repo_dir(repo_path)
    if resolved is None:
        return None
    capped = max(int(limit), 1)
    branch = _run_git(
        runner, resolved, ["rev-parse", "--abbrev-ref", "HEAD"], timeout=timeout
    )
    if not branch:
        # Unreadable repo, or a repository so fresh it has no HEAD yet.
        return None
    upstream = (
        _run_git(
            runner,
            resolved,
            ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"],
            timeout=timeout,
        )
        or None
    )
    log_output = _run_git(
        runner,
        resolved,
        ["log", f"--max-count={capped}", "--format=%h\t%ct\t%s", "HEAD"],
        timeout=timeout,
    )
    rows = _parse_log_lines(log_output)
    # Only commits inside the listed window can be flagged, so the ahead-set
    # read is capped the same way instead of walking an unbounded range.
    unpushed: set[str] = set()
    if upstream and rows:
        ahead = _run_git(
            runner,
            resolved,
            [
                "log",
                f"--max-count={capped}",
                "--format=%h",
                "@{upstream}..HEAD",
            ],
            timeout=timeout,
        )
        unpushed = {line.strip() for line in ahead.splitlines() if line.strip()}
    commits = tuple(
        RecentCommit(
            sha=sha,
            subject=subject,
            timestamp=timestamp,
            # Without an upstream nothing is provably pushed, so every row
            # stays local-only rather than claiming a remote it cannot see.
            pushed=bool(upstream) and sha not in unpushed,
        )
        for sha, timestamp, subject in rows
    )
    return RecentCommitLog(branch=branch, upstream=upstream, commits=commits)


def last_commit_age_seconds(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
    now: float | None = None,
) -> float | None:
    """Return seconds elapsed since the newest commit on ``repo_path``'s HEAD.

    A single ``git log -1 --format=%ct`` read — deliberately cheaper than
    :func:`list_recent_commits` because every visible project row asks for this
    on every repaint. Committer time is used (not author time) so a rebased or
    cherry-picked commit reads as recent work rather than as its original
    authorship date.

    Args:
        repo_path: Local git checkout path from the project tag.
        runner: Subprocess runner (injectable for tests).
        timeout: Git timeout in seconds.
        now: Current Unix epoch seconds; defaults to :func:`time.time`
            (injectable so tests need no real clock).

    Returns:
        Age in seconds as a float, or ``None`` when the path is not a readable
        checkout, has no commits yet, or Git returned an unusable timestamp.
        A commit timestamp in the future (clock skew between machines sharing
        a repository) clamps to ``0.0`` rather than returning a negative age.
    """
    resolved = _resolve_repo_dir(repo_path)
    if resolved is None:
        return None
    output = _run_git(
        runner, resolved, ["log", "-1", "--format=%ct", "HEAD"], timeout=timeout
    )
    if not output:
        # Empty repository (no HEAD commit) or an unreadable checkout.
        return None
    try:
        committed_at = float(output.splitlines()[0].strip())
    except (IndexError, ValueError):
        return None
    current = time.time() if now is None else float(now)
    return max(current - committed_at, 0.0)


class ProjectCommitAgeCache:
    """TTL cache of "seconds since last commit", keyed by repository path.

    Mirrors the access shape of the sibling per-project Git indicators, such as
    :class:`project_unpushed.ProjectUnpushedCache`, so the renderer treats them
    identically: a cold miss computes once synchronously so the first paint
    carries a number, fresh entries return with no work, and a stale entry
    returns the last known value while a daemon thread refreshes it. That keeps
    Git off the evdev thread for every key repeat.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _COMMIT_AGE_TTL_SECONDS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Create an empty cache.

        Args:
            ttl_seconds: How long a successful lookup stays fresh.
            runner: Subprocess runner passed to Git (injectable for tests).
            logger: Centralized debug logger; defaults to a private instance.
            on_update: Optional callback after a background refresh changes a
                stored age, so the overlay can repaint.
            thread_factory: Starts a background worker for a zero-argument
                callable. Defaults to a daemon thread; tests pass
                ``lambda target: None`` to schedule without running Git.
        """
        self._ttl = max(float(ttl_seconds), 0.0)
        self._runner = runner
        self._logger = logger or DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory
        self._lock = threading.Lock()
        # path -> (age_at_capture_or_None, captured_at_monotonic, refresh_in_flight)
        self._entries: dict[str, tuple[float | None, float, bool]] = {}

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

    def get(self, repo_path: str | Path | None) -> float | None:
        """Return seconds since the last commit in ``repo_path``.

        A cached age is advanced by the time elapsed since it was captured, so
        a value served from cache still counts up in real time instead of
        freezing at the number Git reported a minute ago.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            Age in seconds, or ``None`` when unavailable (pathless, non-Git, or
            a repository with no commits).
        """
        key = self._key(repo_path)
        if key is None:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                age, captured_at, in_flight = entry
                staleness = now - captured_at
                if staleness <= self._ttl:
                    return None if age is None else age + staleness
                if not in_flight:
                    self._entries[key] = (age, captured_at, True)
                    self._spawn_refresh(key)
                    self._logger.log_entry(
                        "project_commits.py:commit_age_cache_stale_refresh",
                        path=key,
                        staleness=round(staleness, 3),
                    )
                return None if age is None else age + staleness
        # Cold path (no lock held during Git).
        age = last_commit_age_seconds(key, runner=self._runner)
        with self._lock:
            self._entries[key] = (age, time.monotonic(), False)
        self._logger.log_entry(
            "project_commits.py:commit_age_cache_cold_fill",
            path=key,
            age=None if age is None else round(age, 3),
        )
        return age

    def peek(self, repo_path: str | Path | None) -> float | None:
        """Return the cached age without scheduling a refresh.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            Last known age advanced to now, or ``None`` when nothing is cached.
        """
        key = self._key(repo_path)
        if key is None:
            return None
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            age, captured_at, _ = entry
            return None if age is None else age + (time.monotonic() - captured_at)

    def prime(self, repo_paths: Iterable[str | Path | None]) -> None:
        """Schedule background refreshes for missing or stale paths.

        Returns immediately; Git never runs on the caller thread.

        Args:
            repo_paths: Project-tagged paths about to be drawn.
        """
        now = time.monotonic()
        stale: list[str] = []
        with self._lock:
            for repo_path in repo_paths:
                key = self._key(repo_path)
                if key is None:
                    continue
                entry = self._entries.get(key)
                if entry is None:
                    self._entries[key] = (None, 0.0, True)
                    stale.append(key)
                    continue
                age, captured_at, in_flight = entry
                if in_flight:
                    continue
                if captured_at != 0.0 and (now - captured_at) <= self._ttl:
                    continue
                self._entries[key] = (age, captured_at, True)
                stale.append(key)
        if stale:
            self._logger.log_entry(
                "project_commits.py:cache_prime",
                path_count=len(stale),
            )
        for key in stale:
            self._spawn_refresh(key)

    def invalidate(self, repo_path: str | Path | None = None) -> None:
        """Drop cached ages so the next query re-reads Git.

        Called after this app commits or pushes on the user's behalf, where the
        age must visibly reset instead of waiting out the TTL.

        Args:
            repo_path: Repository to forget, or ``None`` to clear every entry.
        """
        with self._lock:
            if repo_path is None:
                self._entries = {}
                return
            key = self._key(repo_path)
            if key is not None:
                self._entries.pop(key, None)

    def _spawn_refresh(self, key: str) -> None:
        """Start a daemon worker that recomputes ``key`` and stores the result."""
        if self._thread_factory is not None:
            self._thread_factory(lambda: self._refresh_one(key))
            return
        worker = threading.Thread(
            target=self._refresh_one,
            args=(key,),
            name=f"commit-age-{Path(key).name}",
            daemon=True,
        )
        worker.start()

    def _refresh_one(self, key: str) -> None:
        """Compute the commit age for ``key`` and update the cache entry."""
        age = last_commit_age_seconds(key, runner=self._runner)
        with self._lock:
            previous = self._entries.get(key)
            self._entries[key] = (age, time.monotonic(), False)
        changed = previous is None or previous[0] != age
        self._logger.log_entry(
            "project_commits.py:commit_age_cache_refreshed",
            path=key,
            age=None if age is None else round(age, 3),
            changed=changed,
        )
        if changed and self._on_update is not None:
            try:
                self._on_update()
            except Exception as error:  # pragma: no cover - defensive UI boundary
                self._logger.log_entry(
                    "project_commits.py:cache_on_update_failed",
                    path=key,
                    error=str(error),
                )


def commit_day_counts(
    repo_path: str | Path | None,
    *,
    days: int = _COMMIT_GRAPH_DAYS,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
    logger: DebugLogger | None = None,
) -> dict[str, int]:
    """Return ``{"YYYY-MM-DD": commit_count}`` for the last ``days`` days.

    Counts only commits authored or committed by the repository's effective
    ``user.email``; unrelated upstream history is excluded. Committer dates
    are used (not author dates) for the same reason as
    :func:`last_commit_age_seconds`: a rebased or
    cherry-picked commit should light up the day the work actually landed here,
    which is what the activity graph is asking about.

    Days with no commits are simply absent from the mapping rather than stored
    as zeros: the grid renderer already treats a missing day as empty, and
    omitting them keeps the payload that crosses to the overlay helper small.

    Best-effort like every other read in this module -- a missing checkout, a
    non-zero exit, a timeout, or unparsable output all resolve to ``{}`` so a
    broken repository costs the footer its graph and nothing else.

    Args:
        repo_path: Local git checkout path from the project tag.
        days: Size of the history window in days. Non-positive values are
            clamped to one day so the Git argument is always valid.
        runner: Subprocess runner (injectable for tests).
        timeout: Git timeout in seconds (see :data:`_GIT_TIMEOUT_SECONDS`).
        logger: Optional debug logger; when given, the Git call boundary is
            recorded with the window size and how many days came back.

    Returns:
        Commit counts keyed by ISO ``YYYY-MM-DD`` date, or ``{}`` when the
        repository is unreadable or has no commits in the window.
    """
    resolved = _resolve_repo_dir(repo_path)
    if resolved is None:
        return {}
    window = max(int(days), 1)
    identity = _run_git(runner, resolved, ["config", "--get", "user.email"], timeout=timeout)
    if not identity or "@" not in identity or any(
        character.isspace() for character in identity
    ):
        if logger is not None:
            logger.log_entry(
                "project_commits.py:commit_day_counts_missing_identity", path=resolved
            )
        return {}
    identity = identity.casefold()
    output = _run_git(
        runner,
        resolved,
        ["log", f"--since={window}.days", "--date=short", "--format=%cd%x09%ae%x09%ce"],
        timeout=timeout,
    )
    counts: dict[str, int] = {}
    for line in output.splitlines():
        fields = line.split("\t")
        if len(fields) != 3 or identity not in (fields[1].casefold(), fields[2].casefold()):
            continue
        day = fields[0]
        # Git emits exactly ``YYYY-MM-DD`` for ``--date=short``; anything else
        # is noise from a broken runner and is dropped rather than trusted.
        if len(day) != 10 or day[4] != "-" or day[7] != "-":
            continue
        counts[day] = counts.get(day, 0) + 1
    if logger is not None:
        logger.log_entry(
            "project_commits.py:commit_day_counts",
            path=resolved,
            days=window,
            day_count=len(counts),
        )
    return counts


class ProjectCommitDaysCache:
    """TTL cache of per-day commit counts, keyed by repository path.

    Deliberately the same shape as :class:`ProjectCommitAgeCache` (and through
    it the other per-project Git indicators): a cold miss computes once
    synchronously, fresh entries return with no work, and a stale entry returns
    the last known histogram while a daemon thread refreshes it.

    The completion-footer graph must never stall a repaint, so the renderer
    uses :meth:`prime` + :meth:`peek` exclusively -- ``prime`` schedules Git on
    background workers and returns immediately, and ``peek`` only reads what has
    already landed, drawing an empty graph until it does. :meth:`get` keeps the
    sibling caches' synchronous cold-fill contract for callers that are allowed
    to block (tests, priming outside a paint).

    Unlike the commit *age* cache there is nothing to advance on read: a day's
    commit count is a historical fact, not a value that drifts with the clock,
    so a served entry is returned exactly as captured.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _COMMIT_DAYS_TTL_SECONDS,
        days: int = _COMMIT_GRAPH_DAYS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Create an empty cache.

        Args:
            ttl_seconds: How long a successful lookup stays fresh.
            days: History window passed to :func:`commit_day_counts`.
            runner: Subprocess runner passed to Git (injectable for tests).
            logger: Centralized debug logger; defaults to a private instance.
            on_update: Optional callback after a background refresh changes a
                stored histogram, so the overlay can repaint.
            thread_factory: Starts a background worker for a zero-argument
                callable. Defaults to a daemon thread; tests pass
                ``lambda target: None`` to schedule without running Git.
        """
        self._ttl = max(float(ttl_seconds), 0.0)
        self._days = max(int(days), 1)
        self._runner = runner
        self._logger = logger or DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory
        self._lock = threading.Lock()
        # path -> (day_counts, captured_at_monotonic, refresh_in_flight)
        self._entries: dict[str, tuple[dict[str, int], float, bool]] = {}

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

    def get(self, repo_path: str | Path | None) -> dict[str, int]:
        """Return per-day commit counts for ``repo_path``.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            A ``{"YYYY-MM-DD": count}`` mapping, empty when the path is
            uncacheable or the repository has no commits in the window. The
            returned dict is a private copy; mutating it cannot corrupt the
            cache.
        """
        key = self._key(repo_path)
        if key is None:
            return {}
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                counts, captured_at, in_flight = entry
                staleness = now - captured_at
                if staleness > self._ttl and not in_flight:
                    self._entries[key] = (counts, captured_at, True)
                    self._spawn_refresh(key)
                    self._logger.log_entry(
                        "project_commits.py:commit_days_cache_stale_refresh",
                        path=key,
                        staleness=round(staleness, 3),
                    )
                return dict(counts)
        # Cold path (no lock held during Git).
        counts = commit_day_counts(
            key, days=self._days, runner=self._runner, logger=self._logger
        )
        with self._lock:
            self._entries[key] = (counts, time.monotonic(), False)
        self._logger.log_entry(
            "project_commits.py:commit_days_cache_cold_fill",
            path=key,
            day_count=len(counts),
        )
        return dict(counts)

    def peek(self, repo_path: str | Path | None) -> dict[str, int] | None:
        """Return the cached counts without scheduling a refresh.

        This is the render-thread entry point: it never runs Git and never
        blocks, so a cold or in-flight project simply contributes nothing to
        the graph until :meth:`prime`'s worker lands its result.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            A copy of the last known ``{"YYYY-MM-DD": count}`` mapping, or
            ``None`` when nothing is cached for this path yet.
        """
        key = self._key(repo_path)
        if key is None:
            return None
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            return dict(entry[0])

    def prime(self, repo_paths: Iterable[str | Path | None]) -> None:
        """Schedule background refreshes for missing or stale paths.

        Returns immediately; Git never runs on the caller thread.

        Args:
            repo_paths: Project-tagged paths about to be drawn.
        """
        now = time.monotonic()
        stale: list[str] = []
        with self._lock:
            for repo_path in repo_paths:
                key = self._key(repo_path)
                if key is None:
                    continue
                entry = self._entries.get(key)
                if entry is None:
                    self._entries[key] = ({}, 0.0, True)
                    stale.append(key)
                    continue
                counts, captured_at, in_flight = entry
                if in_flight:
                    continue
                if captured_at != 0.0 and (now - captured_at) <= self._ttl:
                    continue
                self._entries[key] = (counts, captured_at, True)
                stale.append(key)
        if stale:
            self._logger.log_entry(
                "project_commits.py:commit_days_cache_prime",
                path_count=len(stale),
            )
        for key in stale:
            self._spawn_refresh(key)

    def invalidate(self, repo_path: str | Path | None = None) -> None:
        """Drop cached histograms so the next query re-reads Git.

        Called after this app commits on the user's behalf, where today's cell
        must brighten immediately instead of waiting out the TTL.

        Args:
            repo_path: Repository to forget, or ``None`` to clear every entry.
        """
        with self._lock:
            if repo_path is None:
                self._entries = {}
                return
            key = self._key(repo_path)
            if key is not None:
                self._entries.pop(key, None)

    def _spawn_refresh(self, key: str) -> None:
        """Start a daemon worker that recomputes ``key`` and stores the result."""
        if self._thread_factory is not None:
            self._thread_factory(lambda: self._refresh_one(key))
            return
        worker = threading.Thread(
            target=self._refresh_one,
            args=(key,),
            name=f"commit-days-{Path(key).name}",
            daemon=True,
        )
        worker.start()

    def _refresh_one(self, key: str) -> None:
        """Compute the day histogram for ``key`` and update the cache entry."""
        counts = commit_day_counts(
            key, days=self._days, runner=self._runner, logger=self._logger
        )
        with self._lock:
            previous = self._entries.get(key)
            self._entries[key] = (counts, time.monotonic(), False)
        changed = previous is None or previous[0] != counts
        self._logger.log_entry(
            "project_commits.py:commit_days_cache_refreshed",
            path=key,
            day_count=len(counts),
            changed=changed,
        )
        if changed and self._on_update is not None:
            try:
                self._on_update()
            except Exception as error:  # pragma: no cover - defensive UI boundary
                self._logger.log_entry(
                    "project_commits.py:commit_days_cache_on_update_failed",
                    path=key,
                    error=str(error),
                )


__all__ = [
    "ProjectCommitAgeCache",
    "ProjectCommitDaysCache",
    "RecentCommit",
    "RecentCommitLog",
    "commit_day_counts",
    "last_commit_age_seconds",
    "list_recent_commits",
]
