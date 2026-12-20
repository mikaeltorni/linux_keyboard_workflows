"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/workspace_runtime.py (SRP split): deactivate.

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


def normalize_workspace(value: object) -> int | None:
    """Return a valid 1-based workspace number, or ``None`` when unassigned."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("workspace must be an integer from 1 through 10")
    if not 1 <= value <= _facade().WORKSPACE_COUNT:
        raise ValueError("workspace must be an integer from 1 through 10")
    return value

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
    except (OSError, _facade().subprocess.TimeoutExpired) as error:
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
    except (OSError, _facade().subprocess.TimeoutExpired):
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
    resolved = _facade().normalize_workspace(workspace)
    if resolved is None or not window_id:  # pragma: no cover - typed callers
        return False
    executable_lookup = which or _facade().shutil.which
    xdotool = executable_lookup("xdotool")
    if not xdotool:
        if logger is not None:
            logger.warn("workspace_runtime.py:window_move_no_xdotool")
        return False
    moved = _facade()._move_window_to_desktop(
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
    resolved_workspace = _facade().normalize_workspace(workspace)
    resolved_monitor = _facade().normalize_monitor(monitor)
    resolved_tile = _facade().normalize_tile_mode(tile)
    commands = _facade()._terminal_commands(argv, cwd, which=which or _facade().shutil.which)
    env = _facade()._outer_environment(extra_env)
    scrubbed = [
        key
        for key in _facade().AGENT_OWNERSHIP_ENV_KEYS
        if key in _facade().os.environ or key in (extra_env or {})
    ]
    if scrubbed and logger is not None:
        logger.info("workspace_runtime.py:agent_ownership_scrubbed", keys=scrubbed)
    started = _facade()._spawn_terminal(
        commands, 0, cwd=cwd, env=env, popen=popen, logger=logger
    )
    if started is None:
        if logger is not None:
            logger.warn("workspace_runtime.py:no_terminal_available", cwd=cwd)
        _facade()._report_launch_failure(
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
        _facade()._watch_terminal_launch(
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
        _facade().threading.Thread(
            target=target,
            name="workspace-terminal-watchdog",
            daemon=True,
        ).start()
    return True

def _default_session_rows() -> list[dict[str, Any]]:
    """Read ACC's session registry without invoking any restore command."""
    root = _facade().Path(
        _facade().os.environ.get(
            "CODEX_AGENT_TRACKER_STATE_DIR",
            _facade().Path.home() / ".local/state/codex-agent-tracker",
        )
    )
    path = root / "sessions" / "registry.json"
    try:
        document = _facade().json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, _facade().json.JSONDecodeError):
        return []
    sessions = document.get("sessions") if isinstance(document, dict) else None
    if not isinstance(sessions, dict):
        return []
    return [dict(value) for value in sessions.values() if isinstance(value, dict)]

def has_tmux_session(name: str) -> bool:
    """Return whether a tmux session is live, without restoring it.

    Public accessor for :func:`_default_has_session`, shared with the
    continue-resume path so "is that agent window still there?" is answered
    identically everywhere.

    Args:
        name: tmux session name (typically ``acc-*``).
    """
    return _facade()._default_has_session(name)

def _default_has_session(name: str) -> bool:
    """Return whether a tmux session already exists, without restoring it."""
    if not _facade().shutil.which("tmux"):
        return False
    try:
        result = _facade().subprocess.run(
            ["tmux", "has-session", "-t", name],
            check=False,
            stdout=_facade().subprocess.DEVNULL,
            stderr=_facade().subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0

def _default_attached(name: str) -> bool:
    """Return whether a tmux session already has a client attached."""
    if not _facade().shutil.which("tmux"):
        return False
    try:
        result = _facade().subprocess.run(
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
    _facade().launch_terminal_window(
        argv,
        cwd,
        workspace=workspace,
        monitor=monitor,
        tile=tile,
        logger=logger,
    )

def _default_boot_id() -> str:
    """Return the kernel boot id, or ``""`` when it cannot be read."""
    try:
        return _facade()._BOOT_ID_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return ""

def _default_startup_marker_path() -> Path:
    """Return the marker recording which boot already auto-opened sessions."""
    root = _facade().Path(_facade().os.environ.get("XDG_STATE_HOME", _facade().Path.home() / ".local" / "state"))
    return root / "phrase-automation" / "workspace-startup.json"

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
            _facade()._default_launch_window(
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
            session_rows if session_rows is not None else _facade()._default_session_rows()
        )
    ]
    live_tmux = {
        tmux_name
        for row in rows
        if (tmux_name := str(row.get("tmux_name") or "").strip())
        and has_session(tmux_name)
    }
    selected, ambiguous = _facade().select_direct_registry_entries_by_note_id(
        rows,
        agents=[dict(agent) for agent in tracker_agents or []],
        live_tmux=live_tmux,
    )
    if ambiguous and logger is not None:
        examples = dict(list(sorted(ambiguous.items()))[:_facade()._IDENTITY_LOG_LIMIT])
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
        workspace = _facade().effective_workspace(_facade().normalize_workspace(getattr(project, "workspace", None))) if project else None
        monitor = None
        tile = None
        if workspace is not None and workspace_placement is not None:
            placement = workspace_placement(workspace)
            monitor = _facade().normalize_monitor(getattr(placement, "monitor", None))
            tile = _facade().normalize_tile_mode(getattr(placement, "tile", None))
        # Reopened startup terminals follow the same rule as a fresh launch: a
        # workspace without its own monitor lands on the desktop's main
        # monitor rather than wherever the focused window happens to be.
        monitor = _facade().default_placement_monitor(monitor, logger=logger)
        tmux_name = str(row.get("tmux_name") or "").strip()
        if not tmux_name or note is None or project is None or workspace is None:
            continue
        if tmux_name not in live_tmux or attached(tmux_name):
            continue
        cwd = str(getattr(project, "path", None) or row.get("project_path") or _facade().Path.home())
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
    if not name or not _facade().shutil.which("tmux"):
        return False
    try:
        result = _facade().subprocess.run(
            ["tmux", "kill-session", "-t", name],
            check=False,
            stdout=_facade().subprocess.DEVNULL,
            stderr=_facade().subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0

def _default_resolve_window(tmux_name: str) -> int:
    """Default resolver used by Done-path session deactivation."""
    return _facade().resolve_tmux_kitty_platform_window_id(tmux_name)

def _default_close_window(window_id: int) -> bool:
    """Default single-window closer used by Done-path session deactivation."""
    return _facade().close_platform_window(window_id)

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
                session_rows if session_rows is not None else _facade()._default_session_rows()
            )
            if isinstance(value.get("launch_env"), _facade().Mapping)
            and str(
                value["launch_env"].get(_facade().PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV)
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
        return _facade().deactivate_session_by_id(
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
    if resolve_window is _facade()._default_resolve_window:
        effective_resolve = lambda name: _facade().resolve_tmux_kitty_platform_window_id(
            name, logger=logger
        )
    if close_window is _facade()._default_close_window:
        effective_close = lambda wid: _facade().close_platform_window(wid, logger=logger)
    return _facade()._deactivate_tmux_and_close_window(
        tmux_name,
        kill=kill,
        resolve_window=effective_resolve,
        close_window=effective_close,
        logger=logger,
        note_id=wanted,
    )

