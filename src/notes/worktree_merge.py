"""Merge a repository's primary branch into one linked worktree.

The notes overlay's In Progress ``↓N`` badge is the number of primary-branch
commits a task checkout is missing. This module is the action that number
asks for: run ``git merge`` of that same primary branch *into the worktree*,
locally, with no fetch.

Primary branch is never hardcoded to ``master``: like :mod:`worktree_behind`
and :mod:`project_worktrees`, it is the branch of the main working tree (the
first record of ``git worktree list --porcelain``).

Git runs only through an injectable subprocess runner with a timeout, so the
grabbed hotkey/evdev thread never calls this itself — the overlay arms a
background job and reads the :class:`WorktreeMergeResult`.

Components:
    - WorktreeMergeResult: Outcome of one merge attempt, including conflicted
      paths when Git stopped in a conflicted merge state.
    - merge_primary_into_worktree: Best-effort local merge of primary into one
      checkout.
    - conflict_fix_prompt: Prompt text sent to a user-picked LLM instance
      when the merge stopped on conflicts.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..debug_logger import DebugLogger
from .project_worktrees import _GIT_TIMEOUT_SECONDS, _run_git, list_worktree_records

# Merge of a busy repo can exceed the 1s lookup cap used for ``rev-list``.
_MERGE_TIMEOUT_SECONDS = 30.0

STATUS_MERGED = "merged"
STATUS_ALREADY_UP_TO_DATE = "already_up_to_date"
STATUS_CONFLICT = "conflict"
STATUS_FAILED = "failed"


def _resolve_path(path: str | Path | None) -> str | None:
    """Return ``path`` as an absolute resolved string, or ``None``.

    Args:
        path: A checkout path, possibly ``None``, blank, or ``~``-relative.

    Returns:
        The resolved absolute path, or ``None`` when there is nothing usable.
    """
    if path is None:
        return None
    text = str(path).strip()
    if not text:
        return None
    try:
        return str(Path(text).expanduser().resolve(strict=False))
    except OSError:
        return None


def _git_env() -> dict[str, str]:
    """Return an environment that never opens a merge editor or prompt.

    Returns:
        A copy of ``os.environ`` with Git's interactive merge knobs disabled.
    """
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_EDITOR"] = "true"
    env["GIT_MERGE_AUTOEDIT"] = "no"
    return env


@dataclass(frozen=True)
class WorktreeMergeResult:
    """Outcome of merging the primary branch into one checkout.

    Attributes:
        worktree_path: Resolved checkout that was the merge target.
        primary_branch: Short name of the repository's primary branch, or
            ``None`` when it could not be determined.
        status: ``merged``, ``already_up_to_date``, ``conflict``, or ``failed``.
        message: Short human-readable reason (no secrets).
        conflicted_files: Paths Git reports as unmerged when ``status`` is
            ``conflict``; empty otherwise.
    """

    worktree_path: str
    primary_branch: str | None
    status: str
    message: str
    conflicted_files: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """Return whether the checkout is no longer behind (or never was)."""
        return self.status in {STATUS_MERGED, STATUS_ALREADY_UP_TO_DATE}

    @property
    def conflicted(self) -> bool:
        """Return whether Git left the checkout in a conflicted merge."""
        return self.status == STATUS_CONFLICT


def conflict_fix_prompt(result: WorktreeMergeResult) -> str:
    """Return the prompt an LLM instance is sent to finish a conflicted merge.

    Args:
        result: A :class:`WorktreeMergeResult` whose ``status`` is ``conflict``.

    Returns:
        Prompt text naming the worktree, the primary branch, and the conflicted
        files, asking the instance to resolve and complete the merge.
    """
    branch = result.primary_branch or "the primary branch"
    files = result.conflicted_files or ("(unlisted)",)
    listed = "\n".join(f"- {name}" for name in files)
    return (
        f"A git merge of the repository's primary branch ({branch}) into this "
        f"worktree has conflicts.\n\n"
        f"Worktree: {result.worktree_path}\n"
        f"Conflicted files:\n{listed}\n\n"
        f"Please resolve the merge conflicts in that worktree, complete the "
        f"merge (git add the resolved files and git commit), and leave the "
        f"worktree no longer behind {branch}. Do not abort the merge unless "
        f"the conflicts cannot be resolved."
    )


def _conflicted_files(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    repo_dir: str,
    *,
    timeout: float,
) -> tuple[str, ...]:
    """Return unmerged paths Git reports for ``repo_dir``.

    Args:
        runner: Subprocess runner.
        repo_dir: Checkout to inspect.
        timeout: Per-command timeout in seconds.

    Returns:
        Sorted unique unmerged path names, or ``()`` when Git has none.
    """
    text = _run_git(
        runner,
        repo_dir,
        ["diff", "--name-only", "--diff-filter=U"],
        timeout=timeout,
    )
    if not text:
        return ()
    return tuple(sorted({line.strip() for line in text.splitlines() if line.strip()}))


def _has_merge_head(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    repo_dir: str,
    *,
    timeout: float,
) -> bool:
    """Return whether ``MERGE_HEAD`` exists in ``repo_dir``.

    Args:
        runner: Subprocess runner.
        repo_dir: Checkout to inspect.
        timeout: Per-command timeout in seconds.

    Returns:
        ``True`` when Git reports an in-progress merge.
    """
    text = _run_git(
        runner,
        repo_dir,
        ["rev-parse", "-q", "--verify", "MERGE_HEAD"],
        timeout=timeout,
    )
    return bool(text)


def _conflict_result(
    resolved: str,
    branch: str | None,
    files: tuple[str, ...],
    *,
    message: str,
) -> WorktreeMergeResult:
    """Build a conflict outcome.

    Args:
        resolved: Checkout path.
        branch: Primary branch name.
        files: Unmerged paths.
        message: Short reason.

    Returns:
        A conflict :class:`WorktreeMergeResult`.
    """
    return WorktreeMergeResult(
        worktree_path=resolved,
        primary_branch=branch,
        status=STATUS_CONFLICT,
        message=message,
        conflicted_files=files,
    )


def merge_primary_into_worktree(
    worktree_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _MERGE_TIMEOUT_SECONDS,
    logger: DebugLogger | None = None,
) -> WorktreeMergeResult:
    """Merge the repository's primary branch into ``worktree_path``.

    Strictly local: no fetch runs. A clean fast-forward or merge commit is
    ``merged``; an already-level checkout is ``already_up_to_date`` (not a
    conflict). When Git stops with unmerged paths the worktree is left in that
    conflicted merge state. Other failures (dirty tree, missing repo, detached
    primary, timeout) are ``failed`` and do not pretend the merge landed.

    Args:
        worktree_path: Target checkout. The repository's main working tree is
            accepted and treated as already up to date (it *is* the primary).
        runner: Subprocess runner (injectable for tests).
        timeout: Per-command timeout in seconds.
        logger: Centralized debug logger; defaults to a private instance.

    Returns:
        A :class:`WorktreeMergeResult` describing what Git did.
    """
    log = logger or DebugLogger()
    resolved = _resolve_path(worktree_path)
    if resolved is None:
        log.log_entry("worktree_merge.py:rejected", reason="no_path")
        return WorktreeMergeResult(
            worktree_path="",
            primary_branch=None,
            status=STATUS_FAILED,
            message="No worktree path.",
        )
    lookup_timeout = min(timeout, _GIT_TIMEOUT_SECONDS)
    records = list_worktree_records(
        resolved, runner=runner, timeout=lookup_timeout
    )
    if not records:
        log.log_entry(
            "worktree_merge.py:rejected",
            path=resolved,
            reason="not_a_repo",
        )
        return WorktreeMergeResult(
            worktree_path=resolved,
            primary_branch=None,
            status=STATUS_FAILED,
            message="Not a git checkout.",
        )
    primary = records[0]
    branch = primary.branch
    if not branch:
        log.log_entry(
            "worktree_merge.py:rejected",
            path=resolved,
            reason="detached_primary",
        )
        return WorktreeMergeResult(
            worktree_path=resolved,
            primary_branch=None,
            status=STATUS_FAILED,
            message="Primary checkout is detached; no branch to merge.",
        )
    known = {_resolve_path(record.path) for record in records}
    if resolved not in known:
        log.log_entry(
            "worktree_merge.py:rejected",
            path=resolved,
            reason="unknown_worktree",
        )
        return WorktreeMergeResult(
            worktree_path=resolved,
            primary_branch=branch,
            status=STATUS_FAILED,
            message="Path is not one of this repository's worktrees.",
        )
    if resolved == _resolve_path(primary.path):
        log.log_entry(
            "worktree_merge.py:already_up_to_date",
            path=resolved,
            branch=branch,
            reason="is_primary",
        )
        return WorktreeMergeResult(
            worktree_path=resolved,
            primary_branch=branch,
            status=STATUS_ALREADY_UP_TO_DATE,
            message=f"Checkout is the primary branch ({branch}).",
        )
    existing = _conflicted_files(runner, resolved, timeout=lookup_timeout)
    if existing or _has_merge_head(runner, resolved, timeout=lookup_timeout):
        files = existing or ("(unlisted)",)
        log.log_entry(
            "worktree_merge.py:already_conflicted",
            path=resolved,
            branch=branch,
            files=list(files),
        )
        return _conflict_result(
            resolved,
            branch,
            existing,
            message="Worktree already has an unfinished merge with conflicts.",
        )
    try:
        completed = runner(
            ["git", "merge", "--no-edit", "--no-stat", branch],
            cwd=resolved,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
            env=_git_env(),
        )
    except subprocess.TimeoutExpired:
        log.warn("worktree_merge.py:timeout", path=resolved, branch=branch)
        return WorktreeMergeResult(
            worktree_path=resolved,
            primary_branch=branch,
            status=STATUS_FAILED,
            message=f"git merge timed out after {timeout:.0f}s.",
        )
    except Exception as error:
        log.warn(
            "worktree_merge.py:run_failed",
            path=resolved,
            branch=branch,
            error=str(error),
        )
        return WorktreeMergeResult(
            worktree_path=resolved,
            primary_branch=branch,
            status=STATUS_FAILED,
            message="git merge could not be started.",
        )
    stdout = (getattr(completed, "stdout", None) or "").strip()
    stderr = (getattr(completed, "stderr", None) or "").strip()
    code = int(getattr(completed, "returncode", 1) or 0)
    if code == 0:
        normalized = stdout.lower().replace("-", " ")
        if "already up to date" in normalized:
            log.log_entry(
                "worktree_merge.py:already_up_to_date",
                path=resolved,
                branch=branch,
            )
            return WorktreeMergeResult(
                worktree_path=resolved,
                primary_branch=branch,
                status=STATUS_ALREADY_UP_TO_DATE,
                message=f"Already up to date with {branch}.",
            )
        log.log_entry(
            "worktree_merge.py:merged",
            path=resolved,
            branch=branch,
        )
        return WorktreeMergeResult(
            worktree_path=resolved,
            primary_branch=branch,
            status=STATUS_MERGED,
            message=f"Merged {branch} into the worktree.",
        )
    unmerged = _conflicted_files(runner, resolved, timeout=lookup_timeout)
    if unmerged or _has_merge_head(runner, resolved, timeout=lookup_timeout):
        log.log_entry(
            "worktree_merge.py:conflict",
            path=resolved,
            branch=branch,
            files=list(unmerged),
        )
        return _conflict_result(
            resolved,
            branch,
            unmerged,
            message=f"Merge of {branch} conflicted.",
        )
    detail = (stderr or stdout).splitlines()
    short = detail[0].strip() if detail else "git merge failed."
    log.warn(
        "worktree_merge.py:failed",
        path=resolved,
        branch=branch,
        returncode=code,
        detail=short,
    )
    return WorktreeMergeResult(
        worktree_path=resolved,
        primary_branch=branch,
        status=STATUS_FAILED,
        message=short,
    )
