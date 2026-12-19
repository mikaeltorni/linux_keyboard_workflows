"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): OutlineSpec.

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
from .kitty_outline_constants import OUTLINE_MARGIN, OUTLINE_OPACITY


@dataclass(frozen=True)
class OutlineSpec:
    """Description of an edge-outline apply or clear for one note/window.

    Attributes:
        note_id: In-progress note id used for kitty ``env:`` matching.
        color: Resolved outline color, or ``None`` when clearing.
        action: ``"apply"`` or ``"clear"``.
        opacity: Target opacity (informative; encoded into color CSS on apply).
        edge_only: Always True — outline is borders/margin only.
        changes_geometry: Always False — never resize/move the OS window.
        margin: Internal margin used so borders draw (apply only).
    """

    note_id: str
    color: OutlineColor | None
    action: str
    opacity: float = OUTLINE_OPACITY
    edge_only: bool = True
    changes_geometry: bool = False
    margin: int = OUTLINE_MARGIN

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly snapshot for tests and diagnostics."""
        payload: dict[str, _facade().Any] = {
            "note_id": self.note_id,
            "action": self.action,
            "opacity": self.opacity,
            "edge_only": self.edge_only,
            "changes_geometry": self.changes_geometry,
            "margin": self.margin,
        }
        if self.color is not None:
            payload["color"] = {
                "rgb": list(self.color.rgb),
                "hex_rgb": self.color.hex_rgb,
                "css_hex": self.color.css_hex,
                "source": self.color.source,
                "opacity": self.color.opacity,
            }
        return payload

