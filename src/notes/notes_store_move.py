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
from .notes_store_constants import DUPLICATE_MIN_REPORT_SCORE, DUPLICATE_RANK_LIMIT
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_store")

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
    Parameters: self - notes store; now - reference instant.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> now={now}", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return sorted(
        due,
        key=lambda entry: _facade()._active_sort_key(entry, project_slots, tag_slots),
    )


def _impl_NotesStore_read_events(self):
    """Return active notes that carry an event date, soonest date first.
    Parameters: self - notes store.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private>", file=sys.stderr)
    with self._lock:
        entries = [
            _facade()._note_entry_from_value(value)
            for value in self._read_document()["current_notes"]
        ]
    dated = [entry for entry in entries if entry.event_date_datetime() is not None]
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return sorted(dated, key=lambda entry: entry.event_date_datetime())  # type: ignore[arg-type]


def _impl_NotesStore_read_recurring_events(self):
    """Return the recurring event templates, earliest time of day first.
    Parameters: self - notes store.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private>", file=sys.stderr)
    recurring = [entry for entry in self.read_events() if entry.is_recurring()]

    def time_of_day(entry: _facade().NoteEntry) -> tuple[int, int, str]:
        """Order templates by local time and text.
        Parameters: entry - event template.
        Returns: hour, minute and text.
        """
        if not threading.current_thread().daemon:
            print(f"entry=<private>", file=sys.stderr)
        when = entry.event_date_datetime()
        assert when is not None  # read_events only yields dated notes
        if not threading.current_thread().daemon:
            print("result=<private records>", file=sys.stderr)
        return (when.hour, when.minute, entry.text)

    ordered = sorted(recurring, key=time_of_day)
    self.logger.info(
        "notes_store.py:read_recurring_events", count=len(ordered)
    )
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return ordered


def _impl_NotesStore_read_upcoming_events(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
    """Return events landing within ``within`` of ``now``, soonest first.
    Parameters: self - notes store; now - reference instant; within - look-ahead interval.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> now={now} within={within}", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return upcoming


def _impl_NotesStore_read_upcoming_deadlines(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
    """Return active notes whose deadline lands within ``within`` of ``now``.
    Parameters: self - notes store; now - reference instant; within - look-ahead interval.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> now={now} within={within}", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return upcoming


def _impl_NotesStore_project_completion(self):
    """Return done/total counts for every project across the stores.
    Parameters: self - notes store.
    Returns: completion counts by project.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private>", file=sys.stderr)

    def _match_ids(value: dict[str, _facade().Any]) -> set[str]:
        """Resolve the assigned project identifier.
        Parameters: value - note record.
        Returns: assigned project identifiers.
        """
        if not threading.current_thread().daemon:
            print(f"value=<private>", file=sys.stderr)
        project = value.get("project")
        if not threading.current_thread().daemon:
            print("result=<private records>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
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
    Parameters: self - notes store; project_id - stable project identifier; offset - signed displacement; to_edge - move to nearest requested edge.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> offset={offset} to_edge={to_edge}", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _impl_NotesStore_move_tag(self, tag_id: str, offset: int):
    """Shift a tag up or down the ordered list (Alt+Up/Down reorder).
    Parameters: self - notes store; tag_id - stable tag identifier; offset - signed displacement.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> tag_id=<private> offset={offset}", file=sys.stderr)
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
        if not threading.current_thread().daemon:
            print("result=<private records>", file=sys.stderr)
        return [_facade()._tag_from_value(value) for value in tags]


def _impl_NotesStore__move_value_by_id(self, document: dict[str, Any], note_id: str, target_collection: str, *, target_cap: int | None, clear_schedule: bool):
    """Move one raw document entry while the caller holds the path lock.
    Parameters: self - notes store; document - locked document; note_id - stable note identifier; target_collection - destination collection; target_cap - optional destination limit; clear_schedule - remove schedule metadata.
    Returns: moved note or None.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> document=<private> note_id=<private> target_collection={target_collection} target_cap={target_cap} clear_schedule={clear_schedule}", file=sys.stderr)
    raw = next(
        (dict(value) for value in document[self.collection] if value["id"] == note_id),
        None,
    )
    if raw is None:
        if not threading.current_thread().daemon:
            print("result=<private records>", file=sys.stderr)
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
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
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


