"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): OutlineColor.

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

from .kitty_outline_constants import OUTLINE_OPACITY


@dataclass(frozen=True)
class OutlineColor:
    """Resolved outline color for one In Progress Kitty window.

    Attributes:
        rgb: 0–255 RGB channels matching the notes identity color.
        opacity: Outline alpha in ``0..1`` (default ~0.5).
        source: ``"project"`` when a project square color was used, else
            ``"phase"`` for the agent-phase badge palette.
    """

    rgb: tuple[int, int, int]
    opacity: float = OUTLINE_OPACITY
    source: str = "phase"

    @property
    def hex_rgb(self) -> str:
        """Return the identity ``RRGGBB`` (no leading ``#``) before opacity blend."""
        r, g, b = self.rgb
        return f"{r:02x}{g:02x}{b:02x}"

    @property
    def css_hex(self) -> str:
        """Return kitty-safe ``#RRGGBB`` using the full identity color.

        Kitty border colors reject ``#RRGGBBAA``. True ~50% opacity is applied
        by the GTK edge-frame helper; the secondary kitty border uses the full
        identity RGB so it remains distinguishable when it is drawn.
        """
        r, g, b = self.rgb
        return f"#{r:02x}{g:02x}{b:02x}"

    def fingerprint(self) -> str:
        """Stable identity for sync diffing (source + RGB + opacity bucket)."""
        return f"{self.source}:{self.hex_rgb}:{self.opacity:.2f}:{self.css_hex}"

