"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): run.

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
from .kitty_outline_OutlineNoteInput import OutlineNoteInput
from .kitty_outline_OutlineSpec import OutlineSpec
from .kitty_outline_constants import DEFAULT_KITTY_LISTEN_ON


def sync_kitty_outlines(
    *,
    notes: Sequence[OutlineNoteInput],
    phases: Mapping[str, str],
    applied: Mapping[str, str] | None = None,
    targets: Sequence[KittyOutlineTarget] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    which: Callable[[str], str | None] | None = None,
    listen_on: str | None = DEFAULT_KITTY_LISTEN_ON,
    logger: Any = None,
) -> dict[str, str]:
    """Apply/update/clear edge outlines for the current In Progress set.

    Safe for the agent-monitor background thread: subprocess failures are
    logged and never re-raised to the caller.

    Args:
        notes: Current In Progress notes with optional project colors.
        phases: note_id → phase string (``RUNNING``, ``DONE``, …).
        applied: Previously successful note_id → fingerprint map (mutated
            copy returned).
        targets: Optional resolved Kitty windows (listen_on + window_id). When
            empty/None, falls back to env match on ``listen_on`` (tests).
        run: Injectable subprocess runner.
        which: Injectable executable lookup (defaults to :func:`shutil.which`).
        listen_on: Fallback kitty remote-control listen address.
        logger: Centralized project logger (``info``/``warn``/``error``).

    Returns:
        Updated note_id → fingerprint map reflecting successful applies. Failed
        applies leave the previous fingerprint (or omit the note) so the next
        poll retries.
    """
    previous = dict(applied or {})
    executable_lookup = which or _facade().shutil.which
    kitty = executable_lookup("kitty")
    if not kitty:
        _facade()._log(logger, "warn", "kitty_outline.py:sync_no_kitty")
        return previous

    # Only outline In Progress notes that the monitor has linked to a live
    # agent (present in ``phases``). Unlinked rows clear on the next plan.
    desired: dict[str, _facade().OutlineColor] = {}
    for note in notes:
        note_id = (note.note_id or "").strip()
        if not note_id or note_id not in phases:
            continue
        desired[note_id] = _facade().resolve_outline_color(
            note.project_color, phases.get(note_id)
        )

    targets_by_note: dict[str, list[_facade().KittyOutlineTarget]] = {}
    for target in targets or ():
        targets_by_note.setdefault(target.note_id, []).append(target)

    plan = _facade().plan_outline_sync(desired=desired, applied=previous)
    next_applied = dict(previous)
    # Live callers pass ``targets`` (possibly empty). Only use the env-match
    # fallback when targets was omitted entirely (unit tests / direct harness).
    allow_env_fallback = targets is None

    for note_id in plan.to_clear:
        note_targets = list(targets_by_note.get(note_id) or [])
        if not note_targets:
            if allow_env_fallback:
                note_targets = _facade().previous_targets_fallback(note_id, listen_on)
            else:
                # No real socket to hit — drop applied state without spam.
                next_applied.pop(note_id, None)
                _facade()._log(
                    logger,
                    "info",
                    "kitty_outline.py:outline_cleared",
                    note_id=note_id,
                    reason="no_target",
                )
                continue
        # Skip known-dead shared default when a real listen was never resolved.
        note_targets = [
            t
            for t in note_targets
            if (t.listen_on or "").strip()
            and not (
                (t.listen_on or "").strip() == _facade().DEFAULT_KITTY_LISTEN_ON
                and not (t.window_id or "").strip()
                and not t.platform_window_id
            )
        ]
        if not note_targets:
            next_applied.pop(note_id, None)
            continue
        spec = _facade().build_outline_spec(note_id, None)
        ok = _facade()._run_outline_for_note(
            spec,
            kitty=kitty,
            note_targets=note_targets,
            fallback_listen_on=None if not allow_env_fallback else listen_on,
            run=run,
            logger=logger,
        )
        if ok:
            next_applied.pop(note_id, None)
            _facade()._log(
                logger,
                "info",
                "kitty_outline.py:outline_cleared",
                note_id=note_id,
            )

    for note_id, color in plan.to_apply.items():
        spec = _facade().build_outline_spec(note_id, color)
        note_targets = list(targets_by_note.get(note_id) or [])
        if not note_targets:
            if allow_env_fallback:
                note_targets = _facade().previous_targets_fallback(note_id, listen_on)
            else:
                # Frames are the primary outline; missing kitty remote is idle.
                _facade()._log(
                    logger,
                    "info",
                    "kitty_outline.py:outline_no_target",
                    note_id=note_id,
                )
                continue
        # Prefer targets that look like real per-process listen sockets.
        real_targets = [
            t
            for t in note_targets
            if (t.listen_on or "").strip()
            and (t.listen_on or "").strip() != _facade().DEFAULT_KITTY_LISTEN_ON
        ]
        if real_targets:
            note_targets = real_targets
        elif not allow_env_fallback:
            # Live path: refuse the shared dead default that always connection-refuses.
            _facade()._log(
                logger,
                "info",
                "kitty_outline.py:outline_skip_dead_default_listen",
                note_id=note_id,
            )
            continue
        ok = _facade()._run_outline_for_note(
            spec,
            kitty=kitty,
            note_targets=note_targets,
            fallback_listen_on=None if not allow_env_fallback else listen_on,
            run=run,
            logger=logger,
        )
        if ok:
            next_applied[note_id] = color.fingerprint()
            _facade()._log(
                logger,
                "info",
                "kitty_outline.py:outline_applied",
                note_id=note_id,
                color_source=color.source,
                hex_rgb=color.hex_rgb,
                css_hex=color.css_hex,
                opacity=color.opacity,
                target_count=len(note_targets),
                platform_window_ids=[
                    t.platform_window_id for t in note_targets if t.platform_window_id
                ],
            )

    return next_applied

