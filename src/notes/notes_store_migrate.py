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


def _impl_NotesStore__migrate_v1(self, document: dict[str, Any]):
    """Convert version-1 string arrays to structured note objects."""
    current = document.get("current_notes")
    used = document.get("used_notes")
    if not isinstance(current, list) or not all(isinstance(value, str) for value in current):
        raise ValueError("notes JSON field 'current_notes' must be a list of strings")
    if not isinstance(used, list) or not all(isinstance(value, str) for value in used):
        raise ValueError("notes JSON field 'used_notes' must be a list of strings")
    return self._document_from_texts(current, used)


def _impl_NotesStore__migrate_v2(document: dict[str, Any]):
    """Add the version-3 ``priority`` field (unset) to version-2 note objects."""
    migrated: dict[str, _facade().Any] = {"version": _facade().V3_SCHEMA_VERSION}
    for name in ("current_notes", "used_notes"):
        values = document.get(name)
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = [{**value, "priority": value.get("priority")} for value in values]
    return migrated


def _impl_NotesStore__migrate_v3(document: dict[str, Any]):
    """Add the version-4 ``projects`` section and per-note ``project`` field."""
    migrated: dict[str, _facade().Any] = {"version": _facade().V4_SCHEMA_VERSION}
    for name in ("current_notes", "used_notes"):
        values = document.get(name)
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = [{**value, "project": value.get("project")} for value in values]
    projects = document.get("projects", [])
    if not isinstance(projects, list):
        raise ValueError("notes JSON field 'projects' must be a list")
    migrated["projects"] = projects
    return migrated


def _impl_NotesStore__migrate_v4(document: dict[str, Any]):
    """Add the version-5 ``done_notes`` collection (empty) to version-4 documents."""
    for name in ("current_notes", "used_notes"):
        values = document.get(name)
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
    done = document.get("done_notes", [])
    if not isinstance(done, list):
        raise ValueError("notes JSON field 'done_notes' must be a list")
    return {**document, "version": _facade().V5_SCHEMA_VERSION, "done_notes": done}


def _impl_NotesStore__migrate_v5(document: dict[str, Any]):
    """Add the version-6 ``daily``/``daily_done_at`` fields to every note."""
    migrated: dict[str, _facade().Any] = {
        "version": _facade().V6_SCHEMA_VERSION,
        "projects": document.get("projects", []),
    }
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = [
            {
                **value,
                "daily": bool(value.get("daily", False)),
                "daily_done_at": value.get("daily_done_at"),
            }
            for value in values
        ]
    return migrated


def _impl_NotesStore__migrate_v6(document: dict[str, Any]):
    """Add the version-7 ``tags`` section and per-note ``tags`` list."""
    migrated: dict[str, _facade().Any] = {
        "version": _facade().V7_SCHEMA_VERSION,
        "projects": document.get("projects", []),
        "tags": document.get("tags", []),
    }
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = [
            {
                **value,
                "tags": list(value.get("tags", [])) if isinstance(value.get("tags"), list) else [],
            }
            for value in values
        ]
    return migrated


def _impl_NotesStore__migrate_v7(document: dict[str, Any]):
    """Add the version-8 per-note ``event_date`` field (unset) to every note."""
    migrated: dict[str, _facade().Any] = {
        "version": _facade().V8_SCHEMA_VERSION,
        "projects": document.get("projects", []),
        "tags": document.get("tags", []),
    }
    for name in ("current_notes", "used_notes", "done_notes"):
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = [
            {**value, "event_date": value.get("event_date")} for value in values
        ]
    return migrated


def _impl_NotesStore__migrate_v8(document: dict[str, Any]):
    """Add the version-9 ``in_progress_notes`` collection (empty) to version-8 documents."""
    for name in ("current_notes", "used_notes", "done_notes"):
        values = document.get(name)
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
    in_progress = document.get("in_progress_notes", [])
    if not isinstance(in_progress, list):
        raise ValueError("notes JSON field 'in_progress_notes' must be a list")
    return {
        **document,
        "version": _facade().V9_SCHEMA_VERSION,
        "in_progress_notes": in_progress,
    }


def _impl_NotesStore__migrate_v10(document: dict[str, Any]):
    """Add the version-11 ``groups`` section (empty) to version-10 documents."""
    groups = document.get("groups", [])
    if not isinstance(groups, list):
        raise ValueError("notes JSON field 'groups' must be a list")
    return {**document, "version": _facade().V11_SCHEMA_VERSION, "groups": groups}


def _impl_NotesStore__migrate_v11(document: dict[str, Any]):
    """Add the version-12 per-note agent config fields (unset) to every note."""
    migrated: dict[str, _facade().Any] = {
        "version": _facade().V12_SCHEMA_VERSION,
        "projects": document.get("projects", []),
        "tags": document.get("tags", []),
        "groups": document.get("groups", []),
    }
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = [
            {
                **value,
                "agent_harness": value.get("agent_harness"),
                "agent_model": value.get("agent_model"),
                "agent_effort": value.get("agent_effort"),
            }
            for value in values
        ]
    return migrated


def _impl_NotesStore__migrate_v12(document: dict[str, Any]):
    """Add the version-13 ``blocked_notes`` collection (empty) to version-12 docs.

    Tasks that cannot be started yet live in ``blocked_notes``, a sibling of
    ``in_progress_notes`` in the same JSON document. Documents written before
    this version omit the collection, so it is defaulted to an empty list.
    """
    migrated: dict[str, _facade().Any] = {
        "version": _facade().V13_SCHEMA_VERSION,
        "projects": document.get("projects", []),
        "tags": document.get("tags", []),
        "groups": document.get("groups", []),
    }
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = values
    return migrated


