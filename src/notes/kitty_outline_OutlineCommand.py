"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/kitty_outline.py (SRP split): OutlineCommand.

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


@dataclass(frozen=True)
class OutlineCommand:
    """One injectable kitty remote-control argv list.

    Attributes:
        argv: Full command including ``kitty`` binary path or name.
        action: ``apply_colors`` / ``apply_margin`` / ``clear_colors`` /
            ``clear_margin``.
        changes_geometry: Always False for this feature.
    """

    argv: list[str]
    action: str
    changes_geometry: bool = False

