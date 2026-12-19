"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): CloneFetchProgress.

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
class CloneFetchProgress:
    """Live progress snapshot for a remote-list fetch (UI progress bar).

    Attributes:
        phase: Short machine-readable stage (``start``, ``cache``, ``connect``,
            ``page``, ``cli``, ``merge``, ``done``, ``error``).
        message: Human-readable status line for the overlay.
        found: How many remotes have been collected so far.
        total: Known total when the API reports one, else ``0``.
        page: GraphQL page number (1-based) while paging, else ``0``.
        owner: Owner currently being listed (may be empty for multi-owner).
        percent: Clamped 0–100 estimate for :func:`format_progress_bar`.
        from_cache: True when this update reflects a disk-cache hit.
        cache_age_seconds: Age of the cache entry when ``from_cache``, else
            ``None``.
    """

    phase: str
    message: str
    found: int = 0
    total: int = 0
    page: int = 0
    owner: str = ""
    percent: int = 0
    from_cache: bool = False
    cache_age_seconds: float | None = None

