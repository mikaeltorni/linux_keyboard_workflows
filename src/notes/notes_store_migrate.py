"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): migrate.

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
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_store")

from .notes_store_AgentPreset import AgentPreset
from .notes_store_NoteEntry import NoteEntry


def _impl_NotesStore_move_agent_preset(self, preset_id: str, offset: int):
    """Shift a reusable agent preset up or down its quick-apply slot order.

    Args:
        preset_id: Stable id of the preset to move.
        offset: -1 to move toward slot 1, +1 toward the end; clamped.

    Returns:
        The complete preset catalog in its new persisted order.
    """
    moved_from: int | None = None
    moved_to: int | None = None
    with self._lock:
        document = self._read_document()
        presets = list(document["agent_presets"])
        index = next(
            (i for i, value in enumerate(presets) if value["id"] == preset_id),
            None,
        )
        if index is not None:
            target = min(max(index + offset, 0), len(presets) - 1)
            if target != index:
                value = presets.pop(index)
                presets.insert(target, value)
                document["agent_presets"] = presets
                self._write_document(document)
                moved_from = index + 1
                moved_to = target + 1
                self._record_change("Reorder agent presets")
        result = [
            _facade().AgentPreset(
                id=value["id"],
                harness=value["harness"],
                model=value.get("model"),
                effort=value.get("effort"),
            )
            for value in presets
        ]
    if moved_from is not None and moved_to is not None:
        self.logger.info(
            "notes_store.py:move_agent_preset",
            preset_id=preset_id,
            from_slot=moved_from,
            to_slot=moved_to,
        )
    return result


def _impl_NotesStore_move_at_to(self, sorted_index: int, target_collection: str, target_cap: int | None=None, *, clear_schedule: bool=False):
    """Atomically move a displayed entry into another notes collection.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        target_collection: Destination collection from :data:`COLLECTIONS`.
        target_cap: Optional oldest-entry retention cap applied to the
            target collection after the move.
        clear_schedule: Remove a consumed relative schedule while moving.

    Returns:
        The moved entry with all metadata intact, or ``None`` when the
        index is out of range. Moves out of the active list automatically
        switch the note's notification bell off so archived (used/done)
        notes never alarm; every other field is preserved verbatim.
    """
    if target_collection not in _facade().COLLECTIONS:
        raise ValueError(f"unknown notes collection: {target_collection}")
    if target_collection == self.collection:
        raise ValueError("source and target notes collections must differ")
    self.log_entry(
        "notes_store.py_move_at_to",
        source_collection=self.collection,
        target_collection=target_collection,
        index=sorted_index,
    )
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        moved = self._move_value_by_id(
            document,
            target.id,
            target_collection,
            target_cap=target_cap,
            clear_schedule=clear_schedule,
        )
        if moved is None:
            return None
        self._write_document(document)
    self._record_change("Move note between collections")
    # A note leaving the active list must cancel any pending deadline
    # notification, matching removal (e.g. marking a task done).
    if self.collection in _facade()._ACTIVE_COLLECTIONS:
        self._emit_notification_dismissed(moved.id)
    self.logger.info(
        "notes_store.py:move_at_to",
        note_id=moved.id,
        source_collection=self.collection,
        target_collection=target_collection,
    )
    return moved


def _impl_NotesStore_move_by_id(self, note_id: str, target_collection: str, target_cap: int | None=None, *, clear_schedule: bool=False):
    """Atomically move a note by stable id across collections.

    Args:
        note_id: Stable note id in this store's collection.
        target_collection: Destination collection from :data:`COLLECTIONS`.
        target_cap: Optional destination retention cap.
        clear_schedule: Remove a consumed relative schedule while moving.

    Returns:
        The moved entry, or ``None`` when the id is not present.
    """
    if target_collection not in _facade().COLLECTIONS:
        raise ValueError(f"unknown notes collection: {target_collection}")
    if target_collection == self.collection:
        raise ValueError("source and target notes collections must differ")
    self.log_entry(
        "notes_store.py_move_by_id",
        source_collection=self.collection,
        target_collection=target_collection,
        note_id=note_id,
    )
    with self._lock:
        document = self._read_document()
        moved = self._move_value_by_id(
            document,
            note_id,
            target_collection,
            target_cap=target_cap,
            clear_schedule=clear_schedule,
        )
        if moved is None:
            return None
        self._write_document(document)
    self._record_change("Move note between collections")
    if self.collection in _facade()._ACTIVE_COLLECTIONS:
        self._emit_notification_dismissed(moved.id)
    self.logger.info(
        "notes_store.py:move_by_id",
        note_id=moved.id,
        source_collection=self.collection,
        target_collection=target_collection,
    )
    return moved
