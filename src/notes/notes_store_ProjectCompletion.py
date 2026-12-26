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


def _completion_call(field, done, total):
    """Call one native completion property and translate Python overflow.

    Parameters: field - remaining or percent; done - done count; total - total count.
    Returns: the native result mapping.
    Raises: OverflowError when Python float conversion overflows; ValueError for invalid input.
    """
    print(f"field={field} done={done} total={total}", file=sys.stderr)
    try:
        result = native.call(
            "notes_completion", done=done, total=total, field=field
        )
    except ValueError as error:
        message = str(error)
        if message == "overflow:integer division result too large for a float":
            raise OverflowError(message.removeprefix("overflow:")) from error
        raise
    print(f"result={result}", file=sys.stderr)
    return result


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
        """Return the native nonnegative count of tagged tasks not yet done.

        Parameters: self - project completion counts.
        Returns: total minus done, clamped to zero.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        result = _completion_call("remaining", self.done, self.total)["remaining"]
        print(result, file=sys.stderr)
        return result

    @property
    def percent(self) -> int:
        """Return the native completion percentage with Python rounding.

        Parameters: self - project completion counts.
        Returns: whole percentage rounded ties to even, or zero for no tasks.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        result = _completion_call("percent", self.done, self.total)["percent"]
        print(result, file=sys.stderr)
        return result