def _impl_NotesStore__migrate_v13(document: dict[str, Any]):
    """Add the version-14 per-project ``hidden`` flag (default False).

    Version 13 projects carry no ``hidden`` key; hidden is optional and
    defaults to ``False`` at load (see :func:`_project_from_value`), so the
    project list passes through unchanged and only the schema version is
    bumped. The validator now permits the ``hidden`` key on each project.
    """
    return {**document, "version": _facade().V14_SCHEMA_VERSION}


def _impl_NotesStore__migrate_v14(document: dict[str, Any]):
    """Add the version-15 ``browse_filters`` section with empty defaults."""
    return {
        **document,
        "version": _facade().V15_SCHEMA_VERSION,
        "browse_filters": _facade().BrowseFilterState.empty_dict(),
    }


def _impl_NotesStore__migrate_v15(document: dict[str, Any]):
    """Add the version-16 per-note ``blocked_on`` chain link (``None``)."""
    migrated: dict[str, _facade().Any] = {**document, "version": _facade().V16_SCHEMA_VERSION}
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = [
            {**value, "blocked_on": value.get("blocked_on")} for value in values
        ]
    return migrated


def _impl_NotesStore__migrate_v16(document: dict[str, Any]):
    """Add the reusable agent-preset catalog without changing notes."""
    presets = document.get("agent_presets", [])
    if not isinstance(presets, list):
        raise ValueError("notes JSON field 'agent_presets' must be a list")
    return {**document, "version": _facade().V17_SCHEMA_VERSION, "agent_presets": presets}


def _impl_NotesStore__migrate_v17(document: dict[str, Any]):
    """Add frozen relative-schedule fields without starting old notes."""
    migrated = {**document, "version": _facade().V18_SCHEMA_VERSION}
    for name in _facade().COLLECTIONS:
        if name == "scheduled_notes":
            continue  # Introduced in v19; absent from v17 documents.
        migrated[name] = [
            {**value, "schedule_duration": None, "schedule_started_at": None}
            for value in document.get(name, [])
        ]
    return migrated


def _impl_NotesStore__migrate_v18(document: dict[str, Any]):
    """Add the version-19 ``scheduled_notes`` collection (empty) to version-18 docs.

    Scheduled tasks (todo notes carrying a running relative-schedule timer)
    live in ``scheduled_notes``, a sibling of ``in_progress_notes`` rendered
    between the In Progress and Todo sections. Documents written before this
    version omit the collection, so it is defaulted to an empty list.
    """
    migrated = {**document, "version": _facade().V19_SCHEMA_VERSION}
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = values
    return migrated


def _impl_NotesStore__migrate_v19(document: dict[str, Any]):
    """Add empty private image attachment lists to every existing note."""
    migrated = {**document, "version": _facade().V20_SCHEMA_VERSION}
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = [{**value, "images": []} for value in values]
    return migrated


def _impl_NotesStore__migrate_v20(document: dict[str, Any]):
    """Add the version-21 per-workspace ``workspace_filters`` mapping.

    The mapping is keyed by the 1-based workspace number as a string (JSON
    objects only take string keys) and holds the project ids whose notes
    stay visible on that workspace. It starts empty: no workspace filters
    anything until the user saves a selection with Left Ctrl+W.
    """
    return {**document, "version": _facade().V21_SCHEMA_VERSION, "workspace_filters": {}}


def _impl_NotesStore__migrate_v21(document: dict[str, Any]):
    """Add the version-22 per-workspace ``workspace_placements`` mapping."""
    return {**document, "version": _facade().V22_SCHEMA_VERSION, "workspace_placements": {}}


def _impl_NotesStore__migrate_v22(document: dict[str, Any]):
    """Collapse the old four chronotype bands into the version-23 three.

    ``afternoon`` becomes ``midday`` and ``evening`` becomes ``night`` (see
    :data:`_V22_CHRONOTYPE_RENAMES`); every other field is carried through
    untouched, so a document whose notes never carried a chronotype is only
    re-stamped with the new version.

    Args:
        document: The version-22 document to upgrade.

    Returns:
        The same document at :data:`SCHEMA_VERSION` with renamed bands.
    """
    migrated: dict[str, _facade().Any] = {**document, "version": _facade().SCHEMA_VERSION}
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list):
            continue
        notes: list[_facade().Any] = []
        for value in values:
            if isinstance(value, dict) and value.get("chronotype") in (
                _facade()._V22_CHRONOTYPE_RENAMES
            ):
                value = {
                    **value,
                    "chronotype": _facade()._V22_CHRONOTYPE_RENAMES[value["chronotype"]],
                }
            notes.append(value)
        migrated[name] = notes
    return migrated


def _impl_NotesStore__migrate_v9(document: dict[str, Any]):
    """Add ``notify_before`` and strip deadlines from dated events (v10)."""
    migrated: dict[str, _facade().Any] = {
        "version": _facade().V10_SCHEMA_VERSION,
        "projects": document.get("projects", []),
        "tags": document.get("tags", []),
        "groups": [],
    }
    for name in _facade().COLLECTIONS:
        values = document.get(name, [])
        if not isinstance(values, list) or not all(
            isinstance(value, dict) for value in values
        ):
            raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        migrated[name] = []
        for value in values:
            note = {**value, "notify_before": value.get("notify_before")}
            if note.get("event_date") is not None:
                note["deadline"] = None
            migrated[name].append(note)
    return migrated


