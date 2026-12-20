"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): read.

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

from .notes_store_EventOccurrence import EventOccurrence
from .notes_store_GithubActivityEntry import GithubActivityEntry
from .notes_store_GroupEntry import GroupEntry
from .notes_store_NoteEntry import NoteEntry
from .notes_store_ProjectEntry import ProjectEntry
from .notes_store_TagEntry import TagEntry
from .notes_store_WorkspacePlacement import WorkspacePlacement


def _impl_NotesStore_recurring_occurrences(self, start: datetime, end: datetime):
    """Expand every recurring event into instances inside ``[start, end]``.

    Each template fires on the weekdays its rule names, repeating the
    template's wall-clock time of day. Because the time of day is reapplied
    per calendar day (rather than adding multiples of 24 hours), instances
    stay at the intended local time across a daylight-saving shift. The
    template's own ``event_date`` bounds the rule's beginning, so weeks
    before it stay empty; the rule has no end.

    Args:
        start: Inclusive window start. A naive value is read as local time.
        end: Inclusive window end. A naive value is read as local time.

    Returns:
        Instances sorted by start time, then by note text so instances
        sharing a slot keep a stable order. Empty when ``end`` precedes
        ``start`` or no template fires in the window.
    """
    window_start = start if start.tzinfo else start.astimezone()
    window_end = end if end.tzinfo else end.astimezone()
    occurrences: list[_facade().EventOccurrence] = []
    if window_end < window_start:
        self.logger.warning(
            "notes_store.py:recurring_occurrences.empty_window",
            start=window_start.isoformat(timespec="minutes"),
            end=window_end.isoformat(timespec="minutes"),
        )
        return occurrences
    for entry in self.read_recurring_events():
        template = entry.event_date_datetime()
        if template is None:  # pragma: no cover - read_events guarantees this
            continue
        rule = entry.recurrence_rule()
        if rule is None:  # pragma: no cover - read_recurring_events filters
            continue
        duration = entry.event_duration()
        # Optional user-set bounds decide which days the rule may fire on.
        # An explicit "from day X" is authoritative and *replaces* the
        # template's own day as the floor (so a rule can start before the
        # day it was created on); without it the template day stays the
        # floor, as it always has. "until day X" only ever lowers the last
        # day, and an inverted pair simply yields nothing.
        rule_start = entry.recurrence_start_date()
        rule_end = entry.recurrence_end_date()
        floor = (
            window_start.astimezone(template.tzinfo)
            if rule_start is not None
            else max(window_start, template).astimezone(template.tzinfo)
        )
        day = floor.date()
        last_day = window_end.astimezone(template.tzinfo).date()
        if rule_start is not None:
            day = max(day, rule_start)
        if rule_end is not None:
            last_day = min(last_day, rule_end)
        while day <= last_day:
            if rule.matches(day):
                moment = _facade().datetime.combine(
                    day, template.timetz()
                ).astimezone(template.tzinfo)
                after_floor = rule_start is not None or moment >= template
                if window_start <= moment <= window_end and after_floor:
                    occurrences.append(
                        _facade().EventOccurrence(
                            entry=entry,
                            start=moment,
                            end=moment + duration if duration else None,
                        )
                    )
            day += _facade().timedelta(days=1)
    occurrences.sort(key=lambda item: (item.start, item.entry.text))
    self.logger.info(
        "notes_store.py:recurring_occurrences",
        count=len(occurrences),
        start=window_start.isoformat(timespec="minutes"),
        end=window_end.isoformat(timespec="minutes"),
    )
    return occurrences


