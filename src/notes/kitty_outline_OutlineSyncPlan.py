"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): OutlineSyncPlan.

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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "kitty_outline")

from .kitty_outline_OutlineColor import OutlineColor


@dataclass(frozen=True)
class OutlineSyncPlan:
    """Diff between desired and currently applied outline fingerprints.

    Attributes:
        to_apply: note_id → color that must be (re)applied.
        to_clear: note_ids whose outline must be removed.
    """

    to_apply: dict[str, OutlineColor]
    to_clear: list[str]

