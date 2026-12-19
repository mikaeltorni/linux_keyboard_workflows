"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): acknowledge.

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
from .notes_store_GithubActivityEntry import GithubActivityEntry
from .notes_store_GroupEntry import GroupEntry
from .notes_store_NoteEntry import NoteEntry
from .notes_store_ProjectEntry import ProjectEntry
from .notes_store_TagEntry import TagEntry


def _impl_NotesStore_add_agent_preset(self, harness: str, model: str | None, effort: str | None, *, after_id: str | None=None):
    """Persist a reusable agent preset after the specified preset when present.

    Parameters: self - store; harness - agent launcher; model - model identifier; effort - reasoning level; after_id - preceding preset id or None.
    Returns: the new preset.
    """
    print(f"self={self}, harness={harness}, model={model}, effort={effort}, after_id={after_id}")
    _facade()._validate_agent_preset(harness, model, effort)
    preset = _facade().AgentPreset(str(_facade().uuid.uuid4()), harness, model, effort)
    with self._lock:
        document = self._read_document()
        presets = document["agent_presets"]
        position = next((i + 1 for i, value in enumerate(presets) if value["id"] == after_id), len(presets))
        presets.insert(position, preset.as_dict())
        self._write_document(document)
    self.logger.info("notes_store.py:add_agent_preset", preset_id=preset.id)
    self._record_change("Add agent preset")
    print(preset)
    return preset


