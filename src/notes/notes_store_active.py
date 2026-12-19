"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): active.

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

from .notes_store_GithubActivityEntry import GithubActivityEntry
from .notes_store_GroupEntry import GroupEntry
from .notes_store_NoteEntry import NoteEntry


def _document_cache_key(path: Path) -> str:
    """Return the stable cache key for ``path``."""
    try:
        return str(path.expanduser().resolve())
    except OSError:
        return str(path)

def _document_file_token(path: Path) -> tuple[int, int] | None:
    """Return ``(mtime_ns, size)`` for ``path``, or ``None`` if it is missing."""
    try:
        stat_result = path.stat()
    except OSError:
        return None
    return stat_result.st_mtime_ns, stat_result.st_size

def _merge_record(
    original: dict[str, Any],
    updated: dict[str, Any],
    *,
    clear_missing: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Merge owned fields into a record while retaining newer unknown fields.

    ``clear_missing`` lists optional fields whose absence in the local
    serialization means the current checkout intentionally cleared them.
    Other unknown fields remain untouched for sibling worktrees.
    """
    merged = {**original, **updated}
    for name in clear_missing:
        if name not in updated:
            merged.pop(name, None)
    return merged

def _github_activity_from_value(value: Any) -> GithubActivityEntry | None:
    """Parse one stored GitHub activity record, ignoring malformed additions."""
    if not isinstance(value, dict):
        return None
    names = ("kind", "repository", "username", "occurred_at", "detected_at")
    if not all(isinstance(value.get(name), str) and value[name] for name in names):
        return None
    return _facade().GithubActivityEntry(**{name: value[name] for name in names})

def _github_activity_identity(value: Mapping[str, Any]) -> tuple[str, str, str, str] | None:
    """Return the stable identity used to deduplicate imported API events."""
    names = ("kind", "repository", "username", "occurred_at")
    if not all(isinstance(value.get(name), str) and value[name] for name in names):
        return None
    return (
        value["kind"].casefold(),
        value["repository"].casefold(),
        value["username"].casefold(),
        value["occurred_at"],
    )

def github_positive_star_days(
    entries: Iterable[GithubActivityEntry],
    *,
    repositories: set[str] | None = None,
    timezone_override: tzinfo | None = None,
) -> dict[str, int]:
    """Return positive daily net star gains from timestamped activity.

    Args:
        entries: Stored GitHub activity records.
        repositories: Optional case-insensitive repository filter.
        timezone_override: Calendar timezone; local timezone when omitted.

    Returns:
        ``YYYY-MM-DD -> max(stars - unstars, 0)`` for positive days only.
    """
    allowed = (
        {slug.casefold() for slug in repositories}
        if repositories is not None
        else None
    )
    net: dict[str, int] = {}
    for entry in entries:
        if entry.kind not in {"starred", "unstarred"}:
            continue
        if allowed is not None and entry.repository.casefold() not in allowed:
            continue
        try:
            instant = _facade().datetime.fromisoformat(entry.occurred_at.replace("Z", "+00:00"))
        except ValueError:
            continue
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=_facade().timezone.utc)
        day = instant.astimezone(timezone_override).date().isoformat()
        net[day] = net.get(day, 0) + (1 if entry.kind == "starred" else -1)
    return {day: count for day, count in net.items() if count > 0}

def _group_from_value(value: dict[str, Any]) -> GroupEntry:
    project_ids = value.get("project_ids", [])
    if not isinstance(project_ids, list):
        raise ValueError("notes JSON group project_ids must be a list")
    return _facade().GroupEntry(
        id=value["id"],
        name=value["name"],
        project_ids=[pid for pid in project_ids if isinstance(pid, str)],
    )

def normalize_project_label(value: Any) -> str:
    """Return a clean single-line project label, or ``""`` when there is none.

    Non-printing characters and private-use codepoints are stripped so the label
    cannot smuggle overlay row markers, surrounding whitespace is trimmed, inner
    whitespace runs collapse to single spaces, and the result is capped at
    :data:`_MAX_PROJECT_LABEL_CHARS`.

    Args:
        value: Raw label from user input or a persisted document (any type).

    Returns:
        The sanitized label string.
    """
    if not isinstance(value, str):
        return ""
    kept = "".join(
        ch
        for ch in value
        if ch.isprintable() and not (0xE000 <= ord(ch) <= 0xF8FF)
    )
    return " ".join(kept.split())[:_facade()._MAX_PROJECT_LABEL_CHARS]

def _edit_stamp(target: NoteEntry, normalized: str) -> str | None:
    """Return the ``edited_at`` value for a text update of ``target``.

    Only a real change of the stored text counts as an edit: re-saving a note
    unchanged (opening the editor and closing it, or a metadata-only update)
    keeps the previous stamp so the last-edited ordering is not disturbed by
    no-op saves.

    Args:
        target: The note as currently stored.
        normalized: The normalized replacement text.

    Returns:
        A fresh UTC timestamp when the text changed, else the existing stamp.
    """
    if normalized == target.text:
        return target.edited_at
    return _facade().datetime.now(_facade().timezone.utc).isoformat(timespec="microseconds")

def _new_entry(
    text: str,
    *,
    created_at: datetime | None = None,
    deadline: str | None = None,
    event_date: str | None = None,
    event_end: str | None = None,
    recurrence: str | None = None,
    notify_before: str | None = None,
    notify: bool = True,
    priority: str | None = None,
    pinned: bool = False,
    project: str | None = None,
    daily: bool = False,
    tags: list[str] | None = None,
    agent_harness: str | None = None,
    agent_model: str | None = None,
    agent_effort: str | None = None,
    dispatch_skills: Iterable[str] | None = None,
    night_mode: bool = False,
    cannot_one_agent: bool = False,
    schedule_duration: str | None = None,
    images: list[str] | None = None,
    note_id: str | None = None,
) -> NoteEntry:
    """Build a new structured note from normalized text and metadata."""
    instant = created_at or _facade().datetime.now(_facade().timezone.utc)
    return _facade().NoteEntry(
        id=note_id or str(_facade().uuid.uuid4()),
        text=text,
        created_at=instant.isoformat(timespec="microseconds"),
        deadline=deadline,
        event_date=event_date,
        event_end=event_end,
        recurrence=recurrence,
        notify_before=notify_before,
        notify=notify,
        priority=priority,
        pinned=pinned,
        project=project,
        daily=daily,
        daily_done_at=None,
        tags=list(tags) if tags else [],
        agent_harness=agent_harness,
        agent_model=agent_model,
        agent_effort=agent_effort,
        dispatch_skills=_facade()._normalize_dispatch_skills(dispatch_skills or ()),
        night_mode=night_mode,
        cannot_one_agent=cannot_one_agent,
        schedule_duration=schedule_duration,
        schedule_started_at=(instant.isoformat(timespec="microseconds") if schedule_duration else None),
        images=list(images or []),
    )

def _normalize_dispatch_skills(skills: Iterable[str]) -> list[str]:
    """Return non-blank, de-duplicated skill names in caller order."""
    ordered: list[str] = []
    for skill in skills:
        name = str(skill).strip()
        if name and name not in ordered:
            ordered.append(name)
    return ordered

def daily_reset_boundary(now: datetime | None = None) -> datetime:
    """Return the most recent :data:`DAILY_RESET_HOUR` (6 AM local) at or before ``now``.

    Done daily tasks marked before this instant have been reset and count as
    undone again. The boundary is timezone-aware in the local zone.
    """
    local = (now or _facade().datetime.now().astimezone()).astimezone()
    boundary = local.replace(
        hour=_facade().DAILY_RESET_HOUR, minute=0, second=0, microsecond=0
    )
    if local < boundary:
        boundary -= _facade().timedelta(days=1)
    return boundary

def _normalize_deadline(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    parsed = _facade()._parse_datetime(value) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        raise ValueError("deadline must include a timezone")
    return parsed.replace(second=0, microsecond=0).isoformat(timespec="minutes")

def _normalize_event_date(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    parsed = _facade()._parse_datetime(value) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        raise ValueError("event date must include a timezone")
    return parsed.replace(second=0, microsecond=0).isoformat(timespec="minutes")

def _normalize_recurrence_bound(value: str | date | datetime | None) -> str | None:
    """Normalize a recurrence bound into the stored ``YYYY-MM-DD`` form.

    Args:
        value: ``None`` or an empty string to clear the bound, a ``date`` /
            ``datetime`` (its local calendar day is taken), or an ISO date
            string.

    Returns:
        The canonical ``YYYY-MM-DD`` string, or ``None`` when the bound is
        cleared.

    Raises:
        ValueError: The value is neither a date nor a parsable ISO date string.
    """
    if value is None:
        return None
    if isinstance(value, _facade().datetime):
        return value.date().isoformat()
    if isinstance(value, _facade().date):
        return value.isoformat()
    if not isinstance(value, str):
        raise ValueError("recurrence bound must be a date or YYYY-MM-DD string")
    text = value.strip()
    if not text:
        return None
    try:
        return _facade().date.fromisoformat(text[:10]).isoformat()
    except ValueError as error:
        raise ValueError(f"invalid recurrence bound: {value!r}") from error

def _active_priority_deadline_key(entry: NoteEntry) -> tuple[int, int, float]:
    """Order active notes: priority is the primary grouping; deadlines lead each band.

    Priority (high → medium → low → unprioritized) sorts first, so a low-priority
    note never sits above a higher-priority one. Within each priority band a
    deadline note leads the undated ones and the band is ordered by closest
    deadline first. Undated notes share a single fixed sentinel as their third
    term so that, once the priority and deadline groups are honored, the full
    sort key (see :func:`_active_sort_key`) moves to the project and tag slot
    tie-breakers before falling back to recency — undated notes therefore group
    by project/tag rather than scatter by creation time. This keeps urgent
    deadlines visible without ever letting a low-priority deadline outrank a
    higher-priority task, e.g. a low-priority deadline lands at the top of the
    low-priority band rather than above the high-priority notes.

    Within a band a deadline note (including a scheduled task, which carries
    both a date and a deadline) leads, then an event (a date with no deadline)
    ordered by its event date, then plain undated notes.
    """
    rank = _facade()._PRIORITY_RANK.get(entry.priority, len(_facade().PRIORITIES))
    deadline = entry.deadline_datetime()
    if deadline is not None:
        return rank, 0, deadline.timestamp()
    event_date = entry.event_date_datetime()
    if event_date is not None:
        return rank, 1, event_date.timestamp()
    return rank, 2, 0.0

def current_chronotype(now: datetime | None = None) -> str:
    """Return the chronotype band the given local wall-clock time falls in.

    The bands tile the whole day, so there is always exactly one answer: an hour
    belongs to the last band whose start hour it has reached, and the small hours
    before ``morning`` belong to ``night``, which wraps past midnight.

    Args:
        now: The instant to classify. Naive or aware; it is read in local time.
            Defaults to the current local time.

    Returns:
        One of :data:`CHRONOTYPES`.
    """
    moment = (now or _facade().datetime.now()).astimezone()
    hour = moment.hour
    band = "night"
    for name in _facade().CHRONOTYPES:
        if hour >= _facade()._CHRONOTYPE_START_HOURS[name]:
            band = name
    return band

def chronotype_distance(chronotype: str | None, reference: str) -> int:
    """Return how many bands ahead ``chronotype`` sits from ``reference``.

    The day is a cycle, so "ahead" wraps: from ``midday`` the next band is
    ``night`` and the one after that is tomorrow's ``morning``. Distance ``0``
    therefore means "this is the band you are in right now" and larger values
    count the bands still to come, which is exactly the order the chronotype
    sort wants. Notes without a chronotype ("anytime") are not part of the cycle
    and sort after every band, so an explicit energy match is never buried under
    unclassified work.

    Args:
        chronotype: The note's band, or ``None`` for "anytime".
        reference: The band to measure from, normally :func:`current_chronotype`.

    Returns:
        ``0``-based band distance, or ``len(CHRONOTYPES)`` for an unset or
        unknown chronotype.
    """
    if chronotype not in _facade().CHRONOTYPES:
        return len(_facade().CHRONOTYPES)
    return (_facade().CHRONOTYPES.index(chronotype) - _facade().CHRONOTYPES.index(reference)) % len(
        _facade().CHRONOTYPES
    )

def _active_sort_key(
    entry: NoteEntry,
    project_slots: Mapping[str, int],
    tag_slots: Mapping[str, int],
) -> tuple[int, int, int, float, int, int, float]:
    """Full active-list sort key with pin-first, then project and tag tie-break.

    Pin is the outermost term: every pinned note sorts above every unpinned
    note in the same collection, overriding priority, deadline/event,
    project/tag slot, and recency for the pin-vs-unpin split. Among pinned
    notes and among unpinned notes the remaining terms honor the existing
    priority/deadline grouping (see :func:`_active_priority_deadline_key`):
    priority bands lead, and deadlines lead within a band (closest deadline
    first). Within the same priority and deadline group notes are then ordered
    by their assigned project slot (the 1-10 quick-assign order, slot 1 =
    first project), with untagged notes last; then by the lowest tag slot the
    note carries (no tags sorts last); and finally, only when everything else
    is identical, by recency (newest first).
    """
    # 0 = pinned (leads), 1 = unpinned. Boolean False/True would also work but
    # an explicit rank keeps the direction obvious next to priority ranks.
    pin_rank = 0 if entry.pinned else 1
    base = _facade()._active_priority_deadline_key(entry)
    # Notes without a project (or with a project that no longer exists) sort
    # after every assigned project slot, so the quick-assign 1-10 order groups
    # all tagged notes together first.
    project_slot = project_slots.get(entry.project, len(project_slots) + 1)
    tag_slots_here = [tag_slots[tag_id] for tag_id in entry.tags if tag_id in tag_slots]
    # Untagged notes sort after every tagged note within the same project.
    tag_slot = min(tag_slots_here) if tag_slots_here else len(tag_slots) + 1
    recency = -_facade()._parse_datetime(entry.created_at).timestamp()
    return (pin_rank,) + base + (project_slot, tag_slot, recency)

def chain_note_after(
    child_id: str,
    parent_id: str,
    *,
    notes_path: str | os.PathLike[str],
    logger=None,
) -> bool:
    """Chain one active note behind another so it unblocks when the parent is done.

    The child moves from whichever active collection currently holds it into
    ``blocked_notes`` with ``blocked_on`` set to the parent's stable id. The
    parent may live in any active collection — including ``blocked_notes``
    itself — so chains of arbitrary length are possible; completing, archiving,
    or deleting the parent later frees the child back into the todo list.

    Args:
        child_id: Stable id of the note to chain (becomes blocked).
        parent_id: Stable id of the note it waits on.
        notes_path: Shared ``notes.json`` document path.
        logger: Optional debug logger for entry logs.

    Returns:
        ``True`` when the link was created; ``False`` (no document mutation)
        when either id is absent from the active collections, the ids are
        equal, or the link would close a dependency cycle.
    """
    child = (child_id or "").strip()
    parent = (parent_id or "").strip()
    if not child or not parent or child == parent:
        return False
    store = _facade().NotesStore(path=notes_path, collection="blocked_notes", logger=logger)
    store.log_entry(
        "notes_store.py_chain_note_after",
        child_id=child,
        parent_id=parent,
        path=str(store.path),
    )
    with store._lock:
        document = store._read_document()
        child_source: str | None = None
        child_value: dict[str, _facade().Any] | None = None
        parent_found = False
        for name in _facade().COLLECTIONS:
            if name not in _facade()._ACTIVE_COLLECTIONS:
                continue
            for value in document.get(name, []):
                if value.get("id") == child:
                    child_source, child_value = name, value
                if value.get("id") == parent:
                    parent_found = True
        if child_source is None or child_value is None or not parent_found:
            return False
        # Walk the parent's own chain; reaching the child would close a cycle
        # that could never unlock. Links form a forest, so the walk terminates.
        links = {
            value.get("id"): value.get("blocked_on")
            for value in document.get("blocked_notes", [])
        }
        cursor: str | None = parent
        while cursor is not None:
            if cursor == child:
                return False
            cursor = links.get(cursor)
        document[child_source] = [
            value for value in document[child_source] if value.get("id") != child
        ]
        document["blocked_notes"].append(
            {**child_value, "blocked_on": parent, "schedule_started_at": None}
        )
        store._write_document(document)
    store._record_change("Chain note after parent")
    store.logger.info(
        "notes_store.py:chain_note_after",
        child_id=child,
        parent_id=parent,
        source_collection=child_source,
        path=str(store.path),
    )
    return True

