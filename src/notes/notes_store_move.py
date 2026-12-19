"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): move.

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
from .notes_store_NoteDuplicate import NoteDuplicate
from .notes_store_NoteEntry import NoteEntry
from .notes_store_ProjectEntry import ProjectEntry
from .notes_store_TagEntry import TagEntry


def _impl_NotesStore_read_newest_first(self):
    """Return display-ordered note text for compatibility with existing callers."""
    return [entry.text for entry in self.read_entries_sorted()]


def _impl_NotesStore_mutation_transaction(self):
    """Hold document and optional Git locks across one agent mutation.

    The Git lock is acquired first, matching Git sync's flush path; the
    document lock then stays held while a normal store method writes and
    calls ``record_change``. Resident app writers therefore cannot absorb
    this mutation into an unrelated background commit.
    """
    transaction = getattr(self.sync, "transaction", None)
    if callable(transaction):
        with transaction():
            with self._lock:
                yield
        return
    with self._lock:
        yield


def _impl_NotesStore_read_agent_presets(self):
    """Return the reusable agent presets in their user-visible order."""
    with self._lock:
        return [
            _facade().AgentPreset(
                id=value["id"],
                harness=value["harness"],
                model=value.get("model"),
                effort=value.get("effort"),
            )
            for value in self._read_document()["agent_presets"]
        ]


def _impl_NotesStore__project_slot_map(self, document: dict[str, Any]):
    """Map each project id to its 1-based quick-assign slot (list position)."""
    return {value["id"]: i + 1 for i, value in enumerate(document["projects"])}


def _impl_NotesStore_read_entries_sorted(self):
    """Return active notes with pinned notes first, then priority bands.

    For active collections (todo, in-progress, blocked, scheduled), pin is
    the outermost sort term via :func:`_active_sort_key`: every pinned note
    leads every unpinned note. Within each pin band, priority (high →
    medium → low → unprioritized) groups notes so a low-priority note never
    sits above a higher-priority one, and within each priority band a
    deadline note leads the undated ones ordered by closest deadline first.
    Done and used collections ignore pin and keep their own ordering.
    """
    self.log_verbose(
        "notes_store.py_read_entries_sorted",
        path=str(self.path),
        collection=self.collection,
    )
    with self._lock:
        entries = [
            _facade()._note_entry_from_value(value)
            for value in self._read_document()[self.collection]
        ]
    if self.collection in _facade()._ACTIVE_COLLECTIONS:
        return self._sort_active_entries(entries)
    if self.collection == "done_notes":
        # The done menu surfaces the most recently marked-done task at the
        # top. The collection is stored in append order (the first note
        # done sits at index 0), so reverse it to show newest-first. This
        # stays independent of each note's original creation time, deadline,
        # priority, or project: only the moment it was added to the done
        # menu governs its position (the most recently removed note leads).
        return list(reversed(entries))
    # The used-notes history is newest-first; re-pasting a used note bumps
    # its created_at (see touch_at) so it surfaces at the top of the list.
    return sorted(entries, key=lambda entry: _facade()._parse_datetime(entry.created_at), reverse=True)


def _impl_NotesStore_rank_similar_notes(self, text: str, *, limit: int=DUPLICATE_RANK_LIMIT, min_score: float=DUPLICATE_MIN_REPORT_SCORE, collections: Iterable[str] | None=None):
    """Return the existing notes closest to ``text``, most similar first.

    This is the read-only twin of the always-on write-time check
    (:meth:`_report_similar_notes`): it ranks the same candidates with the
    same engine but never writes, never logs per call, and reports every
    match at or above ``min_score`` rather than only near-duplicates. It
    backs the live duplicate preview shown under the compose editor while
    the user types.

    Args:
        text: Candidate note text to rank existing notes against.
        limit: Maximum number of closest matches to return.
        min_score: Lowest similarity still worth returning.
        collections: Collections to scan; defaults to the active task lists.

    Returns:
        :class:`NoteDuplicate` results sorted by descending similarity;
        empty for blank text or an empty store.
    """
    if not text or not text.strip():
        return []
    with self._lock:
        document = self._read_document()
        pairs = self._scan_candidates(document, collections)
    return _facade()._ranked_duplicates(text, pairs, limit=limit, min_score=min_score)


