"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): clear.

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


def _impl_NotesStore_find_near_duplicates(self, text: str, *, threshold: float=DUPLICATE_THRESHOLD, collections: Iterable[str] | None=None, exclude_id: str | None=None):
    """Return existing notes whose content is a near-duplicate of ``text``.

    The text is compared against the notes in the scanned collections using
    the fuzzy content-similarity engine (typo-, reorder-, and
    punctuation-tolerant). This is a read-only scan: it never mutates the
    notes document.

    Args:
        text: Candidate note text to check for redundancy.
        threshold: Minimum similarity (``0.0``-``1.0``) to report a match.
        collections: Collections to scan; defaults to the active task lists.
        exclude_id: Optional stable note id to skip (e.g. the note itself
            when re-checking an existing entry), matched by identity so a
            note never reports as a duplicate of itself.

    Returns:
        :class:`NoteDuplicate` results sorted by descending similarity.
    """
    self.log_entry(
        "notes_store.py_find_near_duplicates",
        collection=self.collection,
        threshold=threshold,
        exclude_id=exclude_id,
    )
    with self._lock:
        document = self._read_document()
        pairs = self._scan_candidates(document, collections)
    matches = _facade()._find_near_duplicates(
        text,
        pairs,
        threshold=threshold,
        key=lambda pair: pair[1].text,
        skip=(lambda pair: pair[1].id == exclude_id) if exclude_id else None,
    )
    results = [
        _facade().NoteDuplicate(note=match.item[1], collection=match.item[0], score=match.score)
        for match in matches
    ]
    if results:
        self.logger.info(
            "notes_store.py:find_near_duplicates",
            query=text,
            match_count=len(results),
            top_score=round(results[0].score, 3),
        )
    return results


def _impl_NotesStore_find_duplicate_clusters(self, *, threshold: float=DUPLICATE_THRESHOLD, collections: Iterable[str] | None=None):
    """Group existing notes into clusters of mutual near-duplicates.

    Every pair of notes in the scanned collections is compared; notes that
    are near-duplicates (transitively) are unioned into one cluster. Only
    clusters holding at least two notes are returned, so the result is
    exactly the redundant groups a user would want to reconcile. Read-only.

    Args:
        threshold: Minimum similarity (``0.0``-``1.0``) linking two notes.
        collections: Collections to scan; defaults to the active task lists.

    Returns:
        A list of clusters, each a list of :class:`NoteDuplicate` (the score
        is that note's similarity to the first note of its cluster), ordered
        largest cluster first.
    """
    self.log_entry(
        "notes_store.py_find_duplicate_clusters",
        collection=self.collection,
        threshold=threshold,
    )
    with self._lock:
        document = self._read_document()
        pairs = self._scan_candidates(document, collections)
    # Union-find over note indices so chains of similar notes collapse into
    # a single cluster even when not every pair individually crosses the bar.
    parent = list(range(len(pairs)))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(left: int, right: int) -> None:
        parent[find(left)] = find(right)

    for i in range(len(pairs)):
        for j in range(i + 1, len(pairs)):
            if _facade()._find_near_duplicates(
                pairs[i][1].text,
                [pairs[j]],
                threshold=threshold,
                key=lambda pair: pair[1].text,
            ):
                union(i, j)
    grouped: dict[int, list[int]] = {}
    for index in range(len(pairs)):
        grouped.setdefault(find(index), []).append(index)
    clusters: list[list[_facade().NoteDuplicate]] = []
    for members in grouped.values():
        if len(members) < 2:
            continue
        anchor_collection, anchor_note = pairs[members[0]]
        cluster = [_facade().NoteDuplicate(note=anchor_note, collection=anchor_collection, score=1.0)]
        for member in members[1:]:
            collection, note = pairs[member]
            cluster.append(
                _facade().NoteDuplicate(
                    note=note,
                    collection=collection,
                    score=_facade()._text_similarity(anchor_note.text, note.text),
                )
            )
        clusters.append(cluster)
    clusters.sort(key=len, reverse=True)
    if clusters:
        self.logger.info(
            "notes_store.py:find_duplicate_clusters",
            cluster_count=len(clusters),
            threshold=threshold,
        )
    return clusters


def _impl_NotesStore_ensure_exists(self):
    """Create or migrate the shared document without changing any notes."""
    with self._lock:
        document = self._read_document()
        if not self.path.exists():
            self._write_document(document)


