"""Cheap identity of everything that can change a repository's ref answers."""

import os
from pathlib import Path

_SHARED_FILES = ("HEAD", "packed-refs", "config", "shallow", "info/attributes", "info/grafts")
_WORKTREE_FILES = ("HEAD", "gitdir", "config.worktree")


def _file_stamps(paths) -> list:
    """Identify file versions without reading them.

    Parameters: paths - files to inspect.
    Returns: change time, modification time, size and inode per file, or None when absent.
    """
    print(f"paths={len(paths)}")
    result = []
    for path in paths:
        try:
            info = os.stat(path)
            result.append((info.st_ctime_ns, info.st_mtime_ns, info.st_size, info.st_ino))
        except OSError:
            result.append(None)
    print(len(result))
    return result


def _tree_stamps(root: str) -> list:
    """Identify every file below a ref or reflog directory.

    Parameters: root - directory to walk.
    Returns: sorted path and version pairs.
    """
    print(f"root={root}")
    result, pending = [], [root]
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
                    else:
                        info = entry.stat(follow_symlinks=False)
                        result.append((entry.path, info.st_ctime_ns, info.st_mtime_ns, info.st_size, info.st_ino))
        except OSError:
            continue  # Git removes empty ref directories while it runs.
    result.sort()
    print(len(result))
    return result


def common_git_dir(checkout) -> str:
    """Find the Git directory shared by all linked worktrees.

    Parameters: checkout - top directory of a primary or linked checkout.
    Returns: absolute shared directory, or an empty string when unknown.
    """
    print(f"checkout={checkout}")
    result, marker = "", Path(checkout) / ".git"
    try:
        if marker.is_dir():
            result = str(marker.resolve())
        else:
            text = marker.read_text(encoding="utf-8").strip()
            if text.startswith("gitdir: "):
                private = Path(checkout, text.removeprefix("gitdir: "))
                result = str((private / (private / "commondir").read_text(encoding="utf-8").strip()).resolve())
    except (OSError, ValueError):
        result = ""
    print(result)
    return result


def repository_state(common: str) -> int | None:
    """Summarize refs, reflogs, checkouts and settings as one comparable value.

    Parameters: common - shared Git directory from common_git_dir.
    Returns: a value that differs after any change, or None when it cannot be known.
    """
    print(f"common={common}")
    result = None
    if common and not os.path.isdir(os.path.join(common, "reftable")):
        stamps = _file_stamps([os.path.join(common, name) for name in _SHARED_FILES])
        trees = [_tree_stamps(os.path.join(common, name)) for name in ("refs", "logs")]
        linked = os.path.join(common, "worktrees")
        try:
            names = sorted(os.listdir(linked))
        except OSError:
            names = []
        checkouts = _file_stamps([os.path.join(linked, name, item) for name in names for item in _WORKTREE_FILES])
        result = hash((tuple(stamps), tuple(map(tuple, trees)), tuple(names), tuple(checkouts)))
    print(result)
    return result