def _impl_NotesStore_read_due(self, now: datetime | None=None):
    """Return enabled, unacknowledged notifications due at ``now``.

    Non-event notes use their deadline; events use ``event_date −
    notify_before``. Delivery is deliberately non-mutating: the alert stays
    pending across poll cycles and service restarts until the user
    explicitly acknowledges it by pasting the note, disabling its bell, or
    removing it. Only ``current_notes`` (Todo) and ``blocked_notes`` are
    eligible; in-progress and scheduled collections are excluded even when
    their stored notification metadata is due. Browse filters do not affect
    notifications, so overdue tasks remain visible even when hidden in the
    interactive list.
    """
    instant = (now or _facade().datetime.now().astimezone()).astimezone(_facade().timezone.utc)
    with self._lock:
        document = self._read_document()
        entries = [
            _facade()._note_entry_from_value(value)
            for collection in _facade().NOTIFICATION_COLLECTIONS
            for value in document[collection]
        ]
    due = [entry for entry in entries if entry.notification_is_due(instant)]
    project_slots = self._project_slot_map(document)
    tag_slots = self._tag_slot_map(document)
    return sorted(
        due,
        key=lambda entry: _facade()._active_sort_key(entry, project_slots, tag_slots),
    )


def _impl_NotesStore_read_events(self):
    """Return active notes that carry an event date, soonest date first.

    Every note with an event date is included so the calendar view can
    place it on its day.
    """
    with self._lock:
        entries = [
            _facade()._note_entry_from_value(value)
            for value in self._read_document()["current_notes"]
        ]
    dated = [entry for entry in entries if entry.event_date_datetime() is not None]
    return sorted(dated, key=lambda entry: entry.event_date_datetime())  # type: ignore[arg-type]


def _impl_NotesStore_read_recurring_events(self):
    """Return the recurring event templates, earliest time of day first.

    Only notes carrying both an ``event_date`` and a readable recurrence rule
    qualify; plain one-off events and undated notes are skipped. Templates are
    ordered by their repeated wall-clock time (then text, so the order is
    stable) because the recurring view reads as a weekly agenda rather than a
    dated list — the template's calendar date is only the rule's start.

    Returns:
        The recurring templates in display order.
    """
    recurring = [entry for entry in self.read_events() if entry.is_recurring()]

    def time_of_day(entry: _facade().NoteEntry) -> tuple[int, int, str]:
        when = entry.event_date_datetime()
        assert when is not None  # read_events only yields dated notes
        return (when.hour, when.minute, entry.text)

    ordered = sorted(recurring, key=time_of_day)
    self.logger.info(
        "notes_store.py:read_recurring_events", count=len(ordered)
    )
    return ordered