def _impl_NotesStore_add(self, note: str, *, dedupe: bool=False, terminal_launch: bool=False, deadline: str | datetime | None=None, event_date: str | datetime | None=None, event_end: str | datetime | None=None, recurrence: str | Iterable[int] | None=None, notify_before: str | timedelta | None=None, notify: bool=True, priority: str | None=None, pinned: bool=False, project: str | None=None, daily: bool=False, tags: list[str] | None=None, agent_harness: str | None=None, agent_model: str | None=None, agent_effort: str | None=None, dispatch_skills: Iterable[str] | None=None, night_mode: bool=False, cannot_one_agent: bool=False, schedule_duration: str | timedelta | None=None, images: list[str] | None=None, note_id: str | None=None, multiline: bool=False, detect_duplicates: bool=True, duplicate_threshold: float=DUPLICATE_THRESHOLD):
    """Normalize and append a note with optional compose-time metadata.

    Parameters: self - target collection store; event_end - event finish;
        agent_harness - launcher; agent_model - model choice; agent_effort - reasoning level;
        night_mode - overnight mode; cannot_one_agent - multi-agent requirement;
        schedule_duration - relative delay.
        note: Note text to normalize and persist.
        terminal_launch: Track this CLI-created row until its first collection move.
        dedupe: Remove an existing note with the same text before appending.
        detect_duplicates: When ``True`` (the default, so the check runs on
            every note write), scan the active task lists for the notes
            closest in content to the new one, log the ranked list with
            each similarity value, and publish it on
            :attr:`last_similar_notes` for the caller to show. This is a
            non-destructive automatic check: the note is still stored so no
            user content is silently dropped (see AGENTS.md "Notes Data Is
            Sacred"); the manual ``pa find-duplicates`` scan is the
            user-facing cleanup path. Pass ``False`` only for bulk/internal
            writes where the scan would be pure overhead.
        duplicate_threshold: Similarity (``0.0``-``1.0``) at or above which
            the automatic check treats an existing note as a duplicate
            (matches below it are still reported as closest matches).
        multiline: When ``True``, preserve embedded newlines (inline
            multi-line compose); otherwise collapse to one trimmed line.
        deadline: Optional timezone-aware deadline.
        event_date: Optional timezone-aware event date and time.
        recurrence: Optional weekly recurrence for a dated event — weekday
            indexes or a ``"weekly:MO,WE,FR"`` rule. Ignored for an undated
            note, which has no time of day to repeat.
        notify_before: Optional ``HH:MM:SS`` duration before an event date.
        notify: Whether the deadline notification bell is enabled.
        priority: Optional high, medium, or low priority.
        pinned: Whether the new note starts pinned above unpinned active notes.
        project: Optional stable id of the tagged project.
        daily: Whether the note is a recurring daily task.
        tags: Optional list of stable tag ids attached to the note.
        dispatch_skills: Optional ordered skill names prepended when this
            task is launched through a coding agent.
        images: Private copied-image filenames attached to the new card.
        note_id: Optional caller-supplied stable id for external linkage.

    Returns: True when a non-blank note was stored, otherwise False.
    """
    print(f"self={object.__repr__(self)} note=<private> {terminal_launch=} {dedupe=} {deadline=} {event_date=} "
          f"{event_end=} {recurrence=} {notify_before=} {notify=} {priority=} {pinned=} "
          f"{project=} {daily=} {tags=} {agent_harness=} {agent_model=} {agent_effort=} "
          f"{dispatch_skills=} {night_mode=} {cannot_one_agent=} {schedule_duration=} "
          f"images=<private> {note_id=} {multiline=} {detect_duplicates=} {duplicate_threshold=}",
          file=_facade().sys.stderr)
    normalized = self._normalize(note, multiline=multiline)
    normalized_deadline = _facade()._normalize_deadline(deadline)
    normalized_event_date = _facade()._normalize_event_date(event_date)
    normalized_event_end = _facade()._normalize_event_date(event_end)
    normalized_recurrence = _facade()._normalize_recurrence(recurrence)
    normalized_notify_before = _facade()._normalize_notify_before(notify_before)
    if normalized_event_date is not None:
        normalized_deadline = None
    else:
        # An end time is only meaningful for a dated event; drop a stray end
        # on an undated note so it never lingers as orphaned metadata.
        normalized_event_end = None
        # Likewise a recurrence: without an event date there is no time of
        # day for the rule to repeat.
        normalized_recurrence = None
    normalized_schedule = _facade()._normalize_notify_before(schedule_duration)
    _facade()._validate_metadata(notify=notify, priority=priority, project=project, tags=tags, agent_harness=agent_harness, agent_model=agent_model, agent_effort=agent_effort)
    if images is not None and not all(_facade()._valid_image_name(image) for image in images):
        raise ValueError("invalid note image attachment")
    self.log_entry(
        "notes_store.py_add", collection=self.collection, note=normalized, dedupe=dedupe
    )
    if not normalized:
        print(False, file=_facade().sys.stderr)
        return False
    with self._lock:
        document = self._read_document()
        # Keep the original collections for the advisory scan. Copy the
        # collection being edited so the new note never ranks against itself.
        before_add = document.copy() if detect_duplicates else None
        notes = list(document[self.collection])
        if dedupe:
            notes = [existing for existing in notes if existing["text"] != normalized]
        notes.append(
            _facade().asdict(
                _facade()._new_entry(
                    normalized,
                    deadline=normalized_deadline,
                    event_date=normalized_event_date,
                    event_end=normalized_event_end,
                    recurrence=normalized_recurrence,
                    notify_before=normalized_notify_before,
                    notify=notify,
                    priority=priority,
                    pinned=pinned,
                    project=project,
                    daily=daily,
                    tags=tags,
                    agent_harness=agent_harness,
                    agent_model=agent_model,
                    agent_effort=agent_effort,
                    dispatch_skills=dispatch_skills,
                    night_mode=night_mode,
                    cannot_one_agent=cannot_one_agent,
                    schedule_duration=normalized_schedule,
                    images=list(images or []),
                    note_id=note_id,
                )
            )
        )
        if terminal_launch and self.collection == "in_progress_notes":
            notes[-1]["terminal_launch"] = True
        if self.max_entries is not None and len(notes) > self.max_entries:
            notes = notes[-self.max_entries :]
        document[self.collection] = notes
        self._write_document(document)
    self.last_similar_notes = (
        self._report_similar_notes(before_add, normalized, duplicate_threshold)
        if before_add is not None
        else []
    )
    self._record_change("Add note")
    print(True, file=_facade().sys.stderr)
    return True


