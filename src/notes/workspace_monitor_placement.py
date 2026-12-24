"""Monitor and half-screen tile placement via MonitorWindowHotkeys D-Bus.

Uses the same session bus, object path, interface, and method names as the
Ctrl+Back tiler in ``linux_hotkey_setup`` (``MoveToMonitor1``–``MoveToMonitor6``,
``TileRightHalf`` / ``TileLeftHalf`` / ``TileTopHalf`` / ``TileBottomHalf``).
All external calls are injectable so unit tests never need a live GNOME session.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Sequence

MONITOR_WINDOW_HOTKEYS_BUS = "org.gnome.shell.extensions.MonitorWindowHotkeys"
MONITOR_WINDOW_HOTKEYS_PATH = "/org/gnome/shell/extensions/monitor_window_hotkeys"
MONITOR_WINDOW_HOTKEYS_INTERFACE = "org.gnome.shell.extensions.MonitorWindowHotkeys"
AUTOMATIC_TILING_BUS = "org.gnome.shell.extensions.AutomaticWindowTiling"
AUTOMATIC_TILING_PATH = "/org/gnome/shell/extensions/automatic_window_tiling"

MONITOR_COUNT = 6
TILE_MODES = frozenset({"right", "left", "top", "bottom"})

_MOVE_TO_MONITOR_METHODS = {
    1: "MoveToMonitor1",
    2: "MoveToMonitor2",
    3: "MoveToMonitor3",
    4: "MoveToMonitor4",
    5: "MoveToMonitor5",
    6: "MoveToMonitor6",
}

_TILE_HALF_METHODS = {
    "right": "TileRightHalf",
    "left": "TileLeftHalf",
    "top": "TileTopHalf",
    "bottom": "TileBottomHalf",
}


def normalize_monitor(value: object) -> int | None:
    """Return a valid 1-based monitor number, or ``None`` when unassigned."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("monitor must be an integer from 1 through 6")
    if not 1 <= value <= MONITOR_COUNT:
        raise ValueError("monitor must be an integer from 1 through 6")
    return value


