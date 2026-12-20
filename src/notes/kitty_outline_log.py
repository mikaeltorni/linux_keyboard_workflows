"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): log.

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

from .kitty_outline_KittyOutlineTarget import KittyOutlineTarget
from .kitty_outline_OutlineColor import OutlineColor
from .kitty_outline_OutlineNoteInput import OutlineNoteInput
from .kitty_outline_OutlineSpec import OutlineSpec
from .kitty_outline_OutlineSyncPlan import OutlineSyncPlan
from .kitty_outline_constants import OUTLINE_SELECT_MIN_TIMEOUT


def opacity_is_visibly_present(opacity: float) -> bool:
    """Return True when opacity is high enough to read on dark terminals."""
    return float(opacity) >= _facade().MIN_VISIBLE_OPACITY

def outline_visible_on_workspace(
    window_desktop: int | None,
    current_desktop: int | None,
) -> bool:
    """Return whether outline strips should be mapped for a terminal.

    Override-redirect outline windows ignore the window manager's workspace
    stacking, so they would otherwise stay visible on every desktop. Callers
    must unmap strips when this returns False.

    Args:
        window_desktop: 0-based desktop of the linked Kitty OS window, or
            ``None`` when unknown. ``0xFFFFFFFF`` means sticky / all desktops.
        current_desktop: 0-based currently viewed desktop, or ``None``.

    Returns:
        True when strips should be shown; False when they must be hidden.
        When either side is unknown, defaults to True (degraded show) so a
        missing xdotool never blanks all outlines.
    """
    if window_desktop is None or current_desktop is None:
        return True
    if int(window_desktop) == _facade().ALL_DESKTOPS:
        return True
    return int(window_desktop) == int(current_desktop)

def resolve_toplevel_ancestor(
    window: int,
    root: int,
    parent_of: Callable[[int], int | None],
    *,
    max_depth: int = 32,
) -> int | None:
    """Walk up the X11 parent chain to the top-level (child-of-root) window.

    Outline strips must be stacked directly *above* the terminal's WM frame —
    not raised to the global top — so windows covering the terminal also cover
    its outline. Under a reparenting WM (Mutter) the kitty client is wrapped in
    a frame window whose parent is the root; that frame is the valid restack
    sibling for root-level override-redirect strips.

    Args:
        window: Starting X11 window id (the kitty client window).
        root: Root window id of the screen.
        parent_of: Lookup returning the parent id of a window, or ``None`` /
            ``0`` when the query fails.
        max_depth: Cycle/pathology guard on the walk length.

    Returns:
        The ancestor whose parent is ``root`` (``window`` itself when it is a
        direct root child), or ``None`` when the chain cannot be resolved.
    """
    current = int(window)
    if current == 0 or current == int(root):
        return None
    for _ in range(max(1, int(max_depth))):
        parent = parent_of(current)
        if not parent:
            return None
        if int(parent) == int(root):
            return current
        current = int(parent)
    return None

def resolve_outline_color(
    project_color: tuple[int, int, int] | None,
    phase: str | None,
) -> OutlineColor:
    """Resolve the outline color for one In Progress note.

    **Status first:** when a monitor phase is present (``RUNNING``, ``ATTN``,
    ``DONE``, ``DRAFT``, ``STOPPED``, ``INTERRUPTED``, …), use the same
    :data:`AGENT_PHASE_BADGE_COLORS` palette as the notes UI so the border
    tracks agent status. Project RGB is only used when no phase is available.

    Args:
        project_color: Optional ``(r, g, b)`` from the note's project tag.
        phase: Agent phase key from the live monitor; blank/None falls through
            to project color, then UNKNOWN.

    Returns:
        An :class:`OutlineColor` with the shared outline opacity.
    """
    phase_key = (phase or "").strip().upper()
    if phase_key:
        hex_color = _facade().AGENT_PHASE_BADGE_COLORS.get(
            phase_key, _facade().AGENT_PHASE_BADGE_COLORS["UNKNOWN"]
        )
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        return _facade().OutlineColor(rgb=(r, g, b), opacity=_facade().OUTLINE_OPACITY, source="phase")
    if project_color is not None:
        r, g, b = (max(0, min(255, int(channel))) for channel in project_color)
        return _facade().OutlineColor(rgb=(r, g, b), opacity=_facade().OUTLINE_OPACITY, source="project")
    hex_color = _facade().AGENT_PHASE_BADGE_COLORS["UNKNOWN"]
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return _facade().OutlineColor(rgb=(r, g, b), opacity=_facade().OUTLINE_OPACITY, source="phase")

