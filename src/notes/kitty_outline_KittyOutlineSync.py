"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): KittyOutlineSync.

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
from .kitty_outline_OutlineFrameController import OutlineFrameController
from .kitty_outline_OutlineNoteInput import OutlineNoteInput
from .kitty_outline_constants import DEFAULT_KITTY_LISTEN_ON


class KittyOutlineSync:
    """Stateful continuous outline sync for the agent-monitor poll path.

    Holds the last successful fingerprint map so each poll only applies
    changes. All I/O stays on the caller thread (monitor daemon). Visible
    edge frames are drawn by :class:`OutlineFrameController` (system GTK);
    kitty border colors remain a secondary remote-control hint.

    Args:
        run: Injectable subprocess runner.
        which: Injectable executable lookup.
        listen_on: Kitty remote-control listen address.
        logger: Centralized project logger.
        read_notes: Optional callback returning current
            :class:`OutlineNoteInput` rows (In Progress + project colors).
        frame_controller: Optional prebuilt frame controller (tests).
    """

    def __init__(
        self,
        *,
        run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        which: Callable[[str], str | None] | None = None,
        listen_on: str | None = DEFAULT_KITTY_LISTEN_ON,
        logger: Any = None,
        read_notes: Callable[[], Sequence[OutlineNoteInput]] | None = None,
        environ_for: Callable[[int], dict[str, str]] | None = None,
        frame_controller: OutlineFrameController | None = None,
    ) -> None:
        self._run = run
        self._which = which
        self._listen_on = listen_on
        self._logger = logger
        self._read_notes = read_notes
        self._environ_for = environ_for
        self._applied: dict[str, str] = {}
        self._frames = frame_controller or _facade().OutlineFrameController(logger=logger)

    @property
    def applied(self) -> dict[str, str]:
        """Return a copy of the last successful note_id → fingerprint map."""
        return dict(self._applied)

    def sync(
        self,
        *,
        notes: Sequence[OutlineNoteInput] | None = None,
        phases: Mapping[str, str],
        note_tmux: Mapping[str, str] | None = None,
        targets: Sequence[KittyOutlineTarget] | None = None,
    ) -> dict[str, str]:
        """Sync outlines to match the current In Progress notes and phases.

        Args:
            notes: Current In Progress notes with optional project colors. When
                ``None``, uses the ``read_notes`` callback if configured.
            phases: note_id → phase string from the latest monitor snapshot.
            note_tmux: Optional note_id → live tmux session name used to resolve
                outer Kitty window ids via attached clients.
            targets: Optional pre-resolved Kitty targets (tests); when omitted,
                derived from ``note_tmux`` when provided.

        Returns:
            Updated applied fingerprint map (also stored on ``self``).
        """
        resolved_notes: _facade().Sequence[_facade().OutlineNoteInput]
        if notes is not None:
            resolved_notes = notes
        elif self._read_notes is not None:
            try:
                resolved_notes = list(self._read_notes())
            except Exception as error:  # pragma: no cover - defensive boundary
                _facade()._log(
                    self._logger,
                    "warn",
                    "kitty_outline.py:read_notes_failed",
                    error=str(error),
                )
                resolved_notes = []
        else:
            resolved_notes = []

        resolved_targets: _facade().Sequence[_facade().KittyOutlineTarget] | None = targets
        if resolved_targets is None and note_tmux:
            try:
                resolved_targets = _facade().resolve_kitty_targets_for_tmux(
                    note_tmux,
                    run=self._run,
                    which=self._which,
                    environ_for=self._environ_for,
                )
            except Exception as error:  # pragma: no cover - defensive boundary
                _facade()._log(
                    self._logger,
                    "warn",
                    "kitty_outline.py:resolve_targets_failed",
                    error=str(error),
                )
                resolved_targets = []

        # Visible edge frames (true RGBA) — primary user-facing outline.
        frame_desired: dict[str, tuple[int, _facade().OutlineColor]] = {}
        notes_by_id = {
            (note.note_id or "").strip(): note for note in resolved_notes
        }
        for target in resolved_targets or ():
            note_id = (target.note_id or "").strip()
            if not note_id or note_id not in phases:
                continue
            if not target.platform_window_id:
                continue
            note = notes_by_id.get(note_id)
            project_color = note.project_color if note is not None else None
            color = _facade().resolve_outline_color(project_color, phases.get(note_id))
            frame_desired[note_id] = (int(target.platform_window_id), color)
        try:
            previous_frames = getattr(self, "_frame_fingerprint", None)
            fingerprint = tuple(
                sorted(
                    (note_id, x11, color.fingerprint())
                    for note_id, (x11, color) in frame_desired.items()
                )
            )
            self._frames.sync_desired(frame_desired)
            if fingerprint != previous_frames:
                self._frame_fingerprint = fingerprint
                _facade()._log(
                    self._logger,
                    "info",
                    "kitty_outline.py:frames_synced",
                    count=len(frame_desired),
                    note_ids=sorted(frame_desired),
                    thickness=_facade().OUTLINE_THICKNESS,
                    opacity=_facade().OUTLINE_OPACITY,
                    platform_window_ids=[
                        frame_desired[n][0] for n in sorted(frame_desired)
                    ],
                )
        except Exception as error:  # pragma: no cover - defensive boundary
            _facade()._log(
                self._logger,
                "warn",
                "kitty_outline.py:frames_sync_failed",
                error=str(error),
            )

        # Secondary: kitty border colors only when real per-process listen
        # targets exist (never spam the shared dead default socket).
        self._applied = _facade().sync_kitty_outlines(
            notes=resolved_notes,
            phases=phases,
            applied=self._applied,
            targets=resolved_targets if resolved_targets is not None else None,
            run=self._run,
            which=self._which,
            listen_on=self._listen_on,
            logger=self._logger,
        )
        return self.applied