def _impl_NotesStore_add_image_by_id(self, note_id: str, image_name: str):
    """Attach one validated private image filename to a note by stable id."""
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
        if target is None:
            return None
        images = [*target.images]
        if image_name not in images:
            images.append(image_name)
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "images": images})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info("notes_store.py:image_added", note_id=note_id, image=image_name)
    self._record_change("Add note image")
    return updated


def _impl_NotesStore_acknowledge_notification_at(self, sorted_index: int, now: datetime | None=None):
    """Persist user acknowledgement for a selected note and dismiss its alert."""
    instant = (now or _facade().datetime.now().astimezone()).astimezone(_facade().timezone.utc)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "notified_at": instant.isoformat(timespec="seconds"),
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:acknowledge_notification",
        note_id=updated.id,
    )
    self._record_change("Acknowledge note notification")
    self._emit_notification_dismissed(updated.id)
    return updated


def _impl_NotesStore_append_github_activity(self, entries: Iterable[GithubActivityEntry], *, limit: int=200):
    """Append detected GitHub changes while preserving additive fields.

    Args:
        entries: Timestamped star/fork records to append.
        limit: Maximum recent records retained in the shared document.

    Returns:
        Number of records appended. No write occurs for an empty iterable.
    """
    additions = [entry.as_dict() for entry in entries]
    if not additions:
        return 0
    with self._lock:
        document = self._read_document()
        existing = document.get("github_activity")
        if not isinstance(existing, list):
            existing = []
        combined = [*existing, *additions]
        document["github_activity"] = combined[-max(int(limit), 1):]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:append_github_activity",
        added=len(additions),
        retained=len(document["github_activity"]),
    )
    return len(additions)


def _impl_NotesStore_apply_github_activity_poll(self, repository: str, stars: Mapping[str, str], forks: Mapping[str, str], entries: Iterable[GithubActivityEntry], *, limit: int=200):
    """Atomically append activity and advance one repository baseline.

    Keeping both values in one file replacement prevents a process stop
    between logging an event and remembering it from producing duplicates
    on the next computer or app start.

    Returns:
        ``True`` when the activity log or saved baseline changed.
    """
    proposed_additions = [entry.as_dict() for entry in entries]
    current_owned = {"stars": dict(stars), "forks": dict(forks)}
    with self._lock:
        document = self._read_document()
        raw_snapshots = document.get("github_activity_snapshots")
        snapshots = dict(raw_snapshots) if isinstance(raw_snapshots, dict) else {}
        snapshot_key = next(
            (
                key for key in snapshots
                if isinstance(key, str) and key.casefold() == repository.casefold()
            ),
            repository,
        )
        prior = snapshots.get(snapshot_key)
        existing = document.get("github_activity")
        if not isinstance(existing, list):
            existing = []
        identities = {
            identity
            for value in existing
            if isinstance(value, dict)
            if (identity := _facade()._github_activity_identity(value)) is not None
        }
        additions = []
        for value in proposed_additions:
            identity = _facade()._github_activity_identity(value)
            if identity is not None and identity in identities:
                continue
            additions.append(value)
            if identity is not None:
                identities.add(identity)
        prior_owned = {
            "stars": prior.get("stars", {}),
            "forks": prior.get("forks", {}),
        } if isinstance(prior, dict) else None
        changed = prior_owned != current_owned or bool(additions)
        if not changed:
            return False
        snapshots[snapshot_key] = {
            **(prior if isinstance(prior, dict) else {}),
            **current_owned,
        }
        document["github_activity_snapshots"] = snapshots
        if additions:
            document["github_activity"] = [*existing, *additions][
                -max(int(limit), 1):
            ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:apply_github_activity_poll",
        repository=repository,
        added=len(additions),
        stars=len(stars),
        forks=len(forks),
    )
    self.sync_github_activity()
    return True


