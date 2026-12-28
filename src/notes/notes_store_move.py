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
from ..native import review_module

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
    result = review_module().due_notes(
        _facade(), entries, instant, self._project_slot_map(document), self._tag_slot_map(document)
    )
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _current_entries(store):
    """Snapshot active calendar entries while holding the document lock.
    Parameters: store - notes store.
    Returns: decoded current notes.
    """
    if not threading.current_thread().daemon:
        print("store=<private>", file=sys.stderr)
    with store._lock:
        result = [_facade()._note_entry_from_value(row) for row in store._read_document()["current_notes"]]
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _impl_NotesStore_read_events(self):
    """Return active notes that carry an event date, soonest date first.
    Parameters: self - notes store.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private>", file=sys.stderr)
    result = review_module().event_notes(_current_entries(self), False)
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _impl_NotesStore_read_recurring_events(self):
    """Return the recurring event templates, earliest time of day first.
    Parameters: self - notes store.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private>", file=sys.stderr)
    result = review_module().event_notes(self.read_events(), True)
    self.logger.info("notes_store.py:read_recurring_events", count=len(result))
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _impl_NotesStore_read_upcoming_events(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
    """Return events landing within ``within`` of ``now``, soonest first.
    Parameters: self - notes store; now - reference instant; within - look-ahead interval.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> now={now} within={within}", file=sys.stderr)
    result = review_module().upcoming_notes(_facade(), self.read_events(), now, within, False)
    self.logger.info(
        "notes_store.py:read_upcoming_events", count=len(result), within_hours=within.total_seconds() / 3600.0
    )
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _impl_NotesStore_read_upcoming_deadlines(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
    """Return active notes whose deadline lands within ``within`` of ``now``.
    Parameters: self - notes store; now - reference instant; within - look-ahead interval.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> now={now} within={within}", file=sys.stderr)
    result = review_module().upcoming_notes(_facade(), _current_entries(self), now, within, True)
    self.logger.info(
        "notes_store.py:read_upcoming_deadlines", count=len(result), within_hours=within.total_seconds() / 3600.0
    )
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _impl_NotesStore_project_completion(self):
    """Return done/total counts for every project across the stores.
    Parameters: self - notes store.
    Returns: completion counts by project.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private>", file=sys.stderr)
    with self._lock:
        result = review_module().completion_counts(_facade(), self._read_document())
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _impl_NotesStore_move_project(self, project_id: str, offset: int, *, to_edge: bool=False):
    """Move a project within the persisted list.
    Parameters: self - notes store; project_id - stable project identifier; offset - signed displacement; to_edge - move to nearest requested edge.
    Returns: ordered matching records.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> offset={offset} to_edge={to_edge}", file=sys.stderr)
    with self._lock:
        result = review_module().reorder_catalog(
            _facade(), self, self._read_document(), True, project_id, offset, to_edge
        )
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
        result = review_module().reorder_catalog(
            _facade(), self, self._read_document(), False, tag_id, offset, False
        )
    if not threading.current_thread().daemon:
        print("result=<private records>", file=sys.stderr)
    return result


def _impl_NotesStore__move_value_by_id(self, document: dict[str, Any], note_id: str, target_collection: str, *, target_cap: int | None, clear_schedule: bool):
    """Move one raw document entry while the caller holds the path lock.
    Parameters: self - notes store; document - locked document; note_id - stable note identifier; target_collection - destination collection; target_cap - optional destination limit; clear_schedule - remove schedule metadata.
    Returns: moved note or None.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> document=<private> note_id=<private> target_collection={target_collection} target_cap={target_cap} clear_schedule={clear_schedule}", file=sys.stderr)
    result = review_module().move_record(
        _facade(), document, self.collection, note_id, target_collection, target_cap, clear_schedule
    )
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


