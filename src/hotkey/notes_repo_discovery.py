"""Git repository and worktree discovery helpers for the notes overlay.

These helpers back the notes-mode project/worktree menus: they locate git
repositories under a scan root, list a repository's worktrees, and resolve the
main checkout that owns a given worktree path. The search and
Git queries run in native code (``rust/src/project/discovery.rs``).
"""

from __future__ import annotations

import os
import subprocess

from ..native import call


def discover_git_repos(root: str) -> list[str]:
    """List the Git checkouts below a folder.

    Hidden folders and checkouts inside another checkout are left out.

    Parameters: root - folder to search.
    Returns: paths relative to the folder, in order.
    """
    print(f"{root=}")
    result = call("checkouts", path=root)
    print(result)
    return result


# Upper bound for the git calls behind the worktree picker; the overlay runs
# on the hotkey thread, so a hung git must not freeze input routing.
_WORKTREE_GIT_TIMEOUT = 5.0


def _git_lines(args: list[str]) -> list[str]:
    """Run a git query and return its stdout lines, or ``[]`` on any failure.

    Worktree listing is best-effort UI decoration: a missing git binary, a
    deleted checkout, or a timeout must degrade to an empty picker rather
    than crash the hotkey controller.
    """
    try:
        completed = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            timeout=_WORKTREE_GIT_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if completed.returncode != 0:
        return []
    return completed.stdout.splitlines()


def _one_line_preview(text: str, limit: int) -> str:
    """Return the first line of ``text`` clipped to ``limit`` characters.

    Used for overlay headers that quote a note back at the user (e.g. the
    worktree picker title) where the full, possibly multiline, note body
    would push the actionable list off screen.
    """
    first = text.splitlines()[0] if text else ""
    if len(first) <= limit:
        return first
    return first[: max(0, limit - 1)] + "…"


def list_repo_worktrees(repo: str) -> list[tuple[str, str, int]]:
    """List a repository's worktrees, the most recently committed first.

    Parameters: repo - any checkout of the repository.
    Returns: path, branch (empty when detached) and commit time of each; empty when Git fails.
    """
    print(f"{repo=}")
    result = [tuple(row) for row in call("worktrees", path=repo)]
    print(result)
    return result


# Shared family worktree store segment used by general-programming-guidelines
# (``projects/.worktrees/<repo>-wt-<task>``). Fresh agent launches must not
# treat a path under this segment as the project's default checkout.
_SHARED_WORKTREES_DIRNAME = ".worktrees"


def is_under_shared_worktrees_store(path: str | None) -> bool:
    """Return whether ``path`` lies under a shared ``.worktrees`` store.

    Detects the family-store layout ``…/.worktrees/<name>`` by path segment so
    accidental project tags or stale launch cwds under that store are visible
    to the launch-path resolver. Empty or non-string paths are not under the
    store.

    Args:
        path: Absolute or user-relative filesystem path to inspect.

    Returns:
        ``True`` when a path segment equals ``.worktrees``.
    """
    if not path or not isinstance(path, str):
        return False
    normalized = os.path.abspath(os.path.expanduser(path))
    return _SHARED_WORKTREES_DIRNAME in normalized.split(os.sep)


def main_checkout_for_path(path: str) -> str | None:
    """Find the primary checkout of a repository.

    Parameters: path - primary checkout or linked worktree.
    Returns: the primary checkout, or None when it cannot be told.
    """
    print(f"{path=}")
    result = call("primary_checkout", path=path) if path and isinstance(path, str) else None
    print(result)
    return result


def resolve_default_project_checkout(path: str) -> str:
    """Prefer the main project checkout over a shared ``.worktrees`` path.

    Fresh note launches start in the project's default working tree. When a
    tagged project path (or other candidate) points under the shared
    ``.worktrees`` store, map it back to the main checkout when git metadata
    allows. Paths outside that store are left unchanged.

    Args:
        path: Candidate launch directory (typically a tagged project path).

    Returns:
        Absolute main-checkout path when ``path`` is under ``.worktrees`` and
        resolvable; otherwise the absolute form of ``path``.
    """
    if not path:
        return path
    absolute = os.path.abspath(os.path.expanduser(path))
    if not is_under_shared_worktrees_store(absolute):
        return absolute
    main = main_checkout_for_path(absolute)
    if main and os.path.isdir(main):
        return main
    return absolute
