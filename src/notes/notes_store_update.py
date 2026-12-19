"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): update.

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

from .notes_store_GroupEntry import GroupEntry
from .notes_store_NoteEntry import NoteEntry
from .notes_store_ProjectEntry import ProjectEntry
from .notes_store_constants import _UNSET


def _impl_NotesStore_update_schedule_at(self, sorted_index: int, schedule_duration: str | timedelta | None):
    """Set or clear a selected note's relative schedule.

    A non-``None`` duration starts the timer immediately (writing
    ``schedule_started_at``), matching how compose-time schedules begin
    counting at add time. Clearing a schedule also drops the started
    timestamp. A blocked note (``blocked_on`` set) keeps its schedule
    frozen until the parent releases it, so its started timestamp stays
    ``None`` even when a duration is assigned here.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        schedule_duration: ``HH:MM:SS`` string, :class:`datetime.timedelta`,
            or ``None`` to clear the schedule entirely.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    normalized = _facade()._normalize_notify_before(schedule_duration)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        started_at = (
            _facade().datetime.now(_facade().timezone.utc).isoformat(timespec="microseconds")
            if normalized is not None and target.blocked_on is None
            else None
        )
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "schedule_duration": normalized,
                "schedule_started_at": started_at,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_schedule_at",
        note_id=updated.id,
        schedule_duration=updated.schedule_duration,
    )
    self._record_change("Update note schedule")
    return updated


def _impl_NotesStore_update_deadline_at(self, sorted_index: int, deadline: str | datetime | None):
    """Set a selected note deadline and clear prior delivery state.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        deadline: Timezone-aware datetime, ISO-8601 string, or ``None``.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    normalized = _facade()._normalize_deadline(deadline)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        if target.event_date is not None:
            return target
        updated = _facade().NoteEntry(
            **{**_facade().asdict(target), "deadline": normalized, "notified_at": None}
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_deadline_at",
        note_id=updated.id,
        deadline=updated.deadline,
    )
    self._record_change("Update note deadline")
    return updated


def _impl_NotesStore_update_notify_before_at(self, sorted_index: int, notify_before: str | timedelta | None):
    """Set or clear an event note's notify-before duration.

    Setting a duration also arms the note's bell: asking to be notified a
    lead time before an event is meaningless while notifications are off,
    and :meth:`read_due` skips notes whose ``notify`` flag is false. Clearing
    the duration leaves the bell untouched so an explicit toggle is never
    silently reverted.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        notify_before: ``HH:MM:SS`` string, :class:`datetime.timedelta`, or
            ``None`` to clear.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    normalized = _facade()._normalize_notify_before(notify_before)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "notify_before": normalized,
                "notify": True if normalized is not None else target.notify,
                "notified_at": None,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_notify_before_at",
        note_id=updated.id,
        notify_before=updated.notify_before,
        notify=updated.notify,
    )
    self._record_change("Update note notify-before")
    return updated


def _impl_NotesStore_update_event_date_at(self, sorted_index: int, event_date: str | datetime | None):
    """Set a selected note's event date and time.

    Setting an event date clears any deadline on the note.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        event_date: Timezone-aware datetime, ISO-8601 string, or ``None``
            to clear the event date.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    normalized = _facade()._normalize_event_date(event_date)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "event_date": normalized,
                "deadline": None,
                # Clearing the event date drops any end time with it so an
                # undated note never keeps an orphaned span.
                "event_end": target.event_end if normalized is not None else None,
                # The recurrence rule repeats the event date's time of day,
                # so it cannot outlive the date it hangs off.
                "recurrence": (
                    target.recurrence if normalized is not None else None
                ),
                "recurrence_start": (
                    target.recurrence_start if normalized is not None else None
                ),
                "recurrence_end": (
                    target.recurrence_end if normalized is not None else None
                ),
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_event_date_at",
        note_id=updated.id,
        event_date=updated.event_date,
        recurrence=updated.recurrence,
    )
    self._record_change("Update note event date")
    return updated


