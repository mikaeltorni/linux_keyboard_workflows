"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): normalize.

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
from .notes_store_RecurrenceRule import RecurrenceRule
from .notes_store_TagEntry import TagEntry


def _prune_browse_filters(document: dict[str, Any]) -> None:
    """Drop browse-filter ids that no longer exist in projects, groups, or tags."""
    project_ids = {value["id"] for value in document.get("projects", [])}
    tag_ids = {value["id"] for value in document.get("tags", [])}
    group_ids = {value["id"] for value in document.get("groups", [])}
    state = _facade().BrowseFilterState.from_dict(document.get("browse_filters"))
    state.projects = [item for item in state.projects if item in project_ids or item == _facade().FILTER_NONE]
    state.groups = [item for item in state.groups if item in group_ids or item == _facade().FILTER_NONE]
    state.tags = [item for item in state.tags if item in tag_ids or item == _facade().FILTER_NONE]
    document["browse_filters"] = state.as_dict()
    _facade()._prune_workspace_filters(document)

def _rewrite_project_id_in_filters(
    document: dict[str, Any], source_id: str, destination_id: str
) -> None:
    """Replace ``source_id`` with ``destination_id`` in browse/workspace filters.

    Used by project merge so selections that pointed at the absorbed project
    keep the surviving destination instead of being dropped. When both ids
    already appear, the source entry is removed so the destination is not
    duplicated. Other filter categories (groups, tags) are left untouched.

    Args:
        document: Shared notes document dict (mutated in place).
        source_id: Project id being absorbed.
        destination_id: Surviving project id that replaces ``source_id``.
    """
    state = _facade().BrowseFilterState.from_dict(document.get("browse_filters"))
    rewritten: list[str] = []
    for item in state.projects:
        if item == source_id:
            if destination_id not in rewritten:
                rewritten.append(destination_id)
        elif item not in rewritten:
            rewritten.append(item)
    state.projects = rewritten
    document["browse_filters"] = state.as_dict()

    raw = document.get("workspace_filters")
    if not isinstance(raw, dict):
        document["workspace_filters"] = {}
        return
    rewritten_ws: dict[str, list[str]] = {}
    for key, values in raw.items():
        if not isinstance(values, list):
            continue
        kept: list[str] = []
        for item in values:
            if not isinstance(item, str):
                continue
            if item == source_id:
                if destination_id not in kept:
                    kept.append(destination_id)
            elif item not in kept:
                kept.append(item)
        if kept:
            rewritten_ws[key] = kept
    document["workspace_filters"] = rewritten_ws

def _prune_workspace_filters(document: dict[str, Any]) -> None:
    """Drop workspace-filter project ids that no longer exist.

    A workspace whose saved selection prunes down to nothing loses its entry
    entirely, so an empty mapping always means "no filter saved" and stale
    keys never linger in ``notes.json``.
    """
    project_ids = {value["id"] for value in document.get("projects", [])}
    raw = document.get("workspace_filters")
    pruned: dict[str, list[str]] = {}
    if isinstance(raw, dict):
        for key, values in raw.items():
            if not isinstance(values, list):
                continue
            kept = [
                item
                for item in values
                if isinstance(item, str)
                and (item in project_ids or item == _facade().FILTER_NONE)
            ]
            if kept:
                pruned[key] = kept
    document["workspace_filters"] = pruned

def _note_entry_from_value(value: dict[str, Any]) -> NoteEntry:
    """Build a local note view while ignoring fields owned by newer worktrees.

    The raw dictionary remains authoritative for persistence. Filtering only
    at the dataclass boundary lets older checkouts read additive note metadata
    without requiring every worktree to deploy the same model first.
    """
    return _facade().NoteEntry(
        **{name: value[name] for name in _facade()._NOTE_ENTRY_FIELDS if name in value}
    )

def _ranked_duplicates(
    text: str,
    pairs: list[tuple[str, NoteEntry]],
    *,
    limit: int,
    min_score: float,
) -> list["NoteDuplicate"]:
    """Rank ``(collection, note)`` pairs against ``text`` as duplicate results.

    Shared by the write-time similarity report and the read-only preview scan
    so both surface identical scores and ordering.

    Args:
        text: Candidate note text.
        pairs: ``(collection_name, NoteEntry)`` candidates to compare against.
        limit: Maximum number of matches to keep.
        min_score: Lowest similarity still worth keeping.

    Returns:
        :class:`NoteDuplicate` results sorted by descending similarity.
    """
    matches = _facade()._rank_similar(
        text,
        pairs,
        limit=limit,
        min_score=min_score,
        key=lambda pair: pair[1].text,
    )
    return [
        _facade().NoteDuplicate(note=match.item[1], collection=match.item[0], score=match.score)
        for match in matches
    ]

