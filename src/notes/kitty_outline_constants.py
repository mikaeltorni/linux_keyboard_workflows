"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): constants.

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


# Outline opacity: semi-transparent but high enough to read on dark terminals.
# (Pure 0.5 of a dark project color is effectively invisible; ~0.78 stays
# translucent while remaining clearly present.)
OUTLINE_OPACITY = 0.78

# Minimum opacity the visibility contract accepts (unit tests lock this).
MIN_VISIBLE_OPACITY = 0.65

# Outside-edge strip thickness in pixels. Does not change Kitty OS geometry —
# strips are separate windows parented into the terminal's frame.
OUTLINE_THICKNESS = 4

# Small internal margin so kitty draws borders even for a single window.
# Does not change outer OS-window geometry.
OUTLINE_MARGIN = 2

# Fallback when a client does not expose KITTY_LISTEN_ON (rare). Never use this
# for live apply when no real per-process listen address was resolved — the
# shared socket is usually unbound and only produces connection-refused spam.
DEFAULT_KITTY_LISTEN_ON = "unix:@agent-command-center-kitty"

PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV = "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"

_PYTHON_CANDIDATES = (
    "/usr/bin/python3",
    "/usr/local/bin/python3",
    "python3",
)

_GEOMETRY_VERBS = frozenset(
    {
        "resize-os-window",
        "resize-window",
        "windowmove",
        "windowsize",
        "set_desktop_for_window",
        "move-window",
    }
)

# EWMH: window is sticky / on all virtual desktops.
ALL_DESKTOPS = 0xFFFFFFFF

# Floor for ``select`` when the poll interval has already elapsed: keep the
# loop responsive without spinning. Must stay well below outline_poll_seconds
# at 144 Hz (~6.9 ms) so it never becomes the effective poll rate.
OUTLINE_SELECT_MIN_TIMEOUT = 0.001