def _impl_NotesStore_duplicate_at(self, sorted_index: int):
    """Append a fresh copy of a displayed note, preserving its task metadata.

    The copy is a distinct note: it gets a new stable ``id`` and a
    ``created_at`` derived from the source (plus a tiny forward offset) so
    the clone sorts immediately after the original instead of leaping to the
    top of the list under the recency tie-break. Its ``daily_done_at`` is
    cleared so a duplicated recurring daily task starts the day undone.
    Every field the shared document permits on a non-blocked note (text,
    deadline, event date, priority, project, tags, agent launch config,
    schedule duration, images) is copied verbatim via :func:`_new_entry`, so
    the duplicate behaves like a second instance of the same task rather
    than an alias of the first.

    The chain link ``blocked_on`` is intentionally NOT copied: the shared
    store validator rejects a non-``None`` ``blocked_on`` outside the
    ``blocked_notes`` collection, and duplicates are always written back
    into a non-blocked collection, so carrying the link would raise
    ``ValueError`` on the next load. A duplicated blocked task therefore
    enters its new collection as a freely-doable note; re-block it manually
    if chaining is wanted. (``notified_at``/``schedule_started_at`` are
    likewise reset because the clone is a brand-new note, not a resumed
    reminder.)

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.

    Returns:
        The newly created clone entry, or ``None`` when the index is out of
        range (in which case the document is left untouched).
    """
    self.log_entry(
        "notes_store.py_duplicate_at",
        collection=self.collection,
        index=sorted_index,
    )
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        # Place the clone just after the source in display order. The active
        # sort key falls back to recency (newest first) only as a last
        # resort, so a fully-identical clone with a fresh created_at would
        # otherwise jump to the top of its priority/deadline band. Inheriting
        # the source timestamp plus a sub-microsecond forward offset keeps the
        # two notes adjacent while leaving the clone as its own entry.
        base = _facade()._parse_datetime(target.created_at)
        clone = _facade()._new_entry(
            target.text,
            created_at=base + _facade().timedelta(microseconds=1),
            deadline=target.deadline,
            event_date=target.event_date,
            notify_before=target.notify_before,
            notify=target.notify,
            priority=target.priority,
            project=target.project,
            daily=target.daily,
            tags=list(target.tags),
            agent_harness=target.agent_harness,
            agent_model=target.agent_model,
            agent_effort=target.agent_effort,
            schedule_duration=target.schedule_duration,
            images=list(target.images),
        )
        document[self.collection].append(_facade().asdict(clone))
        if self.max_entries is not None and len(document[self.collection]) > self.max_entries:
            document[self.collection] = document[self.collection][-self.max_entries:]
        self._write_document(document)
    self._record_change("Duplicate note")
    self.logger.info(
        "notes_store.py:duplicate_at",
        note_id=clone.id,
        source_id=target.id,
    )
    return clone


def _impl_NotesStore_clear_schedule_at(self, sorted_index: int):
    """Clear consumed relative schedule fields on a note in place.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.

    Returns:
        The updated entry, or ``None`` when the index is out of range.
    """
    self.log_entry(
        "notes_store.py_clear_schedule_at",
        collection=self.collection,
        index=sorted_index,
    )
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "schedule_duration": None,
                "schedule_started_at": None,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self._record_change("Clear note schedule")
    self.logger.info(
        "notes_store.py:clear_schedule_at",
        note_id=updated.id,
    )
    return updated