def _tag_from_value(value: dict[str, Any]) -> TagEntry:
    return _facade().TagEntry(
        id=value["id"],
        name=value["name"],
        color=tuple(value["color"]),
    )

def _project_from_value(value: dict[str, Any]) -> ProjectEntry:
    raw_hidden = value.get("hidden", False)
    return _facade().ProjectEntry(
        id=value["id"],
        name=value["name"],
        color=tuple(value["color"]),
        path=value.get("path"),
        hidden=bool(raw_hidden),
        workspace=_facade().normalize_workspace(value.get("workspace")),
        vibe=bool(value.get("vibe", False)),
        cannot_one_agent=bool(value.get("cannot_one_agent", False)),
        label=_facade().normalize_project_label(value.get("label")),
        agent_codex_instance=(
            value.get("agent_codex_instance")
            if type(value.get("agent_codex_instance")) is int
            and value["agent_codex_instance"] > 0 else None
        ),
    )

def _parse_datetime(value: str) -> datetime:
    parsed = _facade().datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("note timestamps must include a timezone")
    return parsed

def _parse_recurrence_rule(value: str) -> RecurrenceRule:
    """Parse any supported rule string into a :class:`RecurrenceRule`.

    Args:
        value: A stored rule such as ``"weekly:MO,WE"``, ``"monthly:1,15"``, or
            ``"yearly:03-15"``.

    Returns:
        The parsed rule, with its selection deduplicated and sorted.

    Raises:
        ValueError: The frequency is unsupported, the selection is empty, or a
            token is not a valid weekday code / day number / ``MM-DD`` pair.
    """
    if not isinstance(value, str):
        raise ValueError("recurrence must be a <frequency>:<selection> rule")
    prefix, separator, selection = value.partition(":")
    kind = prefix.strip().lower()
    if not separator:
        raise ValueError(f"unsupported recurrence rule: {value!r}")
    tokens = [token.strip() for token in selection.split(",") if token.strip()]
    if not tokens:
        raise ValueError("recurrence must name at least one day")
    if kind == _facade()._RECURRENCE_MONTHLY_PREFIX:
        monthdays: set[int] = set()
        for token in tokens:
            if not token.isdigit() or not 1 <= int(token) <= 31:
                raise ValueError(f"invalid monthly recurrence day: {token!r}")
            monthdays.add(int(token))
        return _facade().RecurrenceRule(kind=kind, monthdays=tuple(sorted(monthdays)))
    if kind == _facade()._RECURRENCE_YEARLY_PREFIX:
        yeardays: set[tuple[int, int]] = set()
        for token in tokens:
            month_text, dash, day_text = token.partition("-")
            if not dash or not month_text.isdigit() or not day_text.isdigit():
                raise ValueError(f"invalid yearly recurrence day: {token!r}")
            month, day = int(month_text), int(day_text)
            if not 1 <= month <= 12 or not 1 <= day <= 31:
                raise ValueError(f"invalid yearly recurrence day: {token!r}")
            yeardays.add((month, day))
        return _facade().RecurrenceRule(kind=kind, yeardays=tuple(sorted(yeardays)))
    if kind != _facade()._RECURRENCE_WEEKLY_PREFIX:
        raise ValueError(f"unsupported recurrence rule: {value!r}")
    weekdays: set[int] = set()
    for token in tokens:
        code = token.upper()
        if code not in _facade().RECURRENCE_WEEKDAY_CODES:
            raise ValueError(f"unknown recurrence weekday: {token!r}")
        weekdays.add(_facade().RECURRENCE_WEEKDAY_CODES.index(code))
    return _facade().RecurrenceRule(kind=kind, weekdays=tuple(sorted(weekdays)))

def _parse_recurrence(value: str) -> tuple[int, ...]:
    """Parse a ``"weekly:MO,WE,FR"`` rule into sorted weekday indexes.

    Args:
        value: A recurrence rule string.

    Returns:
        Deduplicated ``datetime.weekday()`` indexes in Monday-first order.

    Raises:
        ValueError: The rule is not ``weekly:`` prefixed, names no weekday, or
            contains a code outside :data:`RECURRENCE_WEEKDAY_CODES`.
    """
    rule = _facade()._parse_recurrence_rule(value)
    if rule.kind != _facade()._RECURRENCE_WEEKLY_PREFIX:
        raise ValueError(f"not a weekly recurrence rule: {value!r}")
    return rule.weekdays

