"""Workspace-aware terminal and tmux helpers for project-linked note work.

The notes UI records a workspace on each project tag. This module keeps all
desktop and tmux subprocesses behind injectable helpers so the evdev hotkey
thread only schedules work and never waits on a window manager or terminal.

Done-path session cleanup deactivates the linked ACC tmux session **and**
closes the specific Kitty OS window that was attached to it (resolved from the
live attach client's Kitty env / platform window id while the session is still
identifiable). Benching uses the same window resolution but closes only the
Kitty window, leaving the tmux session alive for a later reopen. Missing
tooling or an unresolvable window soft-fails with a log warning; the note move
to Done or bench still succeeds.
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

PHRASE_AUTOMATION_WORKSPACE_ENV = "PHRASE_AUTOMATION_WORKSPACE"
PHRASE_AUTOMATION_MONITOR_ENV = "PHRASE_AUTOMATION_MONITOR"
PHRASE_AUTOMATION_TILE_ENV = "PHRASE_AUTOMATION_TILE"
WORKSPACE_WINDOW_TITLE_ENV = "PHRASE_AUTOMATION_WINDOW_TITLE"
PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV = "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"
# Outer terminals must not inherit a parent agent's identity: ACC treats it as
# a command typed in that agent's shell and replaces the supplied note link.
AGENT_OWNERSHIP_ENV_KEYS = (
    "CODEX_AGENT_FEATURE_KEY", "CODEX_AGENT_LABEL", "CODEX_AGENT_RUN_ID",
    "AGENT_COMMAND_CENTER_SESSION_RUN", "AGENT_COMMAND_CENTER_RAW_LAUNCH",
    "ACC_WORKFLOW_FILE",
)
WORKSPACE_COUNT = 10
_IDENTITY_LOG_LIMIT = 10


def normalize_workspace(value: object) -> int | None:
    """Return a valid 1-based workspace number, or ``None`` when unassigned."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("workspace must be an integer from 1 through 10")
    if not 1 <= value <= WORKSPACE_COUNT:
        raise ValueError("workspace must be an integer from 1 through 10")
    return value


def workspace_label(workspace: int | None) -> str:
    """Return the compact task/menu label for an optional workspace."""
    return f"W{workspace}" if workspace is not None else ""


