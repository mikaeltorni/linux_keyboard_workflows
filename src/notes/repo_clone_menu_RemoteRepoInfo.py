"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): RemoteRepoInfo.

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
class RemoteRepoInfo:
    """One remote GitHub repository returned by the list API.

    Attributes:
        name: Short repository name (folder name under the projects root).
        full_name: ``owner/name`` slug.
        owner: Owning user or organisation login.
        is_private: Whether the remote is private.
        default_branch: Primary branch name (``main``, ``master``, …).
        pushed_at: Unix epoch of last push to any branch, or ``None``.
        primary_committed_at: Unix epoch of the default-branch tip commit, or
            ``None`` when the API did not supply one.
    """

    name: str
    full_name: str
    owner: str
    is_private: bool
    default_branch: str
    pushed_at: float | None
    primary_committed_at: float | None = None