def _impl_NotesStore_update_recurrence_at(self, sorted_index: int, weekdays: str | Iterable[int] | None):
    """Set (or clear) the weekdays a selected event repeats on.

    The rule only makes sense for a dated event — the event date supplies the
    repeated time of day — so it is dropped for an undated note, mirroring
    :meth:`update_event_end_at`.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        weekdays: ``datetime.weekday()`` indexes (Monday ``0`` … Sunday
            ``6``), a rule string (``"weekly:MO,WE,FR"``, ``"monthly:1,15"``,
            or ``"yearly:03-15"``), or ``None`` / an empty selection to clear
            the recurrence.

    Returns:
        The updated note, or ``None`` when the index is out of range.

    Raises:
        ValueError: ``weekdays`` contains an unknown weekday or a malformed
            rule string.
    """
    normalized = _facade()._normalize_recurrence(weekdays)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        if target.event_date is None:
            normalized = None  # no dated event → nothing to repeat
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "recurrence": normalized,
                # Bounds only describe a rule; dropping the rule drops them.
                "recurrence_start": (
                    target.recurrence_start if normalized is not None else None
                ),
                "recurrence_end": (
                    target.recurrence_end if normalized is not None else None
                ),
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_recurrence_at",
        note_id=updated.id,
        recurrence=updated.recurrence,
    )
    self._record_change("Update note recurrence")
    return updated


def _impl_NotesStore_update_recurrence_window_at(self, sorted_index: int, start: str | date | datetime | None, end: str | date | datetime | None):
    """Set (or clear) the optional day bounds of a selected event's rule.

    Both bounds are independent and completely optional: the caller may pass
    only a start ("from day X"), only an end ("until day X"), both, or
    neither (an unbounded weekly rule, the default). Bounds are meaningless
    without a recurrence rule, so they are dropped for a note that does not
    repeat, mirroring :meth:`update_recurrence_at`.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        start: First day the rule may fire — a ``date``/``datetime``, a
            ``YYYY-MM-DD`` string, or ``None`` to leave the start open.
        end: Last day the rule may fire, in the same forms, or ``None`` to
            leave the end open.

    Returns:
        The updated note, or ``None`` when the index is out of range.

    Raises:
        ValueError: A bound is not a date or parsable ``YYYY-MM-DD`` string,
            or the start day falls after the end day (an empty rule the user
            never means).
    """
    normalized_start = _facade()._normalize_recurrence_bound(start)
    normalized_end = _facade()._normalize_recurrence_bound(end)
    if (
        normalized_start is not None
        and normalized_end is not None
        and normalized_start > normalized_end
    ):
        raise ValueError(
            f"recurrence start {normalized_start} is after end {normalized_end}"
        )
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        if not target.is_recurring():
            normalized_start = normalized_end = None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "recurrence_start": normalized_start,
                "recurrence_end": normalized_end,
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_recurrence_window_at",
        note_id=updated.id,
        recurrence_start=updated.recurrence_start,
        recurrence_end=updated.recurrence_end,
    )
    self._record_change("Update note recurrence window")
    return updated


def _impl_NotesStore_update_event_end_at(self, sorted_index: int, event_end: str | datetime | None):
    """Set (or clear) a selected note's event end time.

    The end time is only meaningful for a dated event, so it is refused (and
    cleared) on a note without an ``event_date``. The calendar timeline draws
    a start→end span when an end is present and a single point otherwise.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        event_end: Timezone-aware datetime, ISO-8601 string, or ``None`` to
            clear the end time.

    Returns:
        The updated note, or ``None`` when the index is out of range.
    """
    normalized = _facade()._normalize_event_date(event_end)
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        if target.event_date is None:
            normalized = None  # no dated event → no end time to hang it on
        updated = _facade().NoteEntry(**{**_facade().asdict(target), "event_end": normalized})
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_event_end_at",
        note_id=updated.id,
        event_end=updated.event_end,
    )
    self._record_change("Update note event end")
    return updated


def _impl_NotesStore_update_text_at(self, sorted_index: int, note: str, *, multiline: bool=False):
    """Replace a selected note's text while preserving all metadata.

    Args:
        sorted_index: Index in :meth:`read_entries_sorted`.
        note: Replacement text, normalized like newly added notes unless
            ``multiline`` is ``True`` (external-editor edits).
        multiline: When ``True``, preserve embedded newlines in the stored
            text instead of collapsing them to a single line.

    Returns:
        The updated note, or ``None`` for an invalid index or blank text.
    """
    normalized = self._normalize(note, multiline=multiline)
    if not normalized:
        return None
    with self._lock:
        document = self._read_document()
        target = self._entry_at(document, sorted_index)
        if target is None:
            return None
        updated = _facade().NoteEntry(
            **{
                **_facade().asdict(target),
                "text": normalized,
                "edited_at": _facade()._edit_stamp(target, normalized),
            }
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_text_at",
        note_id=updated.id,
        collection=self.collection,
    )
    self._record_change("Edit note")
    return updated


