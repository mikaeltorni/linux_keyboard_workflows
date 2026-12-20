"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): KittyOutlineTarget.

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


@dataclass(frozen=True)
class KittyOutlineTarget:
    """One remote-control destination for a note-linked Kitty window.

    Attributes:
        note_id: In-progress note id this target belongs to.
        listen_on: Kitty ``--to`` address (per-process abstract socket).
        window_id: Kitty window id for ``--match id:…`` (preferred).
        platform_window_id: X11 window id for the OS frame (GTK helper).
        kitty_pid: Outer Kitty process id (xdotool fallback).
    """

    note_id: str
    listen_on: str
    window_id: str
    platform_window_id: int = 0
    kitty_pid: int = 0