def _impl_NotesStore_read_upcoming_events(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
    """Return events landing within ``within`` of ``now``, soonest first.

    An *event* is an active note carrying an ``event_date`` and no deadline
    (see the schema notes); deadlines never surface here. Only events whose
    date falls in the closed window ``[now, now + within]`` are returned, so
    a caller can draw a rolling next-24-hours timeline rather than a whole
    calendar day: an event later tonight and one tomorrow morning both
    qualify, while events already past or beyond the horizon are excluded.

    Recurring templates never surface here: a template is a rule, not a
    single event, so its repeats reach the timeline through
    :meth:`recurring_occurrences` instead.

    Args:
        now: Instant the window is measured from; defaults to the current
            local time. A naive value is interpreted in the local zone.
        within: Length of the look-ahead window (24 hours by default).

    Returns:
        The matching events sorted by event date, soonest first.
    """
    reference = now or _facade().datetime.now().astimezone()
    if reference.tzinfo is None:
        reference = reference.astimezone()
    horizon = reference + within
    upcoming: list[_facade().NoteEntry] = []
    for entry in self.read_events():
        if entry.is_recurring():
            continue  # repeats come from recurring_occurrences
        when = entry.event_date_datetime()
        if when is not None and reference <= when <= horizon:
            upcoming.append(entry)
    self.logger.info(
        "notes_store.py:read_upcoming_events",
        count=len(upcoming),
        within_hours=within.total_seconds() / 3600.0,
    )
    return upcoming


def _impl_NotesStore_read_upcoming_deadlines(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
    """Return active notes whose deadline lands within ``within`` of ``now``.

    A *deadline* note carries a ``deadline`` and no ``event_date`` (a note
    with an event date can never carry a deadline; see the schema notes), so
    this is the complement of :meth:`read_upcoming_events`. Only deadlines in
    the closed window ``[now, now + within]`` are returned, sorted soonest
    first, so the timeline can mark them alongside events over the same
    rolling 24-hour window. Deadlines already past or beyond the horizon are
    excluded.

    Args:
        now: Instant the window is measured from; defaults to the current
            local time. A naive value is interpreted in the local zone.
        within: Length of the look-ahead window (24 hours by default).

    Returns:
        The matching deadline notes sorted by deadline, soonest first.
    """
    reference = now or _facade().datetime.now().astimezone()
    if reference.tzinfo is None:
        reference = reference.astimezone()
    horizon = reference + within
    with self._lock:
        entries = [
            _facade()._note_entry_from_value(value)
            for value in self._read_document()["current_notes"]
        ]
    upcoming: list[_facade().NoteEntry] = []
    for entry in entries:
        if entry.event_date is not None:
            continue  # events surface via read_upcoming_events, not here
        due = entry.deadline_datetime()
        if due is not None and reference <= due <= horizon:
            upcoming.append(entry)
    upcoming.sort(key=lambda entry: entry.deadline_datetime())  # type: ignore[arg-type,return-value]
    self.logger.info(
        "notes_store.py:read_upcoming_deadlines",
        count=len(upcoming),
        within_hours=within.total_seconds() / 3600.0,
    )
    return upcoming


def _impl_NotesStore_project_completion(self):
    """Return done/total counts for every project across the stores.

    "Done" is a task recorded in ``done_notes``; open work is an active
    task in ``current_notes``, ``in_progress_notes``, or ``blocked_notes``
    still waiting to be finished. A note tagged with a project in any of
    these collections counts toward that project's totals, and a note tagged
    with several projects counts once toward each. Untagged notes never
    affect a project's completion. Projects with no tagged notes at all are
    reported with zero done and zero total so the UI can still show them
    sitting at 0%.

    Returns:
        A mapping of stable project id to a :class:`ProjectCompletion` with
        ``done``, ``total``, ``name``, and ``color`` for that project.
    """

    def _match_ids(value: dict[str, _facade().Any]) -> set[str]:
        project = value.get("project")
        return {project} if isinstance(project, str) else set()

    with self._lock:
        document = self._read_document()
        projects = [_facade()._project_from_value(value) for value in document["projects"]]
        done_values = document.get("done_notes", [])
        current_values = document.get("current_notes", [])
        in_progress_values = document.get("in_progress_notes", [])
        blocked_values = document.get("blocked_notes", [])

    totals: dict[str, int] = {}
    done_counts: dict[str, int] = {}
    for project in projects:
        totals[project.id] = 0
        done_counts[project.id] = 0
    for value in done_values:
        for project_id in _match_ids(value):
            if project_id in totals:
                totals[project_id] += 1
                done_counts[project_id] += 1
    for value in current_values:
        for project_id in _match_ids(value):
            if project_id in totals:
                totals[project_id] += 1
    # Tasks promoted into in progress are still open work: they count
    # toward the project's total but are not done. Dropping them from the
    # counter when a task moves out of the todo list hides real work.
    for value in in_progress_values:
        for project_id in _match_ids(value):
            if project_id in totals:
                totals[project_id] += 1
    # Blocked tasks are still open work: they count toward total only so
    # toggling block/unblock does not shift the completion gauge.
    for value in blocked_values:
        for project_id in _match_ids(value):
            if project_id in totals:
                totals[project_id] += 1
    return {
        project.id: _facade().ProjectCompletion(
            project_id=project.id,
            name=project.name,
            color=project.color,
            done=done_counts[project.id],
            total=totals[project.id],
        )
        for project in projects
    }


def _impl_NotesStore_move_project(self, project_id: str, offset: int, *, to_edge: bool=False):
    """Move a project within the persisted list.

    Parameters: self - notes store; project_id - stable project id;
        offset - signed number of rows; to_edge - use the offset's direction to select an edge.
    Returns: the full project list in persisted order.
    """
    print(f"self={self} project_id={project_id} offset={offset} to_edge={to_edge}")
    with self._lock:
        document = self._read_document()
        projects = list(document["projects"])
        index = next(
            (i for i, value in enumerate(projects) if value["id"] == project_id), None
        )
        if index is not None:
            if to_edge and offset != 0:
                target = 0 if offset < 0 else len(projects) - 1
            else:
                target = min(max(index + offset, 0), len(projects) - 1)
            if target != index:
                value = projects.pop(index)
                projects.insert(target, value)
                document["projects"] = projects
                self._write_document(document)
                self._record_change("Reorder projects")
        result = [_facade()._project_from_value(value) for value in projects]
    print(result)
    return result


def _impl_NotesStore_move_tag(self, tag_id: str, offset: int):
    """Shift a tag up or down the ordered list (Alt+Up/Down reorder).

    Args:
        tag_id: Stable id of the tag to move.
        offset: -1 to move toward slot 1, +1 toward the end; clamped.

    Returns:
        The full tag list in its new persisted order.
    """
    with self._lock:
        document = self._read_document()
        tags = list(document["tags"])
        index = next(
            (i for i, value in enumerate(tags) if value["id"] == tag_id), None
        )
        if index is not None:
            target = min(max(index + offset, 0), len(tags) - 1)
            if target != index:
                value = tags.pop(index)
                tags.insert(target, value)
                document["tags"] = tags
                self._write_document(document)
                self._record_change("Reorder tags")
        return [_facade()._tag_from_value(value) for value in tags]


def _impl_NotesStore__move_value_by_id(self, document: dict[str, Any], note_id: str, target_collection: str, *, target_cap: int | None, clear_schedule: bool):
    """Move one raw document entry while the caller holds the path lock.

    Parameters: self - source store; document - locked data; note_id - stable ID;
        target_collection - destination; target_cap - retention limit; clear_schedule - consume timer.
    Returns: the moved note or None when absent.
    """
    print(f"self={object.__repr__(self)} document=<private> {note_id=} {target_collection=} "
          f"{target_cap=} {clear_schedule=}", file=_facade().sys.stderr)
    raw = next(
        (dict(value) for value in document[self.collection] if value["id"] == note_id),
        None,
    )
    if raw is None:
        print(None, file=_facade().sys.stderr)
        return None
    target = _facade()._note_entry_from_value(raw)
    moved = {**raw, **_facade().asdict(target)}
    moved.pop("terminal_launch", None)
    document[self.collection] = [
        value for value in document[self.collection] if value["id"] != target.id
    ]
    if clear_schedule:
        moved["schedule_duration"] = None
        moved["schedule_started_at"] = None
    if target_collection != "blocked_notes":
        moved["blocked_on"] = None
        if moved.get("schedule_duration") and moved.get("schedule_started_at") is None:
            moved["schedule_started_at"] = _facade().datetime.now(_facade().timezone.utc).isoformat(
                timespec="microseconds"
            )
    if target_collection not in _facade()._ACTIVE_COLLECTIONS:
        moved["notify"] = False
        moved["notified_at"] = None
        _facade()._release_chained_children(document, target.id)
    document[target_collection].append(moved)
    if target_cap is not None and len(document[target_collection]) > target_cap:
        document[target_collection] = document[target_collection][-target_cap:]
    result = _facade()._note_entry_from_value(moved)
    print(f"moved={result.id} content=<private>", file=_facade().sys.stderr)
    return result


def _impl_NotesStore__normalize(note: str, *, multiline: bool=False):
    """Normalize note text for persistence.

    Inline compose and newly added notes collapse to one trimmed line.
    External-editor round-trips keep embedded newlines (one trimmed line
    per row, trailing blank rows removed).
    """
    if multiline:
        lines = [" ".join(part.split()) for part in note.splitlines()]
        while lines and not lines[-1]:
            lines.pop()
        return "\n".join(lines).strip()
    return " ".join(note.split())