def _impl_NotesStore_update_text_by_id(self, note_id: str, note: str, *, multiline: bool=False, record_original: bool=False):
    """Replace a note's text by stable id while preserving all metadata.

    Args:
        note_id: Stable id of the note to update.
        note: Replacement text, normalized like :meth:`update_text_at`.
        multiline: When ``True``, preserve embedded newlines.
        record_original: When ``True``, remember the text being replaced in
            ``original_text`` so :meth:`restore_original_by_id` can bring it
            back. Used by automated rewrites (F8 goal refinement) rather
            than by human edits, which intentionally leave no undo copy.
            The earliest pre-rewrite form wins: a second rewrite keeps the
            originally captured text instead of overwriting it with the
            first rewrite's output.

    Returns:
        The updated note, or ``None`` when the id is missing or text is blank.
    """
    normalized = self._normalize(note, multiline=multiline)
    if not normalized:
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
        fields: dict[str, _facade().Any] = {
            **_facade().asdict(target),
            "text": normalized,
            "edited_at": _facade()._edit_stamp(target, normalized),
        }
        if (
            record_original
            and target.original_text is None
            and target.text != normalized
        ):
            fields["original_text"] = target.text
        updated = _facade().NoteEntry(**fields)
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_text_by_id",
        note_id=updated.id,
        collection=self.collection,
    )
    self._record_change("Edit note")
    return updated


def _impl_NotesStore_update_tool_fields_by_id(self, note_id: str, *, text: str | object=_UNSET, deadline: str | datetime | None | object=_UNSET, notify: bool | object=_UNSET, priority: str | None | object=_UNSET, project: str | None | object=_UNSET, dispatch_skills: Iterable[str] | object=_UNSET):
    """Atomically edit agent-exposed fields by stable note id.

    Omitted fields use an internal sentinel and remain byte-for-byte
    untouched; explicit ``None`` clears nullable metadata. Unknown fields
    written by newer checkouts are merged back into the raw note record.
    This method cannot move or delete a note.

    Args:
        note_id: Stable id inside this store's collection.
        text: Replacement text, or omitted to preserve it.
        deadline: Timezone-aware deadline, ``None`` to clear, or omitted.
        notify: Deadline-bell enabled state, or omitted to preserve it.
        priority: Known priority, ``None`` to clear, or omitted.
        project: Stable project id, ``None`` to clear, or omitted.
        dispatch_skills: Ordered skill names, empty to clear, or omitted.

    Returns:
        The updated note, or ``None`` when this collection has no such id.

    Raises:
        ValueError: If a requested value is blank, malformed, unknown, or
            incompatible with an event note.
    """
    normalized_text: str | object = _facade()._UNSET
    if text is not _facade()._UNSET:
        normalized_text = self._normalize(str(text))
        if not normalized_text:
            raise ValueError("note text must not be blank")
    normalized_deadline: str | None | object = _facade()._UNSET
    if deadline is not _facade()._UNSET:
        normalized_deadline = _facade()._normalize_deadline(deadline)
    if notify is not _facade()._UNSET and not isinstance(notify, bool):
        raise ValueError("note notify state must be a boolean")
    if priority is not _facade()._UNSET and priority is not None and priority not in _facade().PRIORITIES:
        raise ValueError(f"unknown note priority: {priority!r}")
    normalized_skills: list[str] | object = _facade()._UNSET
    if dispatch_skills is not _facade()._UNSET:
        normalized_skills = _facade()._normalize_dispatch_skills(dispatch_skills)

    dismissed = False
    with self._lock:
        document = self._read_document()
        raw = next(
            (
                value
                for value in document[self.collection]
                if value.get("id") == note_id
            ),
            None,
        )
        if raw is None:
            return None
        target = _facade()._note_entry_from_value(raw)
        fields = _facade().asdict(target)
        if normalized_text is not _facade()._UNSET:
            fields["text"] = normalized_text
            fields["edited_at"] = _facade()._edit_stamp(target, normalized_text)
        if normalized_deadline is not _facade()._UNSET:
            if normalized_deadline is not None and target.event_date is not None:
                raise ValueError("event notes cannot also carry a deadline")
            fields["deadline"] = normalized_deadline
            fields["notified_at"] = None
        if notify is not _facade()._UNSET:
            fields["notify"] = notify
            if notify and not target.notify:
                fields["notified_at"] = None
            dismissed = bool(target.notify and not notify)
        if priority is not _facade()._UNSET:
            fields["priority"] = priority
        if project is not _facade()._UNSET:
            fields["project"] = project
        if normalized_skills is not _facade()._UNSET:
            fields["dispatch_skills"] = normalized_skills
        updated = _facade().NoteEntry(**fields)
        document[self.collection] = [
            _facade()._merge_record(value, _facade().asdict(updated))
            if value.get("id") == note_id
            else value
            for value in document[self.collection]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_tool_fields_by_id",
        note_id=updated.id,
        collection=self.collection,
        text_changed=normalized_text is not _facade()._UNSET,
        deadline_changed=normalized_deadline is not _facade()._UNSET,
        notify_changed=notify is not _facade()._UNSET,
        notify=updated.notify,
        priority_changed=priority is not _facade()._UNSET,
        project_changed=project is not _facade()._UNSET,
        skills_changed=normalized_skills is not _facade()._UNSET,
    )
    self._record_change("Update note")
    if dismissed:
        self._emit_notification_dismissed(updated.id)
    return updated