def _impl_NotesStore_read_past_events(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
    """Return events whose start falls in the past window ending at ``now``.

    Same event definition as :meth:`read_upcoming_events` (active note with
    an ``event_date`` and no deadline). Only events in the closed window
    ``[now - within, now]`` are returned, sorted soonest-past first (oldest
    of the window first), so a rolling past-24h / past-48h timeline can
    place them left-to-right from furthest past toward *now*. Recurring
    templates are skipped for the same reason as in
    :meth:`read_upcoming_events`.

    Args:
        now: Instant the window ends at; defaults to the current local time.
            A naive value is interpreted in the local zone.
        within: Length of the look-back window (24 hours by default).

    Returns:
        The matching events sorted by event date, oldest first.
    """
    reference = now or _facade().datetime.now().astimezone()
    if reference.tzinfo is None:
        reference = reference.astimezone()
    floor = reference - within
    past: list[_facade().NoteEntry] = []
    for entry in self.read_events():
        if entry.is_recurring():
            continue  # repeats come from recurring_occurrences
        when = entry.event_date_datetime()
        if when is not None and floor <= when <= reference:
            past.append(entry)
    self.logger.info(
        "notes_store.py:read_past_events",
        count=len(past),
        within_hours=within.total_seconds() / 3600.0,
    )
    return past


def _impl_NotesStore_read_past_deadlines(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
    """Return deadline notes whose due instant falls in the past window.

    Complement of :meth:`read_upcoming_deadlines`: active notes with a
    ``deadline`` and no ``event_date``, limited to the closed window
    ``[now - within, now]`` and sorted oldest first so the past timeline
    can place them alongside past events over the same rolling span.

    Args:
        now: Instant the window ends at; defaults to the current local time.
            A naive value is interpreted in the local zone.
        within: Length of the look-back window (24 hours by default).

    Returns:
        The matching deadline notes sorted by deadline, oldest first.
    """
    reference = now or _facade().datetime.now().astimezone()
    if reference.tzinfo is None:
        reference = reference.astimezone()
    floor = reference - within
    with self._lock:
        entries = [
            _facade()._note_entry_from_value(value)
            for value in self._read_document()["current_notes"]
        ]
    past: list[_facade().NoteEntry] = []
    for entry in entries:
        if entry.event_date is not None:
            continue  # events surface via read_past_events, not here
        due = entry.deadline_datetime()
        if due is not None and floor <= due <= reference:
            past.append(entry)
    past.sort(key=lambda entry: entry.deadline_datetime())  # type: ignore[arg-type,return-value]
    self.logger.info(
        "notes_store.py:read_past_deadlines",
        count=len(past),
        within_hours=within.total_seconds() / 3600.0,
    )
    return past


def _impl_NotesStore_read_projects(self):
    """Read project tags with ACC's shared workspace assignments.

    Parameters: self - notes store instance.
    Returns: project entries in persisted quick-assign order.
    """
    print(f"self={object.__repr__(self)}")
    with self._lock:
        rows = self._read_document()["projects"]
    # Git configuration and GitHub visibility may take seconds to resolve.
    result = [self._sanitized_project_vibe(_facade()._project_from_value(value)) for value in rows]
    print(result)
    return result


def _impl_NotesStore_read_github_activity(self):
    """Return valid GitHub activity records in oldest-to-newest order."""
    with self._lock:
        raw = self._read_document().get("github_activity", [])
    if not isinstance(raw, list):
        return []
    return [entry for value in raw if (entry := _facade()._github_activity_from_value(value))]


def _impl_NotesStore_read_github_activity_snapshots(self):
    """Return validated actor baselines keyed by GitHub repository slug."""
    with self._lock:
        raw = self._read_document().get("github_activity_snapshots", {})
    if not isinstance(raw, dict):
        return {}
    snapshots: dict[str, dict[str, dict[str, str]]] = {}
    for repository, value in raw.items():
        if not isinstance(repository, str) or not isinstance(value, dict):
            continue
        stars = value.get("stars")
        forks = value.get("forks")
        if not isinstance(stars, dict) or not isinstance(forks, dict):
            continue
        if not all(
            isinstance(username, str) and isinstance(timestamp, str)
            for actors in (stars, forks)
            for username, timestamp in actors.items()
        ):
            continue
        snapshots[repository] = {
            "stars": dict(stars),
            "forks": dict(forks),
        }
    return snapshots


def _impl_NotesStore_read_workspace_placement(self, workspace: int):
    """Return monitor/tile settings for one 1-based workspace."""
    resolved = _facade().normalize_workspace(workspace)
    if resolved is None:
        return _facade().WorkspacePlacement()
    with self._lock:
        document = self._read_document()
        raw = document.get("workspace_placements") or {}
        entry = raw.get(str(resolved), {}) if isinstance(raw, dict) else {}
        if not isinstance(entry, dict):
            return _facade().WorkspacePlacement()
        monitor = _facade().normalize_monitor(entry.get("monitor"))
        tile = _facade().normalize_tile_mode(entry.get("tile"))
        return _facade().WorkspacePlacement(monitor=monitor, tile=tile)


def _impl_NotesStore_read_workspace_placements(self):
    """Return every saved workspace placement from one document read.

    Parameters: self - the notes store.
    Returns: monitor and tile settings keyed by 1-based workspace number.
    """
    print(f"self={object.__repr__(self)}")
    with self._lock:
        document = self._read_document()
        raw = document.get("workspace_placements") or {}
    placements: dict[int, _facade().WorkspacePlacement] = {}
    if isinstance(raw, dict):
        for key, entry in raw.items():
            try:
                number = int(key)
            except (TypeError, ValueError):
                continue
            try:
                resolved = _facade().normalize_workspace(number)
            except ValueError:
                continue
            if resolved is None or not isinstance(entry, dict):
                continue
            try:
                monitor = _facade().normalize_monitor(entry.get("monitor"))
                tile = _facade().normalize_tile_mode(entry.get("tile"))
            except ValueError:
                continue
            placements[resolved] = _facade().WorkspacePlacement(monitor=monitor, tile=tile)
    print(placements)
    return placements


def _impl_NotesStore_read_groups(self):
    """Return all project groups in their persisted order."""
    with self._lock:
        return [_facade()._group_from_value(value) for value in self._read_document()["groups"]]


def _impl_NotesStore_read_chronotype_sort(self):
    """Return whether the chronotype sort (F11) was left on in the last session.

    Like the bench flag this is additive metadata (no schema bump):
    documents written before the chronotype sort existed simply lack the
    key. Any non-boolean value is treated as ``False`` so a hand-edited
    file cannot wedge the list into an energy ordering the user cannot
    explain.
    """
    with self._lock:
        value = self._read_document().get("chronotype_sort")
    return value is True


def _impl_NotesStore_read_bench_revealed(self):
    """Return whether the bench (F7) was left revealed in the last session.

    The flag is additive metadata (no schema bump): documents written before
    the bench existed simply lack the key. Any non-boolean value is treated
    as ``False`` so a hand-edited file cannot wedge the list open.
    """
    with self._lock:
        value = self._read_document().get("bench_revealed")
    return value is True


def _impl_NotesStore_read_browse_filters(self):
    """Return the persisted browse-list filter selections.

    Unknown project, group, and tag ids are dropped so renamed or deleted
    metadata cannot leave a stale filter behind.
    """
    with self._lock:
        document = self._read_document()
        project_ids = {value["id"] for value in document["projects"]}
        tag_ids = {value["id"] for value in document["tags"]}
        group_ids = {value["id"] for value in document["groups"]}
        state = _facade().BrowseFilterState.from_dict(document.get("browse_filters"))
        state.projects = [item for item in state.projects if item in project_ids or item == _facade().FILTER_NONE]
        state.groups = [item for item in state.groups if item in group_ids or item == _facade().FILTER_NONE]
        state.tags = [item for item in state.tags if item in tag_ids or item == _facade().FILTER_NONE]
        return state


def _impl_NotesStore_read_workspace_filter_modes(self):
    """Return the persisted Ctrl+W view choice per 1-based workspace.

    The additive ``workspace_filter_modes`` key maps digit workspace keys
    to whether that desktop includes unprojected notes (Ctrl+Shift+W).
    Missing entries mean the filter is off there. Malformed keys or values
    are ignored defensively so a hand-edited or newer document cannot wedge
    the browse list; unknown top-level fields elsewhere stay untouched.
    """
    with self._lock:
        raw = self._read_document().get("workspace_filter_modes")
    modes: dict[int, bool] = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            if not isinstance(key, str) or not key.isdigit():
                continue
            workspace = int(key)
            if not 1 <= workspace <= _facade().WORKSPACE_COUNT or not isinstance(value, bool):
                continue
            modes[workspace] = value
    return modes


def _impl_NotesStore_read_workspace_filter(self, workspace: int):
    """Return the saved project filter for one 1-based workspace.

    Unknown project ids are dropped on read (mirroring
    :meth:`read_browse_filters`) so hidden-then-deleted metadata cannot
    resurface. An empty set means the workspace shows every note.
    """
    resolved = _facade().normalize_workspace(workspace)
    if resolved is None:
        return set()
    with self._lock:
        document = self._read_document()
        project_ids = {value["id"] for value in document["projects"]}
        raw = document.get("workspace_filters") or {}
        values = raw.get(str(resolved), []) if isinstance(raw, dict) else []
        return {
            value
            for value in values
            if isinstance(value, str)
            and (value in project_ids or value == _facade().FILTER_NONE)
        }


def _impl_NotesStore_read_tags(self):
    """Return all tags in their persisted (quick-assign) order."""
    with self._lock:
        return [_facade()._tag_from_value(value) for value in self._read_document()["tags"]]


def _impl_NotesStore_read_daily_entries(self):
    """Return this collection's daily tasks in stable display order.

    Ordering follows the active-list sort so a task keeps the same 1-10 slot
    (and numpad key) regardless of its done state; being done only changes
    how it renders, never where it sits.
    """
    with self._lock:
        entries = [
            _facade()._note_entry_from_value(value)
            for value in self._read_document()[self.collection]
            if value.get("daily")
        ]
    return self._sort_active_entries(entries)


def _impl_NotesStore__read_document(self):
    """Read notes and resolve shared project metadata without writing on read.

    Parameters: self - notes store instance.
    Returns: validated notes fields carrying the effective project catalog.
    """
    print(f"self={object.__repr__(self)}", file=_facade().sys.stderr)
    cached = self._cached_document()
    if cached is not None:
        result = _facade().attach_projects(_facade().ProjectDocument(cached), str(self.path))
        print("document=<private>", file=_facade().sys.stderr)
        return result
    try:
        raw = self.path.read_text(encoding="utf-8")
    except FileNotFoundError:
        document = self._legacy_document()
        if any(document[name] for name in _facade().COLLECTIONS):
            self.logger.info(
                "notes_store.py:migrate_legacy_text",
                current_count=len(document["current_notes"]),
                used_count=len(document["used_notes"]),
            )
            self._write_document(document)
        self._remember_document(document)
        result = _facade().attach_projects(_facade().ProjectDocument(document), str(self.path))
        print("document=<private>", file=_facade().sys.stderr)
        return result
    except OSError as error:
        self.logger.error("notes_store.py:read", path=str(self.path), error=str(error))
        raise

    try:
        document = _facade().json.loads(raw)
    except _facade().json.JSONDecodeError as error:
        self.logger.error("notes_store.py:decode", path=str(self.path), error=str(error))
        raise ValueError(f"invalid notes JSON at {self.path}: {error}") from error
    if isinstance(document, dict) and document.get("version") == _facade().LEGACY_SCHEMA_VERSION:
        document = self._migrate_v1(document)
        self._write_document(document)
        self.logger.info("notes_store.py:migrate_v1", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V2_SCHEMA_VERSION:
        document = self._migrate_v2(document)
        self.logger.info("notes_store.py:migrate_v2", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V3_SCHEMA_VERSION:
        document = self._migrate_v3(document)
        self.logger.info("notes_store.py:migrate_v3", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V4_SCHEMA_VERSION:
        document = self._migrate_v4(document)
        self.logger.info("notes_store.py:migrate_v4", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V5_SCHEMA_VERSION:
        document = self._migrate_v5(document)
        self.logger.info("notes_store.py:migrate_v5", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V6_SCHEMA_VERSION:
        document = self._migrate_v6(document)
        self.logger.info("notes_store.py:migrate_v6", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V7_SCHEMA_VERSION:
        document = self._migrate_v7(document)
        self.logger.info("notes_store.py:migrate_v7", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V8_SCHEMA_VERSION:
        document = self._migrate_v8(document)
        self.logger.info("notes_store.py:migrate_v8", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V9_SCHEMA_VERSION:
        document = self._migrate_v9(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v9", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V10_SCHEMA_VERSION:
        document = self._migrate_v10(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v10", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V11_SCHEMA_VERSION:
        document = self._migrate_v11(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v11", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V12_SCHEMA_VERSION:
        document = self._migrate_v12(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v12", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V13_SCHEMA_VERSION:
        document = self._migrate_v13(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v13", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V14_SCHEMA_VERSION:
        document = self._migrate_v14(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v14", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V15_SCHEMA_VERSION:
        document = self._migrate_v15(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v15", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V16_SCHEMA_VERSION:
        document = self._migrate_v16(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v16", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V17_SCHEMA_VERSION:
        document = self._migrate_v17(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v17", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V18_SCHEMA_VERSION:
        document = self._migrate_v18(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v18", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V19_SCHEMA_VERSION:
        document = self._migrate_v19(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v19", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V20_SCHEMA_VERSION:
        document = self._migrate_v20(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v20", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V21_SCHEMA_VERSION:
        document = self._migrate_v21(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v21", path=str(self.path))
    if isinstance(document, dict) and document.get("version") == _facade().V22_SCHEMA_VERSION:
        document = self._migrate_v22(document)
        self._write_document(document, validate=False)
        self.logger.info("notes_store.py:migrate_v22", path=str(self.path))
    self._validate_document(document)
    self._remember_document(document)
    result = _facade().attach_projects(_facade().ProjectDocument(document), str(self.path))
    print("document=<private>", file=_facade().sys.stderr)
    return result


def _impl_NotesStore__read_legacy_lines(self, path: Path | None):
    """Read legacy entries using the exact normalization of the old store."""
    if path is None:
        return []
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as error:
        self.logger.error("notes_store.py:read_legacy", path=str(path), error=str(error))
        raise
    return [line.strip() for line in raw.splitlines() if line.strip()]


def _impl_NotesStore__record_change(self, message: str):
    if self.sync is not None:
        self.sync.record_change(message)


