"""Resolve a pinned review, hovered tile or Kitty process to its Git root."""

from pathlib import Path
import subprocess

from ..agent_monitor.published_status import edited_worktrees, read_published_snapshot
from .notes_mode_codex_instance import tmux_name_for_kitty_pid


def require_directory(path):
    """Reject missing targets instead of falling back to the interceptor repository.
    Parameters: path - terminal or review directory.
    Returns: absolute existing directory.
    """
    print(f"{path=}")
    if not path or not Path(path).is_absolute() or not Path(path).is_dir():
        raise ValueError("No current checkout")
    result = Path(path).resolve()
    print(result)
    return result


def checkout_for(source):
    """Prefer the selected review, then exact task worktrees, then the pinned terminal.
    Parameters: source - initiating identity.
    Returns: physical Git checkout root.
    """
    print(f"{source=}")
    if source.workspace:
        path = source.workspace.root
    else:
        window = source.window
        name = (tmux_name_for_kitty_pid(window.pid, window.window_id, prefix="acc-")
                if window else source.target.get("tmux_name"))
        path = source.target.get("worktree")
        if name:
            rows = read_published_snapshot().get("entries", [])
            matches = [row for row in rows if isinstance(row, dict) and row.get("tmux_name") == name]
            if len(matches) == 1:
                row = matches[0]
                edited = edited_worktrees(row)
                current = row.get("worktree_path")
                if edited:
                    path = current if current in edited else edited[-1]
                else:
                    path = current or path or row.get("project_path")
            if not path:
                path = subprocess.check_output(
                    ["tmux", "display-message", "-p", "-t", f"={name}:", "#{pane_current_path}"],
                    timeout=3, text=True,
                ).strip()
        elif window:
            from scripts.launcher_common import _newest_shell_descendant

            pid = _newest_shell_descendant(window.pid) or window.pid
            path = Path(f"/proc/{pid}/cwd").resolve(strict=True)
    directory = require_directory(path)
    root = subprocess.check_output(
        ["git", "-C", str(directory), "rev-parse", "--show-toplevel"],
        stderr=subprocess.DEVNULL, timeout=5, text=True,
    )
    result = require_directory(root.rstrip("\n"))
    print(result)
    return result
