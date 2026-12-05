"""Git repository and worktree discovery helpers for the notes overlay.

These helpers back the notes-mode project/worktree menus: they locate git
repositories under a scan root, list a repository's worktrees, and resolve the
main checkout that owns a given worktree path. They are pure filesystem/git
queries with no notes-overlay state, so they live outside the controller.

Extracted verbatim from :mod:`src.hotkey.notes_mode` during the notes-monolith
breakdown; behavior is unchanged.
"""

from __future__ import annotations

import os
import subprocess


# How deep below the projects root the repo picker searches for .git folders.
_REPO_SCAN_MAX_DEPTH = 4


def discover_git_repos(root: str) -> list[str]:
    """Return git working copies under ``root`` as sorted relative paths.

    Walks the projects folder and its subfolders, keeping every directory that
    contains a ``.git`` entry (an active repository). Hidden directories are
    skipped and the walk does not descend into a repository once found, so
    nested checkouts/submodules do not flood the picker.

    Args:
        root: The projects root directory to scan.

    Returns:
        Repository paths relative to ``root``, sorted alphabetically.
    """
    base = os.path.abspath(os.path.expanduser(root))
    repos: list[str] = []
    for current, dirnames, _filenames in os.walk(base, topdown=True):
        relative = os.path.relpath(current, base)
        depth = 0 if relative == "." else relative.count(os.sep) + 1
        if os.path.exists(os.path.join(current, ".git")):
            if relative != ".":
                repos.append(relative)
            dirnames[:] = []
            continue
        if depth >= _REPO_SCAN_MAX_DEPTH:
            dirnames[:] = []
            continue
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
    return sorted(repos)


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
    """Return the git worktrees of ``repo``, most recently committed first.

    Feeds the notes-UI worktree picker: each worktree is a candidate
    work-in-progress checkout a fresh agent context window (or a newer
    model) can be pointed at to continue an earlier attempt.

    Args:
        repo: Path of any checkout of the repository (the main working copy
            a project is tagged with).

    Returns:
        ``(path, branch, last_commit_epoch)`` tuples — branch is ``""`` for a
        detached HEAD — sorted by last commit time, newest first. Empty when
        ``repo`` is not a git checkout or git is unavailable.
    """
    worktrees: list[tuple[str, str, int]] = []
    path: str | None = None
    branch = ""
    entries: list[tuple[str, str]] = []
    for line in [*_git_lines(["-C", repo, "worktree", "list", "--porcelain"]), ""]:
        if line.startswith("worktree "):
            path = line[len("worktree "):]
            branch = ""
        elif line.startswith("branch refs/heads/"):
            branch = line[len("branch refs/heads/"):]
        elif not line.strip():
            if path is not None:
                entries.append((path, branch))
            path = None
            branch = ""
    for wt_path, wt_branch in entries:
        stamp_lines = _git_lines(["-C", wt_path, "log", "-1", "--format=%ct"])
        try:
            stamp = int(stamp_lines[0].strip()) if stamp_lines else 0
        except ValueError:
            stamp = 0
        worktrees.append((wt_path, wt_branch, stamp))
    worktrees.sort(key=lambda item: item[2], reverse=True)
    return worktrees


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


def _git_common_dir_for_checkout(checkout: str) -> str | None:
    """Return the absolute common git directory for ``checkout``, if any.

    Reads ``.git`` metadata without spawning git so launch resolution stays
    safe on the hotkey thread. Main checkouts use a ``.git`` directory; linked
    worktrees use a ``gitdir:`` file that points at the common object store.

    Args:
        checkout: Path of a working tree (main or linked).

    Returns:
        Absolute path of the common ``.git`` directory, or ``None`` when the
        path is not a git checkout or metadata is unreadable.
    """
    try:
        root = os.path.abspath(os.path.expanduser(checkout))
    except (TypeError, ValueError, OSError):
        return None
    dot_git = os.path.join(root, ".git")
    if os.path.isdir(dot_git):
        return os.path.abspath(dot_git)
    if not os.path.isfile(dot_git):
        return None
    try:
        with open(dot_git, encoding="utf-8") as handle:
            first = handle.readline().strip()
    except OSError:
        return None
    if not first.startswith("gitdir: "):
        return None
    git_dir = first[len("gitdir: ") :].strip()
    if not git_dir:
        return None
    if not os.path.isabs(git_dir):
        git_dir = os.path.join(root, git_dir)
    git_dir = os.path.abspath(git_dir)
    common_file = os.path.join(git_dir, "commondir")
    if not os.path.isfile(common_file):
        return git_dir
    try:
        with open(common_file, encoding="utf-8") as handle:
            common = handle.readline().strip()
    except OSError:
        return git_dir
    if not common:
        return git_dir
    if not os.path.isabs(common):
        common = os.path.join(git_dir, common)
    return os.path.abspath(common)


def main_checkout_for_path(path: str) -> str | None:
    """Resolve the primary working tree for a git checkout path.

    Args:
        path: Any checkout of a repository (main tree or linked worktree).

    Returns:
        Absolute path of the main working tree (parent of the common ``.git``
        directory) when discoverable; otherwise ``None``.
    """
    if not path or not isinstance(path, str):
        return None
    common = _git_common_dir_for_checkout(path)
    if common is None:
        return None
    base = os.path.basename(common.rstrip(os.sep))
    if base == ".git":
        return os.path.dirname(common)
    return None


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
