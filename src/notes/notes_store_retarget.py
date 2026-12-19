"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): retarget.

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
from .notes_store_ProjectEntry import ProjectEntry
from .notes_store_WorkspacePlacement import WorkspacePlacement


def _impl_NotesStore__scan_candidates(self, document: dict[str, Any], collections: Iterable[str] | None):
    """Return ``(collection, note)`` pairs to compare against for dedup.

    Args:
        document: The already-read shared document.
        collections: Collections to scan; ``None`` scans the active task
            lists (:data:`_ACTIVE_COLLECTIONS`), which is where redundant
            todo entries matter. Archived history (``used``/``done``) is
            excluded by default.

    Returns:
        Flattened ``(collection_name, NoteEntry)`` pairs.
    """
    scanned = tuple(collections) if collections is not None else tuple(_facade()._ACTIVE_COLLECTIONS)
    pairs: list[tuple[str, _facade().NoteEntry]] = []
    for name in scanned:
        if name not in _facade().COLLECTIONS:
            raise ValueError(f"unknown notes collection: {name}")
        for value in document.get(name, []):
            pairs.append((name, _facade()._note_entry_from_value(value)))
    return pairs


def _impl_NotesStore_set_project_by_id(self, note_id: str, project_id: str | None):
    """Replace only a note's project tag by stable id.

    Used by the brain dump flow: the dumped lines are stored immediately as
    untagged notes so no typed content can ever be lost, and the background
    Qwen Flash pass then tags each stored note by its stable id. Every other
    field (text, schedule, priority, tags, agent metadata) is preserved.

    Args:
        note_id: Stable note id in this store's collection.
        project_id: Stable project id to tag with, or ``None`` to clear the
            tag. Unknown ids are accepted here; callers validate against
            the projects list before calling.

    Returns:
        The updated note, the unchanged note when the tag already matches,
        or ``None`` when the note id is not in this collection.
    """
    normalized = (project_id or "").strip() or None
    with self._lock:
        document = self._read_document()
        target = next(
            (
                _facade()._note_entry_from_value(value)
                for value in document[self.collection]
                if value["id"] == note_id
            ),
            None,
        )
        if target is None:
            return None
        if target.project == normalized:
            return target
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "project": normalized})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_project_by_id",
        note_id=updated.id,
        collection=self.collection,
        project=normalized,
    )
    self._record_change("Tag note project")
    return updated


def _impl_NotesStore_set_watched_acc_session_by_id(self, note_id, session_id, tmux_name, name, key):
    """Bind a note to an ACC session while preserving other document fields.

    Parameters: self - notes store; note_id - stable note id; session_id - ACC registry id; tmux_name - live tmux identity; name - session display name; key - ACC snapshot identity.
    Returns: True when saved, or False when the note no longer exists.
    """
    print(f"self={object.__repr__(self)} note_id={note_id} session_id={session_id} tmux_name={tmux_name} name={name} key={key}")
    from .acc_session_binding import require_session_identity

    session_id, tmux_name, name, key = require_session_identity(session_id, tmux_name, name, key)
    with self._lock:
        document = self._read_document()
        target = next((_facade()._note_entry_from_value(value) for value in document[self.collection]
                       if value["id"] == note_id), None)
        if target is None:
            print(False)
            return False
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "watched_acc_session_id": session_id,
                               "watched_acc_tmux_name": tmux_name,
                               "watched_acc_session_name": name, "watched_acc_key": key})
        self._replace(document, updated)
        self._write_document(document)
    self._record_change("Bind note to ACC session")
    print(True)
    return True


def _impl_NotesStore_set_priority_at(self, sorted_index: int, priority: str | None):
    """Set or clear a selected note's high/medium/low priority.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        priority: One of :data:`PRIORITIES`, or ``None`` to clear.

    Returns:
        The updated note, or ``None`` when the index is out of range.

    Raises:
        ValueError: If ``priority`` is not a known priority name.
    """
    if priority is not None and priority not in _facade().PRIORITIES:
        raise ValueError(f"unknown note priority: {priority!r}")
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "priority": priority})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_priority_at",
        note_id=updated.id,
        priority=updated.priority,
    )
    self._record_change("Set note priority")
    return updated


