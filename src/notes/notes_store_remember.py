"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): remember.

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

from .notes_store_NoteDuplicate import NoteDuplicate
from .notes_store_NoteEntry import NoteEntry
from .notes_store_ProjectEntry import ProjectEntry


def _impl_NotesStore_remove_agent_preset(self, preset_id: str):
    """Delete a reusable preset without changing any existing notes."""
    with self._lock:
        document = self._read_document()
        presets = [value for value in document["agent_presets"] if value["id"] != preset_id]
        if len(presets) == len(document["agent_presets"]):
            return False
        document["agent_presets"] = presets
        self._write_document(document)
    self.logger.info("notes_store.py:remove_agent_preset", preset_id=preset_id)
    self._record_change("Remove agent preset")
    return True


def _impl_NotesStore__report_similar_notes(self, document: dict[str, Any], text: str, threshold: float, *, limit: int=DUPLICATE_RANK_LIMIT, min_score: float=DUPLICATE_MIN_REPORT_SCORE):
    """Rank the active notes closest to ``text`` and log them with scores.

    This advisory check ranks the previously committed Notes snapshot after
    the write releases its lock. It adds no extra document read. Matches at
    or above ``threshold`` are additionally logged as a
    near-duplicate warning; everything else is logged at info level as a
    ranked "closest matches" list so the caller can show the user how close
    the new note came to an existing one.

    Args:
        document: The pre-add snapshot, captured while holding the lock.
        text: The normalized text about to be stored.
        threshold: Similarity at or above which a match counts as a
            near-duplicate (drives the warning log level).
        limit: Maximum number of closest matches to report.
        min_score: Lowest similarity still worth reporting.

    Returns:
        The closest :class:`NoteDuplicate` results, most similar first
        (empty when the store holds nothing comparable).
    """
    if not text:
        return []
    pairs = self._scan_candidates(document, None)
    results = _facade()._ranked_duplicates(text, pairs, limit=limit, min_score=min_score)
    if not results:
        self.logger.file_log(
            "info",
            "notes_store.py:similarity_on_add",
            collection=self.collection,
            text=text,
            match_count=0,
        )
        return []
    # One compact "score | collection | text" row per closest match so the
    # log carries the same list the user is shown.
    ranked = [
        {
            "score": round(result.score, 3),
            "collection": result.collection,
            "text": result.note.text,
        }
        for result in results
    ]
    near_duplicates = [row for row, result in zip(ranked, results) if result.score >= threshold]
    if near_duplicates:
        # File-only even at warn level: this check now runs on every write,
        # and printing to stdout would corrupt the machine-readable JSON
        # that ``pa`` subcommands emit there. Callers surface the list.
        self.logger.file_log(
            "warn",
            "notes_store.py:duplicate_on_add",
            collection=self.collection,
            text=text,
            threshold=round(threshold, 3),
            match_count=len(near_duplicates),
            top_score=ranked[0]["score"],
            duplicate_of=results[0].note.text,
            matches=ranked,
        )
    else:
        self.logger.file_log(
            "info",
            "notes_store.py:similarity_on_add",
            collection=self.collection,
            text=text,
            threshold=round(threshold, 3),
            match_count=len(ranked),
            top_score=ranked[0]["score"],
            matches=ranked,
        )
    return results


def _impl_NotesStore_remove_at(self, sorted_index: int):
    """Remove and return an entry by its index in the display-sorted view."""
    self.log_entry(
        "notes_store.py_remove_at", collection=self.collection, index=sorted_index
    )
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        document[self.collection] = [
            value for value in document[self.collection] if value["id"] != target.id
        ]
        # A deleted parent must never leave its dependents stranded.
        _facade()._release_chained_children(document, target.id)
        self._write_document(document)
    self._record_change("Remove note")
    self._emit_notification_dismissed(target.id)
    return target.text


