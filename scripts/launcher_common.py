"""Working directory of the focused terminal, for directory hotkeys.

The native kitty launchers resolve it the same way in ``rust/src/launcher``.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess

_SHELL_NAMES = {"bash", "zsh", "fish", "sh", "dash"}


def resolve_target_cwd(explicit_cwd: str | None, logger: logging.Logger | None = None) -> str:
    """Resolve the working directory the launched terminal(s) should use.

    Resolution order:
        1. An explicit ``--cwd`` argument.
        2. The ``KBW_KITTY_CWD`` environment variable.
        3. The cwd of the shell inside the currently focused window (X11).
        4. The user's home directory.

    Args:
        explicit_cwd: Directory passed on the command line, if any.
        logger: Optional logger for tracing the resolution path.

    Returns:
        An existing directory path.
    """
    for source, candidate in (
        ("argument", explicit_cwd),
        ("environment", os.environ.get("KBW_KITTY_CWD")),
        ("active window", _active_window_cwd(logger)),
    ):
        expanded_candidate = (
            os.path.expanduser(os.path.expandvars(candidate))
            if candidate
            else None
        )
        if expanded_candidate and os.path.isdir(expanded_candidate):
            if logger:
                logger.info(
                    "Resolved target cwd from %s: %s",
                    source,
                    expanded_candidate,
                )
            return expanded_candidate
    home = os.path.expanduser("~")
    if logger:
        logger.info("Falling back to home directory: %s", home)
    return home


def _active_window_cwd(logger: logging.Logger | None = None) -> str | None:
    """Return the cwd of the shell running in the focused X11 window, if any.

    Reads ``_NET_ACTIVE_WINDOW`` / ``_NET_WM_PID`` via ``xprop``, then walks the
    process tree under that PID looking for the most recently started shell and
    reads its ``/proc/<pid>/cwd``. Returns None when anything is unavailable
    (Wayland-only session, missing xprop, no shell child, permissions).
    """
    try:
        root = subprocess.run(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            capture_output=True, text=True, timeout=5,
        )
        match = re.search(r"window id # (0x[0-9a-fA-F]+)", root.stdout)
        if not match:
            return None
        pid_out = subprocess.run(
            ["xprop", "-id", match.group(1), "_NET_WM_PID"],
            capture_output=True, text=True, timeout=5,
        )
        pid_match = re.search(r"= (\d+)", pid_out.stdout)
        if not pid_match:
            return None
        window_pid = int(pid_match.group(1))
    except (OSError, subprocess.SubprocessError):
        return None

    shell_pid = _newest_shell_descendant(window_pid) or window_pid
    try:
        cwd = os.readlink(f"/proc/{shell_pid}/cwd")
    except OSError:
        return None
    if logger:
        logger.info("Active window pid=%s shell pid=%s cwd=%s", window_pid, shell_pid, cwd)
    return cwd


def _newest_shell_descendant(root_pid: int) -> int | None:
    """Return the highest-PID shell process descending from ``root_pid``."""
    children: dict[int, list[int]] = {}
    names: dict[int, str] = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8") as stat_file:
                stat = stat_file.read()
            name = stat[stat.index("(") + 1:stat.rindex(")")]
            ppid = int(stat[stat.rindex(")") + 2:].split()[1])
        except (OSError, ValueError):
            continue
        names[pid] = name
        children.setdefault(ppid, []).append(pid)

    shells: list[int] = []
    queue = [root_pid]
    while queue:
        pid = queue.pop()
        for child in children.get(pid, []):
            if names.get(child) in _SHELL_NAMES:
                shells.append(child)
            queue.append(child)
    return max(shells) if shells else None