def outline_poll_seconds(max_refresh_hz: float) -> float:
    """Return the geometry poll interval for the highest connected refresh rate.

    Args:
        max_refresh_hz: Peak active monitor rate (e.g. 119.98). Clamped to a
            practical 30–144 Hz band so X11 isn't flooded on bogus values.

    Returns:
        Seconds between geometry polls (``1 / hz``).
    """
    hz = float(max_refresh_hz)
    if hz <= 0 or hz != hz:  # noqa: PLR0124 — NaN check
        hz = 60.0
    hz = max(30.0, min(hz, 144.0))
    return 1.0 / hz

def outline_select_timeout(
    poll_seconds: float,
    elapsed_since_poll: float,
    *,
    min_timeout: float = OUTLINE_SELECT_MIN_TIMEOUT,
) -> float:
    """Return the ``select`` wait for one outline-helper loop iteration.

    Must never clamp to a large fixed floor (e.g. 50 ms) that overrides a
    monitor-matched ``poll_seconds`` (~8 ms at 120 Hz).

    Args:
        poll_seconds: Target geometry poll interval from
            :func:`outline_poll_seconds`.
        elapsed_since_poll: Seconds since the last geometry poll.
        min_timeout: Tiny positive floor when the next poll is due immediately
            (avoids a busy-spin ``select`` with timeout 0 in a tight loop).

    Returns:
        Seconds to pass to ``select.select``; always ``<= poll_seconds`` when
        ``elapsed_since_poll >= 0`` and ``poll_seconds > 0``.
    """
    poll = max(0.0, float(poll_seconds))
    if poll <= 0.0:
        return max(0.0, float(min_timeout))
    remaining = poll - max(0.0, float(elapsed_since_poll))
    if remaining <= 0.0:
        return max(0.0, min(float(min_timeout), poll))
    return remaining

def parse_xrandr_max_refresh_hz(xrandr_text: str) -> float:
    """Parse ``xrandr`` output for the highest starred (active) refresh rate.

    Args:
        xrandr_text: Full or partial ``xrandr --current`` text.

    Returns:
        Max Hz among modes marked with ``*``, or 60.0 when none found.
    """
    import re

    rates: list[float] = []
    # e.g. "3840x2160    119.98*+" or "59.98*"
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*\*", xrandr_text or ""):
        try:
            rates.append(float(match.group(1)))
        except ValueError:
            continue
    return max(rates) if rates else 60.0

def _match_clause(
    note_id: str,
    *,
    window_id: str | None = None,
) -> str:
    """Return the kitty ``--match`` expression for one note-linked window.

    Prefers ``id:`` when the outer Kitty window id is known (tmux-client
    path). Falls back to env match for tests / direct-env launches.
    """
    wid = (window_id or "").strip()
    if wid:
        return f"id:{wid}"
    return f"env:{_facade().PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV}={note_id}"

