"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): CloneMenuRow.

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

from .repo_clone_menu_RemoteRepoInfo import RemoteRepoInfo


@dataclass(frozen=True)
class CloneMenuRow:
    """One clone-menu row: remote metadata merged with local and link status.

    Attributes:
        repo: Remote repository info.
        local_path: Absolute checkout path under the projects root, or ``None``
            when no matching folder exists.
        local_relative: Path relative to the projects root, or ``None``.
        linked_project_ids: Project ids whose ``path`` resolves to this checkout.
        linked_project_names: Display names parallel to ``linked_project_ids``.
        activity_age_seconds: Seconds since last remote activity (any branch).
        primary_age_seconds: Seconds since last change on the primary branch.
    """

    repo: RemoteRepoInfo
    local_path: str | None
    local_relative: str | None
    linked_project_ids: tuple[str, ...]
    linked_project_names: tuple[str, ...]
    activity_age_seconds: float | None
    primary_age_seconds: float | None

    @property
    def is_local(self) -> bool:
        """True when a checkout already exists under the projects folder."""
        return self.local_path is not None

    @property
    def is_linked(self) -> bool:
        """True when at least one project tag points at this checkout."""
        return bool(self.linked_project_ids)