def _impl_NotesStore_clear_agent_task_by_id(self, note_id: str):
    """Drop a note's observed AI task summary by stable id.

    The live monitor never clears a summary (a dead session simply stops
    updating it), so this exists for the repair path in
    :mod:`src.notes.agent_task_audit`: documents written before the
    one-title-one-note rule can hold the same summary — and therefore the
    same worktree — on several unrelated notes, and every note but the
    owner must give it back. Every other field is preserved.

    Args:
        note_id: Stable note id in this store's collection.

    Returns:
        The updated note, or ``None`` when the id is unknown or the note
        has no summary to clear.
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
        if target is None or not str(target.agent_task or "").strip():
            return None
        previous = target.agent_task
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "agent_task": None})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.warn(
        "notes_store.py:agent_task_cleared",
        note_id=updated.id,
        collection=self.collection,
        task=str(previous)[:120],
    )
    self._record_change("Clear duplicated agent task summary")
    return updated


def _impl_NotesStore_merge_projects(self, source_id: str, destination_id: str):
    """Reassign every source project reference onto destination, then drop source.

    One locked transaction rewrites note ``project`` tags across all
    collections, group membership lists, and browse/workspace filter
    selections so they point at ``destination_id`` instead of
    ``source_id`` (deduplicating when both already appear), then removes
    the source project definition. Destination is left in the catalog.

    Self-merge and unknown source or destination ids are rejected without
    writing the document.

    Args:
        source_id: Project id whose notes/memberships/filters move away.
        destination_id: Surviving project id that receives those references.

    Returns:
        ``True`` when both projects existed, differed, and the merge
        completed; otherwise ``False`` with no document mutation.
    """
    if not source_id or not destination_id or source_id == destination_id:
        self.logger.info(
            "notes_store.py:merge_projects_rejected",
            source_id=source_id,
            destination_id=destination_id,
            reason="self_or_empty",
        )
        return False
    with self._lock:
        document = self._read_document()
        project_ids = {value["id"] for value in document.get("projects", [])}
        if source_id not in project_ids or destination_id not in project_ids:
            self.logger.info(
                "notes_store.py:merge_projects_rejected",
                source_id=source_id,
                destination_id=destination_id,
                reason="missing",
            )
            return False
        document["projects"] = [
            value
            for value in document["projects"]
            if value["id"] != source_id
        ]
        for collection in _facade().COLLECTIONS:
            for note in document[collection]:
                if note.get("project") == source_id:
                    note["project"] = destination_id
        for group in document.get("groups", []):
            members = list(group.get("project_ids") or [])
            if source_id not in members:
                continue
            rewritten: list[str] = []
            for item in members:
                if item == source_id:
                    if destination_id not in rewritten:
                        rewritten.append(destination_id)
                elif item not in rewritten:
                    rewritten.append(item)
            group["project_ids"] = rewritten
        _facade()._rewrite_project_id_in_filters(document, source_id, destination_id)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:merge_projects",
        source_id=source_id,
        destination_id=destination_id,
    )
    self._record_change("Merge projects")
    return True


def _impl_NotesStore_clear_workspace_placement(self, workspace: int):
    """Remove monitor and tile settings for one workspace."""
    self._write_workspace_placement_entry(workspace, _facade().WorkspacePlacement())


def _impl_NotesStore_mark_daily_done(self, note_id: str, done: bool, now: datetime | None=None):
    """Cross a daily task off (or restore it) by stable id.

    Args:
        note_id: Stable id of the daily task to update.
        done: ``True`` to record it done for today, ``False`` to restore it.
        now: Instant recorded as the done time; defaults to the current time.

    Returns:
        The updated note, or ``None`` for an unknown id.
    """
    instant = (now or _facade().datetime.now().astimezone()).astimezone()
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
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "daily_done_at": instant.isoformat(timespec="seconds") if done else None,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:mark_daily_done", note_id=note_id, done=done
    )
    self._record_change("Mark daily task done")
    return updated


def _impl_NotesStore__entry_at(self, document: dict[str, Any], sorted_index: int):
    entries = [_facade()._note_entry_from_value(value) for value in document[self.collection]]
    if self.collection in _facade()._ACTIVE_COLLECTIONS:
        project_slots = self._project_slot_map(document)
        tag_slots = self._tag_slot_map(document)
        entries = sorted(
            entries,
            key=lambda entry: _facade()._active_sort_key(entry, project_slots, tag_slots),
        )
    elif self.collection == "done_notes":
        # Mirror read_entries_sorted: the done menu is displayed newest-first
        # (append order reversed), so an index coming from the on-screen done
        # list resolves against the same reversed order when editing or
        # recovering a done note.
        entries = list(reversed(entries))
    else:
        entries = sorted(
            entries,
            key=lambda item: _facade()._parse_datetime(item.created_at),
            reverse=True,
        )
    if sorted_index < 0 or sorted_index >= len(entries):
        return None
    return entries[sorted_index]


def _impl_NotesStore__legacy_document(self):
    """Build a version-2 document from both retained legacy text files."""
    current = self._read_legacy_lines(self.legacy_current_path)
    used = self._read_legacy_lines(self.legacy_used_path)
    return self._document_from_texts(current, used)


def _impl_NotesStore__document_from_texts(current: list[str], used: list[str]):
    base = _facade().datetime.now(_facade().timezone.utc)

    def entries(values: list[str], offset: int) -> list[dict[str, _facade().Any]]:
        return [
            _facade().asdict(_facade()._new_entry(value, created_at=base + _facade().timedelta(microseconds=offset + index)))
            for index, value in enumerate(values)
        ]

    return {
        "version": _facade().SCHEMA_VERSION,
        "current_notes": entries(current, 0),
        "in_progress_notes": [],
        "scheduled_notes": [],
        "blocked_notes": [],
        "used_notes": entries(used, len(current)),
        "done_notes": [],
        "projects": [],
        "tags": [],
        "groups": [],
        "browse_filters": _facade().BrowseFilterState.empty_dict(),
        "workspace_filters": {},
        "workspace_placements": {},
        "agent_presets": [],
    }


def _impl_NotesStore_end_sync_batch(self):
    """Flush mutations deferred since begin_sync_batch as one commit."""
    if self.sync is not None:
        self.sync.end_batch()


def _impl_NotesStore__emit_notification_dismissed(self, note_id: str):
    """Notify in-process alert listeners without allowing callback failures through."""
    for listener in tuple(self._notification_dismissed_listeners):
        try:
            listener(note_id)
        except Exception as error:  # pragma: no cover - defensive observer boundary
            self.logger.warn(
                "notes_store.py:notification_listener",
                note_id=note_id,
                error=str(error),
            )


