"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/workspace_runtime.py (SRP split): outer.

The facade workspace_runtime.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from ..agent_monitor.mapper import select_direct_registry_entries_by_note_id
from ..agent_window_icons import agent_key_for_argv, ensure_agent_window_icon
from .kitty_outline import resolve_kitty_targets_for_tmux
from .primary_monitor import default_placement_monitor
from .acc_projects import effective_workspace
from .workspace_monitor_placement import (
    apply_workspace_monitor_placement,
    monitor_label,
    normalize_monitor,
    normalize_tile_mode,
    tile_label,
    tile_window_group,
)

import importlib as _importlib


def _facade():
    """Return the facade module notes.workspace_runtime (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.workspace_runtime module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'workspace_runtime')

from .workspace_runtime_constants import _TERMINAL_STARTUP_GRACE_SECONDS


def switch_to_workspace(
    workspace: int,
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> bool:
    """Switch the active X11 desktop to a 1-based notes workspace.

    Args:
        workspace: Notes workspace number from 1 through 10.
        which: Injectable executable lookup.
        run: Injectable subprocess runner.
        logger: Optional centralized project logger.

    Returns:
        ``True`` when ``xdotool`` accepted the workspace switch.
    """
    resolved = _facade().normalize_workspace(workspace)
    if resolved is None:  # pragma: no cover - the annotation excludes None
        return False
    executable_lookup = which or _facade().shutil.which
    xdotool = executable_lookup("xdotool")
    if not xdotool:
        if logger is not None:
            logger.warn("workspace_runtime.py:switch_workspace_no_xdotool")
        return False
    try:
        result = run(
            [xdotool, "set_desktop", str(resolved - 1)],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, _facade().subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:switch_workspace_failed",
                workspace=resolved,
                error=str(error),
            )
        return False
    if result.returncode != 0:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:switch_workspace_rejected",
                workspace=resolved,
                status=result.returncode,
            )
        return False
    if logger is not None:
        logger.info(
            "workspace_runtime.py:workspace_switched",
            workspace=resolved,
        )
    return True

def place_window_in_workspace(
    pid: int,
    workspace: int | None,
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = 10,
    delay: float = 0.5,
) -> list[str]:
    """Move the X11 windows owned by one process to a 0-based desktop index.

    Terminals such as kitty can expose a short-lived transient window before
    the real OS window maps, so a single search-and-move races the window
    manager and may relocate only the transient window. This loop re-scans the
    pid, moves every window it finds, verifies each landed on the target
    desktop, and only succeeds once two consecutive scans return the same
    verified window set.
    """
    resolved = _facade().normalize_workspace(workspace)
    executable_lookup = which or _facade().shutil.which
    xdotool = executable_lookup("xdotool")
    if resolved is None or not pid or not xdotool:
        return []
    target = resolved - 1
    previous_verified: list[str] | None = None
    window_ids: list[str] = []
    for attempt in range(attempts):
        if attempt:
            sleep(delay)
        window_ids = _facade()._window_ids_for_pid(pid, which=which, run=run, logger=logger)
        verified = bool(window_ids) and all(
            _facade()._move_window_to_desktop(xdotool, window_id, target, run=run, logger=logger)
            for window_id in window_ids
        )
        if verified and window_ids == previous_verified:
            if logger is not None:
                logger.info(
                    "workspace_runtime.py:windows_placed",
                    pid=pid,
                    workspace=resolved,
                    windows=window_ids,
                )
            return window_ids
        previous_verified = window_ids if verified else None
    if logger is not None and window_ids:
        logger.warn(
            "workspace_runtime.py:windows_place_unverified",
            pid=pid,
            workspace=resolved,
            windows=window_ids,
        )
    return window_ids

def run_terminal_placement(
    pid: int,
    *,
    workspace: int | None = None,
    monitor: int | None = None,
    tile: str | None = None,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> None:
    """Place one spawned terminal, then grid its application peers in place."""
    window_ids = _facade().place_window_in_workspace(
        pid,
        workspace,
        which=which,
        run=run,
        logger=logger,
    )
    if not window_ids:
        window_ids = _facade()._window_ids_for_pid(pid, which=which, run=run, logger=logger)
    _facade().apply_workspace_monitor_placement(
        window_ids,
        monitor=monitor,
        tile=tile,
        which=which,
        run=run,
        logger=logger,
    )
    for window_id in window_ids:
        _facade().tile_window_group(str(window_id), which=which, run=run, logger=logger)

def _outer_environment(extra_env: Mapping[str, str] | None) -> dict[str, str]:
    """Build a child environment without nested tmux or parent-agent identity.

    Parameters: extra_env - explicit launch variables, including stable note and account choices.
    Returns: a child environment without a parent session, workflow, run id or implicit account.
    """
    print(f"extra_env={object.__repr__(extra_env)}")
    env = _facade().os.environ.copy()
    env.pop("ACC_CODEX_INSTANCE", None)
    env.update(extra_env or {})
    env.pop("TMUX", None)
    env.pop("TMUX_PANE", None)
    for key in _facade().AGENT_OWNERSHIP_ENV_KEYS:
        env.pop(key, None)
    print(object.__repr__(env))
    return env

def _terminal_commands(
    argv: Sequence[str], cwd: str, *, which: Callable[[str], str | None]
) -> list[list[str]]:
    """Build terminal-emulator argv variants in preference order.

    No launcher gets a ``--title`` argument. Locking the OS window title at
    launch would stop Agent Command Center from updating it with the
    AI-generated task description, project name, and branch (set via tmux
    rename-window / kitty remote control). Leaving the title free lets the
    live description reach the window-list/taskbar. Window placement uses the
    launched process id instead of the title.

    Kitty windows opened for a coding agent (a launcher such as ``cca`` or an
    Agent Command Center session attach) get that provider's ``--class`` so the
    dock and task switcher show the provider's mark instead of the generic
    kitty icon. Non-agent commands keep the default class.

    Args:
        argv: Command to run inside the terminal.
        cwd: Working directory for the terminal.
        which: Executable lookup used to pick the emulator.

    Returns:
        Candidate emulator argv lists, most preferred first.
    """
    commands: list[list[str]] = []
    kitty = which("kitty")
    if kitty:
        wm_class = _facade().ensure_agent_window_icon(_facade().agent_key_for_argv(argv))
        class_args = ["--class", wm_class] if wm_class else []
        commands.append([kitty, "--hold", *class_args, "--directory", cwd, *argv])
    gnome = which("gnome-terminal")
    if gnome:
        commands.append([gnome, f"--working-directory={cwd}", "--", *argv])
    konsole = which("konsole")
    if konsole:
        commands.append([konsole, "--workdir", cwd, "-e", *argv])
    for name in ("x-terminal-emulator", "xterm"):
        found = which(name)
        if found:
            commands.append([found, "-e", *argv])
    return commands

def _terminal_stderr_sink():
    """Return a private temporary file that captures one terminal's stderr.

    The child's stderr used to go to ``DEVNULL``, which made an emulator that
    died on startup (for example kitty aborting with an X ``BadAlloc`` GLX
    error) completely invisible: the agent send was logged as launched while
    no window ever appeared. The sink is an unlinked temp file, so it never
    touches the repository and disappears with the process.

    Returns:
        A text-mode temporary file, or ``None`` when one cannot be created.
    """
    try:
        return _facade().tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
    except OSError:
        return None

def _read_stderr_tail(sink) -> str:
    """Return the tail of a captured stderr sink for logging.

    Args:
        sink: Capture file created by :func:`_terminal_stderr_sink`.

    Returns:
        The last :data:`_TERMINAL_STDERR_TAIL_CHARS` characters written by the
        terminal, or an empty string when nothing is readable.
    """
    if sink is None:
        return ""
    try:
        sink.flush()
        sink.seek(0)
        text = sink.read()
    except (OSError, ValueError):
        return ""
    if isinstance(text, bytes):  # pragma: no cover - text-mode sink
        text = text.decode("utf-8", "replace")
    text = text.strip()
    if len(text) > _facade()._TERMINAL_STDERR_TAIL_CHARS:
        text = text[-_facade()._TERMINAL_STDERR_TAIL_CHARS:]
    return text

def _spawn_terminal(
    commands: Sequence[Sequence[str]],
    start_index: int,
    *,
    cwd: str,
    env: Mapping[str, str],
    popen: Callable[..., Any],
    logger=None,
):
    """Start the first candidate emulator at or after ``start_index``.

    Args:
        commands: Candidate emulator argv lists in preference order.
        start_index: First candidate to try (later candidates are fallbacks).
        cwd: Working directory for the terminal.
        env: Child environment.
        popen: Injectable process spawner.
        logger: Optional centralized project logger.

    Returns:
        ``(index, command, process, stderr_sink)`` for the started terminal, or
        ``None`` when every remaining candidate failed to spawn.
    """
    for index in range(start_index, len(commands)):
        command = list(commands[index])
        sink = _facade()._terminal_stderr_sink()
        try:
            process = popen(
                command,
                cwd=cwd,
                env=dict(env),
                start_new_session=True,
                stdout=_facade().subprocess.DEVNULL,
                stderr=sink if sink is not None else _facade().subprocess.DEVNULL,
            )
        except OSError as error:
            _facade()._close_stderr_sink(sink)
            if logger is not None:
                logger.warn(
                    "workspace_runtime.py:terminal_launch_failed",
                    terminal=command[0],
                    error=str(error),
                )
            continue
        return index, command, process, sink
    return None

def _report_launch_failure(
    on_launch_failed: Callable[[str], None] | None,
    message: str,
    *,
    logger=None,
) -> None:
    """Hand a lost terminal launch to the caller's user-visible reporter.

    Args:
        on_launch_failed: Optional callback that surfaces the failure (a corner
            toast in notes mode), so an agent send never vanishes silently.
        message: Human-readable failure description.
        logger: Optional centralized project logger.
    """
    if on_launch_failed is None:
        return
    try:
        on_launch_failed(message)
    except Exception as error:  # pragma: no cover - defensive reporter boundary
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:launch_failure_report_failed",
                error=str(error),
            )

def _watch_terminal_launch(
    commands: Sequence[Sequence[str]],
    index: int,
    command: Sequence[str],
    process,
    sink,
    *,
    cwd: str,
    env: Mapping[str, str],
    workspace: int | None,
    monitor: int | None,
    tile: str | None,
    popen: Callable[..., Any],
    which: Callable[[str], str | None] | None,
    logger=None,
    sleep: Callable[[float], None] = time.sleep,
    grace_seconds: float = _TERMINAL_STARTUP_GRACE_SECONDS,
    on_launch_failed: Callable[[str], None] | None = None,
) -> None:
    """Confirm a terminal really came up, then place it (or fall back).

    An emulator that exits non-zero inside the startup grace window never
    showed a window, so the agent command it carried never ran. Rather than
    dropping the user's note on the floor, the watchdog logs the captured
    stderr and relaunches the send with the next candidate emulator; when no
    candidate survives it reports the loss through ``on_launch_failed``.

    A clean early exit (status ``0``) is normal for launchers that fork into a
    server process, such as ``gnome-terminal``, and is never retried.
    """
    active_index = index
    active_command = list(command)
    active_process = process
    active_sink = sink
    while True:
        status = _facade()._await_terminal_startup(
            active_process, grace_seconds=grace_seconds, sleep=sleep
        )
        if status is None or status == 0:
            _facade()._close_stderr_sink(active_sink)
            pid = int(getattr(active_process, "pid", 0) or 0)
            if pid:
                _facade().run_terminal_placement(
                    pid,
                    workspace=workspace,
                    monitor=monitor,
                    tile=tile,
                    run=_facade().subprocess.run,
                    which=which,
                    logger=logger,
                )
            return
        stderr_tail = _facade()._read_stderr_tail(active_sink)
        _facade()._close_stderr_sink(active_sink)
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:terminal_exited_early",
                terminal=active_command[0],
                pid=int(getattr(active_process, "pid", 0) or 0),
                status=status,
                stderr=stderr_tail,
            )
        started = _facade()._spawn_terminal(
            commands,
            active_index + 1,
            cwd=cwd,
            env=env,
            popen=popen,
            logger=logger,
        )
        if started is None:
            if logger is not None:
                logger.warn(
                    "workspace_runtime.py:terminal_launch_abandoned",
                    terminal=active_command[0],
                    cwd=cwd,
                    status=status,
                    stderr=stderr_tail,
                )
            detail = stderr_tail or f"exit status {status}"
            _facade()._report_launch_failure(
                on_launch_failed,
                f"Agent terminal failed to open ({_facade().os.path.basename(active_command[0])}): {detail}",
                logger=logger,
            )
            return
        active_index, active_command, active_process, active_sink = started
        if logger is not None:
            logger.info(
                "workspace_runtime.py:terminal_relaunched",
                terminal=active_command[0],
                pid=int(getattr(active_process, "pid", 0) or 0),
            )

def read_session_registry_rows() -> list[dict[str, Any]]:
    """Return ACC's session registry rows through the shared read path.

    Public accessor for :func:`_default_session_rows` so sibling modules
    (notably :mod:`src.notes.agent_continue`) resolve note-to-tmux links from
    the exact same registry document instead of re-implementing the read.
    """
    return _facade()._default_session_rows()

def resolve_tmux_kitty_platform_window_id(
    tmux_name: str,
    *,
    resolve_targets: Callable[..., Sequence[Any]] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ_for: Callable[[int], dict[str, str]] | None = None,
    logger=None,
) -> int:
    """Return the X11 platform window id for Kitty attached to ``tmux_name``.

    Must be called while the tmux session still has attach clients so Kitty
    env (``KITTY_WINDOW_ID`` / ``KITTY_LISTEN_ON`` / ``KITTY_PID``) remains
    readable. Reuses :func:`resolve_kitty_targets_for_tmux` rather than
    matching window titles.

    Args:
        tmux_name: Live ``acc-*`` (or other) tmux session name.
        resolve_targets: Injectable target resolver (tests); defaults to
            :func:`resolve_kitty_targets_for_tmux`.
        run: Injectable subprocess runner.
        which: Injectable executable lookup.
        environ_for: Injectable ``/proc`` environ reader.
        logger: Optional centralized project logger.

    Returns:
        Positive X11 window id, or ``0`` when none can be resolved.
    """
    name = (tmux_name or "").strip()
    if not name:
        if logger is not None:
            logger.warn("workspace_runtime.py:window_resolve_empty_tmux_name")
        return 0
    resolver = resolve_targets or _facade().resolve_kitty_targets_for_tmux
    try:
        targets = resolver(
            {"_done_cleanup": name},
            run=run,
            which=which,
            environ_for=environ_for,
        )
    except TypeError:
        # Injectable stubs may accept only note_tmux.
        try:
            targets = resolver({"_done_cleanup": name})
        except Exception as error:  # pragma: no cover - resolve soft-fail
            if logger is not None:
                logger.warn(
                    "workspace_runtime.py:window_resolve_failed",
                    tmux_name=name,
                    error=str(error),
                )
            return 0
    except Exception as error:  # pragma: no cover - resolve soft-fail
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:window_resolve_failed",
                tmux_name=name,
                error=str(error),
            )
        return 0
    for target in targets or ():
        platform_id = int(getattr(target, "platform_window_id", 0) or 0)
        if platform_id > 0:
            if logger is not None:
                logger.info(
                    "workspace_runtime.py:window_resolved",
                    tmux_name=name,
                    platform_window_id=platform_id,
                )
            return platform_id
    if logger is not None:
        logger.warn(
            "workspace_runtime.py:window_resolve_miss",
            tmux_name=name,
        )
    return 0

