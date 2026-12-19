"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): RecurrenceRule.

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
class RecurrenceRule:
    """One parsed recurrence rule: how often an event repeats and on which days.

    Attributes:
        kind: ``"weekly"``, ``"monthly"``, or ``"yearly"``.
        weekdays: ``datetime.weekday()`` indexes for a weekly rule, else empty.
        monthdays: Day-of-month numbers (1-31) for a monthly rule, else empty.
        yeardays: ``(month, day)`` pairs for a yearly rule, else empty.
    """

    kind: str
    weekdays: tuple[int, ...] = ()
    monthdays: tuple[int, ...] = ()
    yeardays: tuple[tuple[int, int], ...] = ()

    def matches(self, day: date) -> bool:
        """Return True when this rule fires on ``day``.

        Args:
            day: The calendar day to test.

        Returns:
            True when the day is named by the rule. Day numbers a month never
            reaches (31 in February) simply do not match, so a monthly rule
            skips that month instead of sliding to another day.
        """
        if self.kind == _facade()._RECURRENCE_MONTHLY_PREFIX:
            return day.day in self.monthdays
        if self.kind == _facade()._RECURRENCE_YEARLY_PREFIX:
            return (day.month, day.day) in self.yeardays
        return day.weekday() in self.weekdays

    def canonical(self) -> str:
        """Return the stored string form of this rule (e.g. ``"monthly:1,15"``)."""
        if self.kind == _facade()._RECURRENCE_MONTHLY_PREFIX:
            selection = ",".join(str(day) for day in self.monthdays)
        elif self.kind == _facade()._RECURRENCE_YEARLY_PREFIX:
            selection = ",".join(f"{month:02d}-{day:02d}" for month, day in self.yeardays)
        else:
            selection = ",".join(_facade().RECURRENCE_WEEKDAY_CODES[i] for i in self.weekdays)
        return f"{self.kind}:{selection}"

