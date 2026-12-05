"""launcher_common.py - shared helpers for the kitty launcher scripts.

Provides logging into the repository's ``.log/`` directory, resolution of the
target working directory (explicit argument -> env override -> active window's
shell cwd -> home), and the kitty argv builder used by both launchers.

Components:
    - setup_logger: File logger writing under <repo>/.log/.
    - resolve_target_cwd: Pick the directory the new terminal(s) should open in.
    - build_kitty_argv: Compose the kitty command line for one launch,
      including the per-provider WM_CLASS that gives agent terminals their
      provider icon (see src/agent_window_icons.py).
    - spawn_kitty: Launch a detached kitty window for a single plan.

Usage example:
    cwd = resolve_target_cwd(args.cwd)
    spawn_kitty({"cwd": cwd, "command": "ls"}, logger)
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agent_window_icons import agent_key_for_command, ensure_agent_window_icon
from src.debug_logger import get_logger
from src.notes.xrandr_current import cached_monitor_geometry, xrandr_current_argv

_SHELL_NAMES = {"bash", "zsh", "fish", "sh", "dash"}
_CLIENT_MESSAGE = 33
_SUBSTRUCTURE_NOTIFY_MASK = 1 << 19
_SUBSTRUCTURE_REDIRECT_MASK = 1 << 20
_MOVE_X = 1 << 8
_MOVE_Y = 1 << 9
_SOURCE_APPLICATION = 1 << 12


class _XClientMessageData(ctypes.Union):
    _fields_ = [
        ("bytes", ctypes.c_char * 20),
        ("shorts", ctypes.c_short * 10),
        ("longs", ctypes.c_long * 5),
    ]


class _XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("message_type", ctypes.c_ulong),
        ("format", ctypes.c_int),
        ("data", _XClientMessageData),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [
        ("client_message", _XClientMessageEvent),
        ("padding", ctypes.c_long * 24),
    ]


def is_git_repository(path: str) -> bool:
    """Return True when ``path`` contains a ``.git`` entry.

    The fan-out launchers (``§km`` / ``§ks``) open a terminal per subfolder.
    Restricting them to directories that hold a ``.git`` entry keeps them from
    descending into folders that merely group projects, so commands never run
    inside non-repository directories that should not be touched. A ``.git``
    directory (normal clone) and a ``.git`` file (submodule or linked worktree)
    both qualify.

    Args:
        path: Absolute path to the candidate subdirectory.

    Returns:
        True when ``path`` is the root of a git working tree.
    """
    return os.path.exists(os.path.join(path, ".git"))


def command_executable_name(command: str) -> str | None:
    """Return the executable basename selected by a shell command.

    Leading environment assignments and an optional ``env`` wrapper are
    ignored, so configured names do not depend on an installation path.

    Args:
        command: Shell command entered by the user.

    Returns:
        Executable basename, or ``None`` when the command cannot be parsed.
    """
    try:
        tokens = shlex.split(command)
    except ValueError:
        return None
    index = 0
    while index < len(tokens) and re.match(
        r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[index]
    ):
        index += 1
    if index < len(tokens) and tokens[index] == "env":
        index += 1
        while index < len(tokens) and (
            tokens[index].startswith("-")
            or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[index])
        ):
            index += 1
    if index >= len(tokens):
        return None
    return os.path.basename(tokens[index])


def command_uses_clean_git_filter(
    command: str,
    configured_commands: set[str] | None,
) -> bool:
    """Return whether ``command`` is configured to skip clean worktrees.

    Args:
        command: Shell command entered by the user.
        configured_commands: Executable basenames supplied by the binding.
    """
    executable = command_executable_name(command)
    return bool(executable and executable in (configured_commands or set()))


def git_worktree_is_clean(path: str, logger=None) -> bool:
    """Return whether Git reports no staged, unstaged, or untracked changes.

    The check fails open: a missing Git executable, timeout, or non-zero status
    returns ``False`` so a project is launched instead of silently suppressed.

    Args:
        path: Repository path selected from the user-configured launcher root.
        logger: Optional centralized launcher logger for status decisions.
    """
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                path,
                "status",
                "--porcelain=v1",
                "--untracked-files=normal",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        if logger:
            logger.warning("Git status failed for %s: %s", path, error)
        return False
    if result.returncode != 0:
        if logger:
            logger.warning(
                "Git status returned %d for %s; keeping launch plan",
                result.returncode,
                path,
            )
        return False
    clean = not result.stdout.strip()
    if logger:
        logger.info("Git worktree is %s: %s", "clean" if clean else "dirty", path)
    return clean


def setup_logger(name: str):
    """Create a logger writing timestamped lines to <repo>/.log/<name>.log.

    Args:
        name: Base name for both the logger and its log file.

    Returns:
        A configured ``logging.Logger`` that also echoes to stderr.
    """
    return get_logger(name, f"{name}.log", log_root=PROJECT_ROOT / ".log", stream=True)


def resolve_target_cwd(explicit_cwd: str | None, logger: logging.Logger | None = None) -> str:
    """Resolve the working directory the launched terminal(s) should use.

    Resolution order:
        1. An explicit ``--cwd`` argument.
        2. The ``PHRASE_AUTOMATION_KITTY_CWD`` environment variable.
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
        ("environment", os.environ.get("PHRASE_AUTOMATION_KITTY_CWD")),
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