def current_workspace(
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> int | None:
    """Return the 1-based desktop workspace the user is currently on.

    ``xdotool get_desktop`` reports the 0-based active desktop; the notes UI
    numbers workspaces from 1, matching :func:`normalize_workspace`. A missing
    binary, a failing call, or an out-of-range desktop returns ``None`` so the
    caller can degrade gracefully (the per-workspace note filter is simply not
    editable when the desktop cannot be identified).

    Args:
        which: Injectable executable lookup.
        run: Injectable subprocess runner.
        logger: Optional centralized project logger.
    """
    executable_lookup = which or shutil.which
    xdotool = executable_lookup("xdotool")
    if not xdotool:
        if logger is not None:
            logger.warn("workspace_runtime.py:current_workspace_no_xdotool")
        return None
    try:
        result = run(
            [xdotool, "get_desktop"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:current_workspace_failed", error=str(error)
            )
        return None
    if result.returncode != 0:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:current_workspace_nonzero",
                returncode=result.returncode,
            )
        return None
    try:
        desktop = int((result.stdout or "").strip())
    except ValueError:
        return None
    workspace = desktop + 1
    if not 1 <= workspace <= WORKSPACE_COUNT:
        return None
    return workspace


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
    resolved = normalize_workspace(workspace)
    if resolved is None:  # pragma: no cover - the annotation excludes None
        return False
    executable_lookup = which or shutil.which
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
    except (OSError, subprocess.TimeoutExpired) as error:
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


def build_workspace_launch_env(
    base: Mapping[str, str] | None,
    workspace: int | None,
    *,
    monitor: int | None = None,
    tile: str | None = None,
) -> dict[str, str]:
    """Add placement metadata to a terminal child environment."""
    result = dict(base or {})
    resolved_workspace = normalize_workspace(workspace)
    if resolved_workspace is not None:
        result[PHRASE_AUTOMATION_WORKSPACE_ENV] = str(resolved_workspace)
    resolved_monitor = normalize_monitor(monitor)
    if resolved_monitor is not None:
        result[PHRASE_AUTOMATION_MONITOR_ENV] = str(resolved_monitor)
    resolved_tile = normalize_tile_mode(tile)
    if resolved_tile is not None:
        result[PHRASE_AUTOMATION_TILE_ENV] = resolved_tile
    return result


def _window_ids_for_pid(
    pid: int,
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> list[str]:
    """Return mapped X11 window ids owned by one process id."""
    executable_lookup = which or shutil.which
    xdotool = executable_lookup("xdotool")
    if not pid or not xdotool:
        return []
    search = [xdotool, "search", "--sync", "--pid", str(pid)]
    try:
        result = run(
            search,
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:window_search_failed",
                pid=pid,
                error=str(error),
            )
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def _move_window_to_desktop(
    xdotool: str,
    window_id: str,
    desktop: int,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]],
    logger=None,
) -> bool:
    """Move one window to a 0-based desktop and confirm it landed there."""
    try:
        moved = run(
            [xdotool, "set_desktop_for_window", window_id, str(desktop)],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:window_move_failed",
                window_id=window_id,
                desktop=desktop,
                error=str(error),
            )
        return False
    if moved.returncode != 0:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:window_move_rejected",
                window_id=window_id,
                desktop=desktop,
                status=moved.returncode,
            )
        return False
    try:
        current = run(
            [xdotool, "get_desktop_for_window", window_id],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return current.returncode == 0 and (current.stdout or "").strip() == str(desktop)


def move_window_to_workspace(
    window_id: str,
    workspace: int,
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> bool:
    """Move one existing X11 window to a 1-based notes workspace.

    Args:
        window_id: X11 window id to relocate.
        workspace: Notes workspace number from 1 through 10.
        which: Injectable executable lookup.
        run: Injectable subprocess runner.
        logger: Optional centralized project logger.

    Returns:
        ``True`` when the move was accepted and verified.
    """
    resolved = normalize_workspace(workspace)
    if resolved is None or not window_id:  # pragma: no cover - typed callers
        return False
    executable_lookup = which or shutil.which
    xdotool = executable_lookup("xdotool")
    if not xdotool:
        if logger is not None:
            logger.warn("workspace_runtime.py:window_move_no_xdotool")
        return False
    moved = _move_window_to_desktop(
        xdotool,
        window_id,
        resolved - 1,
        run=run,
        logger=logger,
    )
    if logger is not None:
        log_method = logger.info if moved else logger.warn
        log_method(
            "workspace_runtime.py:existing_window_placed",
            window_id=window_id,
            workspace=resolved,
            moved=moved,
        )
    return moved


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
    resolved = normalize_workspace(workspace)
    executable_lookup = which or shutil.which
    xdotool = executable_lookup("xdotool")
    if resolved is None or not pid or not xdotool:
        return []
    target = resolved - 1
    previous_verified: list[str] | None = None
    window_ids: list[str] = []
    for attempt in range(attempts):
        if attempt:
            sleep(delay)
        window_ids = _window_ids_for_pid(pid, which=which, run=run, logger=logger)
        verified = bool(window_ids) and all(
            _move_window_to_desktop(xdotool, window_id, target, run=run, logger=logger)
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
    window_ids = place_window_in_workspace(
        pid,
        workspace,
        which=which,
        run=run,
        logger=logger,
    )
    if not window_ids:
        window_ids = _window_ids_for_pid(pid, which=which, run=run, logger=logger)
    apply_workspace_monitor_placement(
        window_ids,
        monitor=monitor,
        tile=tile,
        which=which,
        run=run,
        logger=logger,
    )
    for window_id in window_ids:
        tile_window_group(str(window_id), which=which, run=run, logger=logger)


def _outer_environment(extra_env: Mapping[str, str] | None) -> dict[str, str]:
    """Build a child environment without nested tmux or parent-agent identity.

    Parameters: extra_env - explicit launch variables, including stable note and account choices.
    Returns: a child environment without a parent session, workflow, run id or implicit account.
    """
    print(f"extra_env={object.__repr__(extra_env)}")
    env = os.environ.copy()
    env.pop("ACC_CODEX_INSTANCE", None)
    env.update(extra_env or {})
    env.pop("TMUX", None)
    env.pop("TMUX_PANE", None)
    for key in AGENT_OWNERSHIP_ENV_KEYS:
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
        wm_class = ensure_agent_window_icon(agent_key_for_argv(argv))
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


_TERMINAL_STARTUP_GRACE_SECONDS = 6.0
_TERMINAL_POLL_SECONDS = 0.25
_TERMINAL_STDERR_TAIL_CHARS = 400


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
        return tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
    except OSError:
        return None


def _close_stderr_sink(sink) -> None:
    """Close a stderr capture file, ignoring an already-closed handle."""
    if sink is None:
        return
    try:
        sink.close()
    except (OSError, ValueError):  # pragma: no cover - defensive close
        pass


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
    if len(text) > _TERMINAL_STDERR_TAIL_CHARS:
        text = text[-_TERMINAL_STDERR_TAIL_CHARS:]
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
        sink = _terminal_stderr_sink()
        try:
            process = popen(
                command,
                cwd=cwd,
                env=dict(env),
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=sink if sink is not None else subprocess.DEVNULL,
            )
        except OSError as error:
            _close_stderr_sink(sink)
            if logger is not None:
                logger.warn(
                    "workspace_runtime.py:terminal_launch_failed",
                    terminal=command[0],
                    error=str(error),
                )
            continue
        return index, command, process, sink
    return None


def _await_terminal_startup(
    process,
    *,
    grace_seconds: float,
    sleep: Callable[[float], None],
    poll_seconds: float = _TERMINAL_POLL_SECONDS,
) -> int | None:
    """Poll a freshly spawned terminal through its startup grace window.

    Args:
        process: The spawned terminal process object.
        grace_seconds: How long a terminal gets to stay alive before it counts
            as successfully started.
        sleep: Injectable sleep used between polls.
        poll_seconds: Delay between two liveness polls.

    Returns:
        The exit status when the emulator died inside the grace window,
        otherwise ``None`` (still running, so its window is coming up).
    """
    waited = 0.0
    step = max(float(poll_seconds), 0.01)
    while waited < max(float(grace_seconds), 0.0):
        status = process.poll()
        if status is not None:
            return status
        sleep(step)
        waited += step
    return process.poll()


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
        status = _await_terminal_startup(
            active_process, grace_seconds=grace_seconds, sleep=sleep
        )
        if status is None or status == 0:
            _close_stderr_sink(active_sink)
            pid = int(getattr(active_process, "pid", 0) or 0)
            if pid:
                run_terminal_placement(
                    pid,
                    workspace=workspace,
                    monitor=monitor,
                    tile=tile,
                    run=subprocess.run,
                    which=which,
                    logger=logger,
                )
            return
        stderr_tail = _read_stderr_tail(active_sink)
        _close_stderr_sink(active_sink)
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:terminal_exited_early",
                terminal=active_command[0],
                pid=int(getattr(active_process, "pid", 0) or 0),
                status=status,
                stderr=stderr_tail,
            )
        started = _spawn_terminal(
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
            _report_launch_failure(
                on_launch_failed,
                f"Agent terminal failed to open ({os.path.basename(active_command[0])}): {detail}",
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


def launch_terminal_window(
    argv: Sequence[str],
    cwd: str,
    *,
    workspace: int | None = None,
    monitor: int | None = None,
    tile: str | None = None,
    extra_env: Mapping[str, str] | None = None,
    logger=None,
    which: Callable[[str], str | None] = shutil.which,
    popen: Callable[..., Any] = subprocess.Popen,
    thread_runner: Callable[[Callable[[], None]], Any] | None = None,
    on_launch_failed: Callable[[str], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    startup_grace_seconds: float = _TERMINAL_STARTUP_GRACE_SECONDS,
) -> bool:
    """Open one terminal, verify it survived startup, and place its window.

    The launched terminal's OS window title is left untouched so Agent Command
    Center can set it to the AI-generated task description, project, and branch
    (via tmux rename-window). Placement keys on the spawned process id,
    captured from the ``Popen`` object, rather than a static window title.

    A background watchdog thread confirms the emulator is still alive after a
    short grace window. A terminal that crashed on startup (kitty aborting with
    an X ``BadAlloc``, for instance) is retried with the next available
    emulator so the agent command still runs, and a launch that no emulator can
    carry is reported through ``on_launch_failed`` instead of failing silently.

    Args:
        argv: Command to run inside the terminal.
        cwd: Working directory for the terminal.
        workspace: Optional 1-based workspace for the new window.
        monitor: Optional monitor index for the new window.
        tile: Optional tile mode for the new window.
        extra_env: Extra environment variables for the child process.
        logger: Optional centralized project logger.
        which: Injectable executable lookup.
        popen: Injectable process spawner.
        thread_runner: Injectable runner for the watchdog callable (tests run
            it inline); defaults to a daemon thread.
        on_launch_failed: Optional callback receiving a human-readable message
            when no emulator could carry the command.
        sleep: Injectable sleep used by the startup watchdog.
        startup_grace_seconds: Seconds a terminal must survive to count as
            started.

    Returns:
        ``True`` when a terminal process was spawned.
    """
    resolved_workspace = normalize_workspace(workspace)
    resolved_monitor = normalize_monitor(monitor)
    resolved_tile = normalize_tile_mode(tile)
    commands = _terminal_commands(argv, cwd, which=which or shutil.which)
    env = _outer_environment(extra_env)
    scrubbed = [
        key
        for key in AGENT_OWNERSHIP_ENV_KEYS
        if key in os.environ or key in (extra_env or {})
    ]
    if scrubbed and logger is not None:
        logger.info("workspace_runtime.py:agent_ownership_scrubbed", keys=scrubbed)
    started = _spawn_terminal(
        commands, 0, cwd=cwd, env=env, popen=popen, logger=logger
    )
    if started is None:
        if logger is not None:
            logger.warn("workspace_runtime.py:no_terminal_available", cwd=cwd)
        _report_launch_failure(
            on_launch_failed,
            "Agent terminal failed to open: no terminal emulator could be started",
            logger=logger,
        )
        return False
    index, command, process, sink = started
    pid = int(getattr(process, "pid", 0) or 0)
    if logger is not None:
        logger.info(
            "workspace_runtime.py:terminal_launched",
            terminal=command[0],
            workspace=resolved_workspace,
            monitor=resolved_monitor,
            tile=resolved_tile,
            pid=pid,
        )

    def target() -> None:
        """Run the startup watchdog for the terminal just spawned."""
        _watch_terminal_launch(
            commands,
            index,
            command,
            process,
            sink,
            cwd=cwd,
            env=env,
            workspace=resolved_workspace,
            monitor=resolved_monitor,
            tile=resolved_tile,
            popen=popen,
            which=which,
            logger=logger,
            sleep=sleep,
            grace_seconds=startup_grace_seconds,
            on_launch_failed=on_launch_failed,
        )

    if thread_runner is not None:
        thread_runner(target)
    else:
        threading.Thread(
            target=target,
            name="workspace-terminal-watchdog",
            daemon=True,
        ).start()
    return True


def _default_session_rows() -> list[dict[str, Any]]:
    """Read ACC's session registry without invoking any restore command."""
    root = Path(
        os.environ.get(
            "CODEX_AGENT_TRACKER_STATE_DIR",
            Path.home() / ".local/state/codex-agent-tracker",
        )
    )
    path = root / "sessions" / "registry.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    sessions = document.get("sessions") if isinstance(document, dict) else None
    if not isinstance(sessions, dict):
        return []
    return [dict(value) for value in sessions.values() if isinstance(value, dict)]


def read_session_registry_rows() -> list[dict[str, Any]]:
    """Return ACC's session registry rows through the shared read path.

    Public accessor for :func:`_default_session_rows` so sibling modules
    (notably :mod:`src.notes.agent_continue`) resolve note-to-tmux links from
    the exact same registry document instead of re-implementing the read.
    """
    return _default_session_rows()


def has_tmux_session(name: str) -> bool:
    """Return whether a tmux session is live, without restoring it.

    Public accessor for :func:`_default_has_session`, shared with the
    continue-resume path so "is that agent window still there?" is answered
    identically everywhere.

    Args:
        name: tmux session name (typically ``acc-*``).
    """
    return _default_has_session(name)


def _default_has_session(name: str) -> bool:
    """Return whether a tmux session already exists, without restoring it."""
    if not shutil.which("tmux"):
        return False
    try:
        result = subprocess.run(
            ["tmux", "has-session", "-t", name],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


def _default_attached(name: str) -> bool:
    """Return whether a tmux session already has a client attached."""
    if not shutil.which("tmux"):
        return False
    try:
        result = subprocess.run(
            ["tmux", "display-message", "-p", "-t", name, "#{session_attached}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return False
    return result.returncode == 0 and (result.stdout or "").strip() == "1"


def _default_launch_window(
    argv,
    cwd: str,
    workspace: int | None,
    *,
    monitor: int | None = None,
    tile: str | None = None,
    logger=None,
) -> None:
    """Open a live tmux session in a terminal with project placement."""
    launch_terminal_window(
        argv,
        cwd,
        workspace=workspace,
        monitor=monitor,
        tile=tile,
        logger=logger,
    )


_BOOT_ID_PATH = Path("/proc/sys/kernel/random/boot_id")


def _default_boot_id() -> str:
    """Return the kernel boot id, or ``""`` when it cannot be read."""
    try:
        return _BOOT_ID_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _default_startup_marker_path() -> Path:
    """Return the marker recording which boot already auto-opened sessions."""
    root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return root / "phrase-automation" / "workspace-startup.json"


def claim_startup_open_for_boot(
    *,
    boot_id: Callable[[], str] = _default_boot_id,
    marker_path: Path | None = None,
    logger=None,
) -> bool:
    """Return ``True`` at most once per OS boot, recording the claim on disk.

    The startup auto-open of in-progress workspace windows must fire only
    after a reboot. The app process itself restarts far more often (config
    reloads, supervisor restarts, crashes), and each restart used to re-attach
    live-but-detached ACC tmux sessions as bare untitled terminals — the
    "ghost" window. A user who closes such a window keeps it closed for the
    rest of the boot; the notes menu remains the explicit way to reopen it.

    An unreadable boot id refuses the claim: skipping one auto-open is
    recoverable from the notes UI, while reopening on every restart is the
    exact bug this guard exists to prevent.
    """
    current = (boot_id() or "").strip()
    if not current:
        if logger is not None:
            logger.warn("workspace_runtime.py:startup_claim_no_boot_id")
        return False
    path = marker_path or _default_startup_marker_path()
    try:
        recorded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        recorded = None
    if isinstance(recorded, dict) and recorded.get("boot_id") == current:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"boot_id": current}), encoding="utf-8")
    except OSError as error:
        # A marker that cannot be written would make every restart look like a
        # fresh boot, resurrecting the ghost window. Refuse the claim instead.
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:startup_claim_marker_write_failed",
                error=str(error),
            )
        return False
    return True


def open_live_in_progress_sessions(
    notes: Sequence[Any],
    projects: Sequence[Any],
    *,
    session_rows: Sequence[Mapping[str, Any]] | None = None,
    tracker_agents: Sequence[Mapping[str, Any]] | None = None,
    has_session: Callable[[str], bool] = _default_has_session,
    attached: Callable[[str], bool] = _default_attached,
    workspace_placement: Callable[[int], Any] | None = None,
    launch_window: Callable[..., Any] | None = None,
    claim: Callable[[], bool] | None = None,
    logger=None,
) -> int:
    """Open only already-live tmux sessions linked to in-progress notes.

    Missing sessions are intentionally skipped: startup must not invoke ACC's
    restore path because that path resumes an agent prompt. Duplicate direct
    note links are resolved only by the active tracker's exact feature key or a
    sole live candidate; ambiguity fails closed instead of opening ghost
    windows. A user-triggered Enter action still uses ACC's restore behavior.

    ``claim`` gates the actual opening and is invoked before session discovery.
    ACC restore-on-boot is disabled, so the first app start normally sees no
    sessions. Consuming the boot claim on that empty start is intentional:
    sessions that appear later were launched or restored by the user, and a
    routine app reload must not resurrect any terminal they subsequently
    closed. Explicit Notes-mode Enter actions remain the reopen path.
    Parameters: notes - in-progress notes; projects - project metadata; session_rows - registry records; tracker_agents - active tracker rows; has_session - live tmux probe; attached - attached-client probe; workspace_placement - monitor/tile reader; launch_window - terminal opener; claim - boot gate; logger - diagnostics.
    Returns: the number of opened live sessions.
    """
    print(f"notes={object.__repr__(notes)} projects={projects} session_rows={object.__repr__(session_rows)} tracker_agents={object.__repr__(tracker_agents)} has_session={has_session} attached={attached} workspace_placement={workspace_placement} launch_window={launch_window} claim={claim} logger={logger}")
    if claim is not None:
        if not claim():
            if logger is not None:
                logger.info(
                    "workspace_runtime.py:startup_open_claim_refused",
                    reason="already_opened_this_boot",
                )
            print(0)
            return 0
        if logger is not None:
            logger.info(
                "workspace_runtime.py:startup_open_claim_accepted",
                reason="first_app_start_this_boot",
            )
    note_by_id = {str(getattr(note, "id", "")): note for note in notes}
    project_by_id = {str(getattr(project, "id", "")): project for project in projects}
    opener = launch_window or (
        lambda argv, cwd, _title, workspace, monitor=None, tile=None: (
            _default_launch_window(
                argv,
                cwd,
                workspace,
                monitor=monitor,
                tile=tile,
                logger=logger,
            )
        )
    )
    rows = [
        dict(row)
        for row in (
            session_rows if session_rows is not None else _default_session_rows()
        )
    ]
    live_tmux = {
        tmux_name
        for row in rows
        if (tmux_name := str(row.get("tmux_name") or "").strip())
        and has_session(tmux_name)
    }
    selected, ambiguous = select_direct_registry_entries_by_note_id(
        rows,
        agents=[dict(agent) for agent in tracker_agents or []],
        live_tmux=live_tmux,
    )
    if ambiguous and logger is not None:
        examples = dict(list(sorted(ambiguous.items()))[:_IDENTITY_LOG_LIMIT])
        logger.warn(
            "workspace_runtime.py:startup_session_links_ambiguous",
            ambiguous_count=len(ambiguous),
            examples={
                note_id: list(session_ids)
                for note_id, session_ids in examples.items()
            },
            omitted_count=max(len(ambiguous) - len(examples), 0),
        )
    opened = 0
    for note_id, row in selected.items():
        note = note_by_id.get(note_id)
        project = project_by_id.get(str(getattr(note, "project", "") or "")) if note else None
        workspace = effective_workspace(normalize_workspace(getattr(project, "workspace", None))) if project else None
        monitor = None
        tile = None
        if workspace is not None and workspace_placement is not None:
            placement = workspace_placement(workspace)
            monitor = normalize_monitor(getattr(placement, "monitor", None))
            tile = normalize_tile_mode(getattr(placement, "tile", None))
        # Reopened startup terminals follow the same rule as a fresh launch: a
        # workspace without its own monitor lands on the desktop's main
        # monitor rather than wherever the focused window happens to be.
        monitor = default_placement_monitor(monitor, logger=logger)
        tmux_name = str(row.get("tmux_name") or "").strip()
        if not tmux_name or note is None or project is None or workspace is None:
            continue
        if tmux_name not in live_tmux or attached(tmux_name):
            continue
        cwd = str(getattr(project, "path", None) or row.get("project_path") or Path.home())
        opener(
            ["tmux", "attach", "-t", tmux_name],
            cwd,
            None,
            workspace,
            monitor,
            tile,
        )
        opened += 1
        if logger is not None:
            logger.info(
                "workspace_runtime.py:startup_session_opened",
                note_id=note_id,
                tmux_name=tmux_name,
                workspace=workspace,
                monitor=monitor,
                tile=tile,
            )
    print(opened)
    return opened


def _default_kill_tmux(name: str) -> bool:
    """Kill one tmux session without affecting any other session."""
    if not name or not shutil.which("tmux"):
        return False
    try:
        result = subprocess.run(
            ["tmux", "kill-session", "-t", name],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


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
    resolver = resolve_targets or resolve_kitty_targets_for_tmux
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


def close_platform_window(
    window_id: int | str,
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> bool:
    """Close one X11 OS window via ``xdotool windowclose``.

    Soft-fails when ``xdotool`` is missing, the id is empty, or the window
    is already gone — Done-path cleanup must never fail the note move.

    Args:
        window_id: X11/platform window id (decimal int or digit string).
        which: Injectable executable lookup.
        run: Injectable subprocess runner.
        logger: Optional centralized project logger.

    Returns:
        ``True`` when xdotool reports success; ``False`` otherwise.
    """
    executable_lookup = which or shutil.which
    xdotool = executable_lookup("xdotool")
    if not xdotool:
        if logger is not None:
            logger.warn("workspace_runtime.py:window_close_no_xdotool")
        return False
    try:
        wid = int(window_id)
    except (TypeError, ValueError):
        wid = 0
    if wid <= 0:
        return False
    try:
        result = run(
            [xdotool, "windowclose", str(wid)],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:window_close_failed",
                platform_window_id=wid,
                error=str(error),
            )
        return False
    ok = getattr(result, "returncode", 1) == 0
    if logger is not None:
        if ok:
            logger.info(
                "workspace_runtime.py:window_closed",
                platform_window_id=wid,
            )
        else:
            logger.warn(
                "workspace_runtime.py:window_close_rejected",
                platform_window_id=wid,
                returncode=getattr(result, "returncode", None),
            )
    return ok


def _default_resolve_window(tmux_name: str) -> int:
    """Default resolver used by Done-path session deactivation."""
    return resolve_tmux_kitty_platform_window_id(tmux_name)


def _default_close_window(window_id: int) -> bool:
    """Default single-window closer used by Done-path session deactivation."""
    return close_platform_window(window_id)


def close_tmux_attached_window(
    tmux_name: str,
    *,
    resolve_window: Callable[[str], int] = _default_resolve_window,
    close_window: Callable[[int], bool] = _default_close_window,
    logger=None,
    note_id: str | None = None,
) -> bool:
    """Close a tmux session's Kitty window without killing the session.

    This bench-path helper captures the one platform window while the session
    is still attached, closes that window, and deliberately never invokes
    ``tmux kill-session``. The injected collaborators keep the desktop side
    effect testable without opening or closing real windows.

    Args:
        tmux_name: Live tmux session whose attached Kitty window is closing.
        resolve_window: Resolver returning the platform window id.
        close_window: Single-window close operation.
        logger: Optional centralized project logger.
        note_id: Optional linked note id for log context.

    Returns:
        ``True`` when the resolved platform window was closed successfully.
    """
    name = (tmux_name or "").strip()
    if not name:
        return False
    effective_resolve = resolve_window
    effective_close = close_window
    if resolve_window is _default_resolve_window:
        effective_resolve = lambda value: resolve_tmux_kitty_platform_window_id(
            value, logger=logger
        )
    if close_window is _default_close_window:
        effective_close = lambda window_id: close_platform_window(
            window_id, logger=logger
        )
    try:
        platform_id = int(effective_resolve(name) or 0)
    except Exception as error:  # pragma: no cover - resolver boundary
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:bench_window_resolve_exception",
                tmux_name=name,
                note_id=note_id,
                error=str(error),
            )
        return False
    if platform_id <= 0:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:bench_window_resolve_miss",
                tmux_name=name,
                note_id=note_id,
            )
        return False
    if logger is not None:
        logger.info(
            "workspace_runtime.py:bench_window_captured",
            tmux_name=name,
            note_id=note_id,
            platform_window_id=platform_id,
        )
    try:
        closed = bool(effective_close(platform_id))
    except Exception as error:  # pragma: no cover - close boundary
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:bench_window_close_exception",
                tmux_name=name,
                note_id=note_id,
                platform_window_id=platform_id,
                error=str(error),
            )
        return False
    if logger is not None:
        logger.info(
            "workspace_runtime.py:bench_window_close",
            tmux_name=name,
            note_id=note_id,
            platform_window_id=platform_id,
            closed=closed,
        )
    return closed


def _deactivate_tmux_and_close_window(
    tmux_name: str,
    *,
    kill: Callable[[str], bool],
    resolve_window: Callable[[str], int],
    close_window: Callable[[int], bool],
    logger=None,
    session_id: str | None = None,
    note_id: str | None = None,
) -> bool:
    """Resolve Kitty window id, kill tmux, then close that one OS window.

    Order is mandatory: after ``kill-session`` attach clients exit and Kitty
    env may vanish, so the platform window id is captured first. Close targets
    only the resolved id — never other Kitty windows on the same workspace.

    Args:
        tmux_name: Live tmux session to deactivate.
        kill: Injectable tmux kill helper.
        resolve_window: Injectable window-id resolver (called before kill).
        close_window: Injectable single-window closer (called after kill when
            resolve returned a positive id).
        logger: Optional centralized project logger.
        session_id: Optional ACC session id for log context.
        note_id: Optional linked note id for log context.

    Returns:
        Whether the tmux kill helper reported success.
    """
    name = (tmux_name or "").strip()
    if not name:
        return False
    platform_id = 0
    try:
        platform_id = int(resolve_window(name) or 0)
    except Exception as error:  # pragma: no cover - resolve soft-fail
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:window_resolve_exception",
                tmux_name=name,
                error=str(error),
            )
        platform_id = 0
    if logger is not None and platform_id > 0:
        logger.info(
            "workspace_runtime.py:done_cleanup_window_captured",
            tmux_name=name,
            platform_window_id=platform_id,
            session_id=session_id,
            note_id=note_id,
        )
    stopped = kill(name)
    if logger is not None:
        logger.info(
            "workspace_runtime.py:session_deactivated",
            session_id=session_id,
            note_id=note_id,
            tmux_name=name,
            stopped=stopped,
            platform_window_id=platform_id or None,
        )
    if platform_id > 0:
        try:
            closed = bool(close_window(platform_id))
        except Exception as error:  # pragma: no cover - close soft-fail
            closed = False
            if logger is not None:
                logger.warn(
                    "workspace_runtime.py:window_close_exception",
                    platform_window_id=platform_id,
                    error=str(error),
                )
        else:
            if logger is not None:
                logger.info(
                    "workspace_runtime.py:done_cleanup_window_close",
                    platform_window_id=platform_id,
                    closed=closed,
                    session_id=session_id,
                    note_id=note_id,
                )
    return stopped


def deactivate_session_by_id(
    session_id: str,
    *,
    session_rows: Sequence[Mapping[str, Any]] | None = None,
    kill: Callable[[str], bool] = _default_kill_tmux,
    resolve_window: Callable[[str], int] = _default_resolve_window,
    close_window: Callable[[int], bool] = _default_close_window,
    logger=None,
) -> bool:
    """Deactivate one linked ACC tmux session after its note reaches done.

    Resolves the attached Kitty OS window while the session is still live,
    kills the tmux session, then closes that one platform window. Shared by
    the notes-mode Right-arrow path (session id) and any caller that only
    has the ACC session id.

    Args:
        session_id: ACC session id (or ``acc-*`` tmux name fallback).
        session_rows: Injectable session registry rows (tests).
        kill: Injectable tmux kill helper.
        resolve_window: Injectable platform-window resolver for the tmux name.
        close_window: Injectable single-window closer.
        logger: Optional centralized project logger.
    """
    wanted = (session_id or "").strip()
    if not wanted:
        return False
    row = next(
        (
            value
            for value in (session_rows if session_rows is not None else _default_session_rows())
            if str(value.get("id") or "") == wanted
        ),
        None,
    )
    tmux_name = str(row.get("tmux_name") or "").strip() if row else ""
    if not tmux_name and wanted.startswith("acc-"):
        tmux_name = wanted
    if not tmux_name:
        return False
    effective_resolve = resolve_window
    effective_close = close_window
    if resolve_window is _default_resolve_window:
        effective_resolve = lambda name: resolve_tmux_kitty_platform_window_id(
            name, logger=logger
        )
    if close_window is _default_close_window:
        effective_close = lambda wid: close_platform_window(wid, logger=logger)
    return _deactivate_tmux_and_close_window(
        tmux_name,
        kill=kill,
        resolve_window=effective_resolve,
        close_window=effective_close,
        logger=logger,
        session_id=wanted,
    )


def deactivate_session_by_note_id(
    note_id: str,
    *,
    session_rows: Sequence[Mapping[str, Any]] | None = None,
    kill: Callable[[str], bool] = _default_kill_tmux,
    resolve_window: Callable[[str], int] = _default_resolve_window,
    close_window: Callable[[int], bool] = _default_close_window,
    logger=None,
) -> bool:
    """Deactivate the ACC tmux session directly linked to one note id.

    Used by code-review Done confirmation. Same resolve → kill → close
    sequence as :func:`deactivate_session_by_id`.

    Args:
        note_id: In-progress note id linked via launch env.
        session_rows: Injectable session registry rows (tests).
        kill: Injectable tmux kill helper.
        resolve_window: Injectable platform-window resolver for the tmux name.
        close_window: Injectable single-window closer.
        logger: Optional centralized project logger.
    """
    wanted = (note_id or "").strip()
    if not wanted:
        return False
    row = next(
        (
            value
            for value in (
                session_rows if session_rows is not None else _default_session_rows()
            )
            if isinstance(value.get("launch_env"), Mapping)
            and str(
                value["launch_env"].get(PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV)
                or ""
            ).strip()
            == wanted
        ),
        None,
    )
    if row is None:
        return False
    session_id = str(row.get("id") or "").strip()
    if session_id:
        return deactivate_session_by_id(
            session_id,
            session_rows=session_rows,
            kill=kill,
            resolve_window=resolve_window,
            close_window=close_window,
            logger=logger,
        )
    tmux_name = str(row.get("tmux_name") or "").strip()
    if not tmux_name:
        return False
    effective_resolve = resolve_window
    effective_close = close_window
    if resolve_window is _default_resolve_window:
        effective_resolve = lambda name: resolve_tmux_kitty_platform_window_id(
            name, logger=logger
        )
    if close_window is _default_close_window:
        effective_close = lambda wid: close_platform_window(wid, logger=logger)
    return _deactivate_tmux_and_close_window(
        tmux_name,
        kill=kill,
        resolve_window=effective_resolve,
        close_window=effective_close,
        logger=logger,
        note_id=wanted,
    )