def resolve_platform_window_id(
    *,
    kitty: str,
    listen_on: str,
    window_id: str,
    kitty_pid: int = 0,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
) -> int:
    """Resolve the X11 ``platform_window_id`` for one Kitty window.

    Prefers ``kitty @ ls`` JSON (authoritative). Falls back to
    ``xdotool search --pid`` when remote control fails.

    Args:
        kitty: Path to the kitty binary.
        listen_on: Kitty remote-control listen address.
        window_id: Kitty internal window id (string digits).
        kitty_pid: Outer Kitty process id for xdotool fallback.
        run: Injectable subprocess runner.
        which: Injectable executable lookup.

    Returns:
        Decimal X11 window id, or ``0`` when unknown.
    """
    if kitty and listen_on:
        try:
            result = run(
                [*_facade()._kitty_base(kitty, listen_on), "ls"],
                check=False,
                capture_output=True,
                text=True,
                timeout=2,
            )
        except (OSError, _facade().subprocess.TimeoutExpired):
            result = None
        if result is not None and getattr(result, "returncode", 1) == 0:
            try:
                payload = _facade().json.loads(result.stdout or "[]")
            except _facade().json.JSONDecodeError:
                payload = None
            if isinstance(payload, list):
                wanted = str(window_id).strip()
                for os_window in payload:
                    if not isinstance(os_window, dict):
                        continue
                    platform_id = int(os_window.get("platform_window_id") or 0)
                    if not platform_id:
                        continue
                    # Match any tab/window id inside this OS window.
                    for tab in os_window.get("tabs") or []:
                        if not isinstance(tab, dict):
                            continue
                        for win in tab.get("windows") or []:
                            if not isinstance(win, dict):
                                continue
                            if str(win.get("id", "")).strip() == wanted or not wanted:
                                return platform_id
                    # Single-window OS frames: use platform id even if id match
                    # failed (common when only one window exists).
                    if platform_id and not wanted:
                        return platform_id
                # Fallback: first OS window on this listen socket.
                for os_window in payload:
                    if isinstance(os_window, dict):
                        platform_id = int(os_window.get("platform_window_id") or 0)
                        if platform_id:
                            return platform_id

    if kitty_pid:
        executable_lookup = which or _facade().shutil.which
        xdotool = executable_lookup("xdotool")
        if xdotool:
            try:
                result = run(
                    [xdotool, "search", "--pid", str(int(kitty_pid))],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
            except (OSError, _facade().subprocess.TimeoutExpired):
                return 0
            if getattr(result, "returncode", 1) == 0:
                for line in (result.stdout or "").splitlines():
                    text = line.strip()
                    if text.isdigit():
                        return int(text)
    return 0

def resolve_kitty_targets_for_tmux(
    note_tmux: Mapping[str, str],
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    environ_for: Callable[[int], dict[str, str]] | None = None,
) -> list[KittyOutlineTarget]:
    """Resolve Kitty remote-control targets for note→tmux pairs.

    Mirrors Agent Command Center title updates: each attached tmux client
    exposes ``KITTY_WINDOW_ID`` and ``KITTY_LISTEN_ON`` on its process
    environment; those identify the outer OS window without env-matching the
    nested agent process.

    Args:
        note_tmux: note_id → live tmux session name.
        run: Injectable subprocess runner.
        which: Injectable executable lookup.
        environ_for: Injectable ``/proc`` environ reader (tests).

    Returns:
        One :class:`KittyOutlineTarget` per discoverable client window.
    """
    read_env = environ_for or _facade().environ_from_pid
    executable_lookup = which or _facade().shutil.which
    kitty = executable_lookup("kitty") or "kitty"
    targets: list[_facade().KittyOutlineTarget] = []
    seen: set[tuple[str, str, str]] = set()
    for note_id, tmux_name in note_tmux.items():
        nid = (note_id or "").strip()
        if not nid:
            continue
        for pid in _facade().list_tmux_client_pids(tmux_name, run=run, which=which):
            env = read_env(pid)
            window_id = (env.get("KITTY_WINDOW_ID") or "").strip()
            listen_on = (env.get("KITTY_LISTEN_ON") or "").strip()
            kitty_pid_raw = (env.get("KITTY_PID") or "").strip()
            kitty_pid = int(kitty_pid_raw) if kitty_pid_raw.isdigit() else 0
            if not window_id:
                continue
            if not listen_on:
                listen_on = _facade().DEFAULT_KITTY_LISTEN_ON
            key = (nid, listen_on, window_id)
            if key in seen:
                continue
            seen.add(key)
            platform_id = _facade().resolve_platform_window_id(
                kitty=kitty,
                listen_on=listen_on,
                window_id=window_id,
                kitty_pid=kitty_pid,
                run=run,
                which=which,
            )
            targets.append(
                _facade().KittyOutlineTarget(
                    note_id=nid,
                    listen_on=listen_on,
                    window_id=window_id,
                    platform_window_id=platform_id,
                    kitty_pid=kitty_pid,
                )
            )
    return targets

def plan_outline_sync(
    *,
    desired: Mapping[str, OutlineColor],
    applied: Mapping[str, str],
) -> OutlineSyncPlan:
    """Diff desired note→color map against applied fingerprints.

    Args:
        desired: note_id → resolved outline color for currently In Progress
            notes that should show an outline.
        applied: note_id → :meth:`OutlineColor.fingerprint` last successfully
            applied.

    Returns:
        :class:`OutlineSyncPlan` with applies (new or changed) and clears
        (previously applied notes no longer desired).
    """
    to_apply: dict[str, _facade().OutlineColor] = {}
    for note_id, color in desired.items():
        key = (note_id or "").strip()
        if not key:
            continue
        fingerprint = color.fingerprint()
        if applied.get(key) != fingerprint:
            to_apply[key] = color
    # Clear anything previously applied that is no longer desired.
    to_clear = sorted(key for key in applied if key not in desired)
    return _facade().OutlineSyncPlan(to_apply=to_apply, to_clear=to_clear)

def _log(logger: Any, level: str, source: str, **params: Any) -> None:
    """Best-effort log through the centralized logger facade."""
    if logger is None:
        return
    sink = getattr(logger, level, None)
    if callable(sink):
        try:
            sink(source, **params)
        except Exception:  # pragma: no cover - logging must never raise
            return

def previous_targets_fallback(
    note_id: str, listen_on: str | None
) -> list[KittyOutlineTarget]:
    """Env-match fallback target when no tmux/Kitty window id is known."""
    return [
        _facade().KittyOutlineTarget(
            note_id=note_id,
            listen_on=(listen_on or _facade().DEFAULT_KITTY_LISTEN_ON),
            window_id="",  # triggers env: match
            platform_window_id=0,
            kitty_pid=0,
        )
    ]

def _run_outline_for_note(
    spec: OutlineSpec,
    *,
    kitty: str,
    note_targets: Sequence[KittyOutlineTarget],
    fallback_listen_on: str | None,
    run: Callable[..., subprocess.CompletedProcess[str]],
    logger: Any,
) -> bool:
    """Apply one outline spec to every resolved target for a note.

    Returns True when at least one target applied successfully, or when every
    target reported a soft no-match (idle-safe). Hard failures return False so
    the next poll retries.
    """
    if not note_targets:
        if fallback_listen_on is None:
            return False
        note_targets = _facade().previous_targets_fallback(spec.note_id, fallback_listen_on)
    any_hard_ok = False
    any_attempt = False
    for target in note_targets:
        any_attempt = True
        ok = _facade()._run_outline_spec(
            spec,
            kitty=kitty,
            listen_on=target.listen_on,
            window_id=target.window_id,
            run=run,
            logger=logger,
        )
        if ok:
            any_hard_ok = True
    if not any_attempt:
        return False
    return any_hard_ok

def outline_notes_from_stores(
    notes_store: Any,
    in_progress_store: Any,
) -> list[OutlineNoteInput]:
    """Build outline inputs from the shared notes document (temp-safe).

    Reads project RGB for each In Progress entry's project tag. Does not mutate
    the notes document.

    Args:
        notes_store: Shared notes store exposing ``read_projects()``.
        in_progress_store: In-progress collection exposing
            ``read_entries_sorted()``.

    Returns:
        One :class:`OutlineNoteInput` per in-progress row.
    """
    projects = {project.id: project for project in notes_store.read_projects()}
    results: list[_facade().OutlineNoteInput] = []
    for entry in in_progress_store.read_entries_sorted():
        project_color: tuple[int, int, int] | None = None
        project_id = (getattr(entry, "project", None) or "").strip()
        if project_id:
            project = projects.get(project_id)
            if project is not None:
                color = getattr(project, "color", None)
                if (
                    isinstance(color, (tuple, list))
                    and len(color) == 3
                    and all(isinstance(channel, int) for channel in color)
                ):
                    project_color = (int(color[0]), int(color[1]), int(color[2]))
        results.append(
            _facade().OutlineNoteInput(note_id=entry.id, project_color=project_color)
        )
    return results