def build_kitty_argv(
    cwd: str,
    command: str,
    *,
    window_name: str | None = None,
) -> list[str]:
    """Compose the kitty argv for one terminal launch.

    ``--detach`` keeps the launcher from blocking on the window. After the
    command finishes the process execs into an interactive bash instead of
    using ``--hold``: a held window has no live shell, so further typing —
    including § hotkey sequences — would go nowhere. With ``exec bash`` the
    output stays visible and the terminal remains fully usable.

    When the command starts an agent launcher, the window gets a per-provider
    WM_CLASS (``kitty-agent-<launcher>``) backed by a generated desktop entry,
    so the dock and task switcher show that provider's mark instead of the
    generic kitty icon. The class keeps its ``kitty`` substring because the
    focus probes identify terminals that way. Non-agent launches, and agent
    launches whose icon could not be installed, keep the shared ``kitty``
    class.

    Args:
        cwd: Directory the new terminal starts in.
        command: Shell command executed inside the terminal.
        window_name: Optional WM_CLASS instance name used to locate the mapped
            X11 window without changing kitty's shared application class.

    Returns:
        The argv list for ``subprocess.Popen``.
    """
    argv = ["kitty", "--detach"]
    agent_class = ensure_agent_window_icon(agent_key_for_command(command))
    if agent_class:
        argv.extend(["--class", agent_class])
        if window_name:
            argv.extend(["--name", window_name])
    elif window_name:
        argv.extend(["--class", "kitty", "--name", window_name])
    argv.extend(["--directory", cwd, "bash", "-c", f"{command}; exec bash"])
    return argv


