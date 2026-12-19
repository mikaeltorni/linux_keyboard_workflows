"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): assert.

The facade kitty_outline.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO
from ..overlay.notes_display import AGENT_PHASE_BADGE_COLORS

import importlib as _importlib


def _facade():
    """Return the facade module notes.kitty_outline (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.kitty_outline module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'kitty_outline')

from .kitty_outline_OutlineColor import OutlineColor
from .kitty_outline_OutlineCommand import OutlineCommand
from .kitty_outline_OutlineSpec import OutlineSpec
from .kitty_outline_constants import DEFAULT_KITTY_LISTEN_ON, OUTLINE_THICKNESS


def edge_strip_rects(
    x: int,
    y: int,
    width: int,
    height: int,
    thickness: int = OUTLINE_THICKNESS,
    *,
    outside: bool = False,
) -> dict[str, tuple[int, int, int, int]]:
    """Return screen rects for top/bottom/left/right edge strips.

    Default ``outside=False`` draws *inside* the OS frame. That keeps Super+T
    (edge-to-edge auto-tile) from stacking double borders into neighboring
    windows and from painting strips at negative off-monitor coordinates.
    Strips are solid override-redirect windows stacked directly above the
    Kitty frame (not globally on top), so they stay visible on top of the
    Kitty client but never bleed through windows covering the terminal. The
    Kitty window itself is never resized.

    Args:
        x: Window left edge in root coordinates.
        y: Window top edge in root coordinates.
        width: Window width in pixels.
        height: Window height in pixels.
        thickness: Strip thickness in pixels.
        outside: When True, draw outside the frame (legacy; spills into
            neighbors under Super+T). When False (default), draw inside.

    Returns:
        Mapping of edge name → ``(x, y, w, h)``. Empty when too small.
    """
    w = int(width)
    h = int(height)
    t = max(1, int(thickness))
    if w < 1 or h < 1:
        return {}
    ox = int(x)
    oy = int(y)
    if outside:
        return {
            "top": (ox - t, oy - t, w + 2 * t, t),
            "bottom": (ox - t, oy + h, w + 2 * t, t),
            "left": (ox - t, oy, t, h),
            "right": (ox + w, oy, t, h),
        }
    if w < t * 2 + 1 or h < t * 2 + 1:
        return {}
    return {
        "top": (ox, oy, w, t),
        "bottom": (ox, oy + h - t, w, t),
        "left": (ox, oy + t, t, h - 2 * t),
        "right": (ox + w - t, oy + t, t, h - 2 * t),
    }

def geometry_delta_large(
    previous: tuple[int, int, int, int] | None,
    current: tuple[int, int, int, int] | None,
    *,
    threshold_px: int = 8,
) -> bool:
    """Return True when a window frame jumped enough to count as a retile.

    Used to burst-poll after Super+T ``move_resize_frame`` batches so strips
    catch the final frame promptly.

    Args:
        previous: Prior ``(x, y, w, h)`` or None.
        current: Latest ``(x, y, w, h)`` or None.
        threshold_px: Min abs delta on any axis to count as large.

    Returns:
        True when either box is missing or any component moved by
        ``threshold_px`` or more.
    """
    if previous is None or current is None:
        return previous != current
    thr = max(0, int(threshold_px))
    return any(abs(int(a) - int(b)) >= thr for a, b in zip(previous, current))

def build_frame_upsert_line(
    note_id: str,
    x11_window_id: int,
    color: OutlineColor,
    *,
    thickness: int = OUTLINE_THICKNESS,
) -> str:
    """Build one helper protocol UPSERT line for a note-linked OS window.

    Args:
        note_id: Stable in-progress note id.
        x11_window_id: Decimal X11 window id (kitty ``platform_window_id``).
        color: Resolved outline color.
        thickness: Edge strip thickness in pixels.

    Returns:
        A single protocol line without a trailing newline.
    """
    r, g, b = color.rgb
    return (
        f"UPSERT {note_id} {int(x11_window_id)} {r} {g} {b} "
        f"{float(color.opacity):.3f} {int(thickness)}"
    )

def build_frame_remove_line(note_id: str) -> str:
    """Build one helper protocol REMOVE line."""
    return f"REMOVE {(note_id or '').strip()}"

def frame_geometry_from_parent(
    parent_abs_x: int,
    parent_abs_y: int,
    parent_width: int,
    parent_height: int,
) -> tuple[int, int, int, int]:
    """Return the WM reparent parent box (includes CSD shadows — avoid for outlines).

    Kept for diagnostics/tests. Live outlines use
    :func:`frame_geometry_from_client_and_extents` so Super+T borders hug the
    visible window, not the drop-shadow bounding box.

    Args:
        parent_abs_x: Parent Absolute upper-left X.
        parent_abs_y: Parent Absolute upper-left Y.
        parent_width: Parent Width.
        parent_height: Parent Height.

    Returns:
        Parent box in root coordinates (shadow-inflated on Mutter).
    """
    return (
        int(parent_abs_x),
        int(parent_abs_y),
        max(1, int(parent_width)),
        max(1, int(parent_height)),
    )

def frame_geometry_from_xwininfo(
    *,
    absolute_x: int,
    absolute_y: int,
    relative_x: int,
    relative_y: int,
    width: int,
    height: int,
    right_extent: int | None = None,
    bottom_extent: int | None = None,
) -> tuple[int, int, int, int]:
    """Build outer frame ``(x, y, w, h)`` from *client* xwininfo fields.

    On this WM, Absolute is the **client** root position (not the frame).
    Relative is the client offset inside the frame, so::

        frame_origin = (absolute - relative)
        frame_size   = client_size + left + right / top + bottom

    Left/top extents equal Relative X/Y. Right/bottom must be supplied when
    known (from the parent frame or ``_NET_FRAME_EXTENTS``); when omitted,
    right defaults to left (``relative_x``) and bottom defaults to 0 so we
    never invent a fake bottom chrome.

    Args:
        absolute_x: Client Absolute upper-left X.
        absolute_y: Client Absolute upper-left Y.
        relative_x: Client Relative upper-left X (left chrome).
        relative_y: Client Relative upper-left Y (top chrome).
        width: Client width.
        height: Client height.
        right_extent: Optional right chrome width (defaults to ``relative_x``).
        bottom_extent: Optional bottom chrome height (defaults to 0).

    Returns:
        Outer frame box in root coordinates.
    """
    ax = int(absolute_x)
    ay = int(absolute_y)
    rx = max(0, int(relative_x))
    ry = max(0, int(relative_y))
    right = rx if right_extent is None else max(0, int(right_extent))
    bottom = 0 if bottom_extent is None else max(0, int(bottom_extent))
    return (
        ax - rx,
        ay - ry,
        max(1, int(width) + rx + right),
        max(1, int(height) + ry + bottom),
    )

def frame_geometry_from_client_and_extents(
    client_x: int,
    client_y: int,
    client_w: int,
    client_h: int,
    *,
    left: int = 0,
    right: int = 0,
    top: int = 0,
    bottom: int = 0,
) -> tuple[int, int, int, int]:
    """Expand client geometry by ``_NET_FRAME_EXTENTS`` (left,right,top,bottom)."""
    l = max(0, int(left))
    r = max(0, int(right))
    t = max(0, int(top))
    b = max(0, int(bottom))
    return (
        int(client_x) - l,
        int(client_y) - t,
        max(1, int(client_w) + l + r),
        max(1, int(client_h) + t + b),
    )

def build_outline_spec(note_id: str, color: OutlineColor | None) -> OutlineSpec:
    """Build an edge-only outline apply/clear description.

    Args:
        note_id: Stable in-progress note id.
        color: Color to apply, or ``None`` to clear the outline.

    Returns:
        An :class:`OutlineSpec` that never requests geometry changes.
    """
    normalized = (note_id or "").strip()
    if color is None:
        return _facade().OutlineSpec(
            note_id=normalized,
            color=None,
            action="clear",
            opacity=_facade().OUTLINE_OPACITY,
            edge_only=True,
            changes_geometry=False,
            margin=0,
        )
    return _facade().OutlineSpec(
        note_id=normalized,
        color=color,
        action="apply",
        opacity=color.opacity,
        edge_only=True,
        changes_geometry=False,
        margin=_facade().OUTLINE_MARGIN,
    )

def _kitty_base(kitty: str, listen_on: str | None) -> list[str]:
    """Return the ``kitty @ [--to ADDR]`` prefix for remote control."""
    base = [kitty, "@"]
    address = (listen_on or "").strip()
    if address:
        base.extend(["--to", address])
    return base

def build_outline_commands(
    spec: OutlineSpec,
    *,
    kitty: str = "kitty",
    listen_on: str | None = DEFAULT_KITTY_LISTEN_ON,
    window_id: str | None = None,
) -> list[OutlineCommand]:
    """Build kitty remote-control commands for one outline apply/clear.

    Commands only set border colors and a tiny internal margin. They never
    include resize/move verbs.

    Args:
        spec: Outline apply/clear description from :func:`build_outline_spec`.
        kitty: Path or name of the kitty binary.
        listen_on: Optional ``--to`` listen address; empty skips ``--to``.
        window_id: Optional kitty window id for ``--match id:…``.

    Returns:
        Ordered :class:`OutlineCommand` list ready for an injectable runner.
    """
    note_id = (spec.note_id or "").strip()
    if not note_id:
        return []
    base = _facade()._kitty_base(kitty, listen_on)
    match = _facade()._match_clause(note_id, window_id=window_id)
    commands: list[_facade().OutlineCommand] = []
    if spec.action == "clear" or spec.color is None:
        commands.append(
            _facade().OutlineCommand(
                argv=[
                    *base,
                    "set-spacing",
                    "--match",
                    match,
                    "margin=0",
                ],
                action="clear_margin",
                changes_geometry=False,
            )
        )
        commands.append(
            _facade().OutlineCommand(
                argv=[
                    *base,
                    "set-colors",
                    # Border colors only stick when --configured is set; without
                    # it kitty accepts the args (rc=0) but get-colors stays default.
                    "--configured",
                    "--match",
                    match,
                    "active_border_color=none",
                    "inactive_border_color=none",
                    "bell_border_color=none",
                ],
                action="clear_colors",
                changes_geometry=False,
            )
        )
        return _facade()._assert_no_geometry(commands)

    css = spec.color.css_hex
    commands.append(
        _facade().OutlineCommand(
            argv=[
                *base,
                "set-colors",
                # Border colors only stick when --configured is set; without it
                # kitty accepts the args (rc=0) but get-colors stays default.
                "--configured",
                "--match",
                match,
                f"active_border_color={css}",
                f"inactive_border_color={css}",
                f"bell_border_color={css}",
            ],
            action="apply_colors",
            changes_geometry=False,
        )
    )
    commands.append(
        _facade().OutlineCommand(
            argv=[
                *base,
                "set-spacing",
                "--match",
                match,
                f"margin={int(spec.margin)}",
            ],
            action="apply_margin",
            changes_geometry=False,
        )
    )
    return _facade()._assert_no_geometry(commands)

def _assert_no_geometry(commands: list[OutlineCommand]) -> list[OutlineCommand]:
    """Raise if any command argv contains a geometry-changing verb."""
    for command in commands:
        for verb in _facade()._GEOMETRY_VERBS:
            if verb in command.argv:
                raise ValueError(f"outline command must not change geometry: {verb}")
    return commands

def environ_from_pid(pid: int) -> dict[str, str]:
    """Read ``/proc/<pid>/environ`` into a string map (best-effort).

    Args:
        pid: Process id to inspect.

    Returns:
        Decoded environment mapping, or empty on failure.
    """
    if not pid:
        return {}
    try:
        raw = _facade().Path(f"/proc/{int(pid)}/environ").read_bytes()
    except (OSError, ValueError):
        return {}
    env: dict[str, str] = {}
    for item in raw.split(b"\0"):
        if not item or b"=" not in item:
            continue
        key, value = item.split(b"=", 1)
        try:
            env[key.decode()] = value.decode(errors="replace")
        except Exception:
            continue
    return env

def list_tmux_client_pids(
    tmux_name: str,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
) -> list[int]:
    """Return tmux client pids attached to ``tmux_name``.

    Args:
        tmux_name: Live ``acc-*`` session name.
        run: Injectable subprocess runner.
        which: Injectable executable lookup.

    Returns:
        Client process ids (may be empty).
    """
    name = (tmux_name or "").strip()
    if not name:
        return []
    executable_lookup = which or _facade().shutil.which
    tmux = executable_lookup("tmux")
    if not tmux:
        return []
    try:
        result = run(
            [tmux, "list-clients", "-t", name, "-F", "#{client_pid}"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, _facade().subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    pids: list[int] = []
    for line in (result.stdout or "").splitlines():
        text = line.strip()
        if text.isdigit():
            pids.append(int(text))
    return pids

def _find_outline_helper_interpreter(
    which: Callable[[str], str | None] | None = None,
) -> str | None:
    """Return a Python that can run the X11 outline helper (ctypes + libX11).

    Prefers system ``/usr/bin/python3`` over the uv venv. The helper no longer
    needs PyGObject — only libX11 via ctypes.
    """
    executable_lookup = which or _facade().shutil.which
    candidates: list[str] = []
    for name in _facade()._PYTHON_CANDIDATES:
        found = (
            executable_lookup(name)
            if "/" not in name
            else (name if _facade().Path(name).exists() else None)
        )
        if found:
            candidates.append(found)
    for interpreter in candidates:
        try:
            result = _facade().subprocess.run(
                [
                    interpreter,
                    "-c",
                    "import ctypes,ctypes.util; assert ctypes.util.find_library('X11')",
                ],
                check=False,
                capture_output=True,
                timeout=3,
            )
        except (OSError, _facade().subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return interpreter
    return None

def _is_no_match_stderr(stderr: str) -> bool:
    """Return True when kitty reports no windows matched the env clause."""
    text = (stderr or "").lower()
    return (
        "no matches" in text
        or "no matching" in text
        or "matched 0" in text
        or "0 windows" in text
    )

