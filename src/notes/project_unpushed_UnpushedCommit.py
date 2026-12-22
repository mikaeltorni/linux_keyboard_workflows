"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): UnpushedCommit.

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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "project_unpushed")


@dataclass(frozen=True)
class UnpushedCommit:
    """One local commit not yet on the branch upstream.

    Attributes:
        sha: Short object name (e.g. first 7 hex chars from ``git log``).
        subject: First line of the commit message.
    """

    sha: str
    subject: str