def _impl_NotesStore_update_agent_model_by_id(self, note_id: str, model: str):
    """Replace only a linked note's canonical agent model by stable id.

    This narrow update is used by the background tmux monitor after a
    Claude/Codex pane reports a model switch. It preserves the task text,
    schedule, harness, effort, tags, and every other note field.

    Args:
        note_id: Stable note id in this store's collection.
        model: Non-empty canonical model identifier from the live pane.

    Returns:
        The updated note, the unchanged note when the model already
        matches, or ``None`` when the note id/model is invalid.
    """
    normalized_model = str(model or "").strip()
    if not normalized_model:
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
        if target.agent_model == normalized_model:
            return target
        updated = _facade().NoteEntry(
            **{**_facade().asdict(target), "agent_model": normalized_model}
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_agent_model_by_id",
        note_id=updated.id,
        collection=self.collection,
        model=normalized_model,
    )
    self._record_change("Sync live agent model")
    return updated


def _impl_NotesStore_update_agent_codex_instance_by_id(self, note_id: str, instance_id: int | None):
    """Set or clear one note's ACC Codex instance override by stable id.

    Args:
        note_id: Stable note id in this store's collection.
        instance_id: Positive CX registry id, or ``None`` to follow ACC's
            persisted default again.

    Returns:
        The updated or already-matching note, or ``None`` when ``note_id``
        is absent.

    Raises:
        ValueError: If ``instance_id`` is not a positive integer or None.
    """
    if instance_id is not None and (
        not isinstance(instance_id, int)
        or isinstance(instance_id, bool)
        or instance_id < 1
    ):
        raise ValueError("Codex instance id must be a positive integer or None")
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
        if target.agent_codex_instance == instance_id:
            return target
        updated = _facade().NoteEntry(
            **{**_facade().asdict(target), "agent_codex_instance": instance_id}
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_agent_codex_instance_by_id",
        note_id=updated.id,
        collection=self.collection,
        instance_id=instance_id,
    )
    self._record_change(
        "Clear note Codex account override"
        if instance_id is None
        else "Set note Codex account override"
    )
    return updated