def normalize_tile_mode(value: object) -> str | None:
    """Return a supported half-screen tile mode, or ``None`` when unset."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("tile must be one of: right, left, top, bottom")
    resolved = value.strip().lower()
    if resolved not in TILE_MODES:
        raise ValueError("tile must be one of: right, left, top, bottom")
    return resolved


def monitor_label(monitor: int | None) -> str:
    """Return the compact overlay label for an optional monitor."""
    return f"M{monitor}" if monitor is not None else ""


def tile_label(tile: str | None) -> str:
    """Return the compact overlay label for an optional tile mode."""
    if not tile:
        return ""
    return f"TILE-{tile.upper()}"


def move_to_monitor_method(monitor: int) -> str:
    """Map a 1-based monitor index to the matching D-Bus method name."""
    resolved = normalize_monitor(monitor)
    if resolved is None:
        raise ValueError("monitor must be an integer from 1 through 6")
    return _MOVE_TO_MONITOR_METHODS[resolved]


def tile_half_method(tile: str) -> str:
    """Map a tile mode to the matching D-Bus half-screen method name."""
    resolved = normalize_tile_mode(tile)
    if resolved is None:
        raise ValueError("tile must be one of: right, left, top, bottom")
    return _TILE_HALF_METHODS[resolved]


def activate_window(
    window_id: str,
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> bool:
    """Focus one X11 window id via ``xdotool windowactivate``.

    Used only when the caller explicitly wants to visit the window.
    """
    executable_lookup = which or shutil.which
    xdotool = executable_lookup("xdotool")
    if not window_id or not xdotool:
        return False
    try:
        result = run(
            [xdotool, "windowactivate", window_id],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn(
                "workspace_monitor_placement.py:activate_failed",
                window_id=window_id,
                error=str(error),
            )
        return False
    if result.returncode != 0 and logger is not None:
        logger.warn(
            "workspace_monitor_placement.py:activate_rejected",
            window_id=window_id,
            status=result.returncode,
        )
    return result.returncode == 0


def dbus_call_method(
    method_name: str,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    logger=None,
    window_id: str | None = None,
) -> bool:
    """Invoke a window action; an explicit XID preserves focus/workspace.

    Without ``window_id``, keep the legacy focused-window D-Bus surface.
    """
    executable_lookup = which or shutil.which
    gdbus = executable_lookup("gdbus")
    if not gdbus:
        if logger is not None:
            logger.warn("workspace_monitor_placement.py:dbus_no_gdbus")
        return False
    action = "PerformWindowAction" if window_id is not None else method_name
    full_method = f"{MONITOR_WINDOW_HOTKEYS_INTERFACE}.{action}"
    try:
        result = run(
            [
                gdbus,
                "call",
                "--session",
                "--dest",
                MONITOR_WINDOW_HOTKEYS_BUS,
                "--object-path",
                MONITOR_WINDOW_HOTKEYS_PATH,
                "--method",
                full_method,
                *([window_id, method_name] if window_id is not None else []),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn(
                "workspace_monitor_placement.py:dbus_call_failed",
                method=method_name,
                error=str(error),
            )
        return False
    if result.returncode != 0:
        if logger is not None:
            logger.warn(
                "workspace_monitor_placement.py:dbus_call_rejected",
                method=method_name,
                status=result.returncode,
            )
        return False
    if logger is not None:
        logger.info(
            "workspace_monitor_placement.py:dbus_call_ok",
            method=method_name,
        )
    return True


def _call_auto_tile(
    method: str,
    argument: str,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    logger=None,
) -> bool:
    """Call the automatic tiler without activating a workspace or window."""
    gdbus = (which or shutil.which)("gdbus")
    if not argument or not gdbus:
        if logger is not None:
            logger.warn("workspace_monitor_placement.py:auto_tile_unavailable", method=method)
        return False
    try:
        result = run(
            [gdbus, "call", "--session", "--dest", AUTOMATIC_TILING_BUS,
             "--object-path", AUTOMATIC_TILING_PATH, "--method",
             f"{AUTOMATIC_TILING_BUS}.{method}", argument],
            check=False, capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn("workspace_monitor_placement.py:auto_tile_failed", error=str(error))
        return False
    if result.returncode != 0:
        if logger is not None:
            logger.warn("workspace_monitor_placement.py:auto_tile_rejected", status=result.returncode)
        return False
    if logger is not None:
        logger.info("workspace_monitor_placement.py:auto_tile_ok", method=method)
    return True


def tile_window_group(
    window_id: str,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    logger=None,
) -> bool:
    """Apply the Super+T grid around one X11 window on its own workspace."""
    return _call_auto_tile(
        "TileWindowGroup", window_id, run=run, which=which, logger=logger
    )


def tile_window_group_after_close(
    window_id: str | int,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    logger=None,
) -> bool:
    """Schedule background Super+T retiling after one closing X11 window disappears."""
    return _call_auto_tile(
        "TileWindowGroupAfterClose", str(window_id), run=run, which=which, logger=logger
    )


def schedule_window_retile_after_close(
    window_id: int,
    *,
    retile: Callable[[int], bool] = tile_window_group_after_close,
    logger=None,
    session_id: str | None = None,
    note_id: str | None = None,
) -> bool:
    """Schedule background Super+T retiling for a closing window without blocking close.

    Parameters: window_id - resolved platform window id still alive before teardown;
        retile - injectable scheduler returning whether the D-Bus request was accepted;
        logger - optional centralized project logger; session_id - optional ACC session log context;
        note_id - optional linked note id log context.
    Returns: whether the retiling request was accepted; failures return False.
    """
    print(f"window_id={window_id} logger={logger} session_id={session_id} note_id={note_id}")
    try:
        retiled = bool(retile(window_id))
    except Exception as error:  # pragma: no cover - retile soft-fail
        retiled = False
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:window_retile_exception",
                platform_window_id=window_id,
                error=str(error),
            )
    else:
        if logger is not None:
            logger.info(
                "workspace_runtime.py:window_retile_scheduled",
                platform_window_id=window_id,
                retiled=retiled,
                session_id=session_id,
                note_id=note_id,
            )
    print(retiled)
    return retiled


def tile_window_groups(
    window_ids: Sequence[str],
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    logger=None,
) -> bool:
    """Grid each actual workspace/monitor represented by X11 windows once."""
    if not window_ids:
        return False
    return _call_auto_tile(
        "TileWindowGroups", repr([str(window_id) for window_id in window_ids]),
        run=run, which=which, logger=logger,
    )


def apply_workspace_monitor_placement(
    window_ids: Sequence[str],
    *,
    monitor: int | None = None,
    tile: str | None = None,
    activate: Callable[..., bool] = activate_window,
    dbus_call: Callable[..., bool] = dbus_call_method,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> None:
    """Move/tile each XID without activating its workspace.

    ``activate`` remains an unused compatibility parameter; explicit focus is
    the interactive caller's responsibility. Missing APIs never trigger focus.
    """
    resolved_monitor = normalize_monitor(monitor)
    resolved_tile = normalize_tile_mode(tile)
    if resolved_monitor is None and resolved_tile is None:
        return
    if not window_ids:
        if logger is not None:
            logger.warn("workspace_monitor_placement.py:no_windows")
        return
    for window_id in window_ids:
        if resolved_monitor is not None:
            dbus_call(
                move_to_monitor_method(resolved_monitor),
                run=run,
                which=which,
                logger=logger,
                window_id=window_id,
            )
        if resolved_tile is not None:
            dbus_call(
                tile_half_method(resolved_tile),
                run=run,
                which=which,
                logger=logger,
                window_id=window_id,
            )
