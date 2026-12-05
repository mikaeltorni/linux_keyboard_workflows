"""Shared Git worktree record helpers for notes-related repository features.

The notes app and code-review tools need the paths and branches reported by
``git worktree list --porcelain``. This module owns that parsing and the
short-timeout local Git call used to retrieve it. Higher-level features decide
which worktree facts to display or act on.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# Cap a single Git lookup so a stuck subprocess cannot freeze a worker.
_GIT_TIMEOUT_SECONDS = 1.0


def _run_git(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    repo_dir: str,
    args: list[str],
    *,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> str:
    """Run a Git command in ``repo_dir`` and return stripped stdout, or ``""``.

    Any failure (non-zero exit, timeout, missing repo, or runner exception)
    resolves to an empty string so worktree discovery remains best-effort.

    Args:
        runner: Subprocess runner (injectable for tests).
        repo_dir: Working directory for the Git command.
        args: Arguments after ``git``.
        timeout: Seconds before the command is abandoned.

    Returns:
        Stripped stdout on success, otherwise ``""``.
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


@dataclass(frozen=True)
class WorktreeRecord:
    """One entry of ``git worktree list --porcelain``.

    Attributes:
        path: Absolute checkout path as Git reported it.
        branch: Short branch name, or ``None`` for a detached/bare worktree.
    """

    path: str
    branch: str | None


def parse_worktree_records(porcelain: str) -> list[WorktreeRecord]:
    """Return the per-worktree path/branch records from ``worktree list``.

    The porcelain stream lists one record per worktree, records separated by a
    blank line. Each record starts with a ``worktree <path>`` line and may carry
    a ``branch refs/heads/<name>`` line, a ``detached`` line, or a ``bare`` line.
    The first record is the main working tree.

    Args:
        porcelain: Raw ``git worktree list --porcelain`` stdout.

    Returns:
        One :class:`WorktreeRecord` per worktree in listing order. Records
        without a parsable ``worktree <path>`` header are skipped.
    """
    records: list[WorktreeRecord] = []
    path: str | None = None
    branch: str | None = None
    for raw_line in porcelain.splitlines():
        line = raw_line.rstrip()
        if line.startswith("worktree "):
            if path is not None:
                records.append(WorktreeRecord(path=path, branch=branch))
            path = line[len("worktree ") :].strip()
            branch = None
        elif line.startswith("branch refs/heads/"):
            branch = line[len("branch refs/heads/") :]
        # ``detached`` / ``bare`` / ``HEAD ...`` lines leave branch as None.
    if path is not None:
        records.append(WorktreeRecord(path=path, branch=branch))
    return records


def list_worktree_records(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> list[WorktreeRecord]:
    """Return every worktree of ``repo_path`` (main first), or ``[]``.

    This is the shared entry point for callers that need linked checkout paths
    and branches, including the project diffstat and worktree action helpers.

    Args:
        repo_path: Project-tagged repository path, or ``None``.
        runner: Subprocess runner (injectable for tests).
        timeout: Per-command timeout in seconds.

    Returns:
        Parsed records, or an empty list when the path is pathless, not a Git
        checkout, or Git could not be read.
    """
    if repo_path is None:
        return []
    path_text = str(repo_path).strip()
    if not path_text:
        return []
    repo = Path(path_text).expanduser()
    try:
        resolved = str(repo.resolve(strict=False))
    except OSError:
        return []
    if not (repo / ".git").exists():
        return []
    porcelain = _run_git(
        runner, resolved, ["worktree", "list", "--porcelain"], timeout=timeout
    )
    if not porcelain:
        return []
    return parse_worktree_records(porcelain)


__all__ = [
    "WorktreeRecord",
    "list_worktree_records",
    "parse_worktree_records",
]
