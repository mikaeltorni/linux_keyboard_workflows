"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): constants.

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

from .notes_store_NoteEntry import NoteEntry


SCHEMA_VERSION = 23

V22_SCHEMA_VERSION = 22

V21_SCHEMA_VERSION = 21

V20_SCHEMA_VERSION = 20

V19_SCHEMA_VERSION = 19

V18_SCHEMA_VERSION = 18

V17_SCHEMA_VERSION = 17

V16_SCHEMA_VERSION = 16

V15_SCHEMA_VERSION = 15

V14_SCHEMA_VERSION = 14

V13_SCHEMA_VERSION = 13

V10_SCHEMA_VERSION = 10

V11_SCHEMA_VERSION = 11

V12_SCHEMA_VERSION = 12

V9_SCHEMA_VERSION = 9

V8_SCHEMA_VERSION = 8

V7_SCHEMA_VERSION = 7

V6_SCHEMA_VERSION = 6

V5_SCHEMA_VERSION = 5

V4_SCHEMA_VERSION = 4

V3_SCHEMA_VERSION = 3

V2_SCHEMA_VERSION = 2

LEGACY_SCHEMA_VERSION = 1

# Local wall-clock hour at which done daily tasks reset back to undone.
DAILY_RESET_HOUR = 6

# Projects are quick-assigned with digits 1-9 and 0 (= tenth) on the current
# slot page. The selector shows overflow projects in the same list, so the
# registry cap bounds the project catalog without hiding selectable entries.
MAX_PROJECTS = 50

# Tags mirror projects: ten quick-assign slots per page, Alt+←/→ cycles the
# pages, so allow the same three-page ceiling.
MAX_TAGS = 30

# Internal provenance tag applied only by successful agent-transfer paths.
# It is stored separately from user tag ids and its name is reserved from the
# editable tag catalog, so users cannot forge or remove transfer provenance.
TRANSFER_NOTE_SYSTEM_TAG = "context-transfer"

RESERVED_SYSTEM_TAGS = frozenset({TRANSFER_NOTE_SYSTEM_TAG})

# Ordered highest urgency first; also the display order among undated notes.
PRIORITIES = ("high", "medium", "low")

# Chronotype bands: when in the day a task suits the user's energy level. Listed
# in the order a day runs through them, which is also the order the chronotype
# sort walks forward from the band that is current right now.
CHRONOTYPES = ("morning", "midday", "night")

# First local hour of each band. The last band wraps past midnight, so a band
# owns every hour from its own start up to (but excluding) the next band's.
# Deliberately fixed rather than user-configurable: the bands are coarse enough
# that "morning" means the same thing to every user, and a configurable schedule
# would have to be persisted in the shared document for no real gain.
_CHRONOTYPE_START_HOURS = {
    "morning": 5,
    "midday": 12,
    "night": 19,
}

# Band renames applied by the version-23 migration. The model used to carry four
# bands; ``midday`` absorbed ``afternoon`` and ``night`` absorbed ``evening`` so
# the set matches the three-way morning / in-between / night split the row
# badges draw. Kept as data so the migration and its test read the same mapping.
_V22_CHRONOTYPE_RENAMES = {"afternoon": "midday", "evening": "night"}

# Reasoning-effort levels accepted for a note's per-note agent configuration.
_AGENT_EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max", "ultra")

_PRIORITY_RANK = {name: index for index, name in enumerate(PRIORITIES)}

COLLECTIONS = (
    "current_notes",
    "in_progress_notes",
    "scheduled_notes",
    "blocked_notes",
    "used_notes",
    "done_notes",
)

# Active task lists used by browse sorting and collection-move semantics.
_ACTIVE_COLLECTIONS = frozenset(
    {"current_notes", "in_progress_notes", "scheduled_notes", "blocked_notes"}
)

# Deadline alerts intentionally cover only actionable todo and blocked tasks.
# In-progress and counting-down scheduled tasks are visible in the browse UI,
# but their state should not produce a deadline overlay.
NOTIFICATION_COLLECTIONS = ("current_notes", "blocked_notes")

_UNSET = object()

# Parsed notes documents keyed by resolved path. Catalog, section, timeline,
# and daily readers on every collection store share one snapshot so a single
# browse open does not re-read and re-validate the file once per query.
# Entries are invalidated by mtime+size so a later open still sees edits from
# concurrent checkouts that wrote the file behind this process.
_DOCUMENT_CACHE_GUARD = threading.Lock()

_DOCUMENT_CACHE: dict[str, tuple[int, int, dict[str, Any]]] = {}

# Weekday codes stored inside a recurrence rule, ordered so that each index
# matches ``datetime.weekday()`` (Monday ``0`` … Sunday ``6``). The stored form
# is a stable ISO-style abbreviation rather than a locale name so the shared
# notes document stays readable from any locale.
RECURRENCE_WEEKDAY_CODES: tuple[str, ...] = (
    "MO",
    "TU",
    "WE",
    "TH",
    "FR",
    "SA",
    "SU",
)

# Display labels for the same weekdays, used by :func:`recurrence_label`.
RECURRENCE_WEEKDAY_LABELS: tuple[str, ...] = (
    "Mon",
    "Tue",
    "Wed",
    "Thu",
    "Fri",
    "Sat",
    "Sun",
)

# The recurrence frequencies this revision understands. The stored rule is
# ``<frequency>:<selection>``: ``weekly:MO,WE`` names weekdays,
# ``monthly:1,15`` names days of the month, and ``yearly:03-15`` names
# ``MM-DD`` pairs. Unknown frequencies are ignored rather than rewritten so a
# rule authored by a newer checkout survives untouched (see AGENTS.md).
_RECURRENCE_WEEKLY_PREFIX = "weekly"

_RECURRENCE_MONTHLY_PREFIX = "monthly"

_RECURRENCE_YEARLY_PREFIX = "yearly"

_NOTE_ENTRY_FIELDS = frozenset(item.name for item in dataclass_fields(NoteEntry))

# Upper bound on a project's external label so a stray long string cannot push
# the color square off the projects submenu. Short badges (e.g. "ACC") are the
# intended use; longer text is truncated rather than rejected.
_MAX_PROJECT_LABEL_CHARS = 12