def spawn_kitty(
    plan: dict,
    logger: logging.Logger,
    *,
    window_name: str | None = None,
) -> bool:
    """Launch one detached kitty terminal for a launch plan.

    Args:
        plan: Mapping with ``cwd`` and ``command`` keys.
        logger: Logger receiving the launch outcome.
        window_name: Optional unique WM_CLASS instance name for window lookup.

    Returns:
        True when the kitty process was spawned, False on failure.
    """
    argv = build_kitty_argv(
        plan["cwd"],
        plan["command"],
        window_name=window_name,
    )
    logger.info("Spawning kitty: cwd=%s command=%r", plan["cwd"], plan["command"])
    try:
        subprocess.Popen(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as error:
        logger.error("Failed to spawn kitty in %s: %s", plan["cwd"], error)
        return False
    return True


def _parse_primary_monitor_geometry(output: str) -> tuple[int, int, int, int] | None:
    """Parse cached RandR query output into primary x, y, width, height."""
    return cached_monitor_geometry(output)


def get_primary_monitor_geometry(
    logger: logging.Logger | None = None,
) -> tuple[int, int, int, int] | None:
    """Return the X11 primary monitor geometry reported by xrandr."""
    try:
        result = subprocess.run(
            xrandr_current_argv("--query"),
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as error:
        if logger:
            logger.warning("Could not query primary monitor: %s", error)
        return None

    geometry = _parse_primary_monitor_geometry(result.stdout)
    if geometry is None and logger:
        logger.warning("xrandr did not report an active primary monitor")
    return geometry


def _find_windows_by_instance(
    window_names: set[str],
) -> dict[str, int]:
    """Return mapped X11 window ids keyed by matching WM_CLASS instance name."""
    try:
        clients = subprocess.run(
            ["xprop", "-root", "_NET_CLIENT_LIST"],
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return {}

    matches: dict[str, int] = {}
    for window_id_text in re.findall(r"0x[0-9a-fA-F]+", clients.stdout):
        try:
            wm_class = subprocess.run(
                ["xprop", "-id", window_id_text, "WM_CLASS"],
                capture_output=True,
                text=True,
                timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        class_values = re.findall(r'"([^"]*)"', wm_class.stdout)
        for window_name in window_names.intersection(class_values):
            matches[window_name] = int(window_id_text, 16)
    return matches


def _request_window_move(window_id: int, x: int, y: int) -> bool:
    """Ask the X11 window manager to move a client via _NET_MOVERESIZE_WINDOW."""
    library_name = ctypes.util.find_library("X11")
    if not library_name:
        return False

    x11 = ctypes.CDLL(library_name)
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XSendEvent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_long,
        ctypes.POINTER(_XEvent),
    ]
    x11.XSendEvent.restype = ctypes.c_int
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]

    display = x11.XOpenDisplay(None)
    if not display:
        return False

    try:
        root = x11.XDefaultRootWindow(display)
        message_type = x11.XInternAtom(display, b"_NET_MOVERESIZE_WINDOW", 0)
        event = _XEvent()
        event.client_message.type = _CLIENT_MESSAGE
        event.client_message.send_event = 1
        event.client_message.display = display
        event.client_message.window = window_id
        event.client_message.message_type = message_type
        event.client_message.format = 32
        event.client_message.data.longs[0] = (
            _MOVE_X | _MOVE_Y | _SOURCE_APPLICATION
        )
        event.client_message.data.longs[1] = x
        event.client_message.data.longs[2] = y
        sent = x11.XSendEvent(
            display,
            root,
            0,
            _SUBSTRUCTURE_NOTIFY_MASK | _SUBSTRUCTURE_REDIRECT_MASK,
            ctypes.byref(event),
        )
        x11.XFlush(display)
        return bool(sent)
    finally:
        x11.XCloseDisplay(display)


def place_windows_on_primary_monitor(
    window_names: list[str],
    geometry: tuple[int, int, int, int],
    logger: logging.Logger,
    *,
    timeout: float = 10.0,
) -> bool:
    """Wait for named kitty windows and move each inside the primary monitor."""
    primary_x, primary_y, _width, _height = geometry
    pending = {window_name: index for index, window_name in enumerate(window_names)}
    deadline = time.monotonic() + timeout

    while pending and time.monotonic() < deadline:
        mapped = _find_windows_by_instance(set(pending))
        for window_name, window_id in mapped.items():
            index = pending[window_name]
            offset = 48 + (index % 12) * 16
            if _request_window_move(
                window_id,
                primary_x + offset,
                primary_y + offset,
            ):
                logger.info(
                    "Moved kitty window %s to primary monitor at %d,%d",
                    window_name,
                    primary_x + offset,
                    primary_y + offset,
                )
                del pending[window_name]
        if pending:
            time.sleep(0.1)

    if pending:
        logger.warning(
            "Could not place %d kitty window(s) on the primary monitor: %s",
            len(pending),
            ", ".join(sorted(pending)),
        )
        return False
    return True


def run_launcher(
    name: str,
    build_launch_plans,
    argv: list[str] | None = None,
    *,
    place_on_primary: bool = False,
) -> int:
    """Shared CLI entry point for both kitty launchers.

    Parses ``--command/--cwd/--dry-run``, resolves the target directory, builds
    the launch plans, and either prints them as JSON (dry run) or spawns kitty
    for each plan.

    Args:
        name: Logger/log-file name for this launcher.
        build_launch_plans: Callable(command, cwd) -> list of plan dicts.
        argv: Optional argument list (defaults to ``sys.argv[1:]``).
        place_on_primary: Move all successfully launched windows to the X11
            primary monitor after they map.

    Returns:
        Process exit code (0 on success, 1 when every spawn failed).
    """
    import argparse
    import json

    parser = argparse.ArgumentParser(description=f"{name}: open kitty terminal(s) running a command.")
    parser.add_argument("--command", required=True, help="Shell command to run in the new terminal(s).")
    parser.add_argument("--cwd", default=None, help="Working directory (defaults to the active window's shell cwd).")
    parser.add_argument(
        "--skip-clean-git-command",
        action="append",
        default=[],
        help="Executable name that should not launch for a clean Git worktree (repeatable).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print the launch plans as JSON without opening kitty.")
    args = parser.parse_args(argv)

    logger = setup_logger(name)
    cwd = resolve_target_cwd(args.cwd, logger)
    plans = build_launch_plans(
        args.command,
        cwd,
        skip_clean_git_for_commands=set(args.skip_clean_git_command),
        logger=logger,
    )
    logger.info("Built %d launch plan(s) for command %r in %s", len(plans), args.command, cwd)

    if args.dry_run:
        print(json.dumps(plans))
        return 0
    if not plans:
        logger.info("No kitty terminals to launch")
        return 0

    geometry = get_primary_monitor_geometry(logger) if place_on_primary else None
    launch_token = f"{os.getpid()}-{time.monotonic_ns()}"
    window_names = [
        f"phrase-automation-{launch_token}-{index}"
        for index in range(len(plans))
    ]
    results = [
        spawn_kitty(
            plan,
            logger,
            window_name=window_names[index] if geometry else None,
        )
        for index, plan in enumerate(plans)
    ]
    succeeded = sum(results)
    if geometry:
        launched_window_names = [
            window_name
            for window_name, success in zip(window_names, results)
            if success
        ]
        place_windows_on_primary_monitor(
            launched_window_names,
            geometry,
            logger,
        )
    logger.info("Spawned %d/%d kitty terminal(s)", succeeded, len(plans))
    return 0 if succeeded else 1
