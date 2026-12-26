"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/workspace_runtime.py (SRP split): await.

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
from ..agent_monitor.launches import select_direct_registry_entries_by_note_id
from ..agent_window_icons import agent_key_for_argv, ensure_agent_window_icon
from .kitty_targets import resolve_kitty_targets_for_tmux
from .primary_monitor import default_placement_monitor
from .acc_projects import effective_workspace
from .workspace_monitor_placement import (
    apply_workspace_monitor_placement,
    monitor_label,
    normalize_monitor,
    normalize_tile_mode,
    schedule_window_retile_after_close,
    tile_label,
    tile_window_group,
    tile_window_group_after_close,
)

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "workspace_runtime")

from .workspace_runtime_constants import _TERMINAL_POLL_SECONDS
from .workspace_runtime_deactivate import _default_boot_id, _default_close_window, _default_kill_tmux, _default_resolve_window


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
    executable_lookup = which or _facade().shutil.which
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
    except (OSError, _facade().subprocess.TimeoutExpired) as error:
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
    if not 1 <= workspace <= _facade().WORKSPACE_COUNT:
        return None
    return workspace

def build_workspace_launch_env(
    base: Mapping[str, str] | None,
    workspace: int | None,
    *,
    monitor: int | None = None,
    tile: str | None = None,
) -> dict[str, str]:
    """Add placement metadata to a terminal child environment."""
    result = dict(base or {})
    resolved_workspace = _facade().normalize_workspace(workspace)
    if resolved_workspace is not None:
        result[_facade().KBW_WORKSPACE_ENV] = str(resolved_workspace)
    resolved_monitor = _facade().normalize_monitor(monitor)
    if resolved_monitor is not None:
        result[_facade().KBW_MONITOR_ENV] = str(resolved_monitor)
    resolved_tile = _facade().normalize_tile_mode(tile)
    if resolved_tile is not None:
        result[_facade().KBW_TILE_ENV] = resolved_tile
    return result

def _close_stderr_sink(sink) -> None:
    """Close a stderr capture file, ignoring an already-closed handle."""
    if sink is None:
        return
    try:
        sink.close()
    except (OSError, ValueError):  # pragma: no cover - defensive close
        pass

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
    path = marker_path or _facade()._default_startup_marker_path()
    try:
        recorded = _facade().json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, _facade().json.JSONDecodeError):
        recorded = None
    if isinstance(recorded, dict) and recorded.get("boot_id") == current:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_facade().json.dumps({"boot_id": current}), encoding="utf-8")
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
    executable_lookup = which or _facade().shutil.which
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
    except (OSError, _facade().subprocess.TimeoutExpired) as error:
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
    if resolve_window is _facade()._default_resolve_window:
        effective_resolve = lambda value: _facade().resolve_tmux_kitty_platform_window_id(
            value, logger=logger
        )
    if close_window is _facade()._default_close_window:
        effective_close = lambda window_id: _facade().close_platform_window(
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
    retile_after_close: Callable[[int], bool] = tile_window_group_after_close,
    logger=None,
    session_id: str | None = None,
    note_id: str | None = None,
) -> bool:
    """Resolve Kitty window id, schedule retiling, kill tmux, then close that one OS window.

    Order is mandatory: after ``kill-session`` attach clients exit and Kitty
    env may vanish, so the platform window id is captured first. Retiling is
    scheduled with that live window id before teardown so the tiler captures
    its workspace and monitor and waits for it to disappear. Close targets
    only the resolved id — never other Kitty windows on the same workspace.

    Args:
        tmux_name: Live tmux session to deactivate.
        kill: Injectable tmux kill helper.
        resolve_window: Injectable window-id resolver (called before kill).
        close_window: Injectable single-window closer (called after kill when
            resolve returned a positive id).
        retile_after_close: Injectable background retiling scheduler called
            with the resolved window id before kill and close.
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
    if platform_id > 0:
        schedule_window_retile_after_close(
            platform_id,
            retile=retile_after_close,
            logger=logger,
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
    retile_after_close: Callable[[int], bool] = tile_window_group_after_close,
    logger=None,
) -> bool:
    """Deactivate one linked ACC tmux session after its note reaches done.

    Resolves the attached Kitty OS window while the session is still live,
    schedules background retiling for that window's workspace and monitor,
    kills the tmux session, then closes that one platform window. Shared by
    the notes-mode Right-arrow path (session id) and any caller that only
    has the ACC session id.

    Args:
        session_id: ACC session id (or ``acc-*`` tmux name fallback).
        session_rows: Injectable session registry rows (tests).
        kill: Injectable tmux kill helper.
        resolve_window: Injectable platform-window resolver for the tmux name.
        close_window: Injectable single-window closer.
        retile_after_close: Injectable background retiling scheduler called
            with the resolved window id before kill and close.
        logger: Optional centralized project logger.
    """
    wanted = (session_id or "").strip()
    if not wanted:
        return False
    row = next(
        (
            value
            for value in (session_rows if session_rows is not None else _facade()._default_session_rows())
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
        retile_after_close=retile_after_close,
        logger=logger,
        session_id=wanted,
    )

