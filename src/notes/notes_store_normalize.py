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
import unicodedata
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
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .. import native
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_store")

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
    limit: int | None,
    min_score: float,
) -> list["NoteDuplicate"]:
    """Rank notes by similarity to a text.

    Parameters: text - candidate note text; pairs - collection name and note to
        compare; limit - most matches to return, or None for all; min_score -
        lowest similarity to keep.
    Returns: matches, best first; equal scores keep the input order. Raises
        RuntimeError when the native library is missing or fails.
    """
    print("text=<private>", f"pairs={len(pairs)} limit={limit} min_score={min_score}", file=sys.stderr)
    if not pairs or (limit is not None and limit <= 0):
        print([], file=sys.stderr)
        return []
    # A lone surrogate cannot be sent as UTF-8.
    texts = [
        item.encode("utf-8", "replace").decode("utf-8")
        for item in (text, *(entry.text for _collection, entry in pairs))
    ]
    try:
        scores = native.call("rank_similar", minimum=min_score, texts=texts)
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Duplicate check failed: {error}") from error
    scores.sort(key=lambda match: match[1], reverse=True)
    result = [
        _facade().NoteDuplicate(note=pairs[index][1], collection=pairs[index][0], score=score)
        for index, score in scores[:limit]
    ]
    print(f"matches={len(result)}", file=sys.stderr)
    return result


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
    """Construct a timezone-aware datetime from native parsed calendar fields.

    Parameters: value - stored ISO 8601 timestamp with a UTC offset.
    Returns: the corresponding timezone-aware datetime.
    Raises: ValueError when the native parser rejects the timestamp.
    """
    print(f"value={value!r}", file=sys.stderr)
    fields = native.call("notes_instant", value=value)
    offset = _facade().timedelta(microseconds=fields["offset"])
    result = _facade().datetime(
        fields["year"],
        fields["month"],
        fields["day"],
        fields["hour"],
        fields["minute"],
        fields["second"],
        fields["microsecond"],
        tzinfo=_facade().timezone(offset),
    )
    print(result, file=sys.stderr)
    return result

def _parse_recurrence_rule(value: str) -> RecurrenceRule:
    """Parse a supported rule through the native recurrence owner.

    Parameters: value - stored weekly, monthly, or yearly rule text.
    Returns: a rule with its selection deduplicated and sorted.
    Raises: ValueError when the native parser rejects the rule.
    """
    print(f"value={value!r}", file=sys.stderr)
    fields = native.call("recurrence_rule", value=value)["rule"]
    result = _facade().RecurrenceRule(
        kind=fields["kind"],
        weekdays=tuple(fields["weekdays"]),
        monthdays=tuple(fields["monthdays"]),
        yeardays=tuple(tuple(item) for item in fields["yeardays"]),
    )
    print(f"result={result}", file=sys.stderr)
    return result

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
    """Normalize a recurrence selection through the native rule owner.

    Parameters: value - optional rule text or iterable of Monday-first weekday indexes.
    Returns: canonical rule text, or None when the selection is empty.
    Raises: ValueError when the native parser rejects a rule or weekday index.
    """
    print(f"value={value!r}", file=sys.stderr)
    if value is None:
        print(None, file=sys.stderr)
        return None
    if isinstance(value, str):
        if not value.strip():
            print(None, file=sys.stderr)
            return None
        selection = value
    else:
        selection = list(value)
        if not selection:
            print(None, file=sys.stderr)
            return None
    result = native.call("recurrence_rule", value=selection)["canonical"]
    print(result, file=sys.stderr)
    return result

def recurrence_label(value: str | None) -> str:
    """Render a recurrence rule with the native calendar label owner.

    Parameters: value - stored recurrence rule, or None.
    Returns: a short human-readable label, or an empty string when unreadable.
    """
    print(f"value={value!r}", file=sys.stderr)
    if not value:
        print("", file=sys.stderr)
        return ""
    try:
        result = native.call("recurrence_rule", value=value)["label"]
    except ValueError:
        print("", file=sys.stderr)
        return ""
    print(result, file=sys.stderr)
    return result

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

def _duration_call(value):
    """Call the native duration owner and translate its distinct overflow errors.

    Parameters: value - duration text or normalized timedelta fields.
    Returns: the native duration result mapping.
    Raises: OverflowError for native range failures; ValueError for malformed input.
    """
    print(f"value={value!r}", file=sys.stderr)
    try:
        result = native.call(
            "notes_duration",
            value=value,
            max_digits=sys.get_int_max_str_digits(),
            unicode_version=unicodedata.unidata_version,
        )
    except ValueError as error:
        message = str(error)
        if message.startswith("overflow:"):
            raise OverflowError(message.removeprefix("overflow:")) from error
        raise
    print(f"result={result}", file=sys.stderr)
    return result


def _parse_notify_before(value: str) -> timedelta:
    """Construct a timedelta from the native duration parser.

    Parameters: value - stored HH:MM:SS duration text.
    Returns: the corresponding nonnegative timedelta.
    Raises: ValueError for malformed input; OverflowError for timedelta range failures.
    """
    print(f"value={value!r}", file=sys.stderr)
    fields = _duration_call(value)
    result = _facade().timedelta(microseconds=fields["microseconds"])
    print(result, file=sys.stderr)
    return result

def _normalize_notify_before(value: str | timedelta | None) -> str | None:
    """Normalize text or a timedelta through the native duration owner.

    Parameters: value - optional HH:MM:SS text or timedelta.
    Returns: canonical duration text, or None when clearing the duration.
    Raises: ValueError for unsupported types or malformed input; OverflowError for range failures.
    """
    print(f"value={value!r}", file=sys.stderr)
    if value is None:
        print(None, file=sys.stderr)
        return None
    if isinstance(value, _facade().timedelta):
        selection = {
            "days": value.days,
            "seconds": value.seconds,
            "microseconds": value.microseconds,
        }
    elif isinstance(value, str):
        selection = value
    else:
        raise ValueError("notify_before must be HH:MM:SS or a timedelta")
    result = _duration_call(selection)["canonical"]
    print(result, file=sys.stderr)
    return result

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