def _parse_recurrence_bound(value: str | None) -> date | None:
    """Parse a stored ``YYYY-MM-DD`` recurrence bound into a date.

    Args:
        value: The stored bound, or ``None`` when the rule is unbounded on that
            side.

    Returns:
        The parsed date, or ``None`` when ``value`` is empty or unreadable by
        this checkout. Unreadable values are ignored rather than raised so a
        bound written by a newer worktree cannot crash expansion (see AGENTS.md
        "Shared Notes Store Compatibility").
    """
    if not value or not isinstance(value, str):
        return None
    try:
        return _facade().date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None

def _normalize_recurrence(
    value: str | Iterable[int] | None,
) -> str | None:
    """Normalize a recurrence selection into the stored rule form.

    Args:
        value: ``None``, a rule string such as ``"weekly:tu,th"``,
            ``"monthly:1,15"``, or ``"yearly:03-15"``, or an iterable of
            ``datetime.weekday()`` indexes (the weekly shorthand the weekday
            toggles use). An empty iterable or string clears the rule.

    Returns:
        The canonical rule string, or ``None`` when the selection is empty (the
        event becomes a plain one-off).

    Raises:
        ValueError: A rule string is malformed, names an unsupported frequency,
            or a weekday index is not 0-6.
    """
    if value is None:
        return None
    if isinstance(value, str):
        if not value.strip():
            return None
        return _facade()._parse_recurrence_rule(value).canonical()
    else:
        weekdays = set()
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int):
                raise ValueError("recurrence weekdays must be integers 0-6")
            if not 0 <= item < len(_facade().RECURRENCE_WEEKDAY_CODES):
                raise ValueError(f"recurrence weekday out of range: {item!r}")
            weekdays.add(item)
        if not weekdays:
            return None
        weekdays = tuple(sorted(weekdays))
    codes = ",".join(_facade().RECURRENCE_WEEKDAY_CODES[index] for index in weekdays)
    return f"{_facade()._RECURRENCE_WEEKLY_PREFIX}:{codes}"

def recurrence_label(value: str | None) -> str:
    """Render a recurrence rule as a short human-readable phrase.

    Args:
        value: A stored recurrence rule, or ``None``.

    Returns:
        A label such as ``"Mon, Wed, Fri"``, ``"Monthly 1., 15."``, or
        ``"Yearly 15.03."``; an empty string when there is no
        readable rule. Shared by the recurring tab header, the compose hint, and
        the calendar legend so the wording never drifts between surfaces.
    """
    if not value:
        return ""
    try:
        rule = _facade()._parse_recurrence_rule(value)
    except ValueError:
        return ""
    if rule.kind == _facade()._RECURRENCE_MONTHLY_PREFIX:
        return "Monthly " + ", ".join(f"{day}." for day in rule.monthdays)
    if rule.kind == _facade()._RECURRENCE_YEARLY_PREFIX:
        return "Yearly " + ", ".join(
            f"{day}.{month:02d}." for month, day in rule.yeardays
        )
    return ", ".join(_facade().RECURRENCE_WEEKDAY_LABELS[index] for index in rule.weekdays)

def recurrence_window_label(start: str | None, end: str | None) -> str:
    """Render optional recurrence bounds as a short ``dd.mm.yyyy`` phrase.

    Args:
        start: Stored ``recurrence_start``, or ``None`` for an open start.
        end: Stored ``recurrence_end``, or ``None`` for an open end.

    Returns:
        ``"from 01.08.2026"``, ``"until 31.08.2026"``, ``"01.08.2026 →
        31.08.2026"``, or an empty string when the rule is unbounded. Shared by
        every surface that shows a rule so the wording never drifts.
    """
    first = _facade()._parse_recurrence_bound(start)
    last = _facade()._parse_recurrence_bound(end)
    if first is not None and last is not None:
        return f"{first:%d.%m.%Y} → {last:%d.%m.%Y}"
    if first is not None:
        return f"from {first:%d.%m.%Y}"
    if last is not None:
        return f"until {last:%d.%m.%Y}"
    return ""