def _impl_NotesStore_replace_with_children_by_id(self, parent: NoteEntry, child_texts: Iterable[str], *, backup: Callable[[Path], Path] | None=None):
    """Atomically replace one todo note with inheriting child tasks.

    Every child copies the current raw parent record, including unknown
    fields from newer checkouts. Only identity and lifecycle timestamps are
    renewed. The expected ``parent`` must still match all owned fields;
    otherwise no backup or write occurs. A backup is required before the
    single document write, which also removes the parent and releases its
    chained dependents using the normal deletion rule.

    Args:
        parent: Note as selected before model generation.
        child_texts: Two to twenty validated child task texts.
        backup: Timestamped backup function; injectable for temp-path tests.

    Returns:
        New entries, or ``None`` if the parent changed or disappeared.
    """
    if self.collection != "current_notes":
        raise ValueError("task splitting requires a todo store")
    texts = tuple(self._normalize(text) for text in child_texts)
    if (
        not 2 <= len(texts) <= 20
        or any(not text or len(text) > 1200 for text in texts)
        or len({text.casefold() for text in texts}) != len(texts)
        or parent.text.strip().casefold() in {text.casefold() for text in texts}
    ):
        raise ValueError("task split requires distinct child tasks")
    self.logger.info(
        "notes_store.py:task_split_accept_started",
        parent_id=parent.id,
        child_count=len(texts),
    )
    with self.mutation_transaction():
        document = self._read_document()
        notes = document[self.collection]
        position = next(
            (index for index, value in enumerate(notes) if value["id"] == parent.id),
            None,
        )
        if position is None or _facade()._note_entry_from_value(notes[position]) != parent:
            self.logger.warn(
                "notes_store.py:task_split_parent_changed", parent_id=parent.id
            )
            return None
        if self.max_entries is not None and len(notes) - 1 + len(texts) > self.max_entries:
            raise ValueError("task split exceeds the todo collection limit")
        raw_parent = notes[position]
        instant = _facade().datetime.now(_facade().timezone.utc)
        children: list[dict[str, _facade().Any]] = []
        for index, text in enumerate(texts):
            child = _facade().copy.deepcopy(raw_parent)
            # Active lists sort newest first. Give each later proposal a
            # slightly older stamp so the model's task order is preserved.
            created_at = (instant - _facade().timedelta(microseconds=index)).isoformat(
                timespec="microseconds"
            )
            child.update(
                id=str(_facade().uuid.uuid4()),
                text=text,
                created_at=created_at,
                edited_at=None,
                original_text=None,
                notified_at=None,
                daily_done_at=None,
                agent_task=None,
                schedule_started_at=(created_at if child.get("schedule_duration") else None),
            )
            children.append(child)
        notes[position:position + 1] = children
        _facade()._release_chained_children(document, parent.id)
        backup_path = (backup or _facade().create_notes_backup)(self.path)
        self.logger.info(
            "notes_store.py:task_split_backup_created",
            parent_id=parent.id,
            path=str(backup_path),
        )
        self._write_document(document)
        self._record_change("Split task into child tasks")
    self._emit_notification_dismissed(parent.id)
    self.logger.info(
        "notes_store.py:task_split_applied", parent_id=parent.id,
        child_ids=[child["id"] for child in children],
    )
    return tuple(_facade()._note_entry_from_value(child) for child in children)


def _impl_NotesStore_restore_original_by_id(self, note_id: str):
    """Put back the pre-rewrite text a note kept in ``original_text``.

    The saved form is consumed: after a restore the note holds no undo copy,
    so a later rewrite is free to capture a fresh one. Every other field —
    schedule, project, tags, images, agent metadata — is preserved.

    Args:
        note_id: Stable note id in this store's collection.

    Returns:
        The restored note, or ``None`` when the id is missing or the note
        never recorded an original form.
    """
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
        if target is None or target.original_text is None:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "text": target.original_text,
                "original_text": None,
                "edited_at": _facade()._edit_stamp(target, target.original_text),
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:restore_original_by_id",
        note_id=updated.id,
        collection=self.collection,
    )
    self._record_change("Restore note original text")
    return updated


def _impl_NotesStore_remove_image_by_id(self, note_id: str, image_name: str):
    """Detach one private image filename from a note by stable id."""
    if not _facade()._valid_image_name(image_name):
        return None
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
        if target is None or image_name not in target.images:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "images": [value for value in target.images if value != image_name],
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info("notes_store.py:image_removed", note_id=note_id, image=image_name)
    self._record_change("Remove note image")
    return updated