def _impl_NotesStore_set_chronotype_at(self, sorted_index: int, chronotype: str | None):
    """Set or clear the part of the day a selected note's work suits.

    The chronotype is a preference, not a schedule: storing it never times,
    notifies, or moves the note. It only feeds the chronotype sort and
    filter, so a note can be re-banded freely at any point in its life.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        chronotype: One of :data:`CHRONOTYPES`, or ``None`` for "anytime".

    Returns:
        The updated note, or ``None`` when the index is out of range.

    Raises:
        ValueError: If ``chronotype`` is not a known band name.
    """
    if chronotype is not None and chronotype not in _facade().CHRONOTYPES:
        raise ValueError(f"unknown note chronotype: {chronotype!r}")
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "chronotype": chronotype})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_chronotype_at",
        note_id=updated.id,
        chronotype=updated.chronotype,
    )
    self._record_change("Set note chronotype")
    return updated


def _impl_NotesStore_set_dispatch_skills_at(self, sorted_index: int, skills: Iterable[str]):
    """Replace the dispatchable skills the note's agent launch should use.

    Called by the notes UI multi-select skill dispatch menu. The selection
    is normalized here — blank names dropped, duplicates collapsed, pick
    order preserved — so every caller stores the same shape. An empty
    selection clears the field. Like ``night_mode`` this is pure additive
    metadata: it never bumps the document schema version and other
    worktrees preserve it (see AGENTS.md "Shared Notes Store
    Compatibility").

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        skills: Skill folder names in pick order.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    ordered = _facade()._normalize_dispatch_skills(skills)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "dispatch_skills": ordered,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_dispatch_skills_at",
        note_id=updated.id,
        dispatch_skills=ordered,
    )
    self._record_change("Set note dispatch skills")
    return updated


def _impl_NotesStore__sanitized_project_vibe(self, entry: ProjectEntry):
    """Drop vibe mode for a verified PUBLIC repo without the exact local consent.

    The raw document is never rewritten here: a legacy ``vibe`` value written
    by another checkout stays stored but reads back as off for public repos
    whose ``phraseautomation.autoPushPublic`` consent does not match the
    remote slug. The input thread uses the latest background result.

    Parameters: self - notes store instance; entry - project entry from the document.
    Returns: the entry, with vibe forced off when a public repo lacks consent.
    """
    print(f"self={object.__repr__(self)} entry={entry}")
    result = entry
    if entry.vibe and entry.path:
        from .vibe_auto_push import (
            cached_public_vibe_blocked, defer_public_vibe_checks, public_vibe_blocked,
        )

        check = cached_public_vibe_blocked if defer_public_vibe_checks.get() else public_vibe_blocked
        if check(entry.path):
            result = _facade().replace(entry, vibe=False)
    print(result)
    return result


def _impl_NotesStore_set_project_path(self, project_id: str, path: str | None):
    """Tag or untag a project with the git repository it belongs to.

    Args:
        project_id: Stable id of the project to update.
        path: Absolute repository path, or ``None`` to clear the tag.

    Returns:
        The updated project, or ``None`` for an unknown id.
    """
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            return None
        updated = _facade().ProjectEntry(
            id=project_id,
            name=existing["name"],
            color=tuple(existing["color"]),
            path=path,
            hidden=bool(existing.get("hidden", False)),
            workspace=_facade().normalize_workspace(existing.get("workspace")),
            vibe=bool(existing.get("vibe", False)),
            cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
            label=_facade().normalize_project_label(existing.get("label")),
        )
        document["projects"] = [
            (
                _facade()._merge_record(
                    value,
                    updated.as_dict(),
                    clear_missing=("path", "hidden", "workspace", "vibe", "cannot_one_agent"),
                )
                if value["id"] == project_id
                else value
            )
            for value in document["projects"]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_project_path", project_id=project_id, path=path
    )
    self._record_change("Tag project repository")
    return updated


def _impl_NotesStore_set_project_workspace(self, project_id: str, workspace: int | None):
    """Assign or clear a project workspace through shared ACC metadata.

    Parameters: self - notes store instance; project_id - stable project id; workspace - explicit desktop or None to inherit.
    Returns: the updated project or None for an unknown id.
    """
    print(f"self={object.__repr__(self)} project_id={project_id} workspace={workspace}")
    from .acc_projects import save_workspace

    resolved = _facade().normalize_workspace(workspace)
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            print(None)
            return None
        updated = _facade().ProjectEntry(
            id=project_id,
            name=existing["name"],
            color=tuple(existing["color"]),
            path=existing.get("path"),
            hidden=bool(existing.get("hidden", False)),
            workspace=resolved,
            vibe=bool(existing.get("vibe", False)),
            cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
            label=_facade().normalize_project_label(existing.get("label")),
        )
        document["projects"] = [
            (
                _facade()._merge_record(
                    value,
                    updated.as_dict(),
                    clear_missing=("path", "hidden", "workspace", "vibe", "cannot_one_agent"),
                )
                if value["id"] == project_id
                else value
            )
            for value in document["projects"]
        ]
        if updated.path:
            save_workspace(updated.path, resolved)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:set_project_workspace",
        project_id=project_id,
        workspace=resolved,
    )
    self._record_change("Set project workspace")
    print(updated)
    return updated


def _impl_NotesStore_set_workspace_monitor(self, workspace: int, monitor: int | None):
    """Assign or clear the monitor for one 1-based workspace."""
    resolved_monitor = _facade().normalize_monitor(monitor)
    current = self.read_workspace_placement(workspace)
    return self._write_workspace_placement_entry(
        workspace,
        _facade().WorkspacePlacement(monitor=resolved_monitor, tile=current.tile),
    )


def _impl_NotesStore_set_workspace_tile(self, workspace: int, tile: str | None):
    """Assign or clear the half-screen tile mode for one workspace."""
    resolved_tile = _facade().normalize_tile_mode(tile)
    current = self.read_workspace_placement(workspace)
    return self._write_workspace_placement_entry(
        workspace,
        _facade().WorkspacePlacement(monitor=current.monitor, tile=resolved_tile),
    )


def _impl_NotesStore_retarget_transferred_agent_by_id(self, note_id: str, *, harness: str, model: str | None=None, effort: str | None=None, codex_instance: int | None=None, worktree: str | None=None):
    """Atomically mark a transfer and assign the note to its receiver.

    The ACC transfer bridge uses one locked document write so the note can
    never expose a receiver harness paired with the source model/worktree.
    Unknown fields from newer checkouts are retained through
    :func:`_merge_record`.

    Args:
        note_id: Stable in-progress note id.
        harness: Non-empty receiving launcher id.
        model: Receiving model override, or empty/``None`` to clear it.
        effort: Receiving effort override, or empty/``None`` to clear it.
        codex_instance: Positive CX instance for ``ca``, or ``None``.
        worktree: Receiving worktree path, or empty/``None`` to clear it.

    Returns:
        The updated note, or ``None`` when the id is unknown.

    Raises:
        ValueError: If receiver metadata is invalid.
    """
    wanted = str(note_id or "").strip()
    receiver_harness = str(harness or "").strip()
    receiver_model = str(model or "").strip() or None
    receiver_effort = str(effort or "").strip().lower() or None
    receiver_worktree = str(worktree or "").strip() or None
    if not wanted or not receiver_harness:
        raise ValueError("transfer receiver note id and harness are required")
    if codex_instance is not None and (
        not isinstance(codex_instance, int)
        or isinstance(codex_instance, bool)
        or codex_instance < 1
    ):
        raise ValueError("Codex instance id must be a positive integer or None")
    _facade()._validate_metadata(
        notify=True,
        priority=None,
        agent_harness=receiver_harness,
        agent_model=receiver_model,
        agent_effort=receiver_effort,
    )
    receiver_instance = codex_instance if receiver_harness == "ca" else None
    with self._lock:
        document = self._read_document()
        for index, value in enumerate(document.get(self.collection, [])):
            if not isinstance(value, dict) or str(value.get("id") or "") != wanted:
                continue
            target = _facade()._note_entry_from_value(value)
            updated = _facade().NoteEntry(
                **{
                    **_facade().asdict(target),
                    "agent_transferred": True,
                    "system_tags": _facade()._transfer_system_tags(
                        target.system_tags, True
                    ),
                    "agent_harness": receiver_harness,
                    "agent_model": receiver_model,
                    "agent_effort": receiver_effort,
                    "agent_codex_instance": receiver_instance,
                    "agent_worktree": receiver_worktree,
                }
            )
            document[self.collection][index] = _facade()._merge_record(
                value, _facade().asdict(updated)
            )
            self._write_document(document)
            self.logger.info(
                "notes_store.py:retarget_transferred_agent_by_id",
                note_id=updated.id,
                harness=receiver_harness,
                model=receiver_model,
                effort=receiver_effort,
                codex_instance=receiver_instance,
                worktree=receiver_worktree,
            )
            self._record_change("Retarget transferred note")
            return updated
    return None