def _parse_notify_before(value: str) -> timedelta:
    """Parse a normalized ``HH:MM:SS`` notify-before duration."""
    parts = value.split(":")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError("notify_before must be HH:MM:SS")
    hours, minutes, seconds = (int(part) for part in parts)
    if not (0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError("notify_before minutes and seconds must be 0-59")
    return _facade().timedelta(hours=hours, minutes=minutes, seconds=seconds)

def _normalize_notify_before(value: str | timedelta | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, _facade().timedelta):
        if value < _facade().timedelta(0):
            raise ValueError("notify_before must not be negative")
        total = int(value.total_seconds())
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    if not isinstance(value, str):
        raise ValueError("notify_before must be HH:MM:SS or a timedelta")
    duration = _facade()._parse_notify_before(value)
    return _facade()._normalize_notify_before(duration)

def sort_by_last_edited(entries: Iterable[NoteEntry]) -> list[NoteEntry]:
    """Return ``entries`` re-ordered most recently edited first.

    This is the single source of truth for the last-edited ordering the notes
    overlay applies when its F10 sort mode is on. It deliberately ignores every
    term the normal active sort uses — pin, priority, deadline, project/tag
    slot — so the answer to "what did I touch last?" is never reshuffled by a
    pinned or high-priority note. Callers apply it per list, so each section
    (in progress / scheduled / todo / blocked) is ordered independently and
    notes never migrate between sections.

    Notes written before ``edited_at`` existed (and notes never edited since)
    fall back to their creation time via :meth:`NoteEntry.edited_at_datetime`,
    which keeps the ordering total instead of clustering untouched notes at one
    end.

    Ties (identical stamps, e.g. bulk-imported notes) are broken by note id so
    the order stays stable between reads rather than flickering per render.

    Args:
        entries: The notes to order. Not mutated; any iterable is accepted.

    Returns:
        A new list holding the same notes, newest edit first.
    """
    return sorted(
        entries,
        key=lambda entry: (entry.edited_at_datetime(), entry.id),
        reverse=True,
    )

def sort_by_chronotype(
    entries: Iterable[NoteEntry], now: datetime | None = None
) -> list[NoteEntry]:
    """Return ``entries`` re-ordered to match the energy level of the moment.

    This is the single source of truth for the chronotype ordering the notes
    overlay applies when its chronotype sort mode is on. Notes tagged with the
    band that is current right now lead, then the bands still to come in the
    order the day reaches them, then the untagged "anytime" notes (see
    :func:`chronotype_distance`). Nothing else about the note is consulted.

    The band distance is the *only* key term, and Python's sort is stable, so
    inside a band the caller's existing order survives untouched — pin,
    priority, deadline and project/tag ordering still decide what leads the
    morning block. Callers apply it per list, so each section (in progress /
    scheduled / todo / blocked) is ordered independently and notes never migrate
    between sections.

    Args:
        entries: The notes to order. Not mutated; any iterable is accepted.
        now: The instant that decides the current band, for tests and for
            callers that render a list "as of" a fixed time. Defaults to now.

    Returns:
        A new list holding the same notes, best energy match first.
    """
    reference = _facade().current_chronotype(now)
    return sorted(
        entries, key=lambda entry: _facade().chronotype_distance(entry.chronotype, reference)
    )

def _release_chained_children(document: dict[str, Any], parent_id: str) -> None:
    """Free every blocked note chained directly onto ``parent_id``.

    Released notes drop their ``blocked_on`` link and are appended to the end
    of the ``current_notes`` todo list. Grandchildren stay chained to their own
    parents, so a multi-link chain unlocks one link at a time as each parent
    completes in turn. Mutates ``document`` in place; the caller persists it.
    """
    blocked = document.get("blocked_notes", [])
    if not isinstance(blocked, list):
        raise ValueError("notes JSON field 'blocked_notes' must be a list")
    released = [value for value in blocked if value.get("blocked_on") == parent_id]
    if not released:
        return
    document["blocked_notes"] = [
        value for value in blocked if value.get("blocked_on") != parent_id
    ]
    current = document.setdefault("current_notes", [])
    if not isinstance(current, list):
        raise ValueError("notes JSON field 'current_notes' must be a list")
    for value in released:
        released = {**value, "blocked_on": None}
        if released.get("schedule_duration") and released.get("schedule_started_at") is None:
            released["schedule_started_at"] = _facade().datetime.now(_facade().timezone.utc).isoformat(timespec="microseconds")
        current.append(released)