def _impl_NotesStore_rename_project(self, project_id: str, name: str):
    """Rename one project while preserving its stable identity and metadata.

    Notes, groups, filters, and agent defaults refer to projects by stable
    id, so this operation updates only the catalog record's ``name`` key.
    Repository paths and unknown fields written by newer checkouts remain
    untouched.

    Args:
        project_id: Stable id of the project to rename.
        name: Replacement display name, normalized like note text.

    Returns:
        The renamed project, or ``None`` for a blank name or unknown id.
    """
    normalized = self._normalize(name)
    if not normalized:
        self.logger.info(
            "notes_store.py:rename_project_rejected",
            project_id=project_id,
            reason="blank_name",
        )
        return None
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["projects"] if value["id"] == project_id),
            None,
        )
        if existing is None:
            self.logger.info(
                "notes_store.py:rename_project_rejected",
                project_id=project_id,
                reason="unknown_project",
            )
            return None
        old_name = existing["name"]
        changed = old_name != normalized
        if changed:
            existing["name"] = normalized
            self._write_document(document)
        renamed = _facade()._project_from_value(existing)
    self.logger.info(
        "notes_store.py:rename_project",
        project_id=project_id,
        old_name=old_name,
        name=normalized,
        changed=changed,
    )
    if changed:
        self._record_change("Rename project")
    return renamed


def _impl_NotesStore_remove_project(self, project_id: str):
    """Delete a project definition and strip it from notes, groups, and filters.

    Removes the project from the shared catalog, clears ``project`` on every
    note across all collections that still references it, drops it from every
    group's membership list, and prunes browse/workspace filter selections
    that pointed at the removed id (via :func:`_prune_browse_filters`).

    Args:
        project_id: Stable id of the project to remove.

    Returns:
        ``True`` when the project existed and was removed, else ``False``.
    """
    with self._lock:
        document = self._read_document()
        if not any(value["id"] == project_id for value in document["projects"]):
            return False
        document["projects"] = [
            value for value in document["projects"] if value["id"] != project_id
        ]
        for collection in _facade().COLLECTIONS:
            for note in document[collection]:
                if note.get("project") == project_id:
                    note["project"] = None
        for group in document.get("groups", []):
            members = group.get("project_ids") or []
            if project_id in members:
                group["project_ids"] = [
                    item for item in members if item != project_id
                ]
        _facade()._prune_browse_filters(document)
        self._write_document(document)
    self.logger.info("notes_store.py:remove_project", project_id=project_id)
    self._record_change("Remove project")
    return True


def _impl_NotesStore_remove_group(self, group_id: str):
    """Delete a group definition.

    Args:
        group_id: Stable id of the group to remove.

    Returns:
        ``True`` when the group existed and was removed, else ``False``.
    """
    with self._lock:
        document = self._read_document()
        if not any(value["id"] == group_id for value in document["groups"]):
            return False
        document["groups"] = [
            value for value in document["groups"] if value["id"] != group_id
        ]
        _facade()._prune_browse_filters(document)
        self._write_document(document)
    self.logger.info("notes_store.py:remove_group", group_id=group_id)
    self._record_change("Remove group")
    return True


def _impl_NotesStore_remove_tag(self, tag_id: str):
    """Delete a tag definition and strip it from every note collection.

    Args:
        tag_id: Stable id of the tag to remove.

    Returns:
        ``True`` when the tag existed and was removed, else ``False``.
    """
    with self._lock:
        document = self._read_document()
        if not any(value["id"] == tag_id for value in document["tags"]):
            return False
        document["tags"] = [
            value for value in document["tags"] if value["id"] != tag_id
        ]
        for collection in _facade().COLLECTIONS:
            for note in document[collection]:
                tags = note.get("tags") or []
                if tag_id in tags:
                    note["tags"] = [tag for tag in tags if tag != tag_id]
        _facade()._prune_browse_filters(document)
        self._write_document(document)
    self.logger.info("notes_store.py:remove_tag", tag_id=tag_id)
    self._record_change("Remove tag")
    return True


def _impl_NotesStore__replace(self, document: dict[str, Any], updated: NoteEntry):
    """Replace one note by stable id inside this store's collection."""
    document[self.collection] = [
        {**value, **_facade().asdict(updated)} if value["id"] == updated.id else value
        for value in document[self.collection]
    ]


def _impl_NotesStore__remember_document(self, document: dict[str, Any]):
    """Store a snapshot of ``document`` keyed by the file's current token.

    Args:
        document: Parsed notes document to reuse until mtime or size change.
    """
    token = _facade()._document_file_token(self.path)
    if token is None:
        return
    key = _facade()._document_cache_key(self.path)
    with _facade()._DOCUMENT_CACHE_GUARD:
        _facade()._DOCUMENT_CACHE[key] = (token[0], token[1], _facade().copy.deepcopy(document))