def _impl_NotesStore_add_project(self, name: str, color: tuple[int, int, int], label: str=''):
    """Create and persist a new project tag at the end of the list.

    Args:
        name: Display name, normalized like note text.
        color: RGB channels, each 0-255.
        label: Optional short external tag rendered left of the color square.

    Returns:
        The stored project, or ``None`` for a blank name or a full list.
    """
    normalized = self._normalize(name)
    _facade()._validate_color(color)
    if not normalized:
        return None
    entry = _facade().ProjectEntry(
        id=str(_facade().uuid.uuid4()),
        name=normalized,
        color=tuple(color),
        label=_facade().normalize_project_label(label),
    )
    with self._lock:
        document = self._read_document()
        if len(document["projects"]) >= _facade().MAX_PROJECTS:
            return None
        document["projects"].append(entry.as_dict())
        self._write_document(document)
    self.logger.info(
        "notes_store.py:add_project", project_id=entry.id, name=entry.name
    )
    self._record_change("Add project")
    return entry


def _impl_NotesStore_add_group(self, name: str):
    """Create and persist a new project group at the end of the list.

    Args:
        name: Display name, normalized like note text.

    Returns:
        The stored group, or ``None`` for a blank name.
    """
    normalized = self._normalize(name)
    if not normalized:
        return None
    entry = _facade().GroupEntry(id=str(_facade().uuid.uuid4()), name=normalized, project_ids=[])
    with self._lock:
        document = self._read_document()
        document["groups"].append(entry.as_dict())
        self._write_document(document)
    self.logger.info(
        "notes_store.py:add_group", group_id=entry.id, name=entry.name
    )
    self._record_change("Add group")
    return entry


def _impl_NotesStore_add_tag(self, name: str, color: tuple[int, int, int]):
    """Create and persist a new tag at the end of the list.

    Mirrors :meth:`add_project` but with no repository binding. Names are
    normalized like note text; the list is capped at :data:`MAX_TAGS`.

    Args:
        name: Display name, normalized like note text.
        color: RGB channels, each 0-255.

    Returns:
        The stored tag, or ``None`` for a blank name or a full list.
    """
    normalized = self._normalize(name)
    _facade()._validate_color(color)
    if not normalized or normalized.casefold() in _facade().RESERVED_SYSTEM_TAGS:
        return None
    entry = _facade().TagEntry(id=str(_facade().uuid.uuid4()), name=normalized, color=tuple(color))
    with self._lock:
        document = self._read_document()
        if len(document["tags"]) >= _facade().MAX_TAGS:
            return None
        document["tags"].append(entry.as_dict())
        self._write_document(document)
    self.logger.info(
        "notes_store.py:add_tag", tag_id=entry.id, name=entry.name
    )
    self._record_change("Add tag")
    return entry


def _impl_NotesStore__cached_document(self):
    """Return a copy of the in-memory snapshot when the file is unchanged.

    Returns:
        A deep copy of the cached document, or ``None`` when the file is
        missing or its mtime/size no longer matches the snapshot.
    """
    token = _facade()._document_file_token(self.path)
    if token is None:
        return None
    key = _facade()._document_cache_key(self.path)
    with _facade()._DOCUMENT_CACHE_GUARD:
        cached = _facade()._DOCUMENT_CACHE.get(key)
    if cached is None:
        return None
    mtime_ns, size, document = cached
    if (mtime_ns, size) != token:
        return None
    self.log_verbose(
        "notes_store.py:_read_document_cache_hit",
        path=str(self.path),
    )
    return _facade().copy.deepcopy(document)


def _impl_NotesStore_begin_sync_batch(self):
    """Defer git commits so a run of mutations becomes a single commit."""
    if self.sync is not None:
        self.sync.begin_batch()