def _run_outline_spec(
    spec: OutlineSpec,
    *,
    kitty: str,
    listen_on: str | None,
    window_id: str | None,
    run: Callable[..., subprocess.CompletedProcess[str]],
    logger: Any,
) -> bool:
    """Execute remote-control commands for one spec; log failures, never raise.

    Args:
        spec: Apply or clear description.
        kitty: Absolute path to the kitty binary.
        listen_on: Optional listen address.
        window_id: Optional kitty window id for ``id:`` matching.
        run: Subprocess runner.
        logger: Centralized logger.

    Returns:
        ``True`` when every command returned exit status 0 (or soft no-match).
    """
    commands = _facade().build_outline_commands(
        spec, kitty=kitty, listen_on=listen_on, window_id=window_id
    )
    if not commands:
        return False
    real_success = False
    saw_no_match = False
    for command in commands:
        if command.changes_geometry:
            _facade()._log(
                logger,
                "error",
                "kitty_outline.py:geometry_command_blocked",
                argv=command.argv,
            )
            return False
        try:
            result = run(
                command.argv,
                check=False,
                capture_output=True,
                text=True,
                timeout=2,
            )
        except (OSError, _facade().subprocess.TimeoutExpired) as error:
            _facade()._log(
                logger,
                "warn",
                "kitty_outline.py:outline_command_failed",
                note_id=spec.note_id,
                action=command.action,
                error=str(error),
            )
            return False
        if getattr(result, "returncode", 1) != 0:
            stderr = (getattr(result, "stderr", None) or "")[:200]
            # No matching OS window is idle-safe (note linked but kitty gone).
            # For apply: do not count as success so a later window still gets
            # outlined. For clear: treat as success so we stop retrying every poll.
            if _facade()._is_no_match_stderr(stderr):
                saw_no_match = True
                _facade()._log(
                    logger,
                    "info",
                    "kitty_outline.py:outline_no_matching_window",
                    note_id=spec.note_id,
                    action=command.action,
                    outline_action=spec.action,
                )
                continue
            _facade()._log(
                logger,
                "warn",
                "kitty_outline.py:outline_command_nonzero",
                note_id=spec.note_id,
                action=command.action,
                returncode=getattr(result, "returncode", None),
                stderr=stderr,
            )
            return False
        real_success = True
    if real_success:
        return True
    # Window already gone: clearing is complete; applying must retry later.
    return saw_no_match and spec.action == "clear"

