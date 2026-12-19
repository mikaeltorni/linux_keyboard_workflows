"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): UnpushedPushPlan.

The facade project_unpushed.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Literal, Sequence
from ..debug_logger import DebugLogger
from ..overlay.notes_display import format_visibility_indicator

import importlib as _importlib


def _facade():
    """Return the facade module notes.project_unpushed (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.project_unpushed module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'project_unpushed')

from .project_unpushed_UnpushedPushCandidate import UnpushedPushCandidate
from .project_unpushed_constants import PushGate


@dataclass(frozen=True)
class UnpushedPushPlan:
    """Decision for the unpushed-push hotkey over a set of project repos.

    Attributes:
        gate: ``nothing`` when no positive-ahead repos; ``private_direct`` when
            every candidate is verified private; ``public_preview`` when any
            candidate is public or unknown (fail-closed).
        candidates: Ordered push candidates (only positive ahead counts).
    """

    gate: PushGate
    candidates: tuple[UnpushedPushCandidate, ...]

