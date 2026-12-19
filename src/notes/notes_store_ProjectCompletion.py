"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): ProjectCompletion.

The facade notes_store.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields as dataclass_fields, replace
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from collections.abc import Iterable, Mapping
from typing import Any, Callable, Iterator
from ..base_component import BaseComponent
from .backup import create_notes_backup
from .agent_title import is_agent_title
from .browse_filter import BrowseFilterState, FILTER_CATEGORIES, FILTER_NONE
from .acc_projects import ProjectDocument, attach_projects, persist_projects
from .document_lock import document_lock
from .duplicate_detection import (
    DEFAULT_MIN_REPORT_SCORE as DUPLICATE_MIN_REPORT_SCORE,
    DEFAULT_RANK_LIMIT as DUPLICATE_RANK_LIMIT,
    DEFAULT_THRESHOLD as DUPLICATE_THRESHOLD,
    find_near_duplicates as _find_near_duplicates,
    rank_similar as _rank_similar,
    similarity as _text_similarity,
)
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

import importlib as _importlib


def _facade():
    """Return the facade module notes.notes_store (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.notes_store module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_store')


@dataclass(frozen=True)
class ProjectCompletion:
    """Aggregated done/total counts for one project across the notes stores.

    ``done`` is the number of tasks recorded in ``done_notes`` (marked done),
    and ``total`` is ``done`` plus the number of active tasks still pending
    (tagged notes in ``current_notes`` or ``in_progress_notes``), for every note
    tagged with the project. A note tagged with several projects counts once
    toward each project it is tagged with.
    """

    project_id: str
    name: str
    color: tuple[int, int, int]
    done: int
    total: int

    @property
    def remaining(self) -> int:
        """Return how many tagged tasks are not yet done."""
        return max(self.total - self.done, 0)

    @property
    def percent(self) -> int:
        """Return the completion percentage rounded to a whole number (0-100)."""
        if self.total == 0:
            return 0
        return round(100 * self.done / self.total)

