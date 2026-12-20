"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): GitCloneProgress.

The facade repo_clone_menu.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence
from ..command_usage_store import format_relative_age
from ..debug_logger import DebugLogger
from ..overlay.notes_display import format_commit_age_suffix, format_progress_bar
from .dupecheck_settings import config_dir
from .project_unpushed import parse_github_slug

import importlib as _importlib


def _facade():
    """Return the facade module notes.repo_clone_menu (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.repo_clone_menu module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'repo_clone_menu')


@dataclass(frozen=True)
class GitCloneProgress:
    """One git-style clone progress sample (Receiving objects / Resolving deltas).

    Attributes:
        percent: 0–100 stage percent when git reports one, else ``-1``.
        stage: Human stage name (``Receiving objects``, ``Resolving deltas``, …).
        detail: Remainder of the line (counts, sizes, rates).
        raw_line: Full stripped progress line from git stderr.
    """

    percent: int
    stage: str
    detail: str
    raw_line: str

