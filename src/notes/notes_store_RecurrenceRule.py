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
from .. import native
from ..base_component import BaseComponent
from .backup import create_notes_backup
from .agent_title import is_agent_title
from .browse_filter import BrowseFilterState, FILTER_CATEGORIES, FILTER_NONE
from .acc_projects import ProjectDocument, attach_projects, persist_projects
from .document_lock import document_lock
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_store")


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
        """Return whether the native rule fires on one calendar day.

        Parameters: self - parsed recurrence rule; day - calendar day to test.
        Returns: True when the day is named; missing month days never roll forward.
        """
        print(f"self={object.__repr__(self)} day={day}", file=sys.stderr)
        ordinal = day.toordinal()
        days = native.call(
            "recurrence_days",
            rule=asdict(self),
            first=ordinal,
            last=ordinal,
            template=ordinal,
            start=None,
            end=None,
        )
        result = bool(days)
        print(result, file=sys.stderr)
        return result

    def canonical(self) -> str:
        """Return the native canonical storage form of this rule.

        Parameters: self - parsed recurrence rule.
        Returns: canonical text such as ``monthly:1,15``.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        result = native.call("recurrence_rule", rule=asdict(self))["canonical"]
        print(result, file=sys.stderr)
        return result