def _impl_NotesStore_update_agent_task_by_id(self, note_id: str, task: str):
    """Replace only a linked note's observed AI task summary by stable id.

    The background tmux monitor calls this whenever the generated Kitty
    title of a linked live session changes, so the summary survives
    reboots. It never clears an existing summary (a dead session simply
    stops updating it) and preserves every other note field.

    ``agent_task`` is not decoration: the notes overlay reads the worktree
    the note was worked in straight out of this string. Two integrity rules
    are therefore enforced here, at the single write boundary, rather than
    trusted to every caller:

    1. Only ACC-published titles are stored (:func:`is_agent_title`), so an
       untitled pane reporting ``bash`` cannot overwrite a real summary.
    2. A title belongs to one note. When another note in this collection
       already holds the exact same title, the first owner keeps it and the
       write is refused — a second note claiming it means a session was
       correlated to the wrong task, and silently copying it is what showed
       one AI description (and its worktree) on unrelated tasks.

    Args:
        note_id: Stable note id in this store's collection.
        task: Non-empty AI-generated task summary from the live window.

    Returns:
        The updated note, the unchanged note when the summary already
        matches, or ``None`` when the note id/summary is invalid, is not an
        ACC title, or is already owned by a different note.
    """
    normalized_task = str(task or "").strip()
    if not normalized_task:
        return None
    if not _facade().is_agent_title(normalized_task):
        self.logger.warn(
            "notes_store.py:update_agent_task_rejected_non_agent_title",
            note_id=note_id,
            collection=self.collection,
            task=normalized_task[:120],
        )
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
        if target.agent_task == normalized_task:
            return target
        owner_id = next(
            (
                str(value["id"])
                for value in document[self.collection]
                if str(value["id"]) != note_id
                and str(value.get("agent_task") or "").strip()
                == normalized_task
            ),
            None,
        )
        if owner_id is not None:
            self.logger.warn(
                "notes_store.py:update_agent_task_rejected_owned_title",
                note_id=note_id,
                owner_note_id=owner_id,
                collection=self.collection,
                task=normalized_task[:120],
            )
            return None
        updated = _facade().NoteEntry(
            **{**_facade().asdict(target), "agent_task": normalized_task}
        )
        self._replace(document, updated)
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_agent_task_by_id",
        note_id=updated.id,
        collection=self.collection,
        task=normalized_task,
    )
    self._record_change("Sync live agent task summary")
    return updated


def _impl_NotesStore_update_project(self, project_id: str, *, name: str, color: tuple[int, int, int], label: str=''):
    """Rename and recolor an existing project tag in place.

    Args:
        project_id: Stable id of the project to update.
        name: Replacement display name.
        color: Replacement RGB channels, each 0-255.

    Returns:
        The updated project, or ``None`` for a blank name or unknown id.

    The project's tagged repository path is preserved untouched: only the
    repo picker (:meth:`set_project_path`) rewrites it.
    """
    normalized = self._normalize(name)
    _facade()._validate_color(color)
    if not normalized:
        return None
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
            name=normalized,
            color=tuple(color),
            path=existing.get("path"),
            hidden=bool(existing.get("hidden", False)),
            workspace=_facade().normalize_workspace(existing.get("workspace")),
            vibe=bool(existing.get("vibe", False)),
            cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
            label=_facade().normalize_project_label(label),
        )
        document["projects"] = [
            (
                _facade()._merge_record(
                    value,
                    updated.as_dict(),
                    clear_missing=(
                        "path", "hidden", "workspace", "vibe",
                        "cannot_one_agent", "label",
                    ),
                )
                if value["id"] == project_id
                else value
            )
            for value in document["projects"]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_project", project_id=project_id, name=normalized
    )
    self._record_change("Edit project")
    return updated


def _impl_NotesStore_update_group(self, group_id: str, *, name: str):
    """Rename an existing project group in place.

    Args:
        group_id: Stable id of the group to update.
        name: Replacement display name.

    Returns:
        The updated group, or ``None`` for a blank name or unknown id.
    """
    normalized = self._normalize(name)
    if not normalized:
        return None
    with self._lock:
        document = self._read_document()
        existing = next(
            (value for value in document["groups"] if value["id"] == group_id),
            None,
        )
        if existing is None:
            return None
        updated = _facade().GroupEntry(
            id=group_id,
            name=normalized,
            project_ids=list(existing.get("project_ids", [])),
        )
        document["groups"] = [
            (
                _facade()._merge_record(value, updated.as_dict())
                if value["id"] == group_id
                else value
            )
            for value in document["groups"]
        ]
        self._write_document(document)
    self.logger.info(
        "notes_store.py:update_group", group_id=group_id, name=normalized
    )
    self._record_change("Edit group")
    return updated


