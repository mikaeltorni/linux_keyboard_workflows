"""Atomic JSON persistence and migration for structured notes.

The optional top-level ``version`` value is legacy metadata, not a
compatibility gate. Readers validate only the fields they own and preserve
additive fields written by other worktrees.

Schema version 20 adds a private ``images`` filename list to every note. The
copied files are stored beside the notes document, never embedded in JSON or
accepted as arbitrary paths.

Project records may also carry an optional 1-10 ``workspace`` field. It is
backward-compatible with schema version 20: old project records remain
unassigned until the user selects a workspace.

Schema version 18 adds ``schedule_duration`` and ``schedule_started_at`` to
every note. The duration is relative (``HH:MM:SS``); the wall-clock start makes
missed expiries recover after a reboot, while a chained child's unset start
keeps its timer frozen until its parent releases it.

Schema version 17 adds the top-level ``agent_presets`` catalog. Each reusable
preset stores a harness, model, and reasoning effort; applying one to a draft
copies those values into that note only when the draft is saved.

Schema version 15 adds the top-level ``browse_filters`` object holding the
active browse-list filter selections (projects, groups, tags, agent harness,
model, and reasoning effort) so the unified **S** filter menu survives overlay
close and service restarts. Version 14 documents default to empty lists for
every dimension on migration.

Schema version 14 adds the per-project ``hidden`` flag: a hidden project stays
listed (dimmed) in the project submenu and keeps its 1-10 quick-assign slot so
notes already tagged with it keep their tag and remain filterable, but it stops
appearing in the bottom-of-screen project completion bars on the main notes
browse list. Bound to the stable project id so the state survives renames and
reorders. Documents written before version 14 omit the key and default to
``False`` at load, so the migration passes the project list through unchanged.

Schema version 5 stores note objects so deadlines, notification state, the
optional high/medium/low priority, and the optional project tag can be updated
without encoding metadata into the note text. Projects live in their own
top-level ``projects`` section (ordered; the list position is the 1-10 quick
assign number) and each carries a name plus an RGB color (0-255 channels).
Version 5 adds the ``done_notes`` collection holding tasks marked done from
the browse list (distinct from the pasted/deleted ``used_notes`` history).
Version 6 adds the per-note ``daily`` flag (recurring daily tasks shown in the
right-side daily box) and ``daily_done_at`` timestamp; a daily task counts as
done only until the next 6 AM local reset boundary, computed at read time so no
background job is needed. Version-1 string arrays, version-2 objects without a
priority, version-3 objects without projects, version-4 documents without
``done_notes``, version-5 documents without the daily fields, and the original
text files are migrated in place and retained losslessly. Version 6 adds the per-note ``daily`` flag and ``daily_done_at`` timestamp (see above). Version 7 adds the ``tags`` section (lightweight, user-defined labels with a name, color, and optional 1-10 quick-assign slot) and a per-note ``tags`` list, mirroring the project feature but without the git-repository binding; tags reuse the same color-randomizing config component as projects. Version-1 string arrays, version-2 objects without a priority, version-3 objects without projects, version-4 documents without ``done_notes``, version-5 documents without the daily fields, version-6 documents without tags, version-7 documents without ``event_date``, and the original text files are migrated in place and retained losslessly. Version 8 adds the per-note ``event_date`` field: a note with an event date but no deadline is an *event*, and one with both an event date and a deadline is a *scheduled task* (doable from that date onward, due by the deadline). Version 9 adds the ``in_progress_notes`` collection holding tasks actively being worked on (distinct from the ``current_notes`` todo list). Version 10 adds the per-note ``notify_before`` duration (``HH:MM:SS``) for events: the notification fires when ``now >= event_date − notify_before``; notes with an ``event_date`` can never carry a ``deadline`` (scheduled tasks lose their deadline on migration). Version 11 adds the ``groups`` section: each group is a named filter collection holding an unbounded list of project ids (groups narrow the browse list by project membership but are not stored on individual notes). Version 12 adds the per-note agent launch configuration (``agent_harness``/``agent_model``/``agent_effort``) so a note can be sent straight to a coding agent from the browse list. Version 13 adds the ``blocked_notes`` collection holding tasks that cannot be started yet (distinct from the todo list and the in-progress list, reachable as a third tab on the active browse overlay). Version 16 adds the per-note ``blocked_on`` chain link: a blocked note carrying the stable id of another active note is *chained* — it is freed back into the ``current_notes`` todo list (link cleared) automatically when that parent is completed, archived, or deleted, so arbitrarily long task chains unlock one link at a time.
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


@dataclass(frozen=True)
class WorkspacePlacement:
    """Per-workspace agent monitor and half-screen tile settings."""

    monitor: int | None = None
    tile: str | None = None


def _prune_browse_filters(document: dict[str, Any]) -> None:
    """Drop browse-filter ids that no longer exist in projects, groups, or tags."""
    project_ids = {value["id"] for value in document.get("projects", [])}
    tag_ids = {value["id"] for value in document.get("tags", [])}
    group_ids = {value["id"] for value in document.get("groups", [])}
    state = BrowseFilterState.from_dict(document.get("browse_filters"))
    state.projects = [item for item in state.projects if item in project_ids or item == FILTER_NONE]
    state.groups = [item for item in state.groups if item in group_ids or item == FILTER_NONE]
    state.tags = [item for item in state.tags if item in tag_ids or item == FILTER_NONE]
    document["browse_filters"] = state.as_dict()
    _prune_workspace_filters(document)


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
    state = BrowseFilterState.from_dict(document.get("browse_filters"))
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
                and (item in project_ids or item == FILTER_NONE)
            ]
            if kept:
                pruned[key] = kept
    document["workspace_filters"] = pruned


SCHEMA_VERSION = 23
V22_SCHEMA_VERSION = 22
V21_SCHEMA_VERSION = 21
V20_SCHEMA_VERSION = 20
V19_SCHEMA_VERSION = 19
V18_SCHEMA_VERSION = 18
V17_SCHEMA_VERSION = 17
V16_SCHEMA_VERSION = 16
V15_SCHEMA_VERSION = 15
V14_SCHEMA_VERSION = 14
V13_SCHEMA_VERSION = 13
V10_SCHEMA_VERSION = 10
V11_SCHEMA_VERSION = 11
V12_SCHEMA_VERSION = 12
V9_SCHEMA_VERSION = 9
V8_SCHEMA_VERSION = 8
V7_SCHEMA_VERSION = 7
V6_SCHEMA_VERSION = 6
V5_SCHEMA_VERSION = 5
V4_SCHEMA_VERSION = 4
V3_SCHEMA_VERSION = 3
V2_SCHEMA_VERSION = 2
LEGACY_SCHEMA_VERSION = 1
# Local wall-clock hour at which done daily tasks reset back to undone.
DAILY_RESET_HOUR = 6
# Projects are quick-assigned with digits 1-9 and 0 (= tenth) on the current
# slot page. The selector shows overflow projects in the same list, so the
# registry cap bounds the project catalog without hiding selectable entries.
MAX_PROJECTS = 50
# Tags mirror projects: ten quick-assign slots per page, Alt+←/→ cycles the
# pages, so allow the same three-page ceiling.
MAX_TAGS = 30
# Internal provenance tag applied only by successful agent-transfer paths.
# It is stored separately from user tag ids and its name is reserved from the
# editable tag catalog, so users cannot forge or remove transfer provenance.
TRANSFER_NOTE_SYSTEM_TAG = "context-transfer"
RESERVED_SYSTEM_TAGS = frozenset({TRANSFER_NOTE_SYSTEM_TAG})
# Ordered highest urgency first; also the display order among undated notes.
PRIORITIES = ("high", "medium", "low")
# Chronotype bands: when in the day a task suits the user's energy level. Listed
# in the order a day runs through them, which is also the order the chronotype
# sort walks forward from the band that is current right now.
CHRONOTYPES = ("morning", "midday", "night")
# First local hour of each band. The last band wraps past midnight, so a band
# owns every hour from its own start up to (but excluding) the next band's.
# Deliberately fixed rather than user-configurable: the bands are coarse enough
# that "morning" means the same thing to every user, and a configurable schedule
# would have to be persisted in the shared document for no real gain.
_CHRONOTYPE_START_HOURS = {
    "morning": 5,
    "midday": 12,
    "night": 19,
}
# Band renames applied by the version-23 migration. The model used to carry four
# bands; ``midday`` absorbed ``afternoon`` and ``night`` absorbed ``evening`` so
# the set matches the three-way morning / in-between / night split the row
# badges draw. Kept as data so the migration and its test read the same mapping.
_V22_CHRONOTYPE_RENAMES = {"afternoon": "midday", "evening": "night"}
# Reasoning-effort levels accepted for a note's per-note agent configuration.
_AGENT_EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max", "ultra")
_PRIORITY_RANK = {name: index for index, name in enumerate(PRIORITIES)}
COLLECTIONS = (
    "current_notes",
    "in_progress_notes",
    "scheduled_notes",
    "blocked_notes",
    "used_notes",
    "done_notes",
)
# Active task lists used by browse sorting and collection-move semantics.
_ACTIVE_COLLECTIONS = frozenset(
    {"current_notes", "in_progress_notes", "scheduled_notes", "blocked_notes"}
)
# Deadline alerts intentionally cover only actionable todo and blocked tasks.
# In-progress and counting-down scheduled tasks are visible in the browse UI,
# but their state should not produce a deadline overlay.
NOTIFICATION_COLLECTIONS = ("current_notes", "blocked_notes")
_UNSET = object()

# Parsed notes documents keyed by resolved path. Catalog, section, timeline,
# and daily readers on every collection store share one snapshot so a single
# browse open does not re-read and re-validate the file once per query.
# Entries are invalidated by mtime+size so a later open still sees edits from
# concurrent checkouts that wrote the file behind this process.
_DOCUMENT_CACHE_GUARD = threading.Lock()
_DOCUMENT_CACHE: dict[str, tuple[int, int, dict[str, Any]]] = {}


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


def _valid_image_name(name: object) -> bool:
    """Return whether ``name`` is a private UUID image attachment basename."""
    if not isinstance(name, str):
        return False
    path = Path(name)
    return (
        bool(name)
        and path.name == name
        and path.suffix.lower() in {".png", ".jpg", ".gif", ".webp", ".bmp"}
        and len(path.stem) == 32
    )


# Weekday codes stored inside a recurrence rule, ordered so that each index
# matches ``datetime.weekday()`` (Monday ``0`` … Sunday ``6``). The stored form
# is a stable ISO-style abbreviation rather than a locale name so the shared
# notes document stays readable from any locale.
RECURRENCE_WEEKDAY_CODES: tuple[str, ...] = (
    "MO",
    "TU",
    "WE",
    "TH",
    "FR",
    "SA",
    "SU",
)
# Display labels for the same weekdays, used by :func:`recurrence_label`.
RECURRENCE_WEEKDAY_LABELS: tuple[str, ...] = (
    "Mon",
    "Tue",
    "Wed",
    "Thu",
    "Fri",
    "Sat",
    "Sun",
)
# The recurrence frequencies this revision understands. The stored rule is
# ``<frequency>:<selection>``: ``weekly:MO,WE`` names weekdays,
# ``monthly:1,15`` names days of the month, and ``yearly:03-15`` names
# ``MM-DD`` pairs. Unknown frequencies are ignored rather than rewritten so a
# rule authored by a newer checkout survives untouched (see AGENTS.md).
_RECURRENCE_WEEKLY_PREFIX = "weekly"
_RECURRENCE_MONTHLY_PREFIX = "monthly"
_RECURRENCE_YEARLY_PREFIX = "yearly"


@dataclass(frozen=True)
class NoteEntry:
    """One persisted note and its optional deadline metadata."""

    id: str
    text: str
    created_at: str
    deadline: str | None = None
    notify: bool = True
    notified_at: str | None = None
    priority: str | None = None
    project: str | None = None
    # A note with an event date but no deadline is an *event* (it happens at
    # this timezone-aware date and time).
    event_date: str | None = None
    # Optional timezone-aware end of an event, so the calendar timeline can draw
    # a start→end span instead of a single point. Only meaningful alongside
    # ``event_date``; ``None`` means the event is a point in time (no duration).
    # Purely additive metadata that never gates the shared document schema (see
    # AGENTS.md "Shared Notes Store Compatibility"); older checkouts preserve it.
    event_end: str | None = None
    # Weekly recurrence rule for an event, ``"weekly:MO,WE,FR"`` — the weekday
    # codes the event repeats on (see :data:`RECURRENCE_WEEKDAY_CODES`). Only
    # meaningful alongside ``event_date``, which acts as the template: it holds
    # the wall-clock time of day and the earliest day the rule may fire, while
    # ``event_end`` holds the duration. Individual instances are generated on
    # demand by :meth:`NotesStore.recurring_occurrences` and never stored, so
    # the document keeps exactly one row per recurring event. Purely additive
    # metadata that never gates the shared document schema (see AGENTS.md
    # "Shared Notes Store Compatibility"); older checkouts preserve it.
    recurrence: str | None = None
    # Optional bounds for a recurrence rule, stored as plain ``YYYY-MM-DD``
    # local dates. ``recurrence_start`` is the first day the rule may fire and
    # ``recurrence_end`` the last one; both are completely optional and
    # independent, so a rule can run "from day X", "until day X", between two
    # days, or forever (both ``None``, the historical behavior). Dates rather
    # than timestamps because the bounds answer "which days", while the time of
    # day still comes from ``event_date``. Purely additive metadata that never
    # gates the shared document schema (see AGENTS.md "Shared Notes Store
    # Compatibility"); older checkouts preserve the keys untouched.
    recurrence_start: str | None = None
    recurrence_end: str | None = None
    # For events only: how long before ``event_date`` the notification should
    # fire, stored as ``HH:MM:SS`` (a duration, not a clock time).
    notify_before: str | None = None
    # Free-form user-defined labels (stable ids, not names) attached to the
    # note, shown as colored, user-named tokens; distinct from the single
    # project tag. Order is preserved as the user assigned it.
    tags: list[str] = field(default_factory=list)
    # Internal provenance labels owned by Phrase Automation. These are not ids
    # from the editable top-level tag catalog and are never exposed through
    # user tag assignment APIs. Additive metadata keeps mixed checkouts safe.
    system_tags: list[str] = field(default_factory=list)
    # Whether this note is a recurring daily task shown in the right-side daily
    # box. Daily tasks stay in ``current_notes``; being marked done is tracked by
    # ``daily_done_at`` and auto-resets at the next 6 AM local boundary.
    daily: bool = False
    daily_done_at: str | None = None
    # Per-note coding-agent launch configuration set from the notes UI so a
    # note can be sent straight to a harness/model/effort on Enter without
    # re-picking them. ``None`` means "not configured"; the UI prompts for the
    # missing pieces. ``agent_harness`` stores the launcher executable (ca, cca,
    # ga, cla, oa, na, ...), ``agent_model`` an upstream model id or friendly
    # flag, and ``agent_effort`` a reasoning-effort level (low/medium/high/
    # xhigh/max).
    agent_harness: str | None = None
    agent_model: str | None = None
    agent_effort: str | None = None
    # Optional per-launch ACC account selector for Codex notes. ``None`` uses
    # ACC's persisted default; a positive value maps to the dynamic CXn
    # instance registry. Additive metadata keeps older checkouts compatible.
    agent_codex_instance: int | None = None
    # Last AI-generated task summary observed on the linked live tmux window
    # (the generated Kitty title), persisted so the notes UI can keep showing
    # it after a reboot or when the session is gone. Never regenerated from
    # storage — only overwritten by a newer observation from a live pane. Like
    # ``night_mode`` this is purely additive metadata that never gates the
    # shared document schema (see AGENTS.md "Shared Notes Store
    # Compatibility"); older checkouts treat it as unknown and preserve it.
    agent_task: str | None = None
    # When True the note is flagged for "night mode": the model is told to work
    # autonomously to completion without asking the user any questions about
    # architecture or approach. The flag is purely additive metadata owned by
    # this checkout and never gates the shared document schema (see AGENTS.md
    # "Shared Notes Store Compatibility"); older checkouts treat it as unknown
    # and preserve it untouched.
    night_mode: bool = False
    # When True the note is marked as "cannot be done with one agent": send-to-
    # agent paths (browse Enter / Alt+Enter, compose Alt+Enter, multi-select
    # send) first show a danger-red confirmation popup before launching. Purely
    # additive metadata owned by this checkout; never gates the shared document
    # schema (see AGENTS.md "Shared Notes Store Compatibility"); older checkouts
    # treat it as unknown and preserve it untouched.
    cannot_one_agent: bool = False
    # Folder names of the dispatchable skills (see src/notes/dispatch_skills.py)
    # the launched agent is told to use for this note, in pick order. The notes
    # UI writes them from the multi-select skill dispatch menu and every launch
    # path prepends their invocations to the prompt. Purely additive metadata
    # owned by this checkout that never gates the shared document schema (see
    # AGENTS.md "Shared Notes Store Compatibility"); older checkouts treat it
    # as unknown and preserve it untouched.
    dispatch_skills: list[str] = field(default_factory=list)
    # When True the note is pinned to the top of its active collection (todo,
    # in-progress, blocked, or scheduled). Pin is the leading active-sort term
    # so every pinned note sorts above every unpinned note in that collection
    # while priority/deadline/project/tag/recency still order within each pin
    # band. Purely additive metadata: never bumps schema version and is
    # preserved by other worktrees (see AGENTS.md "Shared Notes Store
    # Compatibility"). Done and used lists ignore pin for ordering.
    pinned: bool = False
    # When True the note is "on the bench": it keeps its in-progress standing
    # and its linked tmux session, but the notes UI hides it from the ⚡ In
    # Progress rows by default (a small footer counts the benched notes) and
    # bulk session launches skip it. The bench is a staging shelf for work the
    # user has set aside on purpose — it is NOT an archive: the note is not
    # moved between collections and nothing about it is retired. Purely
    # additive metadata: never bumps the schema version and is preserved by
    # other worktrees (see AGENTS.md "Shared Notes Store Compatibility");
    # older checkouts treat it as unknown and leave it untouched.
    benched: bool = False
    # Absolute path of a git worktree holding a work-in-progress attempt at
    # this note, assigned from the notes UI so a fresh agent launch (a new
    # context window or a newer model) is told to check that branch before
    # starting over. Purely additive metadata owned by this checkout that
    # never gates the shared document schema (see AGENTS.md "Shared Notes
    # Store Compatibility"); older checkouts treat it as unknown and preserve
    # it untouched.
    agent_worktree: str | None = None
    # A separately watched ACC session; unrelated to this note's own agent.
    watched_acc_session_id: str = ""
    watched_acc_tmux_name: str = ""
    watched_acc_session_name: str = ""
    watched_acc_key: str = ""
    # When True the note was continued via the worktree-transfer flow
    # (Shift+Enter / ACC ``transfer``): its browse badge shows TRANSFERRED and
    # mark-done routes it into the archive (``used_notes``) rather than the
    # done list. Purely additive metadata that never gates the shared document
    # schema (see AGENTS.md "Shared Notes Store Compatibility"); older
    # checkouts treat it as unknown and preserve it untouched.
    agent_transferred: bool = False
    # Stable id of the note this one is chained behind, or ``None`` when the
    # note is freely doable. Only notes in ``blocked_notes`` carry a link; the
    # chained note is released back into ``current_notes`` (link cleared) when
    # its parent completes, is archived, or is deleted. Parents may themselves
    # be blocked, so chains of arbitrary length unlock one link at a time.
    blocked_on: str | None = None
    # Relative schedule persisted as a HH:MM:SS duration.  The wall-clock
    # start is deliberately separate: chained children keep it unset while
    # blocked, freezing their timer until their parent releases them.
    schedule_duration: str | None = None
    schedule_started_at: str | None = None
    # Private image filenames stored in the sibling ``images`` directory. The
    # names never contain paths, confining card attachments to notes storage.
    images: list[str] = field(default_factory=list)
    # The note's text as it stood before an automated rewrite (F8 Goal
    # refinement) replaced it, kept so the human-written wording is never lost:
    # F9 shows it in a centered popup and can restore it on any note in any
    # phase (todo, in-progress, blocked, scheduled, done, or used history).
    # Only the earliest pre-rewrite form is retained — a second refinement does
    # not overwrite it — and restoring clears it again. Purely additive metadata
    # that never bumps the schema version and is preserved untouched by older
    # checkouts (see AGENTS.md "Shared Notes Store Compatibility").
    original_text: str | None = None
    # Wall-clock instant of the last edit to this note's *text*, stamped by the
    # text-update paths (inline editor, external editor, goal refinement /
    # original restore). ``None`` means the note has never been edited since it
    # was written, in which case ``created_at`` is the effective edit time (see
    # :meth:`edited_at_datetime`). Purely additive metadata that never bumps the
    # schema version and is preserved untouched by older checkouts (see AGENTS.md
    # "Shared Notes Store Compatibility").
    edited_at: str | None = None
    # Which part of the day this task suits — one of :data:`CHRONOTYPES` — or
    # ``None`` for "anytime", the state every note starts in. It records the
    # user's energy/time-of-day preference for the work itself ("deep thinking
    # in the morning", "email in the evening"), not a deadline or a schedule:
    # nothing is timed, notified, or moved because of it. Only the chronotype
    # sort (and the matching browse filter) reads it. Purely additive metadata
    # that never bumps the schema version and is preserved untouched by older
    # checkouts (see AGENTS.md "Shared Notes Store Compatibility").
    chronotype: str | None = None

    def edited_at_datetime(self) -> datetime:
        """Return when this note's text last changed, falling back to creation.

        Notes written before ``edited_at`` existed (and notes never edited since)
        have no stamp, so their creation instant is their last-edited instant.
        This keeps the last-edited ordering total: every note has a time.

        Returns:
            The timezone-aware instant of the most recent text edit.
        """
        return _parse_datetime(self.edited_at or self.created_at)

    def schedule_duration_value(self) -> timedelta | None:
        """Return the relative schedule duration, or ``None`` when unscheduled."""
        return _parse_notify_before(self.schedule_duration) if self.schedule_duration else None

    def schedule_due_at(self) -> datetime | None:
        """Return the wall-clock expiry instant once this schedule is unlocked."""
        duration = self.schedule_duration_value()
        if duration is None or self.schedule_started_at is None:
            return None
        return _parse_datetime(self.schedule_started_at) + duration

    def deadline_datetime(self) -> datetime | None:
        """Return the timezone-aware deadline, or ``None`` for an undated note."""
        return _parse_datetime(self.deadline) if self.deadline else None

    def event_date_datetime(self) -> datetime | None:
        """Return the timezone-aware event date, or ``None`` when unset."""
        return _parse_datetime(self.event_date) if self.event_date else None

    def event_end_datetime(self) -> datetime | None:
        """Return the timezone-aware event end, or ``None`` when the event is a point."""
        return _parse_datetime(self.event_end) if self.event_end else None

    def event_duration(self) -> timedelta | None:
        """Return how long the event spans, or ``None`` when it is a point.

        Returns:
            ``event_end - event_date`` when both are set and the end is not
            before the start, else ``None``. Recurring instances reuse this so
            every repeat keeps the template's length.
        """
        start = self.event_date_datetime()
        finish = self.event_end_datetime()
        if start is None or finish is None or finish <= start:
            return None
        return finish - start

    def is_event(self) -> bool:
        """Return True when this note is an event: it carries an event date."""
        return self.event_date is not None

    def recurrence_rule(self) -> "RecurrenceRule | None":
        """Return this note's parsed recurrence rule, or None when it has none.

        Returns:
            The parsed :class:`RecurrenceRule` (weekly, monthly, or yearly), or
            ``None`` when the note carries no rule or the stored rule is
            unreadable by this checkout (a newer worktree may own a frequency
            this revision cannot parse; ignoring it keeps the document
            forward-compatible instead of crashing).
        """
        if not self.recurrence:
            return None
        try:
            return _parse_recurrence_rule(self.recurrence)
        except ValueError:
            return None

    def recurrence_weekdays(self) -> tuple[int, ...]:
        """Return the weekdays this event repeats on, Monday-first and sorted.

        Returns:
            ``datetime.weekday()`` indexes (Monday ``0`` … Sunday ``6``) parsed
            from the ``recurrence`` rule, or an empty tuple when the note has no
            rule or the stored rule is unreadable by this checkout (a newer
            worktree may own a rule form this revision cannot parse; ignoring it
            keeps the document forward-compatible instead of crashing).
        """
        rule = self.recurrence_rule()
        return rule.weekdays if rule is not None else ()

    def recurrence_start_date(self) -> date | None:
        """Return the first day the recurrence may fire, or None when unbounded.

        Returns:
            The parsed ``recurrence_start`` date, or ``None`` when the note sets
            no lower bound or the stored value is unreadable by this checkout
            (kept forward-compatible: an unparsable bound is ignored rather than
            crashing the expansion).
        """
        return _parse_recurrence_bound(self.recurrence_start)

    def recurrence_end_date(self) -> date | None:
        """Return the last day the recurrence may fire, or None when unbounded.

        Returns:
            The parsed ``recurrence_end`` date, or ``None`` when the note sets no
            upper bound or the stored value is unreadable by this checkout.
        """
        return _parse_recurrence_bound(self.recurrence_end)

    def is_recurring(self) -> bool:
        """Return True when this note is an event repeating on a readable rule."""
        return self.event_date is not None and self.recurrence_rule() is not None

    def notify_before_duration(self) -> timedelta | None:
        """Return the notify-before offset as a duration, or ``None`` when unset."""
        return _parse_notify_before(self.notify_before) if self.notify_before else None

    def notification_instant(self) -> datetime | None:
        """Return when this note's alert becomes due, or ``None`` when not armed."""
        if self.deadline is not None and self.event_date is None:
            return self.deadline_datetime()
        event = self.event_date_datetime()
        offset = self.notify_before_duration()
        if event is not None and offset is not None:
            return event - offset
        return None

    def notification_is_due(self, now: datetime) -> bool:
        """Return whether this note has an active notification at ``now``.

        Args:
            now: Time used to evaluate the deadline or event notification,
                normalized to UTC before comparison.

        Disabled or explicitly acknowledged notifications are inactive even
        after their trigger instant has passed.
        """
        if not self.notify or self.notified_at is not None:
            return False
        notify_at = self.notification_instant()
        return bool(
            notify_at is not None
            and notify_at.astimezone(timezone.utc) <= now.astimezone(timezone.utc)
        )

    def is_daily_done(self, now: datetime | None = None) -> bool:
        """Return whether this daily task is marked done within the current day.

        The day boundary is the most recent :data:`DAILY_RESET_HOUR` (6 AM local)
        instant at or before ``now``; a ``daily_done_at`` earlier than that has
        been reset and the task counts as undone again.
        """
        if not self.daily or self.daily_done_at is None:
            return False
        marked = _parse_datetime(self.daily_done_at).astimezone()
        return marked >= daily_reset_boundary(now)


_NOTE_ENTRY_FIELDS = frozenset(item.name for item in dataclass_fields(NoteEntry))


def _note_entry_from_value(value: dict[str, Any]) -> NoteEntry:
    """Build a local note view while ignoring fields owned by newer worktrees.

    The raw dictionary remains authoritative for persistence. Filtering only
    at the dataclass boundary lets older checkouts read additive note metadata
    without requiring every worktree to deploy the same model first.
    """
    return NoteEntry(
        **{name: value[name] for name in _NOTE_ENTRY_FIELDS if name in value}
    )


@dataclass(frozen=True)
class EventOccurrence:
    """One concrete instance generated from a recurring event template.

    Occurrences are derived values — they are never persisted. Renderers (the
    recurring tab, the month calendar, the rolling next-24-hours bar) ask
    :meth:`NotesStore.recurring_occurrences` for the instances inside a window
    and read ``entry`` for the note's text, priority, tags, and id.

    Attributes:
        entry: The template note that produced this instance.
        start: Instance start, carrying the template's wall-clock time of day.
        end: Instance end when the template has a duration, else ``None``.
    """

    entry: NoteEntry
    start: datetime
    end: datetime | None = None


@dataclass(frozen=True)
class NoteDuplicate:
    """One existing note found to be a near-duplicate of a query text.

    Attributes:
        note: The persisted :class:`NoteEntry` that matched.
        collection: The collection name (from :data:`COLLECTIONS`) the note
            lives in, so callers can report where the redundant entry sits.
        score: The content-similarity score in ``[0.0, 1.0]`` against the query
            (see :func:`src.notes.duplicate_detection.similarity`).
    """

    note: NoteEntry
    collection: str
    score: float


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
    matches = _rank_similar(
        text,
        pairs,
        limit=limit,
        min_score=min_score,
        key=lambda pair: pair[1].text,
    )
    return [
        NoteDuplicate(note=match.item[1], collection=match.item[0], score=match.score)
        for match in matches
    ]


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


@dataclass(frozen=True)
class AgentPreset:
    """Reusable coding-agent launcher configuration stored beside the notes."""

    id: str
    harness: str
    model: str | None = None
    effort: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return the validated JSON representation for this preset."""
        return asdict(self)


@dataclass(frozen=True)
class ProjectEntry:
    """One project tag: a stable id, a display name, and an RGB color.

    The list position inside the shared document's ``projects`` section is
    meaningful: it is the 1-10 quick-assign number shown in the project
    submenu, and Alt+Up/Down reordering rewrites that position.
    """

    id: str
    name: str
    color: tuple[int, int, int]
    # Absolute path of the git repository this project tag points at, used by
    # the Enter "send note to a coding agent" flow to pick the working
    # directory. ``None`` until the user tags a repo from the project submenu.
    path: str | None = None
    # When True the project is hidden from the bottom completion footer of the
    # main notes browse list but stays listed (dimmed) in the project submenu
    # so its slot digit and tagged notes are preserved. Bound to the stable id
    # so it survives reorders and renames.
    hidden: bool = False
    # Optional 1-based GNOME workspace where agent terminals for this project
    # should open. ``None`` preserves the legacy unassigned behavior.
    workspace: int | None = None
    # When True the project is in "vibe mode": the § + Right code review is
    # suppressed for its sessions unless the user holds Ctrl to force a review.
    # The flag is rendered as a leading "VIBE MODE" tag in the project name so
    # it is unmistakable inside the projects submenu. Persisted, additive, and
    # preserved by sibling worktrees that do not know the flag.
    vibe: bool = False
    # When True every note tagged with this project inherits the "cannot be
    # done with one agent" mark (robot+stop badge + red send confirmation).
    # Per-note toggles are blocked while this default is on. Purely additive
    # metadata (see AGENTS.md "Shared Notes Store Compatibility").
    cannot_one_agent: bool = False
    # Optional short external tag (e.g. "ACC" for Agent Command Center) shown
    # immediately left of the project's color square in the projects submenu,
    # rendered in the same project color. It is free text the user types in the
    # project config editor. Empty preserves the legacy square-only look.
    # Persisted, additive, and preserved by sibling worktrees unaware of it.
    label: str = ""
    # Launch default inherited only by Codex notes without an explicit override.
    agent_codex_instance: int | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON representation with the color as a plain list."""
        value: dict[str, Any] = {"id": self.id, "name": self.name, "color": list(self.color)}
        if self.path is not None:
            value["path"] = self.path
        if self.hidden:
            value["hidden"] = True
        if self.workspace is not None:
            value["workspace"] = self.workspace
        if self.vibe:
            value["vibe"] = True
        if self.cannot_one_agent:
            value["cannot_one_agent"] = True
        if self.label:
            value["label"] = self.label
        if self.agent_codex_instance is not None:
            value["agent_codex_instance"] = self.agent_codex_instance
        return value


@dataclass(frozen=True)
class GithubActivityEntry:
    """One timestamped star or fork change detected for a linked project."""

    kind: str
    repository: str
    username: str
    occurred_at: str
    detected_at: str

    def as_dict(self) -> dict[str, str]:
        """Return the additive JSON record stored in the notes document."""
        return asdict(self)


def _github_activity_from_value(value: Any) -> GithubActivityEntry | None:
    """Parse one stored GitHub activity record, ignoring malformed additions."""
    if not isinstance(value, dict):
        return None
    names = ("kind", "repository", "username", "occurred_at", "detected_at")
    if not all(isinstance(value.get(name), str) and value[name] for name in names):
        return None
    return GithubActivityEntry(**{name: value[name] for name in names})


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
            instant = datetime.fromisoformat(entry.occurred_at.replace("Z", "+00:00"))
        except ValueError:
            continue
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=timezone.utc)
        day = instant.astimezone(timezone_override).date().isoformat()
        net[day] = net.get(day, 0) + (1 if entry.kind == "starred" else -1)
    return {day: count for day, count in net.items() if count > 0}




@dataclass(frozen=True)
class GroupEntry:
    """One project group: a stable id, a display name, and member project ids.

    Groups are browse-list filter collections only; notes are not tagged with a
    group. Each group may reference any number of existing projects.
    """

    id: str
    name: str
    project_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON representation with ``project_ids`` as a plain list."""
        return {
            "id": self.id,
            "name": self.name,
            "project_ids": list(self.project_ids),
        }


@dataclass(frozen=True)
class TagEntry:
    """One lightweight label: a stable id, a display name, and an RGB color.

    Tags mirror :class:`ProjectEntry` (same quick-assign 1-10 slot ordering and
    the same color-randomizing config component) but carry no git-repository
    binding. ``name`` is user-defined free text shown verbatim on tagged notes
    as a colored token, so it need not be a project name.
    """

    id: str
    name: str
    color: tuple[int, int, int]

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON representation with the color as a plain list."""
        return {"id": self.id, "name": self.name, "color": list(self.color)}


def _group_from_value(value: dict[str, Any]) -> GroupEntry:
    project_ids = value.get("project_ids", [])
    if not isinstance(project_ids, list):
        raise ValueError("notes JSON group project_ids must be a list")
    return GroupEntry(
        id=value["id"],
        name=value["name"],
        project_ids=[pid for pid in project_ids if isinstance(pid, str)],
    )


def _tag_from_value(value: dict[str, Any]) -> TagEntry:
    return TagEntry(
        id=value["id"],
        name=value["name"],
        color=tuple(value["color"]),
    )

@dataclass(frozen=True)
class ProjectCompletion:
    """Aggregated done/total counts for one project across the notes stores.

    ``done`` is the number of tasks recorded in ``done_notes`` (marked done),
    and ``total`` is ``done`` plus the number of active tasks still pending
    (tagged notes in ``current_notes`` or ``in_progress_notes``), for every note
    tagged with the project. A note tagged with several projects counts once
    toward each project it is tagged with.
    """

    project_id: str
    name: str
    color: tuple[int, int, int]
    done: int
    total: int

    @property
    def remaining(self) -> int:
        """Return how many tagged tasks are not yet done."""
        return max(self.total - self.done, 0)

    @property
    def percent(self) -> int:
        """Return the completion percentage rounded to a whole number (0-100)."""
        if self.total == 0:
            return 0
        return round(100 * self.done / self.total)

# Upper bound on a project's external label so a stray long string cannot push
# the color square off the projects submenu. Short badges (e.g. "ACC") are the
# intended use; longer text is truncated rather than rejected.
_MAX_PROJECT_LABEL_CHARS = 12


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
    return " ".join(kept.split())[:_MAX_PROJECT_LABEL_CHARS]


def _project_from_value(value: dict[str, Any]) -> ProjectEntry:
    raw_hidden = value.get("hidden", False)
    return ProjectEntry(
        id=value["id"],
        name=value["name"],
        color=tuple(value["color"]),
        path=value.get("path"),
        hidden=bool(raw_hidden),
        workspace=normalize_workspace(value.get("workspace")),
        vibe=bool(value.get("vibe", False)),
        cannot_one_agent=bool(value.get("cannot_one_agent", False)),
        label=normalize_project_label(value.get("label")),
        agent_codex_instance=(
            value.get("agent_codex_instance")
            if type(value.get("agent_codex_instance")) is int
            and value["agent_codex_instance"] > 0 else None
        ),
    )


class NotesStore(BaseComponent):
    """Read and mutate one collection in the shared structured notes document."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        max_entries: int | None = None,
        logger=None,
        sync=None,
        *,
        collection: str = "current_notes",
        legacy_current_path: str | os.PathLike[str] | None = None,
        legacy_used_path: str | os.PathLike[str] | None = None,
    ):
        """Initialize a collection-backed store.

        Args:
            path: Path to the shared ``notes.json`` document.
            max_entries: Optional oldest-entry retention cap for this collection.
            logger: Repository debug logger.
            sync: Optional Git synchronization collaborator notified after writes.
            collection: ``current_notes`` or ``used_notes``.
            legacy_current_path: Old active-notes text file to import once.
            legacy_used_path: Old used-notes text file to import once.
        """
        if collection not in COLLECTIONS:
            raise ValueError(f"unknown notes collection: {collection}")
        self.path = Path(path)
        self.collection = collection
        self.max_entries = max_entries
        self.sync = sync
        self.legacy_current_path = Path(legacy_current_path) if legacy_current_path else None
        self.legacy_used_path = Path(legacy_used_path) if legacy_used_path else None
        self._notification_dismissed_listeners: list[Callable[[str], None]] = []
        # Closest matches found by the always-on similarity check during the
        # most recent add(); read by callers that want to show the user how
        # near the new note landed to an existing one.
        self.last_similar_notes: list[NoteDuplicate] = []
        self._lock = document_lock(self.path)
        super().__init__(logger)
        self.log_entry(
            "notes_store.py_NotesStore.__init__",
            path=str(self.path),
            collection=collection,
            max_entries=max_entries,
        )

    def read_newest_first(self) -> list[str]:
        """Return display-ordered note text for compatibility with existing callers."""
        return [entry.text for entry in self.read_entries_sorted()]

    @contextmanager
    def mutation_transaction(self) -> Iterator[None]:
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

    def read_agent_presets(self) -> list[AgentPreset]:
        """Return the reusable agent presets in their user-visible order."""
        with self._lock:
            return [
                AgentPreset(
                    id=value["id"],
                    harness=value["harness"],
                    model=value.get("model"),
                    effort=value.get("effort"),
                )
                for value in self._read_document()["agent_presets"]
            ]

    def add_agent_preset(
        self, harness: str, model: str | None, effort: str | None,
        *, after_id: str | None = None,
    ) -> AgentPreset:
        """Persist a reusable agent preset after the specified preset when present.

        Parameters: self - store; harness - agent launcher; model - model identifier; effort - reasoning level; after_id - preceding preset id or None.
        Returns: the new preset.
        """
        print(f"self={self}, harness={harness}, model={model}, effort={effort}, after_id={after_id}")
        _validate_agent_preset(harness, model, effort)
        preset = AgentPreset(str(uuid.uuid4()), harness, model, effort)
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

    def update_agent_preset(
        self, preset_id: str, harness: str, model: str | None, effort: str | None
    ) -> AgentPreset | None:
        """Replace a reusable preset, returning ``None`` when it no longer exists."""
        _validate_agent_preset(harness, model, effort)
        preset = AgentPreset(preset_id, harness, model, effort)
        with self._lock:
            document = self._read_document()
            if not any(value["id"] == preset_id for value in document["agent_presets"]):
                return None
            document["agent_presets"] = [
                {**value, **preset.as_dict()} if value["id"] == preset_id else value
                for value in document["agent_presets"]
            ]
            self._write_document(document)
        self.logger.info("notes_store.py:update_agent_preset", preset_id=preset_id)
        self._record_change("Edit agent preset")
        return preset

    def remove_agent_preset(self, preset_id: str) -> bool:
        """Delete a reusable preset without changing any existing notes."""
        with self._lock:
            document = self._read_document()
            presets = [value for value in document["agent_presets"] if value["id"] != preset_id]
            if len(presets) == len(document["agent_presets"]):
                return False
            document["agent_presets"] = presets
            self._write_document(document)
        self.logger.info("notes_store.py:remove_agent_preset", preset_id=preset_id)
        self._record_change("Remove agent preset")
        return True

    def move_agent_preset(self, preset_id: str, offset: int) -> list[AgentPreset]:
        """Shift a reusable agent preset up or down its quick-apply slot order.

        Args:
            preset_id: Stable id of the preset to move.
            offset: -1 to move toward slot 1, +1 toward the end; clamped.

        Returns:
            The complete preset catalog in its new persisted order.
        """
        moved_from: int | None = None
        moved_to: int | None = None
        with self._lock:
            document = self._read_document()
            presets = list(document["agent_presets"])
            index = next(
                (i for i, value in enumerate(presets) if value["id"] == preset_id),
                None,
            )
            if index is not None:
                target = min(max(index + offset, 0), len(presets) - 1)
                if target != index:
                    value = presets.pop(index)
                    presets.insert(target, value)
                    document["agent_presets"] = presets
                    self._write_document(document)
                    moved_from = index + 1
                    moved_to = target + 1
                    self._record_change("Reorder agent presets")
            result = [
                AgentPreset(
                    id=value["id"],
                    harness=value["harness"],
                    model=value.get("model"),
                    effort=value.get("effort"),
                )
                for value in presets
            ]
        if moved_from is not None and moved_to is not None:
            self.logger.info(
                "notes_store.py:move_agent_preset",
                preset_id=preset_id,
                from_slot=moved_from,
                to_slot=moved_to,
            )
        return result

    def _project_slot_map(self, document: dict[str, Any]) -> dict[str, int]:
        """Map each project id to its 1-based quick-assign slot (list position)."""
        return {value["id"]: i + 1 for i, value in enumerate(document["projects"])}

    def _tag_slot_map(self, document: dict[str, Any]) -> dict[str, int]:
        """Map each tag id to its 1-based quick-assign slot (list position)."""
        return {value["id"]: i + 1 for i, value in enumerate(document["tags"])}

    def _sort_active_entries(self, entries: list[NoteEntry]) -> list[NoteEntry]:
        """Sort active notes with the project/tag-aware active sort key.

        Reads the project and tag ordering from the shared document so notes
        tie-break by their assigned quick-assign slot; see :func:`_active_sort_key`.
        """
        document = self._read_document()
        project_slots = self._project_slot_map(document)
        tag_slots = self._tag_slot_map(document)
        return sorted(
            entries,
            key=lambda entry: _active_sort_key(entry, project_slots, tag_slots),
        )

    def read_entries_sorted(self) -> list[NoteEntry]:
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
                _note_entry_from_value(value)
                for value in self._read_document()[self.collection]
            ]
        if self.collection in _ACTIVE_COLLECTIONS:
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
        return sorted(entries, key=lambda entry: _parse_datetime(entry.created_at), reverse=True)

    def rank_similar_notes(
        self,
        text: str,
        *,
        limit: int = DUPLICATE_RANK_LIMIT,
        min_score: float = DUPLICATE_MIN_REPORT_SCORE,
        collections: Iterable[str] | None = None,
    ) -> list[NoteDuplicate]:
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
        return _ranked_duplicates(text, pairs, limit=limit, min_score=min_score)

    def _report_similar_notes(
        self,
        document: dict[str, Any],
        text: str,
        threshold: float,
        *,
        limit: int = DUPLICATE_RANK_LIMIT,
        min_score: float = DUPLICATE_MIN_REPORT_SCORE,
    ) -> list[NoteDuplicate]:
        """Rank the active notes closest to ``text`` and log them with scores.

        This advisory check ranks the previously committed Notes snapshot after
        the write releases its lock. It adds no extra document read. Matches at
        or above ``threshold`` are additionally logged as a
        near-duplicate warning; everything else is logged at info level as a
        ranked "closest matches" list so the caller can show the user how close
        the new note came to an existing one.

        Args:
            document: The pre-add snapshot, captured while holding the lock.
            text: The normalized text about to be stored.
            threshold: Similarity at or above which a match counts as a
                near-duplicate (drives the warning log level).
            limit: Maximum number of closest matches to report.
            min_score: Lowest similarity still worth reporting.

        Returns:
            The closest :class:`NoteDuplicate` results, most similar first
            (empty when the store holds nothing comparable).
        """
        if not text:
            return []
        pairs = self._scan_candidates(document, None)
        results = _ranked_duplicates(text, pairs, limit=limit, min_score=min_score)
        if not results:
            self.logger.file_log(
                "info",
                "notes_store.py:similarity_on_add",
                collection=self.collection,
                text=text,
                match_count=0,
            )
            return []
        # One compact "score | collection | text" row per closest match so the
        # log carries the same list the user is shown.
        ranked = [
            {
                "score": round(result.score, 3),
                "collection": result.collection,
                "text": result.note.text,
            }
            for result in results
        ]
        near_duplicates = [row for row, result in zip(ranked, results) if result.score >= threshold]
        if near_duplicates:
            # File-only even at warn level: this check now runs on every write,
            # and printing to stdout would corrupt the machine-readable JSON
            # that ``pa`` subcommands emit there. Callers surface the list.
            self.logger.file_log(
                "warn",
                "notes_store.py:duplicate_on_add",
                collection=self.collection,
                text=text,
                threshold=round(threshold, 3),
                match_count=len(near_duplicates),
                top_score=ranked[0]["score"],
                duplicate_of=results[0].note.text,
                matches=ranked,
            )
        else:
            self.logger.file_log(
                "info",
                "notes_store.py:similarity_on_add",
                collection=self.collection,
                text=text,
                threshold=round(threshold, 3),
                match_count=len(ranked),
                top_score=ranked[0]["score"],
                matches=ranked,
            )
        return results

    def _scan_candidates(
        self, document: dict[str, Any], collections: Iterable[str] | None
    ) -> list[tuple[str, NoteEntry]]:
        """Return ``(collection, note)`` pairs to compare against for dedup.

        Args:
            document: The already-read shared document.
            collections: Collections to scan; ``None`` scans the active task
                lists (:data:`_ACTIVE_COLLECTIONS`), which is where redundant
                todo entries matter. Archived history (``used``/``done``) is
                excluded by default.

        Returns:
            Flattened ``(collection_name, NoteEntry)`` pairs.
        """
        scanned = tuple(collections) if collections is not None else tuple(_ACTIVE_COLLECTIONS)
        pairs: list[tuple[str, NoteEntry]] = []
        for name in scanned:
            if name not in COLLECTIONS:
                raise ValueError(f"unknown notes collection: {name}")
            for value in document.get(name, []):
                pairs.append((name, _note_entry_from_value(value)))
        return pairs

    def find_near_duplicates(
        self,
        text: str,
        *,
        threshold: float = DUPLICATE_THRESHOLD,
        collections: Iterable[str] | None = None,
        exclude_id: str | None = None,
    ) -> list[NoteDuplicate]:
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
        matches = _find_near_duplicates(
            text,
            pairs,
            threshold=threshold,
            key=lambda pair: pair[1].text,
            skip=(lambda pair: pair[1].id == exclude_id) if exclude_id else None,
        )
        results = [
            NoteDuplicate(note=match.item[1], collection=match.item[0], score=match.score)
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

    def find_duplicate_clusters(
        self,
        *,
        threshold: float = DUPLICATE_THRESHOLD,
        collections: Iterable[str] | None = None,
    ) -> list[list[NoteDuplicate]]:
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
                if _find_near_duplicates(
                    pairs[i][1].text,
                    [pairs[j]],
                    threshold=threshold,
                    key=lambda pair: pair[1].text,
                ):
                    union(i, j)
        grouped: dict[int, list[int]] = {}
        for index in range(len(pairs)):
            grouped.setdefault(find(index), []).append(index)
        clusters: list[list[NoteDuplicate]] = []
        for members in grouped.values():
            if len(members) < 2:
                continue
            anchor_collection, anchor_note = pairs[members[0]]
            cluster = [NoteDuplicate(note=anchor_note, collection=anchor_collection, score=1.0)]
            for member in members[1:]:
                collection, note = pairs[member]
                cluster.append(
                    NoteDuplicate(
                        note=note,
                        collection=collection,
                        score=_text_similarity(anchor_note.text, note.text),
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

    def ensure_exists(self) -> None:
        """Create or migrate the shared document without changing any notes."""
        with self._lock:
            document = self._read_document()
            if not self.path.exists():
                self._write_document(document)

    def subscribe_notification_dismissed(self, listener: Callable[[str], None]) -> None:
        """Register a callback invoked when a note's visible alert should close.

        Args:
            listener: Callable receiving the stable note id after an alert is
                disabled, acknowledged by paste, or removed.
        """
        if listener not in self._notification_dismissed_listeners:
            self._notification_dismissed_listeners.append(listener)

    def add(
        self,
        note: str,
        *,
        dedupe: bool = False,
        terminal_launch: bool = False,
        deadline: str | datetime | None = None,
        event_date: str | datetime | None = None,
        event_end: str | datetime | None = None,
        recurrence: str | Iterable[int] | None = None,
        notify_before: str | timedelta | None = None,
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
        schedule_duration: str | timedelta | None = None,
        images: list[str] | None = None,
        note_id: str | None = None,
        multiline: bool = False,
        detect_duplicates: bool = True,
        duplicate_threshold: float = DUPLICATE_THRESHOLD,
    ) -> bool:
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
              file=sys.stderr)
        normalized = self._normalize(note, multiline=multiline)
        normalized_deadline = _normalize_deadline(deadline)
        normalized_event_date = _normalize_event_date(event_date)
        normalized_event_end = _normalize_event_date(event_end)
        normalized_recurrence = _normalize_recurrence(recurrence)
        normalized_notify_before = _normalize_notify_before(notify_before)
        if normalized_event_date is not None:
            normalized_deadline = None
        else:
            # An end time is only meaningful for a dated event; drop a stray end
            # on an undated note so it never lingers as orphaned metadata.
            normalized_event_end = None
            # Likewise a recurrence: without an event date there is no time of
            # day for the rule to repeat.
            normalized_recurrence = None
        normalized_schedule = _normalize_notify_before(schedule_duration)
        _validate_metadata(notify=notify, priority=priority, project=project, tags=tags, agent_harness=agent_harness, agent_model=agent_model, agent_effort=agent_effort)
        if images is not None and not all(_valid_image_name(image) for image in images):
            raise ValueError("invalid note image attachment")
        self.log_entry(
            "notes_store.py_add", collection=self.collection, note=normalized, dedupe=dedupe
        )
        if not normalized:
            print(False, file=sys.stderr)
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
                asdict(
                    _new_entry(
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
        print(True, file=sys.stderr)
        return True

    def update_text_and_metadata_at(
        self,
        sorted_index: int,
        note: str,
        *,
        deadline: str | datetime | None,
        event_date: str | datetime | None = None,
        notify_before: str | timedelta | None = None,
        notify: bool,
        priority: str | None,
        project: str | None = None,
        daily: bool = False,
        tags: list[str] | None = None,
        agent_harness: str | None = None,
        agent_model: str | None = None,
        agent_effort: str | None = None,
        night_mode: bool | object = _UNSET,
        cannot_one_agent: bool | object = _UNSET,
        schedule_duration: str | timedelta | None | object = _UNSET,
        images: list[str] | None = None,
        multiline: bool = False,
    ) -> NoteEntry | None:
        """Atomically replace a selected note's text and compose metadata.

        ``night_mode`` and ``cannot_one_agent`` default to :data:`_UNSET` so
        callers that only change unrelated metadata (e.g. the per-note
        agent-config editor saving harness/model/effort) preserve those flags
        instead of clearing them. Pass an explicit ``True``/``False`` to change
        either flag.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            note: Replacement note text.
            deadline: Optional timezone-aware deadline.
            event_date: Optional timezone-aware event date and time.
            notify_before: Optional ``HH:MM:SS`` duration before an event date.
            notify: Whether deadline notification is enabled.
            priority: Optional high, medium, or low priority.
            project: Optional stable id of the tagged project.
            daily: Whether the note is a recurring daily task. Clearing the flag
                also clears any recorded ``daily_done_at``; keeping it set
                preserves today's done state so editing text never un-crosses a
                task already marked done.
            tags: Optional list of stable tag ids attached to the note; replacing
                it overwrites the existing tag set wholesale.
            images: Replacement private copied-image filenames. ``None`` keeps
                the card's existing attachments.
            multiline: When ``True``, preserve embedded newlines (inline
                multi-line editing) instead of collapsing to a single line.

        Returns:
            The updated stable note, or None for an invalid index or blank text.
        """
        normalized = self._normalize(note, multiline=multiline)
        normalized_deadline = _normalize_deadline(deadline)
        normalized_event_date = _normalize_event_date(event_date)
        normalized_notify_before = _normalize_notify_before(notify_before)
        if normalized_event_date is not None:
            normalized_deadline = None
        _validate_metadata(notify=notify, priority=priority, project=project, tags=tags, agent_harness=agent_harness, agent_model=agent_model, agent_effort=agent_effort)
        if images is not None and not all(_valid_image_name(image) for image in images):
            raise ValueError("invalid note image attachment")
        if not normalized:
            return None
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            normalized_schedule = (
                target.schedule_duration
                if schedule_duration is _UNSET
                else _normalize_notify_before(schedule_duration)
            )
            notified_at = target.notified_at
            if (
                normalized_deadline != target.deadline
                or normalized_notify_before != target.notify_before
                or (not target.notify and notify)
            ):
                notified_at = None
            daily_done_at = target.daily_done_at if daily else None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "text": normalized,
                    "edited_at": _edit_stamp(target, normalized),
                    "deadline": normalized_deadline,
                    "event_date": normalized_event_date,
                    "notify_before": normalized_notify_before,
                    "notify": notify,
                    "notified_at": notified_at,
                    "priority": priority,
                    "project": project,
                    "daily": daily,
                    "daily_done_at": daily_done_at,
                    "tags": tags if tags is not None else list(target.tags),
                    "agent_harness": agent_harness,
                    "agent_model": agent_model,
                    "agent_effort": agent_effort,
                    "night_mode": target.night_mode if night_mode is _UNSET else night_mode,
                    "cannot_one_agent": (
                        target.cannot_one_agent
                        if cannot_one_agent is _UNSET
                        else cannot_one_agent
                    ),
                    "schedule_duration": normalized_schedule,
                    "images": list(target.images) if images is None else list(images),
                    # Editing/replacing a schedule restarts it only for an
                    # unlocked active note; a chained child stays frozen.
                    "schedule_started_at": (
                        target.schedule_started_at
                        if schedule_duration is _UNSET
                        else (
                            datetime.now(timezone.utc).isoformat(timespec="microseconds")
                            if normalized_schedule is not None and target.blocked_on is None
                            else None
                        )
                    ),
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:update_text_and_metadata_at",
            note_id=updated.id,
            deadline=updated.deadline,
            notify=updated.notify,
            priority=updated.priority,
        )
        self._record_change("Edit note and metadata")
        if target.notify and not updated.notify:
            self._emit_notification_dismissed(updated.id)
        return updated

    def remove_at(self, sorted_index: int) -> str | None:
        """Remove and return an entry by its index in the display-sorted view."""
        self.log_entry(
            "notes_store.py_remove_at", collection=self.collection, index=sorted_index
        )
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            document[self.collection] = [
                value for value in document[self.collection] if value["id"] != target.id
            ]
            # A deleted parent must never leave its dependents stranded.
            _release_chained_children(document, target.id)
            self._write_document(document)
        self._record_change("Remove note")
        self._emit_notification_dismissed(target.id)
        return target.text

    def replace_with_children_by_id(
        self,
        parent: NoteEntry,
        child_texts: Iterable[str],
        *,
        backup: Callable[[Path], Path] | None = None,
    ) -> tuple[NoteEntry, ...] | None:
        """Atomically replace one todo note with inheriting child tasks.

        Every child copies the current raw parent record, including unknown
        fields from newer checkouts. Only identity and lifecycle timestamps are
        renewed. The expected ``parent`` must still match all owned fields;
        otherwise no backup or write occurs. A backup is required before the
        single document write, which also removes the parent and releases its
        chained dependents using the normal deletion rule.

        Args:
            parent: Note as selected before model generation.
            child_texts: Two to twenty validated child task texts.
            backup: Timestamped backup function; injectable for temp-path tests.

        Returns:
            New entries, or ``None`` if the parent changed or disappeared.
        """
        if self.collection != "current_notes":
            raise ValueError("task splitting requires a todo store")
        texts = tuple(self._normalize(text) for text in child_texts)
        if (
            not 2 <= len(texts) <= 20
            or any(not text or len(text) > 1200 for text in texts)
            or len({text.casefold() for text in texts}) != len(texts)
            or parent.text.strip().casefold() in {text.casefold() for text in texts}
        ):
            raise ValueError("task split requires distinct child tasks")
        self.logger.info(
            "notes_store.py:task_split_accept_started",
            parent_id=parent.id,
            child_count=len(texts),
        )
        with self.mutation_transaction():
            document = self._read_document()
            notes = document[self.collection]
            position = next(
                (index for index, value in enumerate(notes) if value["id"] == parent.id),
                None,
            )
            if position is None or _note_entry_from_value(notes[position]) != parent:
                self.logger.warn(
                    "notes_store.py:task_split_parent_changed", parent_id=parent.id
                )
                return None
            if self.max_entries is not None and len(notes) - 1 + len(texts) > self.max_entries:
                raise ValueError("task split exceeds the todo collection limit")
            raw_parent = notes[position]
            instant = datetime.now(timezone.utc)
            children: list[dict[str, Any]] = []
            for index, text in enumerate(texts):
                child = copy.deepcopy(raw_parent)
                # Active lists sort newest first. Give each later proposal a
                # slightly older stamp so the model's task order is preserved.
                created_at = (instant - timedelta(microseconds=index)).isoformat(
                    timespec="microseconds"
                )
                child.update(
                    id=str(uuid.uuid4()),
                    text=text,
                    created_at=created_at,
                    edited_at=None,
                    original_text=None,
                    notified_at=None,
                    daily_done_at=None,
                    agent_task=None,
                    schedule_started_at=(created_at if child.get("schedule_duration") else None),
                )
                children.append(child)
            notes[position:position + 1] = children
            _release_chained_children(document, parent.id)
            backup_path = (backup or create_notes_backup)(self.path)
            self.logger.info(
                "notes_store.py:task_split_backup_created",
                parent_id=parent.id,
                path=str(backup_path),
            )
            self._write_document(document)
            self._record_change("Split task into child tasks")
        self._emit_notification_dismissed(parent.id)
        self.logger.info(
            "notes_store.py:task_split_applied", parent_id=parent.id,
            child_ids=[child["id"] for child in children],
        )
        return tuple(_note_entry_from_value(child) for child in children)

    def duplicate_at(self, sorted_index: int) -> NoteEntry | None:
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
            base = _parse_datetime(target.created_at)
            clone = _new_entry(
                target.text,
                created_at=base + timedelta(microseconds=1),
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
            document[self.collection].append(asdict(clone))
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

    def move_at_to(
        self,
        sorted_index: int,
        target_collection: str,
        target_cap: int | None = None,
        *,
        clear_schedule: bool = False,
    ) -> NoteEntry | None:
        """Atomically move a displayed entry into another notes collection.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            target_collection: Destination collection from :data:`COLLECTIONS`.
            target_cap: Optional oldest-entry retention cap applied to the
                target collection after the move.
            clear_schedule: Remove a consumed relative schedule while moving.

        Returns:
            The moved entry with all metadata intact, or ``None`` when the
            index is out of range. Moves out of the active list automatically
            switch the note's notification bell off so archived (used/done)
            notes never alarm; every other field is preserved verbatim.
        """
        if target_collection not in COLLECTIONS:
            raise ValueError(f"unknown notes collection: {target_collection}")
        if target_collection == self.collection:
            raise ValueError("source and target notes collections must differ")
        self.log_entry(
            "notes_store.py_move_at_to",
            source_collection=self.collection,
            target_collection=target_collection,
            index=sorted_index,
        )
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            moved = self._move_value_by_id(
                document,
                target.id,
                target_collection,
                target_cap=target_cap,
                clear_schedule=clear_schedule,
            )
            if moved is None:
                return None
            self._write_document(document)
        self._record_change("Move note between collections")
        # A note leaving the active list must cancel any pending deadline
        # notification, matching removal (e.g. marking a task done).
        if self.collection in _ACTIVE_COLLECTIONS:
            self._emit_notification_dismissed(moved.id)
        self.logger.info(
            "notes_store.py:move_at_to",
            note_id=moved.id,
            source_collection=self.collection,
            target_collection=target_collection,
        )
        return moved

    def terminal_launch_ids(self) -> set[str]:
        """Read only active CLI launches that have never changed collection.
        Parameters: self - source notes store.
        Returns: IDs eligible for abandoned-launch recovery.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        result = set()
        if self.collection == "in_progress_notes":
            with self._lock:
                result = {
                    row["id"] for row in self._read_document()[self.collection]
                    if row.get("terminal_launch") is True and not row.get("benched")
                    and not row.get("agent_transferred") and not row.get("watched_acc_session_id")
                }
        print(result, file=sys.stderr)
        return result

    def move_by_id(
        self,
        note_id: str,
        target_collection: str,
        target_cap: int | None = None,
        *,
        clear_schedule: bool = False,
    ) -> NoteEntry | None:
        """Atomically move a note by stable id across collections.

        Args:
            note_id: Stable note id in this store's collection.
            target_collection: Destination collection from :data:`COLLECTIONS`.
            target_cap: Optional destination retention cap.
            clear_schedule: Remove a consumed relative schedule while moving.

        Returns:
            The moved entry, or ``None`` when the id is not present.
        """
        if target_collection not in COLLECTIONS:
            raise ValueError(f"unknown notes collection: {target_collection}")
        if target_collection == self.collection:
            raise ValueError("source and target notes collections must differ")
        self.log_entry(
            "notes_store.py_move_by_id",
            source_collection=self.collection,
            target_collection=target_collection,
            note_id=note_id,
        )
        with self._lock:
            document = self._read_document()
            moved = self._move_value_by_id(
                document,
                note_id,
                target_collection,
                target_cap=target_cap,
                clear_schedule=clear_schedule,
            )
            if moved is None:
                return None
            self._write_document(document)
        self._record_change("Move note between collections")
        if self.collection in _ACTIVE_COLLECTIONS:
            self._emit_notification_dismissed(moved.id)
        self.logger.info(
            "notes_store.py:move_by_id",
            note_id=moved.id,
            source_collection=self.collection,
            target_collection=target_collection,
        )
        return moved

    def touch_at(self, sorted_index: int) -> NoteEntry | None:
        """Bump a displayed entry to the newest history position, data intact.

        Only ``created_at`` is refreshed so newest-first views show the entry
        on top; deadline, priority, project, and notification state are
        preserved verbatim.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.

        Returns:
            The bumped entry, or ``None`` when the index is out of range.
        """
        self.log_entry(
            "notes_store.py_touch_at", collection=self.collection, index=sorted_index
        )
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            bumped = {
                **next(
                    dict(value)
                    for value in document[self.collection]
                    if value["id"] == target.id
                ),
                **asdict(target),
                "created_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            }
            document[self.collection] = [
                value for value in document[self.collection] if value["id"] != target.id
            ]
            document[self.collection].append(bumped)
            self._write_document(document)
        self._record_change("Bump note to newest")
        return _note_entry_from_value(bumped)

    def clear_schedule_at(self, sorted_index: int) -> NoteEntry | None:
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
            updated = NoteEntry(
                **{
                    **asdict(target),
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

    def update_schedule_at(
        self, sorted_index: int, schedule_duration: str | timedelta | None
    ) -> NoteEntry | None:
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
        normalized = _normalize_notify_before(schedule_duration)
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            started_at = (
                datetime.now(timezone.utc).isoformat(timespec="microseconds")
                if normalized is not None and target.blocked_on is None
                else None
            )
            updated = NoteEntry(
                **{
                    **asdict(target),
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

    def update_deadline_at(
        self, sorted_index: int, deadline: str | datetime | None
    ) -> NoteEntry | None:
        """Set a selected note deadline and clear prior delivery state.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            deadline: Timezone-aware datetime, ISO-8601 string, or ``None``.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        normalized = _normalize_deadline(deadline)
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            if target.event_date is not None:
                return target
            updated = NoteEntry(
                **{**asdict(target), "deadline": normalized, "notified_at": None}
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

    def update_notify_before_at(
        self, sorted_index: int, notify_before: str | timedelta | None
    ) -> NoteEntry | None:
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
        normalized = _normalize_notify_before(notify_before)
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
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

    def update_event_date_at(
        self, sorted_index: int, event_date: str | datetime | None
    ) -> NoteEntry | None:
        """Set a selected note's event date and time.

        Setting an event date clears any deadline on the note.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            event_date: Timezone-aware datetime, ISO-8601 string, or ``None``
                to clear the event date.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        normalized = _normalize_event_date(event_date)
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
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

    def update_recurrence_at(
        self, sorted_index: int, weekdays: str | Iterable[int] | None
    ) -> NoteEntry | None:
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
        normalized = _normalize_recurrence(weekdays)
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            if target.event_date is None:
                normalized = None  # no dated event → nothing to repeat
            updated = NoteEntry(
                **{
                    **asdict(target),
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

    def update_recurrence_window_at(
        self,
        sorted_index: int,
        start: str | date | datetime | None,
        end: str | date | datetime | None,
    ) -> NoteEntry | None:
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
        normalized_start = _normalize_recurrence_bound(start)
        normalized_end = _normalize_recurrence_bound(end)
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
            updated = NoteEntry(
                **{
                    **asdict(target),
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

    def update_event_end_at(
        self, sorted_index: int, event_end: str | datetime | None
    ) -> NoteEntry | None:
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
        normalized = _normalize_event_date(event_end)
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            if target.event_date is None:
                normalized = None  # no dated event → no end time to hang it on
            updated = NoteEntry(**{**asdict(target), "event_end": normalized})
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:update_event_end_at",
            note_id=updated.id,
            event_end=updated.event_end,
        )
        self._record_change("Update note event end")
        return updated

    def update_text_at(
        self, sorted_index: int, note: str, *, multiline: bool = False
    ) -> NoteEntry | None:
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
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "text": normalized,
                    "edited_at": _edit_stamp(target, normalized),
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

    def update_text_by_id(
        self,
        note_id: str,
        note: str,
        *,
        multiline: bool = False,
        record_original: bool = False,
    ) -> NoteEntry | None:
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
                    _note_entry_from_value(value)
                    for value in document[self.collection]
                    if value["id"] == note_id
                ),
                None,
            )
            if target is None:
                return None
            fields: dict[str, Any] = {
                **asdict(target),
                "text": normalized,
                "edited_at": _edit_stamp(target, normalized),
            }
            if (
                record_original
                and target.original_text is None
                and target.text != normalized
            ):
                fields["original_text"] = target.text
            updated = NoteEntry(**fields)
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:update_text_by_id",
            note_id=updated.id,
            collection=self.collection,
        )
        self._record_change("Edit note")
        return updated

    def update_tool_fields_by_id(
        self,
        note_id: str,
        *,
        text: str | object = _UNSET,
        deadline: str | datetime | None | object = _UNSET,
        notify: bool | object = _UNSET,
        priority: str | None | object = _UNSET,
        project: str | None | object = _UNSET,
        dispatch_skills: Iterable[str] | object = _UNSET,
    ) -> NoteEntry | None:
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
        normalized_text: str | object = _UNSET
        if text is not _UNSET:
            normalized_text = self._normalize(str(text))
            if not normalized_text:
                raise ValueError("note text must not be blank")
        normalized_deadline: str | None | object = _UNSET
        if deadline is not _UNSET:
            normalized_deadline = _normalize_deadline(deadline)
        if notify is not _UNSET and not isinstance(notify, bool):
            raise ValueError("note notify state must be a boolean")
        if priority is not _UNSET and priority is not None and priority not in PRIORITIES:
            raise ValueError(f"unknown note priority: {priority!r}")
        normalized_skills: list[str] | object = _UNSET
        if dispatch_skills is not _UNSET:
            normalized_skills = _normalize_dispatch_skills(dispatch_skills)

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
            target = _note_entry_from_value(raw)
            fields = asdict(target)
            if normalized_text is not _UNSET:
                fields["text"] = normalized_text
                fields["edited_at"] = _edit_stamp(target, normalized_text)
            if normalized_deadline is not _UNSET:
                if normalized_deadline is not None and target.event_date is not None:
                    raise ValueError("event notes cannot also carry a deadline")
                fields["deadline"] = normalized_deadline
                fields["notified_at"] = None
            if notify is not _UNSET:
                fields["notify"] = notify
                if notify and not target.notify:
                    fields["notified_at"] = None
                dismissed = bool(target.notify and not notify)
            if priority is not _UNSET:
                fields["priority"] = priority
            if project is not _UNSET:
                fields["project"] = project
            if normalized_skills is not _UNSET:
                fields["dispatch_skills"] = normalized_skills
            updated = NoteEntry(**fields)
            document[self.collection] = [
                _merge_record(value, asdict(updated))
                if value.get("id") == note_id
                else value
                for value in document[self.collection]
            ]
            self._write_document(document)
        self.logger.info(
            "notes_store.py:update_tool_fields_by_id",
            note_id=updated.id,
            collection=self.collection,
            text_changed=normalized_text is not _UNSET,
            deadline_changed=normalized_deadline is not _UNSET,
            notify_changed=notify is not _UNSET,
            notify=updated.notify,
            priority_changed=priority is not _UNSET,
            project_changed=project is not _UNSET,
            skills_changed=normalized_skills is not _UNSET,
        )
        self._record_change("Update note")
        if dismissed:
            self._emit_notification_dismissed(updated.id)
        return updated

    def restore_original_by_id(self, note_id: str) -> NoteEntry | None:
        """Put back the pre-rewrite text a note kept in ``original_text``.

        The saved form is consumed: after a restore the note holds no undo copy,
        so a later rewrite is free to capture a fresh one. Every other field —
        schedule, project, tags, images, agent metadata — is preserved.

        Args:
            note_id: Stable note id in this store's collection.

        Returns:
            The restored note, or ``None`` when the id is missing or the note
            never recorded an original form.
        """
        with self._lock:
            document = self._read_document()
            target = next(
                (
                    _note_entry_from_value(value)
                    for value in document[self.collection]
                    if value["id"] == note_id
                ),
                None,
            )
            if target is None or target.original_text is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "text": target.original_text,
                    "original_text": None,
                    "edited_at": _edit_stamp(target, target.original_text),
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:restore_original_by_id",
            note_id=updated.id,
            collection=self.collection,
        )
        self._record_change("Restore note original text")
        return updated

    def update_agent_model_by_id(
        self, note_id: str, model: str
    ) -> NoteEntry | None:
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
                    _note_entry_from_value(value)
                    for value in document[self.collection]
                    if value["id"] == note_id
                ),
                None,
            )
            if target is None:
                return None
            if target.agent_model == normalized_model:
                return target
            updated = NoteEntry(
                **{**asdict(target), "agent_model": normalized_model}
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

    def update_agent_codex_instance_by_id(
        self, note_id: str, instance_id: int | None
    ) -> NoteEntry | None:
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
                    _note_entry_from_value(value)
                    for value in document[self.collection]
                    if value["id"] == note_id
                ),
                None,
            )
            if target is None:
                return None
            if target.agent_codex_instance == instance_id:
                return target
            updated = NoteEntry(
                **{**asdict(target), "agent_codex_instance": instance_id}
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

    def set_project_by_id(
        self, note_id: str, project_id: str | None
    ) -> NoteEntry | None:
        """Replace only a note's project tag by stable id.

        Used by the brain dump flow: the dumped lines are stored immediately as
        untagged notes so no typed content can ever be lost, and the background
        Qwen Flash pass then tags each stored note by its stable id. Every other
        field (text, schedule, priority, tags, agent metadata) is preserved.

        Args:
            note_id: Stable note id in this store's collection.
            project_id: Stable project id to tag with, or ``None`` to clear the
                tag. Unknown ids are accepted here; callers validate against
                the projects list before calling.

        Returns:
            The updated note, the unchanged note when the tag already matches,
            or ``None`` when the note id is not in this collection.
        """
        normalized = (project_id or "").strip() or None
        with self._lock:
            document = self._read_document()
            target = next(
                (
                    _note_entry_from_value(value)
                    for value in document[self.collection]
                    if value["id"] == note_id
                ),
                None,
            )
            if target is None:
                return None
            if target.project == normalized:
                return target
            updated = NoteEntry(**{**asdict(target), "project": normalized})
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_project_by_id",
            note_id=updated.id,
            collection=self.collection,
            project=normalized,
        )
        self._record_change("Tag note project")
        return updated

    def set_watched_acc_session_by_id(self, note_id, session_id, tmux_name, name, key):
        """Bind a note to an ACC session while preserving other document fields.

        Parameters: self - notes store; note_id - stable note id; session_id - ACC registry id; tmux_name - live tmux identity; name - session display name; key - ACC snapshot identity.
        Returns: True when saved, or False when the note no longer exists.
        """
        print(f"self={object.__repr__(self)} note_id={note_id} session_id={session_id} tmux_name={tmux_name} name={name} key={key}")
        from .acc_session_binding import require_session_identity

        session_id, tmux_name, name, key = require_session_identity(session_id, tmux_name, name, key)
        with self._lock:
            document = self._read_document()
            target = next((_note_entry_from_value(value) for value in document[self.collection]
                           if value["id"] == note_id), None)
            if target is None:
                print(False)
                return False
            updated = NoteEntry(**{**asdict(target), "watched_acc_session_id": session_id,
                                   "watched_acc_tmux_name": tmux_name,
                                   "watched_acc_session_name": name, "watched_acc_key": key})
            self._replace(document, updated)
            self._write_document(document)
        self._record_change("Bind note to ACC session")
        print(True)
        return True

    def update_agent_task_by_id(self, note_id: str, task: str) -> NoteEntry | None:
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
        if not is_agent_title(normalized_task):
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
                    _note_entry_from_value(value)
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
            updated = NoteEntry(
                **{**asdict(target), "agent_task": normalized_task}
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

    def clear_agent_task_by_id(self, note_id: str) -> NoteEntry | None:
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
                    _note_entry_from_value(value)
                    for value in document[self.collection]
                    if value["id"] == note_id
                ),
                None,
            )
            if target is None or not str(target.agent_task or "").strip():
                return None
            previous = target.agent_task
            updated = NoteEntry(**{**asdict(target), "agent_task": None})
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

    def add_image_by_id(self, note_id: str, image_name: str) -> NoteEntry | None:
        """Attach one validated private image filename to a note by stable id."""
        if not _valid_image_name(image_name):
            return None
        with self._lock:
            document = self._read_document()
            target = next(
                (
                    _note_entry_from_value(value)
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
            updated = NoteEntry(**{**asdict(target), "images": images})
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info("notes_store.py:image_added", note_id=note_id, image=image_name)
        self._record_change("Add note image")
        return updated

    def remove_image_by_id(self, note_id: str, image_name: str) -> NoteEntry | None:
        """Detach one private image filename from a note by stable id."""
        if not _valid_image_name(image_name):
            return None
        with self._lock:
            document = self._read_document()
            target = next(
                (
                    _note_entry_from_value(value)
                    for value in document[self.collection]
                    if value["id"] == note_id
                ),
                None,
            )
            if target is None or image_name not in target.images:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "images": [value for value in target.images if value != image_name],
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info("notes_store.py:image_removed", note_id=note_id, image=image_name)
        self._record_change("Remove note image")
        return updated

    def set_priority_at(self, sorted_index: int, priority: str | None) -> NoteEntry | None:
        """Set or clear a selected note's high/medium/low priority.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            priority: One of :data:`PRIORITIES`, or ``None`` to clear.

        Returns:
            The updated note, or ``None`` when the index is out of range.

        Raises:
            ValueError: If ``priority`` is not a known priority name.
        """
        if priority is not None and priority not in PRIORITIES:
            raise ValueError(f"unknown note priority: {priority!r}")
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(**{**asdict(target), "priority": priority})
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_priority_at",
            note_id=updated.id,
            priority=updated.priority,
        )
        self._record_change("Set note priority")
        return updated

    def set_chronotype_at(
        self, sorted_index: int, chronotype: str | None
    ) -> NoteEntry | None:
        """Set or clear the part of the day a selected note's work suits.

        The chronotype is a preference, not a schedule: storing it never times,
        notifies, or moves the note. It only feeds the chronotype sort and
        filter, so a note can be re-banded freely at any point in its life.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            chronotype: One of :data:`CHRONOTYPES`, or ``None`` for "anytime".

        Returns:
            The updated note, or ``None`` when the index is out of range.

        Raises:
            ValueError: If ``chronotype`` is not a known band name.
        """
        if chronotype is not None and chronotype not in CHRONOTYPES:
            raise ValueError(f"unknown note chronotype: {chronotype!r}")
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(**{**asdict(target), "chronotype": chronotype})
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_chronotype_at",
            note_id=updated.id,
            chronotype=updated.chronotype,
        )
        self._record_change("Set note chronotype")
        return updated

    def toggle_notification_at(self, sorted_index: int) -> NoteEntry | None:
        """Toggle deadline alerts for the selected note and persist immediately."""
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "notify": not target.notify,
                    "notified_at": None if not target.notify else target.notified_at,
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:toggle_notification_at",
            note_id=updated.id,
            enabled=updated.notify,
        )
        self._record_change("Toggle note notification")
        if not updated.notify:
            self._emit_notification_dismissed(updated.id)
        return updated

    def toggle_night_mode_at(self, sorted_index: int) -> NoteEntry | None:
        """Toggle the autonomous night-mode flag on the selected note.

        Night mode tells a coding agent to finish the task independently without
        asking the user any architecture or approach questions. The flag is pure
        additive metadata: it never bumps the document schema version and is
        preserved unchanged by other worktrees (see AGENTS.md "Shared Notes Store
        Compatibility").

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "night_mode": not target.night_mode,
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:toggle_night_mode_at",
            note_id=updated.id,
            night_mode=updated.night_mode,
        )
        self._record_change("Toggle note night mode")
        return updated

    def toggle_cannot_one_agent_at(self, sorted_index: int) -> NoteEntry | None:
        """Toggle the "cannot be done with one agent" mark on the selected note.

        When set, send-to-agent entry points ask for a danger-red confirmation
        before launching. Pure additive metadata: never bumps the document
        schema version and is preserved unchanged by other worktrees (see
        AGENTS.md "Shared Notes Store Compatibility").

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "cannot_one_agent": not target.cannot_one_agent,
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:toggle_cannot_one_agent_at",
            note_id=updated.id,
            cannot_one_agent=updated.cannot_one_agent,
        )
        self._record_change("Toggle note cannot-one-agent mark")
        return updated

    def set_dispatch_skills_at(
        self, sorted_index: int, skills: Iterable[str]
    ) -> NoteEntry | None:
        """Replace the dispatchable skills the note's agent launch should use.

        Called by the notes UI multi-select skill dispatch menu. The selection
        is normalized here — blank names dropped, duplicates collapsed, pick
        order preserved — so every caller stores the same shape. An empty
        selection clears the field. Like ``night_mode`` this is pure additive
        metadata: it never bumps the document schema version and other
        worktrees preserve it (see AGENTS.md "Shared Notes Store
        Compatibility").

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            skills: Skill folder names in pick order.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        ordered = _normalize_dispatch_skills(skills)
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "dispatch_skills": ordered,
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_dispatch_skills_at",
            note_id=updated.id,
            dispatch_skills=ordered,
        )
        self._record_change("Set note dispatch skills")
        return updated

    def toggle_pin_at(self, sorted_index: int) -> NoteEntry | None:
        """Toggle the pin flag that keeps a note at the top of its active list.

        Pin is the first term of the active sort key: within this collection,
        every pinned note sorts above every unpinned note, while priority,
        deadline/event, project/tag slot, and recency still order notes inside
        each pin band. The flag is pure additive metadata — it never bumps the
        document schema version and is preserved by other worktrees (see
        AGENTS.md "Shared Notes Store Compatibility"). Done and used collections
        do not use pin for ordering.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "pinned": not target.pinned,
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:toggle_pin_at",
            note_id=updated.id,
            pinned=updated.pinned,
        )
        self._record_change("Toggle note pin")
        return updated

    def toggle_benched_at(self, sorted_index: int) -> NoteEntry | None:
        """Toggle the bench flag that sets an in-progress note aside.

        A benched note stays exactly where it is — same collection, same linked
        tmux session, same sort position — but the notes UI folds it out of the
        visible ⚡ In Progress rows and bulk launches (Ctrl+Shift+R) skip it.
        The bench is a deliberate staging shelf, not an archive: nothing is
        retired or moved. The flag is pure additive metadata — it never bumps
        the document schema version and is preserved by other worktrees (see
        AGENTS.md "Shared Notes Store Compatibility").

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "benched": not target.benched,
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:toggle_benched_at",
            note_id=updated.id,
            benched=updated.benched,
        )
        self._record_change("Toggle note bench")
        return updated

    def read_due(self, now: datetime | None = None) -> list[NoteEntry]:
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
        instant = (now or datetime.now().astimezone()).astimezone(timezone.utc)
        with self._lock:
            document = self._read_document()
            entries = [
                _note_entry_from_value(value)
                for collection in NOTIFICATION_COLLECTIONS
                for value in document[collection]
            ]
        due = [entry for entry in entries if entry.notification_is_due(instant)]
        project_slots = self._project_slot_map(document)
        tag_slots = self._tag_slot_map(document)
        return sorted(
            due,
            key=lambda entry: _active_sort_key(entry, project_slots, tag_slots),
        )

    def read_events(self) -> list[NoteEntry]:
        """Return active notes that carry an event date, soonest date first.

        Every note with an event date is included so the calendar view can
        place it on its day.
        """
        with self._lock:
            entries = [
                _note_entry_from_value(value)
                for value in self._read_document()["current_notes"]
            ]
        dated = [entry for entry in entries if entry.event_date_datetime() is not None]
        return sorted(dated, key=lambda entry: entry.event_date_datetime())  # type: ignore[arg-type]

    def read_recurring_events(self) -> list[NoteEntry]:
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

        def time_of_day(entry: NoteEntry) -> tuple[int, int, str]:
            when = entry.event_date_datetime()
            assert when is not None  # read_events only yields dated notes
            return (when.hour, when.minute, entry.text)

        ordered = sorted(recurring, key=time_of_day)
        self.logger.info(
            "notes_store.py:read_recurring_events", count=len(ordered)
        )
        return ordered

    def recurring_occurrences(
        self, start: datetime, end: datetime
    ) -> list[EventOccurrence]:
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
        occurrences: list[EventOccurrence] = []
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
                    moment = datetime.combine(
                        day, template.timetz()
                    ).astimezone(template.tzinfo)
                    after_floor = rule_start is not None or moment >= template
                    if window_start <= moment <= window_end and after_floor:
                        occurrences.append(
                            EventOccurrence(
                                entry=entry,
                                start=moment,
                                end=moment + duration if duration else None,
                            )
                        )
                day += timedelta(days=1)
        occurrences.sort(key=lambda item: (item.start, item.entry.text))
        self.logger.info(
            "notes_store.py:recurring_occurrences",
            count=len(occurrences),
            start=window_start.isoformat(timespec="minutes"),
            end=window_end.isoformat(timespec="minutes"),
        )
        return occurrences

    def read_upcoming_events(
        self,
        now: datetime | None = None,
        within: timedelta = timedelta(hours=24),
    ) -> list[NoteEntry]:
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
        reference = now or datetime.now().astimezone()
        if reference.tzinfo is None:
            reference = reference.astimezone()
        horizon = reference + within
        upcoming: list[NoteEntry] = []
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

    def read_upcoming_deadlines(
        self,
        now: datetime | None = None,
        within: timedelta = timedelta(hours=24),
    ) -> list[NoteEntry]:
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
        reference = now or datetime.now().astimezone()
        if reference.tzinfo is None:
            reference = reference.astimezone()
        horizon = reference + within
        with self._lock:
            entries = [
                _note_entry_from_value(value)
                for value in self._read_document()["current_notes"]
            ]
        upcoming: list[NoteEntry] = []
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

    def read_past_events(
        self,
        now: datetime | None = None,
        within: timedelta = timedelta(hours=24),
    ) -> list[NoteEntry]:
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
        reference = now or datetime.now().astimezone()
        if reference.tzinfo is None:
            reference = reference.astimezone()
        floor = reference - within
        past: list[NoteEntry] = []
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

    def read_past_deadlines(
        self,
        now: datetime | None = None,
        within: timedelta = timedelta(hours=24),
    ) -> list[NoteEntry]:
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
        reference = now or datetime.now().astimezone()
        if reference.tzinfo is None:
            reference = reference.astimezone()
        floor = reference - within
        with self._lock:
            entries = [
                _note_entry_from_value(value)
                for value in self._read_document()["current_notes"]
            ]
        past: list[NoteEntry] = []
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

    def acknowledge_notification_at(
        self, sorted_index: int, now: datetime | None = None
    ) -> NoteEntry | None:
        """Persist user acknowledgement for a selected note and dismiss its alert."""
        instant = (now or datetime.now().astimezone()).astimezone(timezone.utc)
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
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

    def read_projects(self) -> list[ProjectEntry]:
        """Read project tags with ACC's shared workspace assignments.

        Parameters: self - notes store instance.
        Returns: project entries in persisted quick-assign order.
        """
        print(f"self={object.__repr__(self)}")
        with self._lock:
            rows = self._read_document()["projects"]
        # Git configuration and GitHub visibility may take seconds to resolve.
        result = [self._sanitized_project_vibe(_project_from_value(value)) for value in rows]
        print(result)
        return result

    def _sanitized_project_vibe(self, entry: ProjectEntry) -> ProjectEntry:
        """Drop vibe mode for a verified PUBLIC repo without the exact local consent.

        The raw document is never rewritten here: a legacy ``vibe`` value written
        by another checkout stays stored but reads back as off for public repos
        whose ``phraseautomation.autoPushPublic`` consent does not match the
        remote slug. The input thread uses the latest background result.

        Parameters: self - notes store instance; entry - project entry from the document.
        Returns: the entry, with vibe forced off when a public repo lacks consent.
        """
        print(f"self={object.__repr__(self)} entry={entry}")
        result = entry
        if entry.vibe and entry.path:
            from .vibe_auto_push import (
                cached_public_vibe_blocked, defer_public_vibe_checks, public_vibe_blocked,
            )

            check = cached_public_vibe_blocked if defer_public_vibe_checks.get() else public_vibe_blocked
            if check(entry.path):
                result = replace(entry, vibe=False)
        print(result)
        return result

    def read_github_activity(self) -> list[GithubActivityEntry]:
        """Return valid GitHub activity records in oldest-to-newest order."""
        with self._lock:
            raw = self._read_document().get("github_activity", [])
        if not isinstance(raw, list):
            return []
        return [entry for value in raw if (entry := _github_activity_from_value(value))]

    def append_github_activity(
        self,
        entries: Iterable[GithubActivityEntry],
        *,
        limit: int = 200,
    ) -> int:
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

    def read_github_activity_snapshots(
        self,
    ) -> dict[str, dict[str, dict[str, str]]]:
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

    def apply_github_activity_poll(
        self,
        repository: str,
        stars: Mapping[str, str],
        forks: Mapping[str, str],
        entries: Iterable[GithubActivityEntry],
        *,
        limit: int = 200,
    ) -> bool:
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
                if (identity := _github_activity_identity(value)) is not None
            }
            additions = []
            for value in proposed_additions:
                identity = _github_activity_identity(value)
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

    def sync_github_activity(self) -> None:
        """Commit pending GitHub activity through the configured notes sync."""
        self._record_change("Sync GitHub activity")

    def project_completion(self) -> dict[str, "ProjectCompletion"]:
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

        def _match_ids(value: dict[str, Any]) -> set[str]:
            project = value.get("project")
            return {project} if isinstance(project, str) else set()

        with self._lock:
            document = self._read_document()
            projects = [_project_from_value(value) for value in document["projects"]]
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
            project.id: ProjectCompletion(
                project_id=project.id,
                name=project.name,
                color=project.color,
                done=done_counts[project.id],
                total=totals[project.id],
            )
            for project in projects
        }

    def add_project(
        self, name: str, color: tuple[int, int, int], label: str = ""
    ) -> ProjectEntry | None:
        """Create and persist a new project tag at the end of the list.

        Args:
            name: Display name, normalized like note text.
            color: RGB channels, each 0-255.
            label: Optional short external tag rendered left of the color square.

        Returns:
            The stored project, or ``None`` for a blank name or a full list.
        """
        normalized = self._normalize(name)
        _validate_color(color)
        if not normalized:
            return None
        entry = ProjectEntry(
            id=str(uuid.uuid4()),
            name=normalized,
            color=tuple(color),
            label=normalize_project_label(label),
        )
        with self._lock:
            document = self._read_document()
            if len(document["projects"]) >= MAX_PROJECTS:
                return None
            document["projects"].append(entry.as_dict())
            self._write_document(document)
        self.logger.info(
            "notes_store.py:add_project", project_id=entry.id, name=entry.name
        )
        self._record_change("Add project")
        return entry

    def update_project(
        self,
        project_id: str,
        *,
        name: str,
        color: tuple[int, int, int],
        label: str = "",
    ) -> ProjectEntry | None:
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
        _validate_color(color)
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
            updated = ProjectEntry(
                id=project_id,
                name=normalized,
                color=tuple(color),
                path=existing.get("path"),
                hidden=bool(existing.get("hidden", False)),
                workspace=normalize_workspace(existing.get("workspace")),
                vibe=bool(existing.get("vibe", False)),
                cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
                label=normalize_project_label(label),
            )
            document["projects"] = [
                (
                    _merge_record(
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

    def rename_project(self, project_id: str, name: str) -> ProjectEntry | None:
        """Rename one project while preserving its stable identity and metadata.

        Notes, groups, filters, and agent defaults refer to projects by stable
        id, so this operation updates only the catalog record's ``name`` key.
        Repository paths and unknown fields written by newer checkouts remain
        untouched.

        Args:
            project_id: Stable id of the project to rename.
            name: Replacement display name, normalized like note text.

        Returns:
            The renamed project, or ``None`` for a blank name or unknown id.
        """
        normalized = self._normalize(name)
        if not normalized:
            self.logger.info(
                "notes_store.py:rename_project_rejected",
                project_id=project_id,
                reason="blank_name",
            )
            return None
        with self._lock:
            document = self._read_document()
            existing = next(
                (value for value in document["projects"] if value["id"] == project_id),
                None,
            )
            if existing is None:
                self.logger.info(
                    "notes_store.py:rename_project_rejected",
                    project_id=project_id,
                    reason="unknown_project",
                )
                return None
            old_name = existing["name"]
            changed = old_name != normalized
            if changed:
                existing["name"] = normalized
                self._write_document(document)
            renamed = _project_from_value(existing)
        self.logger.info(
            "notes_store.py:rename_project",
            project_id=project_id,
            old_name=old_name,
            name=normalized,
            changed=changed,
        )
        if changed:
            self._record_change("Rename project")
        return renamed

    def remove_project(self, project_id: str) -> bool:
        """Delete a project definition and strip it from notes, groups, and filters.

        Removes the project from the shared catalog, clears ``project`` on every
        note across all collections that still references it, drops it from every
        group's membership list, and prunes browse/workspace filter selections
        that pointed at the removed id (via :func:`_prune_browse_filters`).

        Args:
            project_id: Stable id of the project to remove.

        Returns:
            ``True`` when the project existed and was removed, else ``False``.
        """
        with self._lock:
            document = self._read_document()
            if not any(value["id"] == project_id for value in document["projects"]):
                return False
            document["projects"] = [
                value for value in document["projects"] if value["id"] != project_id
            ]
            for collection in COLLECTIONS:
                for note in document[collection]:
                    if note.get("project") == project_id:
                        note["project"] = None
            for group in document.get("groups", []):
                members = group.get("project_ids") or []
                if project_id in members:
                    group["project_ids"] = [
                        item for item in members if item != project_id
                    ]
            _prune_browse_filters(document)
            self._write_document(document)
        self.logger.info("notes_store.py:remove_project", project_id=project_id)
        self._record_change("Remove project")
        return True

    def merge_projects(self, source_id: str, destination_id: str) -> bool:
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
            for collection in COLLECTIONS:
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
            _rewrite_project_id_in_filters(document, source_id, destination_id)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:merge_projects",
            source_id=source_id,
            destination_id=destination_id,
        )
        self._record_change("Merge projects")
        return True

    def set_project_path(self, project_id: str, path: str | None) -> ProjectEntry | None:
        """Tag or untag a project with the git repository it belongs to.

        Args:
            project_id: Stable id of the project to update.
            path: Absolute repository path, or ``None`` to clear the tag.

        Returns:
            The updated project, or ``None`` for an unknown id.
        """
        with self._lock:
            document = self._read_document()
            existing = next(
                (value for value in document["projects"] if value["id"] == project_id),
                None,
            )
            if existing is None:
                return None
            updated = ProjectEntry(
                id=project_id,
                name=existing["name"],
                color=tuple(existing["color"]),
                path=path,
                hidden=bool(existing.get("hidden", False)),
                workspace=normalize_workspace(existing.get("workspace")),
                vibe=bool(existing.get("vibe", False)),
                cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
                label=normalize_project_label(existing.get("label")),
            )
            document["projects"] = [
                (
                    _merge_record(
                        value,
                        updated.as_dict(),
                        clear_missing=("path", "hidden", "workspace", "vibe", "cannot_one_agent"),
                    )
                    if value["id"] == project_id
                    else value
                )
                for value in document["projects"]
            ]
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_project_path", project_id=project_id, path=path
        )
        self._record_change("Tag project repository")
        return updated

    def set_project_workspace(
        self, project_id: str, workspace: int | None
    ) -> ProjectEntry | None:
        """Assign or clear a project workspace through shared ACC metadata.

        Parameters: self - notes store instance; project_id - stable project id; workspace - explicit desktop or None to inherit.
        Returns: the updated project or None for an unknown id.
        """
        print(f"self={object.__repr__(self)} project_id={project_id} workspace={workspace}")
        from .acc_projects import save_workspace

        resolved = normalize_workspace(workspace)
        with self._lock:
            document = self._read_document()
            existing = next(
                (value for value in document["projects"] if value["id"] == project_id),
                None,
            )
            if existing is None:
                print(None)
                return None
            updated = ProjectEntry(
                id=project_id,
                name=existing["name"],
                color=tuple(existing["color"]),
                path=existing.get("path"),
                hidden=bool(existing.get("hidden", False)),
                workspace=resolved,
                vibe=bool(existing.get("vibe", False)),
                cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
                label=normalize_project_label(existing.get("label")),
            )
            document["projects"] = [
                (
                    _merge_record(
                        value,
                        updated.as_dict(),
                        clear_missing=("path", "hidden", "workspace", "vibe", "cannot_one_agent"),
                    )
                    if value["id"] == project_id
                    else value
                )
                for value in document["projects"]
            ]
            if updated.path:
                save_workspace(updated.path, resolved)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_project_workspace",
            project_id=project_id,
            workspace=resolved,
        )
        self._record_change("Set project workspace")
        print(updated)
        return updated

    def read_workspace_placement(self, workspace: int) -> WorkspacePlacement:
        """Return monitor/tile settings for one 1-based workspace."""
        resolved = normalize_workspace(workspace)
        if resolved is None:
            return WorkspacePlacement()
        with self._lock:
            document = self._read_document()
            raw = document.get("workspace_placements") or {}
            entry = raw.get(str(resolved), {}) if isinstance(raw, dict) else {}
            if not isinstance(entry, dict):
                return WorkspacePlacement()
            monitor = normalize_monitor(entry.get("monitor"))
            tile = normalize_tile_mode(entry.get("tile"))
            return WorkspacePlacement(monitor=monitor, tile=tile)

    def read_workspace_placements(self) -> dict[int, WorkspacePlacement]:
        """Return every saved workspace placement from one document read.

        Parameters: self - the notes store.
        Returns: monitor and tile settings keyed by 1-based workspace number.
        """
        print(f"self={object.__repr__(self)}")
        with self._lock:
            document = self._read_document()
            raw = document.get("workspace_placements") or {}
        placements: dict[int, WorkspacePlacement] = {}
        if isinstance(raw, dict):
            for key, entry in raw.items():
                try:
                    number = int(key)
                except (TypeError, ValueError):
                    continue
                try:
                    resolved = normalize_workspace(number)
                except ValueError:
                    continue
                if resolved is None or not isinstance(entry, dict):
                    continue
                try:
                    monitor = normalize_monitor(entry.get("monitor"))
                    tile = normalize_tile_mode(entry.get("tile"))
                except ValueError:
                    continue
                placements[resolved] = WorkspacePlacement(monitor=monitor, tile=tile)
        print(placements)
        return placements

    def _write_workspace_placement_entry(
        self, workspace: int, placement: WorkspacePlacement
    ) -> WorkspacePlacement:
        """Persist one workspace placement record."""
        resolved = normalize_workspace(workspace)
        if resolved is None:
            raise ValueError("workspace must be an integer from 1 through 10")
        with self._lock:
            document = self._read_document()
            placements = document.get("workspace_placements")
            if not isinstance(placements, dict):
                placements = {}
            if placement.monitor is None and placement.tile is None:
                placements.pop(str(resolved), None)
            else:
                payload: dict[str, Any] = {}
                if placement.monitor is not None:
                    payload["monitor"] = placement.monitor
                if placement.tile is not None:
                    payload["tile"] = placement.tile
                placements[str(resolved)] = payload
            document["workspace_placements"] = placements
            self._write_document(document)
        self.logger.info(
            "notes_store.py:write_workspace_placement",
            workspace=resolved,
            monitor=placement.monitor,
            tile=placement.tile,
        )
        self._record_change("Update workspace placement")
        return placement

    def set_workspace_monitor(
        self, workspace: int, monitor: int | None
    ) -> WorkspacePlacement:
        """Assign or clear the monitor for one 1-based workspace."""
        resolved_monitor = normalize_monitor(monitor)
        current = self.read_workspace_placement(workspace)
        return self._write_workspace_placement_entry(
            workspace,
            WorkspacePlacement(monitor=resolved_monitor, tile=current.tile),
        )

    def set_workspace_tile(self, workspace: int, tile: str | None) -> WorkspacePlacement:
        """Assign or clear the half-screen tile mode for one workspace."""
        resolved_tile = normalize_tile_mode(tile)
        current = self.read_workspace_placement(workspace)
        return self._write_workspace_placement_entry(
            workspace,
            WorkspacePlacement(monitor=current.monitor, tile=resolved_tile),
        )

    def clear_workspace_placement(self, workspace: int) -> None:
        """Remove monitor and tile settings for one workspace."""
        self._write_workspace_placement_entry(workspace, WorkspacePlacement())

    def move_project(
        self, project_id: str, offset: int, *, to_edge: bool = False
    ) -> list[ProjectEntry]:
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
            result = [_project_from_value(value) for value in projects]
        print(result)
        return result

    def set_project_hidden(
        self, project_id: str, hidden: bool
    ) -> ProjectEntry | None:
        """Toggle whether a project is hidden from the completion footer.

        Hidden projects stay listed (dimmed) in the project submenu and keep
        their quick-assign slot, so notes already tagged with the project keep
        their tag and remain filterable. They simply stop appearing in the
        bottom-of-screen project completion bars on the main notes browse list.
        Bound to the stable project id so the state survives renames/reorders.

        Args:
            project_id: Stable id of the project to update.
            hidden: ``True`` to hide the project from the footer, ``False`` to
                show it again.

        Returns:
            The updated project, or ``None`` for an unknown id.
        """
        with self._lock:
            document = self._read_document()
            existing = next(
                (value for value in document["projects"] if value["id"] == project_id),
                None,
            )
            if existing is None:
                return None
            updated = ProjectEntry(
                id=project_id,
                name=existing["name"],
                color=tuple(existing["color"]),
                path=existing.get("path"),
                hidden=bool(hidden),
                workspace=normalize_workspace(existing.get("workspace")),
                vibe=bool(existing.get("vibe", False)),
                cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
                label=normalize_project_label(existing.get("label")),
            )
            document["projects"] = [
                (
                    _merge_record(
                        value,
                        updated.as_dict(),
                        clear_missing=("path", "hidden", "workspace", "vibe", "cannot_one_agent"),
                    )
                    if value["id"] == project_id
                    else value
                )
                for value in document["projects"]
            ]
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_project_hidden",
            project_id=project_id,
            hidden=updated.hidden,
        )
        self._record_change("Toggle project hidden")
        return updated

    def set_project_vibe(
        self, project_id: str, vibe: bool, *, override_public: bool = False
    ) -> ProjectEntry | None:
        """Toggle or set the vibe-mode flag of a project tag.

        A vibe-mode project suppresses the § + Right code review for its live
        sessions unless the user forces a review with Ctrl. The flag is rendered
        as a leading "VIBE MODE" tag in the project name inside the projects
        submenu so it is unmistakable. Bound to the stable project id so the
        state survives renames and reorders.

        A verified PUBLIC GitHub repository never enters vibe mode silently:
        enabling it raises ``ValueError`` unless the repository-local consent
        (``phraseautomation.autoPushPublic`` matching the remote slug) is
        already present or ``override_public`` is given, which writes that
        destination-pinned consent into the repo config first. Disabling vibe
        mode is always allowed. ``read_projects`` applies the same rule on
        read, so a legacy document value cannot enable it either.

        Args:
            project_id: Stable id of the project to update.
            vibe: ``True`` to enable vibe mode, ``False`` to disable it.
            override_public: Explicit consent for a PUBLIC repo; writes the
                autoPushPublic git config before enabling vibe mode.

        Returns:
            The updated project, or ``None`` for an unknown id.
        """
        print(f"self={object.__repr__(self)} project_id={project_id} vibe={vibe} override_public={override_public}")
        with self._lock:
            document = self._read_document()
            existing = next(
                (value for value in document["projects"] if value["id"] == project_id),
                None,
            )
            if existing is None:
                print(None)
                return None
            if vibe and existing.get("path"):
                from .vibe_auto_push import grant_public_vibe_consent, public_vibe_blocked

                if public_vibe_blocked(existing["path"]):
                    if not override_public:
                        raise ValueError(
                            f"public repository {existing['path']} cannot enter vibe mode"
                            " without an explicit override (Shift+V in the project menu)"
                        )
                    grant_public_vibe_consent(existing["path"])
            updated = ProjectEntry(
                id=project_id,
                name=existing["name"],
                color=tuple(existing["color"]),
                path=existing.get("path"),
                hidden=bool(existing.get("hidden", False)),
                workspace=normalize_workspace(existing.get("workspace")),
                vibe=bool(vibe),
                cannot_one_agent=bool(existing.get("cannot_one_agent", False)),
                label=normalize_project_label(existing.get("label")),
            )
            document["projects"] = [
                (
                    _merge_record(
                        value,
                        updated.as_dict(),
                        clear_missing=("path", "hidden", "workspace", "vibe", "cannot_one_agent"),
                    )
                    if value["id"] == project_id
                    else value
                )
                for value in document["projects"]
            ]
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_project_vibe",
            project_id=project_id,
            vibe=updated.vibe,
        )
        self._record_change("Toggle project vibe mode")
        print(updated)
        return updated

    def set_project_cannot_one_agent(
        self, project_id: str, cannot_one_agent: bool
    ) -> ProjectEntry | None:
        """Toggle or set the project-wide cannot-one-agent default.

        When True, every note tagged with this project inherits the robot+stop
        mark and the red send-to-agent confirmation. Per-note toggles are
        blocked while the default is on (the UI shows a silent info popup).
        Pure additive metadata: never bumps schema version.

        Args:
            project_id: Stable id of the project to update.
            cannot_one_agent: ``True`` to enable the default, ``False`` to clear.

        Returns:
            The updated project, or ``None`` for an unknown id.
        """
        with self._lock:
            document = self._read_document()
            existing = next(
                (value for value in document["projects"] if value["id"] == project_id),
                None,
            )
            if existing is None:
                return None
            updated = ProjectEntry(
                id=project_id,
                name=existing["name"],
                color=tuple(existing["color"]),
                path=existing.get("path"),
                hidden=bool(existing.get("hidden", False)),
                workspace=normalize_workspace(existing.get("workspace")),
                vibe=bool(existing.get("vibe", False)),
                cannot_one_agent=bool(cannot_one_agent),
                label=normalize_project_label(existing.get("label")),
            )
            document["projects"] = [
                (
                    _merge_record(
                        value,
                        updated.as_dict(),
                        clear_missing=(
                            "path", "hidden", "workspace", "vibe", "cannot_one_agent"
                        ),
                    )
                    if value["id"] == project_id
                    else value
                )
                for value in document["projects"]
            ]
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_project_cannot_one_agent",
            project_id=project_id,
            cannot_one_agent=updated.cannot_one_agent,
        )
        self._record_change("Toggle project cannot-one-agent default")
        return updated

    def set_project_codex_instance(
        self, project_id: str, instance_id: int | None
    ) -> ProjectEntry | None:
        """Set a project's Codex launch default; None restores ACC's default.

        Args:
            project_id: Stable project identifier.
            instance_id: Positive registered CX id, or None to clear.

        Unknown shared-document fields and legacy version metadata are preserved.
        Availability is checked by the picker, since other machines may have
        different account registries.
        """
        if instance_id is not None and (type(instance_id) is not int or instance_id < 1):
            raise ValueError("Codex instance id must be a positive integer or None")
        with self._lock:
            document = self._read_document()
            target = next((p for p in document["projects"] if p["id"] == project_id), None)
            if target is None:
                return None
            if target.get("agent_codex_instance") == instance_id:
                return _project_from_value(target)
            if instance_id is None:
                target.pop("agent_codex_instance", None)
            else:
                target["agent_codex_instance"] = instance_id
            updated = _project_from_value(target)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_project_codex_instance",
            project_id=project_id, instance_id=instance_id,
        )
        self._record_change("Set project Codex account default")
        return updated

    def set_project_at(self, sorted_index: int, project_id: str | None) -> NoteEntry | None:
        """Tag or untag the selected note with a project.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            project_id: Stable project id, or ``None`` to clear the tag.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            if project_id is not None and project_id not in {
                value["id"] for value in document["projects"]
            }:
                return None
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(**{**asdict(target), "project": project_id})
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_project_at",
            note_id=updated.id,
            project_id=project_id,
        )
        self._record_change("Tag note project")
        return updated

    def read_groups(self) -> list[GroupEntry]:
        """Return all project groups in their persisted order."""
        with self._lock:
            return [_group_from_value(value) for value in self._read_document()["groups"]]

    def read_chronotype_sort(self) -> bool:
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

    def write_chronotype_sort(self, enabled: bool) -> None:
        """Persist the chronotype sort state so F11 survives a restart.

        Args:
            enabled: ``True`` while the active list is ordered by energy band,
                else ``False``.
        """
        with self._lock:
            document = self._read_document()
            document["chronotype_sort"] = bool(enabled)
            self._write_document(document)
        self.log_entry("notes_store.py:write_chronotype_sort", enabled=bool(enabled))
        self._record_change("Toggle chronotype sort")

    def read_bench_revealed(self) -> bool:
        """Return whether the bench (F7) was left revealed in the last session.

        The flag is additive metadata (no schema bump): documents written before
        the bench existed simply lack the key. Any non-boolean value is treated
        as ``False`` so a hand-edited file cannot wedge the list open.
        """
        with self._lock:
            value = self._read_document().get("bench_revealed")
        return value is True

    def write_bench_revealed(self, revealed: bool) -> None:
        """Persist the bench reveal state so F7 survives a restart.

        Args:
            revealed: ``True`` while benched notes are shown inline, else ``False``.
        """
        with self._lock:
            document = self._read_document()
            document["bench_revealed"] = bool(revealed)
            self._write_document(document)
        self.log_entry("notes_store.py:write_bench_revealed", revealed=bool(revealed))
        self._record_change("Toggle bench reveal")

    def read_browse_filters(self) -> BrowseFilterState:
        """Return the persisted browse-list filter selections.

        Unknown project, group, and tag ids are dropped so renamed or deleted
        metadata cannot leave a stale filter behind.
        """
        with self._lock:
            document = self._read_document()
            project_ids = {value["id"] for value in document["projects"]}
            tag_ids = {value["id"] for value in document["tags"]}
            group_ids = {value["id"] for value in document["groups"]}
            state = BrowseFilterState.from_dict(document.get("browse_filters"))
            state.projects = [item for item in state.projects if item in project_ids or item == FILTER_NONE]
            state.groups = [item for item in state.groups if item in group_ids or item == FILTER_NONE]
            state.tags = [item for item in state.tags if item in tag_ids or item == FILTER_NONE]
            return state

    def write_browse_filters(self, filters: BrowseFilterState) -> None:
        """Persist the active browse-list filter selections."""
        with self._lock:
            document = self._read_document()
            project_ids = {value["id"] for value in document["projects"]}
            tag_ids = {value["id"] for value in document["tags"]}
            group_ids = {value["id"] for value in document["groups"]}
            pruned = BrowseFilterState.from_dict(filters.as_dict())
            pruned.projects = [item for item in pruned.projects if item in project_ids or item == FILTER_NONE]
            pruned.groups = [item for item in pruned.groups if item in group_ids or item == FILTER_NONE]
            pruned.tags = [item for item in pruned.tags if item in tag_ids or item == FILTER_NONE]
            document["browse_filters"] = pruned.as_dict()
            self._write_document(document)
        self.log_entry(
            "notes_store.py:write_browse_filters",
            projects=pruned.projects,
            groups=pruned.groups,
            tags=pruned.tags,
            harness=pruned.harness,
            model=pruned.model,
            effort=pruned.effort,
        )
        self._record_change("Update browse filters")

    def read_workspace_filter_modes(self) -> dict[int, bool]:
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
                if not 1 <= workspace <= WORKSPACE_COUNT or not isinstance(value, bool):
                    continue
                modes[workspace] = value
        return modes

    def write_workspace_filter_modes(self, modes: Mapping[int, bool]) -> None:
        """Persist the per-workspace Ctrl+W view choices additively.

        Args:
            modes: Workspace number to include-unprojected mapping. Invalid
                workspaces and non-boolean values raise before any write, so
                the shared document is never normalized behind the caller.
        """
        payload: dict[str, bool] = {}
        for workspace, include_unprojected in modes.items():
            resolved = normalize_workspace(workspace)
            if resolved is None or not isinstance(include_unprojected, bool):
                raise ValueError(
                    "workspace filter modes must map workspaces 1-10 to booleans"
                )
            payload[str(resolved)] = include_unprojected
        with self._lock:
            document = self._read_document()
            if payload:
                document["workspace_filter_modes"] = payload
            else:
                document.pop("workspace_filter_modes", None)
            self._write_document(document)
        self.log_entry(
            "notes_store.py:write_workspace_filter_modes",
            workspaces=sorted(payload),
        )
        self._record_change("Update workspace filter views")

    def read_workspace_filter(self, workspace: int) -> set[str]:
        """Return the saved project filter for one 1-based workspace.

        Unknown project ids are dropped on read (mirroring
        :meth:`read_browse_filters`) so hidden-then-deleted metadata cannot
        resurface. An empty set means the workspace shows every note.
        """
        resolved = normalize_workspace(workspace)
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
                and (value in project_ids or value == FILTER_NONE)
            }

    def write_workspace_filter(self, workspace: int, project_ids: set[str]) -> None:
        """Persist the project filter for one 1-based workspace.

        An empty selection removes the workspace's entry entirely, restoring
        the unfiltered view. Unknown project ids are pruned before writing.
        """
        resolved = normalize_workspace(workspace)
        if resolved is None:
            return
        with self._lock:
            document = self._read_document()
            known_ids = {value["id"] for value in document["projects"]}
            kept = sorted(
                value
                for value in project_ids
                if value in known_ids or value == FILTER_NONE
            )
            filters = document.get("workspace_filters")
            if not isinstance(filters, dict):
                filters = {}
            if kept:
                filters[str(resolved)] = kept
            else:
                filters.pop(str(resolved), None)
            document["workspace_filters"] = filters
            self._write_document(document)
        self.logger.info(
            "notes_store.py:write_workspace_filter",
            workspace=resolved,
            project_ids=kept,
        )
        self._record_change("Update workspace filter")

    def add_group(self, name: str) -> GroupEntry | None:
        """Create and persist a new project group at the end of the list.

        Args:
            name: Display name, normalized like note text.

        Returns:
            The stored group, or ``None`` for a blank name.
        """
        normalized = self._normalize(name)
        if not normalized:
            return None
        entry = GroupEntry(id=str(uuid.uuid4()), name=normalized, project_ids=[])
        with self._lock:
            document = self._read_document()
            document["groups"].append(entry.as_dict())
            self._write_document(document)
        self.logger.info(
            "notes_store.py:add_group", group_id=entry.id, name=entry.name
        )
        self._record_change("Add group")
        return entry

    def update_group(self, group_id: str, *, name: str) -> GroupEntry | None:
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
            updated = GroupEntry(
                id=group_id,
                name=normalized,
                project_ids=list(existing.get("project_ids", [])),
            )
            document["groups"] = [
                (
                    _merge_record(value, updated.as_dict())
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

    def remove_group(self, group_id: str) -> bool:
        """Delete a group definition.

        Args:
            group_id: Stable id of the group to remove.

        Returns:
            ``True`` when the group existed and was removed, else ``False``.
        """
        with self._lock:
            document = self._read_document()
            if not any(value["id"] == group_id for value in document["groups"]):
                return False
            document["groups"] = [
                value for value in document["groups"] if value["id"] != group_id
            ]
            _prune_browse_filters(document)
            self._write_document(document)
        self.logger.info("notes_store.py:remove_group", group_id=group_id)
        self._record_change("Remove group")
        return True

    def toggle_group_project(
        self, group_id: str, project_id: str
    ) -> GroupEntry | None:
        """Add or remove one project from a group's membership list.

        Args:
            group_id: Stable id of the group to update.
            project_id: Stable id of the project to toggle; ignored when unknown.

        Returns:
            The updated group, or ``None`` for an unknown group or project.
        """
        with self._lock:
            document = self._read_document()
            project_ids = {value["id"] for value in document["projects"]}
            if project_id not in project_ids:
                return None
            existing = next(
                (value for value in document["groups"] if value["id"] == group_id),
                None,
            )
            if existing is None:
                return None
            current = list(existing.get("project_ids", []))
            if project_id in current:
                current.remove(project_id)
            else:
                current.append(project_id)
            updated = GroupEntry(
                id=group_id,
                name=existing["name"],
                project_ids=current,
            )
            document["groups"] = [
                (
                    _merge_record(value, updated.as_dict())
                    if value["id"] == group_id
                    else value
                )
                for value in document["groups"]
            ]
            self._write_document(document)
        self.logger.info(
            "notes_store.py:toggle_group_project",
            group_id=group_id,
            project_id=project_id,
            project_ids=current,
        )
        self._record_change("Toggle group project")
        return updated

    def read_tags(self) -> list[TagEntry]:
        """Return all tags in their persisted (quick-assign) order."""
        with self._lock:
            return [_tag_from_value(value) for value in self._read_document()["tags"]]

    def add_tag(self, name: str, color: tuple[int, int, int]) -> TagEntry | None:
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
        _validate_color(color)
        if not normalized or normalized.casefold() in RESERVED_SYSTEM_TAGS:
            return None
        entry = TagEntry(id=str(uuid.uuid4()), name=normalized, color=tuple(color))
        with self._lock:
            document = self._read_document()
            if len(document["tags"]) >= MAX_TAGS:
                return None
            document["tags"].append(entry.as_dict())
            self._write_document(document)
        self.logger.info(
            "notes_store.py:add_tag", tag_id=entry.id, name=entry.name
        )
        self._record_change("Add tag")
        return entry

    def update_tag(
        self, tag_id: str, *, name: str, color: tuple[int, int, int]
    ) -> TagEntry | None:
        """Rename and recolor an existing tag in place.

        Args:
            tag_id: Stable id of the tag to update.
            name: Replacement display name.
            color: Replacement RGB channels, each 0-255.

        Returns:
            The updated tag, or ``None`` for a blank name or unknown id.
        """
        normalized = self._normalize(name)
        _validate_color(color)
        if not normalized or normalized.casefold() in RESERVED_SYSTEM_TAGS:
            return None
        with self._lock:
            document = self._read_document()
            existing = next(
                (value for value in document["tags"] if value["id"] == tag_id), None
            )
            if existing is None:
                return None
            updated = TagEntry(id=tag_id, name=normalized, color=tuple(color))
            document["tags"] = [
                (
                    _merge_record(value, updated.as_dict())
                    if value["id"] == tag_id
                    else value
                )
                for value in document["tags"]
            ]
            self._write_document(document)
        self.logger.info(
            "notes_store.py:update_tag", tag_id=tag_id, name=normalized
        )
        self._record_change("Edit tag")
        return updated

    def remove_tag(self, tag_id: str) -> bool:
        """Delete a tag definition and strip it from every note collection.

        Args:
            tag_id: Stable id of the tag to remove.

        Returns:
            ``True`` when the tag existed and was removed, else ``False``.
        """
        with self._lock:
            document = self._read_document()
            if not any(value["id"] == tag_id for value in document["tags"]):
                return False
            document["tags"] = [
                value for value in document["tags"] if value["id"] != tag_id
            ]
            for collection in COLLECTIONS:
                for note in document[collection]:
                    tags = note.get("tags") or []
                    if tag_id in tags:
                        note["tags"] = [tag for tag in tags if tag != tag_id]
            _prune_browse_filters(document)
            self._write_document(document)
        self.logger.info("notes_store.py:remove_tag", tag_id=tag_id)
        self._record_change("Remove tag")
        return True

    def move_tag(self, tag_id: str, offset: int) -> list[TagEntry]:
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
            return [_tag_from_value(value) for value in tags]

    def set_tags_at(self, sorted_index: int, tag_ids: list[str]) -> NoteEntry | None:
        """Set the selected note's complete tag list (tags not present are cleared).

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            tag_ids: Full list of stable tag ids; unknown ids are dropped and
                duplicates are collapsed, preserving first-seen order.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            known = {value["id"] for value in document["tags"]}
            seen: set[str] = set()
            ordered: list[str] = []
            for tag_id in tag_ids:
                if tag_id in known and tag_id not in seen:
                    seen.add(tag_id)
                    ordered.append(tag_id)
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(**{**asdict(target), "tags": ordered})
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_tags_at",
            note_id=updated.id,
            tags=ordered,
        )
        self._record_change("Set note tags")
        return updated

    def toggle_tag_at(self, sorted_index: int, tag_id: str) -> NoteEntry | None:
        """Add or remove one tag on the selected note, preserving assignment order.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            tag_id: Stable tag id to toggle; ignored when not a known tag.

        Returns:
            The updated note, or ``None`` when the index is out of range or the
            tag is unknown.
        """
        with self._lock:
            document = self._read_document()
            if tag_id not in {value["id"] for value in document["tags"]}:
                return None
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            current = list(target.tags)
            if tag_id in current:
                current.remove(tag_id)
            else:
                current.append(tag_id)
            updated = NoteEntry(**{**asdict(target), "tags": current})
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:toggle_tag_at",
            note_id=updated.id,
            tag_id=tag_id,
            tags=current,
        )
        self._record_change("Toggle note tag")
        return updated

    def read_daily_entries(self) -> list[NoteEntry]:
        """Return this collection's daily tasks in stable display order.

        Ordering follows the active-list sort so a task keeps the same 1-10 slot
        (and numpad key) regardless of its done state; being done only changes
        how it renders, never where it sits.
        """
        with self._lock:
            entries = [
                _note_entry_from_value(value)
                for value in self._read_document()[self.collection]
                if value.get("daily")
            ]
        return self._sort_active_entries(entries)

    def set_daily_at(self, sorted_index: int, daily: bool) -> NoteEntry | None:
        """Set or clear the daily flag on the selected note.

        Clearing the flag also clears any recorded ``daily_done_at``.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            daily: Whether the note should be a recurring daily task.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "daily": daily,
                    "daily_done_at": target.daily_done_at if daily else None,
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_daily_at", note_id=updated.id, daily=updated.daily
        )
        self._record_change("Set note daily flag")
        return updated

    def set_agent_worktree_at(
        self, sorted_index: int, worktree: str | None
    ) -> NoteEntry | None:
        """Assign or clear the work-in-progress worktree on the selected note.

        The path points a fresh agent launch at the git worktree already
        holding a partial attempt (see AGENTS.md "Shared Notes Store
        Compatibility" — the field is additive metadata).

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            worktree: Absolute worktree path, or ``None`` to clear it.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            updated = NoteEntry(
                **{**asdict(target), "agent_worktree": worktree or None}
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_agent_worktree_at",
            note_id=updated.id,
            worktree=updated.agent_worktree,
        )
        self._record_change("Assign note worktree")
        return updated

    def set_agent_transferred_at(
        self, sorted_index: int, transferred: bool = True
    ) -> NoteEntry | None:
        """Mark (or clear) the worktree-transfer flag on the selected note.

        After a successful Shift+Enter / ACC transfer the source note keeps
        this flag so its badge shows TRANSFERRED and mark-done archives it
        instead of moving it to ``done_notes``.

        Args:
            sorted_index: Index in :meth:`read_entries_sorted`.
            transferred: ``True`` when the note was transferred.

        Returns:
            The updated note, or ``None`` when the index is out of range.
        """
        with self._lock:
            document = self._read_document()
            target = self._entry_at(document, sorted_index)
            if target is None:
                return None
            system_tags = _transfer_system_tags(target.system_tags, transferred)
            updated = NoteEntry(
                **{
                    **asdict(target),
                    "agent_transferred": bool(transferred),
                    "system_tags": system_tags,
                }
            )
            self._replace(document, updated)
            self._write_document(document)
        self.logger.info(
            "notes_store.py:set_agent_transferred_at",
            note_id=updated.id,
            transferred=updated.agent_transferred,
        )
        self._record_change("Mark note transferred")
        return updated

    def set_agent_transferred_by_id(
        self, note_id: str, transferred: bool = True
    ) -> NoteEntry | None:
        """Mark (or clear) transfer status by stable note id.

        Args:
            note_id: Stable id of the note to update.
            transferred: ``True`` when the note was transferred.

        Returns:
            The updated note, or ``None`` when the id is unknown.
        """
        wanted = (note_id or "").strip()
        if not wanted:
            return None
        with self._lock:
            document = self._read_document()
            for index, value in enumerate(document.get(self.collection, [])):
                if not isinstance(value, dict):
                    continue
                if str(value.get("id") or "") != wanted:
                    continue
                target = _note_entry_from_value(value)
                system_tags = _transfer_system_tags(
                    target.system_tags, transferred
                )
                updated = NoteEntry(
                    **{
                        **asdict(target),
                        "agent_transferred": bool(transferred),
                        "system_tags": system_tags,
                    }
                )
                document[self.collection][index] = _merge_record(
                    value, asdict(updated)
                )
                self._write_document(document)
                self.logger.info(
                    "notes_store.py:set_agent_transferred_by_id",
                    note_id=updated.id,
                    transferred=updated.agent_transferred,
                )
                self._record_change("Mark note transferred")
                return updated
        return None

    def retarget_transferred_agent_by_id(
        self,
        note_id: str,
        *,
        harness: str,
        model: str | None = None,
        effort: str | None = None,
        codex_instance: int | None = None,
        worktree: str | None = None,
    ) -> NoteEntry | None:
        """Atomically mark a transfer and assign the note to its receiver.

        The ACC transfer bridge uses one locked document write so the note can
        never expose a receiver harness paired with the source model/worktree.
        Unknown fields from newer checkouts are retained through
        :func:`_merge_record`.

        Args:
            note_id: Stable in-progress note id.
            harness: Non-empty receiving launcher id.
            model: Receiving model override, or empty/``None`` to clear it.
            effort: Receiving effort override, or empty/``None`` to clear it.
            codex_instance: Positive CX instance for ``ca``, or ``None``.
            worktree: Receiving worktree path, or empty/``None`` to clear it.

        Returns:
            The updated note, or ``None`` when the id is unknown.

        Raises:
            ValueError: If receiver metadata is invalid.
        """
        wanted = str(note_id or "").strip()
        receiver_harness = str(harness or "").strip()
        receiver_model = str(model or "").strip() or None
        receiver_effort = str(effort or "").strip().lower() or None
        receiver_worktree = str(worktree or "").strip() or None
        if not wanted or not receiver_harness:
            raise ValueError("transfer receiver note id and harness are required")
        if codex_instance is not None and (
            not isinstance(codex_instance, int)
            or isinstance(codex_instance, bool)
            or codex_instance < 1
        ):
            raise ValueError("Codex instance id must be a positive integer or None")
        _validate_metadata(
            notify=True,
            priority=None,
            agent_harness=receiver_harness,
            agent_model=receiver_model,
            agent_effort=receiver_effort,
        )
        receiver_instance = codex_instance if receiver_harness == "ca" else None
        with self._lock:
            document = self._read_document()
            for index, value in enumerate(document.get(self.collection, [])):
                if not isinstance(value, dict) or str(value.get("id") or "") != wanted:
                    continue
                target = _note_entry_from_value(value)
                updated = NoteEntry(
                    **{
                        **asdict(target),
                        "agent_transferred": True,
                        "system_tags": _transfer_system_tags(
                            target.system_tags, True
                        ),
                        "agent_harness": receiver_harness,
                        "agent_model": receiver_model,
                        "agent_effort": receiver_effort,
                        "agent_codex_instance": receiver_instance,
                        "agent_worktree": receiver_worktree,
                    }
                )
                document[self.collection][index] = _merge_record(
                    value, asdict(updated)
                )
                self._write_document(document)
                self.logger.info(
                    "notes_store.py:retarget_transferred_agent_by_id",
                    note_id=updated.id,
                    harness=receiver_harness,
                    model=receiver_model,
                    effort=receiver_effort,
                    codex_instance=receiver_instance,
                    worktree=receiver_worktree,
                )
                self._record_change("Retarget transferred note")
                return updated
        return None

    def mark_daily_done(
        self, note_id: str, done: bool, now: datetime | None = None
    ) -> NoteEntry | None:
        """Cross a daily task off (or restore it) by stable id.

        Args:
            note_id: Stable id of the daily task to update.
            done: ``True`` to record it done for today, ``False`` to restore it.
            now: Instant recorded as the done time; defaults to the current time.

        Returns:
            The updated note, or ``None`` for an unknown id.
        """
        instant = (now or datetime.now().astimezone()).astimezone()
        with self._lock:
            document = self._read_document()
            target = next(
                (
                    _note_entry_from_value(value)
                    for value in document[self.collection]
                    if value["id"] == note_id
                ),
                None,
            )
            if target is None:
                return None
            updated = NoteEntry(
                **{
                    **asdict(target),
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

    def _entry_at(self, document: dict[str, Any], sorted_index: int) -> NoteEntry | None:
        entries = [_note_entry_from_value(value) for value in document[self.collection]]
        if self.collection in _ACTIVE_COLLECTIONS:
            project_slots = self._project_slot_map(document)
            tag_slots = self._tag_slot_map(document)
            entries = sorted(
                entries,
                key=lambda entry: _active_sort_key(entry, project_slots, tag_slots),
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
                key=lambda item: _parse_datetime(item.created_at),
                reverse=True,
            )
        if sorted_index < 0 or sorted_index >= len(entries):
            return None
        return entries[sorted_index]

    def _move_value_by_id(
        self,
        document: dict[str, Any],
        note_id: str,
        target_collection: str,
        *,
        target_cap: int | None,
        clear_schedule: bool,
    ) -> NoteEntry | None:
        """Move one raw document entry while the caller holds the path lock.

        Parameters: self - source store; document - locked data; note_id - stable ID;
            target_collection - destination; target_cap - retention limit; clear_schedule - consume timer.
        Returns: the moved note or None when absent.
        """
        print(f"self={object.__repr__(self)} document=<private> {note_id=} {target_collection=} "
              f"{target_cap=} {clear_schedule=}", file=sys.stderr)
        raw = next(
            (dict(value) for value in document[self.collection] if value["id"] == note_id),
            None,
        )
        if raw is None:
            print(None, file=sys.stderr)
            return None
        target = _note_entry_from_value(raw)
        moved = {**raw, **asdict(target)}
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
                moved["schedule_started_at"] = datetime.now(timezone.utc).isoformat(
                    timespec="microseconds"
                )
        if target_collection not in _ACTIVE_COLLECTIONS:
            moved["notify"] = False
            moved["notified_at"] = None
            _release_chained_children(document, target.id)
        document[target_collection].append(moved)
        if target_cap is not None and len(document[target_collection]) > target_cap:
            document[target_collection] = document[target_collection][-target_cap:]
        result = _note_entry_from_value(moved)
        print(f"moved={result.id} content=<private>", file=sys.stderr)
        return result

    def _replace(self, document: dict[str, Any], updated: NoteEntry) -> None:
        """Replace one note by stable id inside this store's collection."""
        document[self.collection] = [
            {**value, **asdict(updated)} if value["id"] == updated.id else value
            for value in document[self.collection]
        ]

    def _cached_document(self) -> dict[str, Any] | None:
        """Return a copy of the in-memory snapshot when the file is unchanged.

        Returns:
            A deep copy of the cached document, or ``None`` when the file is
            missing or its mtime/size no longer matches the snapshot.
        """
        token = _document_file_token(self.path)
        if token is None:
            return None
        key = _document_cache_key(self.path)
        with _DOCUMENT_CACHE_GUARD:
            cached = _DOCUMENT_CACHE.get(key)
        if cached is None:
            return None
        mtime_ns, size, document = cached
        if (mtime_ns, size) != token:
            return None
        self.log_verbose(
            "notes_store.py:_read_document_cache_hit",
            path=str(self.path),
        )
        return copy.deepcopy(document)

    def _remember_document(self, document: dict[str, Any]) -> None:
        """Store a snapshot of ``document`` keyed by the file's current token.

        Args:
            document: Parsed notes document to reuse until mtime or size change.
        """
        token = _document_file_token(self.path)
        if token is None:
            return
        key = _document_cache_key(self.path)
        with _DOCUMENT_CACHE_GUARD:
            _DOCUMENT_CACHE[key] = (token[0], token[1], copy.deepcopy(document))

    def _read_document(self) -> dict[str, Any]:
        """Read notes and resolve shared project metadata without writing on read.

        Parameters: self - notes store instance.
        Returns: validated notes fields carrying the effective project catalog.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        cached = self._cached_document()
        if cached is not None:
            result = attach_projects(ProjectDocument(cached), str(self.path))
            print("document=<private>", file=sys.stderr)
            return result
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            document = self._legacy_document()
            if any(document[name] for name in COLLECTIONS):
                self.logger.info(
                    "notes_store.py:migrate_legacy_text",
                    current_count=len(document["current_notes"]),
                    used_count=len(document["used_notes"]),
                )
                self._write_document(document)
            self._remember_document(document)
            result = attach_projects(ProjectDocument(document), str(self.path))
            print("document=<private>", file=sys.stderr)
            return result
        except OSError as error:
            self.logger.error("notes_store.py:read", path=str(self.path), error=str(error))
            raise

        try:
            document = json.loads(raw)
        except json.JSONDecodeError as error:
            self.logger.error("notes_store.py:decode", path=str(self.path), error=str(error))
            raise ValueError(f"invalid notes JSON at {self.path}: {error}") from error
        if isinstance(document, dict) and document.get("version") == LEGACY_SCHEMA_VERSION:
            document = self._migrate_v1(document)
            self._write_document(document)
            self.logger.info("notes_store.py:migrate_v1", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V2_SCHEMA_VERSION:
            document = self._migrate_v2(document)
            self.logger.info("notes_store.py:migrate_v2", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V3_SCHEMA_VERSION:
            document = self._migrate_v3(document)
            self.logger.info("notes_store.py:migrate_v3", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V4_SCHEMA_VERSION:
            document = self._migrate_v4(document)
            self.logger.info("notes_store.py:migrate_v4", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V5_SCHEMA_VERSION:
            document = self._migrate_v5(document)
            self.logger.info("notes_store.py:migrate_v5", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V6_SCHEMA_VERSION:
            document = self._migrate_v6(document)
            self.logger.info("notes_store.py:migrate_v6", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V7_SCHEMA_VERSION:
            document = self._migrate_v7(document)
            self.logger.info("notes_store.py:migrate_v7", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V8_SCHEMA_VERSION:
            document = self._migrate_v8(document)
            self.logger.info("notes_store.py:migrate_v8", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V9_SCHEMA_VERSION:
            document = self._migrate_v9(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v9", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V10_SCHEMA_VERSION:
            document = self._migrate_v10(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v10", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V11_SCHEMA_VERSION:
            document = self._migrate_v11(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v11", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V12_SCHEMA_VERSION:
            document = self._migrate_v12(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v12", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V13_SCHEMA_VERSION:
            document = self._migrate_v13(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v13", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V14_SCHEMA_VERSION:
            document = self._migrate_v14(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v14", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V15_SCHEMA_VERSION:
            document = self._migrate_v15(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v15", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V16_SCHEMA_VERSION:
            document = self._migrate_v16(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v16", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V17_SCHEMA_VERSION:
            document = self._migrate_v17(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v17", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V18_SCHEMA_VERSION:
            document = self._migrate_v18(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v18", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V19_SCHEMA_VERSION:
            document = self._migrate_v19(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v19", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V20_SCHEMA_VERSION:
            document = self._migrate_v20(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v20", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V21_SCHEMA_VERSION:
            document = self._migrate_v21(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v21", path=str(self.path))
        if isinstance(document, dict) and document.get("version") == V22_SCHEMA_VERSION:
            document = self._migrate_v22(document)
            self._write_document(document, validate=False)
            self.logger.info("notes_store.py:migrate_v22", path=str(self.path))
        self._validate_document(document)
        self._remember_document(document)
        result = attach_projects(ProjectDocument(document), str(self.path))
        print("document=<private>", file=sys.stderr)
        return result

    def _legacy_document(self) -> dict[str, Any]:
        """Build a version-2 document from both retained legacy text files."""
        current = self._read_legacy_lines(self.legacy_current_path)
        used = self._read_legacy_lines(self.legacy_used_path)
        return self._document_from_texts(current, used)

    def _migrate_v1(self, document: dict[str, Any]) -> dict[str, Any]:
        """Convert version-1 string arrays to structured note objects."""
        current = document.get("current_notes")
        used = document.get("used_notes")
        if not isinstance(current, list) or not all(isinstance(value, str) for value in current):
            raise ValueError("notes JSON field 'current_notes' must be a list of strings")
        if not isinstance(used, list) or not all(isinstance(value, str) for value in used):
            raise ValueError("notes JSON field 'used_notes' must be a list of strings")
        return self._document_from_texts(current, used)

    @staticmethod
    def _migrate_v2(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-3 ``priority`` field (unset) to version-2 note objects."""
        migrated: dict[str, Any] = {"version": V3_SCHEMA_VERSION}
        for name in ("current_notes", "used_notes"):
            values = document.get(name)
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = [{**value, "priority": value.get("priority")} for value in values]
        return migrated

    @staticmethod
    def _migrate_v3(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-4 ``projects`` section and per-note ``project`` field."""
        migrated: dict[str, Any] = {"version": V4_SCHEMA_VERSION}
        for name in ("current_notes", "used_notes"):
            values = document.get(name)
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = [{**value, "project": value.get("project")} for value in values]
        projects = document.get("projects", [])
        if not isinstance(projects, list):
            raise ValueError("notes JSON field 'projects' must be a list")
        migrated["projects"] = projects
        return migrated

    @staticmethod
    def _migrate_v4(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-5 ``done_notes`` collection (empty) to version-4 documents."""
        for name in ("current_notes", "used_notes"):
            values = document.get(name)
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        done = document.get("done_notes", [])
        if not isinstance(done, list):
            raise ValueError("notes JSON field 'done_notes' must be a list")
        return {**document, "version": V5_SCHEMA_VERSION, "done_notes": done}

    @staticmethod
    def _migrate_v5(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-6 ``daily``/``daily_done_at`` fields to every note."""
        migrated: dict[str, Any] = {
            "version": V6_SCHEMA_VERSION,
            "projects": document.get("projects", []),
        }
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = [
                {
                    **value,
                    "daily": bool(value.get("daily", False)),
                    "daily_done_at": value.get("daily_done_at"),
                }
                for value in values
            ]
        return migrated

    @staticmethod
    def _migrate_v6(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-7 ``tags`` section and per-note ``tags`` list."""
        migrated: dict[str, Any] = {
            "version": V7_SCHEMA_VERSION,
            "projects": document.get("projects", []),
            "tags": document.get("tags", []),
        }
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = [
                {
                    **value,
                    "tags": list(value.get("tags", [])) if isinstance(value.get("tags"), list) else [],
                }
                for value in values
            ]
        return migrated

    @staticmethod
    def _migrate_v7(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-8 per-note ``event_date`` field (unset) to every note."""
        migrated: dict[str, Any] = {
            "version": V8_SCHEMA_VERSION,
            "projects": document.get("projects", []),
            "tags": document.get("tags", []),
        }
        for name in ("current_notes", "used_notes", "done_notes"):
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = [
                {**value, "event_date": value.get("event_date")} for value in values
            ]
        return migrated

    @staticmethod
    def _migrate_v8(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-9 ``in_progress_notes`` collection (empty) to version-8 documents."""
        for name in ("current_notes", "used_notes", "done_notes"):
            values = document.get(name)
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
        in_progress = document.get("in_progress_notes", [])
        if not isinstance(in_progress, list):
            raise ValueError("notes JSON field 'in_progress_notes' must be a list")
        return {
            **document,
            "version": V9_SCHEMA_VERSION,
            "in_progress_notes": in_progress,
        }

    @staticmethod
    def _migrate_v10(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-11 ``groups`` section (empty) to version-10 documents."""
        groups = document.get("groups", [])
        if not isinstance(groups, list):
            raise ValueError("notes JSON field 'groups' must be a list")
        return {**document, "version": V11_SCHEMA_VERSION, "groups": groups}

    @staticmethod
    def _migrate_v11(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-12 per-note agent config fields (unset) to every note."""
        migrated: dict[str, Any] = {
            "version": V12_SCHEMA_VERSION,
            "projects": document.get("projects", []),
            "tags": document.get("tags", []),
            "groups": document.get("groups", []),
        }
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = [
                {
                    **value,
                    "agent_harness": value.get("agent_harness"),
                    "agent_model": value.get("agent_model"),
                    "agent_effort": value.get("agent_effort"),
                }
                for value in values
            ]
        return migrated

    @staticmethod
    def _migrate_v12(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-13 ``blocked_notes`` collection (empty) to version-12 docs.

        Tasks that cannot be started yet live in ``blocked_notes``, a sibling of
        ``in_progress_notes`` in the same JSON document. Documents written before
        this version omit the collection, so it is defaulted to an empty list.
        """
        migrated: dict[str, Any] = {
            "version": V13_SCHEMA_VERSION,
            "projects": document.get("projects", []),
            "tags": document.get("tags", []),
            "groups": document.get("groups", []),
        }
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = values
        return migrated

    @staticmethod
    def _migrate_v13(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-14 per-project ``hidden`` flag (default False).

        Version 13 projects carry no ``hidden`` key; hidden is optional and
        defaults to ``False`` at load (see :func:`_project_from_value`), so the
        project list passes through unchanged and only the schema version is
        bumped. The validator now permits the ``hidden`` key on each project.
        """
        return {**document, "version": V14_SCHEMA_VERSION}

    @staticmethod
    def _migrate_v14(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-15 ``browse_filters`` section with empty defaults."""
        return {
            **document,
            "version": V15_SCHEMA_VERSION,
            "browse_filters": BrowseFilterState.empty_dict(),
        }

    @staticmethod
    def _migrate_v15(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-16 per-note ``blocked_on`` chain link (``None``)."""
        migrated: dict[str, Any] = {**document, "version": V16_SCHEMA_VERSION}
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = [
                {**value, "blocked_on": value.get("blocked_on")} for value in values
            ]
        return migrated

    @staticmethod
    def _migrate_v16(document: dict[str, Any]) -> dict[str, Any]:
        """Add the reusable agent-preset catalog without changing notes."""
        presets = document.get("agent_presets", [])
        if not isinstance(presets, list):
            raise ValueError("notes JSON field 'agent_presets' must be a list")
        return {**document, "version": V17_SCHEMA_VERSION, "agent_presets": presets}

    @staticmethod
    def _migrate_v17(document: dict[str, Any]) -> dict[str, Any]:
        """Add frozen relative-schedule fields without starting old notes."""
        migrated = {**document, "version": V18_SCHEMA_VERSION}
        for name in COLLECTIONS:
            if name == "scheduled_notes":
                continue  # Introduced in v19; absent from v17 documents.
            migrated[name] = [
                {**value, "schedule_duration": None, "schedule_started_at": None}
                for value in document.get(name, [])
            ]
        return migrated

    @staticmethod
    def _migrate_v18(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-19 ``scheduled_notes`` collection (empty) to version-18 docs.

        Scheduled tasks (todo notes carrying a running relative-schedule timer)
        live in ``scheduled_notes``, a sibling of ``in_progress_notes`` rendered
        between the In Progress and Todo sections. Documents written before this
        version omit the collection, so it is defaulted to an empty list.
        """
        migrated = {**document, "version": V19_SCHEMA_VERSION}
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = values
        return migrated

    @staticmethod
    def _migrate_v19(document: dict[str, Any]) -> dict[str, Any]:
        """Add empty private image attachment lists to every existing note."""
        migrated = {**document, "version": V20_SCHEMA_VERSION}
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = [{**value, "images": []} for value in values]
        return migrated

    @staticmethod
    def _migrate_v20(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-21 per-workspace ``workspace_filters`` mapping.

        The mapping is keyed by the 1-based workspace number as a string (JSON
        objects only take string keys) and holds the project ids whose notes
        stay visible on that workspace. It starts empty: no workspace filters
        anything until the user saves a selection with Left Ctrl+W.
        """
        return {**document, "version": V21_SCHEMA_VERSION, "workspace_filters": {}}

    @staticmethod
    def _migrate_v21(document: dict[str, Any]) -> dict[str, Any]:
        """Add the version-22 per-workspace ``workspace_placements`` mapping."""
        return {**document, "version": V22_SCHEMA_VERSION, "workspace_placements": {}}

    @staticmethod
    def _migrate_v22(document: dict[str, Any]) -> dict[str, Any]:
        """Collapse the old four chronotype bands into the version-23 three.

        ``afternoon`` becomes ``midday`` and ``evening`` becomes ``night`` (see
        :data:`_V22_CHRONOTYPE_RENAMES`); every other field is carried through
        untouched, so a document whose notes never carried a chronotype is only
        re-stamped with the new version.

        Args:
            document: The version-22 document to upgrade.

        Returns:
            The same document at :data:`SCHEMA_VERSION` with renamed bands.
        """
        migrated: dict[str, Any] = {**document, "version": SCHEMA_VERSION}
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list):
                continue
            notes: list[Any] = []
            for value in values:
                if isinstance(value, dict) and value.get("chronotype") in (
                    _V22_CHRONOTYPE_RENAMES
                ):
                    value = {
                        **value,
                        "chronotype": _V22_CHRONOTYPE_RENAMES[value["chronotype"]],
                    }
                notes.append(value)
            migrated[name] = notes
        return migrated

    @staticmethod
    def _migrate_v9(document: dict[str, Any]) -> dict[str, Any]:
        """Add ``notify_before`` and strip deadlines from dated events (v10)."""
        migrated: dict[str, Any] = {
            "version": V10_SCHEMA_VERSION,
            "projects": document.get("projects", []),
            "tags": document.get("tags", []),
            "groups": [],
        }
        for name in COLLECTIONS:
            values = document.get(name, [])
            if not isinstance(values, list) or not all(
                isinstance(value, dict) for value in values
            ):
                raise ValueError(f"notes JSON field {name!r} must be a list of notes")
            migrated[name] = []
            for value in values:
                note = {**value, "notify_before": value.get("notify_before")}
                if note.get("event_date") is not None:
                    note["deadline"] = None
                migrated[name].append(note)
        return migrated

    @staticmethod
    def _document_from_texts(current: list[str], used: list[str]) -> dict[str, Any]:
        base = datetime.now(timezone.utc)

        def entries(values: list[str], offset: int) -> list[dict[str, Any]]:
            return [
                asdict(_new_entry(value, created_at=base + timedelta(microseconds=offset + index)))
                for index, value in enumerate(values)
            ]

        return {
            "version": SCHEMA_VERSION,
            "current_notes": entries(current, 0),
            "in_progress_notes": [],
            "scheduled_notes": [],
            "blocked_notes": [],
            "used_notes": entries(used, len(current)),
            "done_notes": [],
            "projects": [],
            "tags": [],
            "groups": [],
            "browse_filters": BrowseFilterState.empty_dict(),
            "workspace_filters": {},
            "workspace_placements": {},
            "agent_presets": [],
        }

    def _read_legacy_lines(self, path: Path | None) -> list[str]:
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

    def _write_document(self, document: dict[str, Any], *, validate: bool = True) -> None:
        """Validate and atomically replace the shared JSON document.

        The ``validate`` flag is disabled while the migration chain writes
        intermediate documents (which are not yet at :data:`SCHEMA_VERSION`),
        since final-schema validation would reject a partially migrated note.
        Parameters: self - store instance; document - notes and project metadata; validate - whether this is a final-schema write.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} document=<private> validate={validate}", file=sys.stderr)
        if validate:
            self._validate_document(document)
            persist_projects(document, str(self.path))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=str(self.path.parent),
            prefix=f".{self.path.name}.",
            suffix=".tmp",
            delete=False,
        )
        try:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        finally:
            handle.close()
        os.replace(handle.name, self.path)
        self._remember_document(document)
        print(None, file=sys.stderr)

    @staticmethod
    def _validate_document(document: Any) -> None:
        """Reject malformed owned fields while tolerating additive metadata.

        Parameters: document - shared notes document to validate.
        Returns: None.
        """
        print(f"document=<private> type={type(document).__name__}", file=sys.stderr)
        if not isinstance(document, dict):
            raise ValueError("notes JSON document must be an object")
        projects = document.get("projects")
        if not isinstance(projects, list) or len(projects) > MAX_PROJECTS:
            raise ValueError(
                f"notes JSON field 'projects' must be a list of at most {MAX_PROJECTS} projects"
            )
        project_ids: set[str] = set()
        for value in projects:
            if not isinstance(value, dict) or not {
                "id", "name", "color"
            } <= set(value):
                raise ValueError("notes JSON field 'projects' contains an invalid project")
            if not isinstance(value["id"], str) or not isinstance(value["name"], str):
                raise ValueError("notes JSON project id and name must be strings")
            if "path" in value and not isinstance(value["path"], str):
                raise ValueError("notes JSON project path must be a string")
            if "hidden" in value and not isinstance(value["hidden"], bool):
                raise ValueError("notes JSON project hidden must be a boolean")
            if "workspace" in value:
                normalize_workspace(value["workspace"])
            _validate_color(value["color"])
            if value["id"] in project_ids:
                raise ValueError("notes JSON field 'projects' contains a duplicate id")
            project_ids.add(value["id"])
        presets = document.get("agent_presets")
        if not isinstance(presets, list):
            raise ValueError("notes JSON field 'agent_presets' must be a list")
        preset_ids: set[str] = set()
        for value in presets:
            if not isinstance(value, dict) or not {
                "id", "harness", "model", "effort"
            } <= set(value):
                raise ValueError("notes JSON field 'agent_presets' contains an invalid preset")
            if not isinstance(value["id"], str) or value["id"] in preset_ids:
                raise ValueError("notes JSON agent preset id must be a unique string")
            preset_ids.add(value["id"])
            _validate_agent_preset(value["harness"], value["model"], value["effort"])
        tags = document.get("tags")
        if not isinstance(tags, list) or len(tags) > MAX_TAGS:
            raise ValueError(
                f"notes JSON field 'tags' must be a list of at most {MAX_TAGS} tags"
            )
        tag_ids: set[str] = set()
        for value in tags:
            if not isinstance(value, dict) or not {
                "id", "name", "color"
            } <= set(value):
                raise ValueError("notes JSON field 'tags' contains an invalid tag")
            if not isinstance(value["id"], str) or not isinstance(value["name"], str):
                raise ValueError("notes JSON tag id and name must be strings")
            _validate_color(value["color"])
            if value["id"] in tag_ids:
                raise ValueError("notes JSON field 'tags' contains a duplicate id")
            tag_ids.add(value["id"])
        groups = document.get("groups")
        if not isinstance(groups, list):
            raise ValueError("notes JSON field 'groups' must be a list")
        group_ids: set[str] = set()
        for value in groups:
            if not isinstance(value, dict) or not {
                "id", "name", "project_ids"
            } <= set(value):
                raise ValueError("notes JSON field 'groups' contains an invalid group")
            if not isinstance(value["id"], str) or not isinstance(value["name"], str):
                raise ValueError("notes JSON group id and name must be strings")
            member_ids = value["project_ids"]
            if not isinstance(member_ids, list) or not all(
                isinstance(project_id, str) and project_id in project_ids
                for project_id in member_ids
            ):
                raise ValueError(
                    "notes JSON field 'groups' references an unknown or malformed project"
                )
            if value["id"] in group_ids:
                raise ValueError("notes JSON field 'groups' contains a duplicate id")
            group_ids.add(value["id"])
        browse_filters = document.get("browse_filters")
        if not isinstance(browse_filters, dict):
            raise ValueError("notes JSON field 'browse_filters' must be an object")
        if not set(FILTER_CATEGORIES) <= set(browse_filters):
            raise ValueError("notes JSON field 'browse_filters' has invalid keys")
        for category in FILTER_CATEGORIES:
            values = browse_filters[category]
            if not isinstance(values, list) or not all(
                isinstance(value, str) for value in values
            ):
                raise ValueError(
                    f"notes JSON field 'browse_filters.{category}' must be a string list"
                )
        workspace_filters = document.get("workspace_filters", {})
        if not isinstance(workspace_filters, dict):
            raise ValueError(
                "notes JSON field 'workspace_filters' must be an object"
            )
        for key, values in workspace_filters.items():
            if not isinstance(key, str) or not key.isdigit():
                raise ValueError(
                    "notes JSON field 'workspace_filters' keys must be workspace numbers"
                )
            if not isinstance(values, list) or not all(
                isinstance(value, str) for value in values
            ):
                raise ValueError(
                    "notes JSON field 'workspace_filters' values must be lists of "
                    "project ids"
                )
        workspace_placements = document.get("workspace_placements", {})
        if not isinstance(workspace_placements, dict):
            raise ValueError(
                "notes JSON field 'workspace_placements' must be an object"
            )
        for key, value in workspace_placements.items():
            if not isinstance(key, str) or not key.isdigit():
                raise ValueError(
                    "notes JSON field 'workspace_placements' keys must be workspace numbers"
                )
            if not isinstance(value, dict):
                raise ValueError(
                    "notes JSON field 'workspace_placements' values must be objects"
                )
            if "monitor" in value:
                normalize_monitor(value["monitor"])
            if "tile" in value:
                normalize_tile_mode(value["tile"])
        required = {
            "id",
            "text",
            "created_at",
            "deadline",
            "notify",
            "notified_at",
            "priority",
            "project",
            "event_date",
            "notify_before",
            "daily",
            "daily_done_at",
            "tags",
            "agent_harness",
            "agent_model",
            "agent_effort",
            "blocked_on",
            "schedule_duration",
            "schedule_started_at",
            "images",
        }
        for name in COLLECTIONS:
            values = document.get(name)
            if not isinstance(values, list):
                raise ValueError(f"notes JSON field {name!r} must be a list")
            for value in values:
                if not isinstance(value, dict) or not required <= set(value):
                    raise ValueError(f"notes JSON field {name!r} contains an invalid note")
                if not all(isinstance(value[key], str) for key in ("id", "text", "created_at")):
                    raise ValueError(f"notes JSON field {name!r} contains invalid text metadata")
                if not isinstance(value["notify"], bool):
                    raise ValueError(f"notes JSON field {name!r} contains invalid notify state")
                if not isinstance(value["daily"], bool):
                    raise ValueError(f"notes JSON field {name!r} contains invalid daily state")
                if value["agent_harness"] is not None and not isinstance(value["agent_harness"], str):
                    raise ValueError(f"notes JSON field {name!r} contains invalid agent_harness")
                if value["agent_model"] is not None and not isinstance(value["agent_model"], str):
                    raise ValueError(f"notes JSON field {name!r} contains invalid agent_model")
                if value.get("agent_codex_instance") is not None and (
                    not isinstance(value["agent_codex_instance"], int)
                    or isinstance(value["agent_codex_instance"], bool)
                    or value["agent_codex_instance"] < 1
                ):
                    raise ValueError(
                        f"notes JSON field {name!r} contains invalid agent_codex_instance"
                    )
                # ``agent_task`` is additive metadata: absent in older
                # documents, so validated only when present.
                if value.get("agent_task") is not None and not isinstance(value["agent_task"], str):
                    raise ValueError(f"notes JSON field {name!r} contains invalid agent_task")
                # ``agent_worktree`` is additive metadata: absent in older
                # documents, so validated only when present.
                if value.get("agent_worktree") is not None and not isinstance(
                    value["agent_worktree"], str
                ):
                    raise ValueError(f"notes JSON field {name!r} contains invalid agent_worktree")
                # ``dispatch_skills`` is additive metadata: absent in older
                # documents, so validated only when present.
                if "dispatch_skills" in value and (
                    not isinstance(value["dispatch_skills"], list)
                    or not all(
                        isinstance(skill, str) and skill.strip()
                        for skill in value["dispatch_skills"]
                    )
                ):
                    raise ValueError(
                        f"notes JSON field {name!r} contains invalid dispatch_skills"
                    )
                # ``system_tags`` is additive internal metadata: accept future
                # non-blank labels so older checkouts preserve newer tags.
                if "system_tags" in value and (
                    not isinstance(value["system_tags"], list)
                    or not all(
                        isinstance(tag, str) and tag.strip()
                        for tag in value["system_tags"]
                    )
                ):
                    raise ValueError(
                        f"notes JSON field {name!r} contains invalid system_tags"
                    )
                # ``original_text`` is additive metadata: absent in older
                # documents, so validated only when present.
                if value.get("original_text") is not None and not isinstance(
                    value["original_text"], str
                ):
                    raise ValueError(f"notes JSON field {name!r} contains invalid original_text")
                # ``chronotype`` is additive metadata: absent in older
                # documents, so validated only when present.
                if (
                    value.get("chronotype") is not None
                    and value["chronotype"] not in CHRONOTYPES
                ):
                    raise ValueError(f"notes JSON field {name!r} contains invalid chronotype")
                if value["agent_effort"] is not None and value["agent_effort"] not in _AGENT_EFFORT_LEVELS:
                    raise ValueError(f"notes JSON field {name!r} contains invalid agent_effort")
                if value["blocked_on"] is not None and not isinstance(value["blocked_on"], str):
                    raise ValueError(f"notes JSON field {name!r} contains invalid blocked_on")
                if name != "blocked_notes" and value["blocked_on"] is not None:
                    raise ValueError(
                        f"notes JSON field {name!r} contains a chain link outside blocked_notes"
                    )
                if value["schedule_duration"] is not None:
                    _parse_notify_before(value["schedule_duration"])
                if value["schedule_started_at"] is not None and not isinstance(value["schedule_started_at"], str):
                    raise ValueError(f"notes JSON field {name!r} contains invalid schedule_started_at")
                if value["blocked_on"] is not None and value["schedule_started_at"] is not None:
                    raise ValueError(f"blocked schedule {name!r} must stay frozen")
                if not isinstance(value["images"], list) or not all(
                    _valid_image_name(image) for image in value["images"]
                ):
                    raise ValueError(f"notes JSON field {name!r} contains invalid image attachments")
                if value["priority"] is not None and value["priority"] not in PRIORITIES:
                    raise ValueError(f"notes JSON field {name!r} contains an invalid priority")
                if value["project"] is not None and value["project"] not in project_ids:
                    raise ValueError(f"notes JSON field {name!r} references an unknown project")
                if not isinstance(value["tags"], list) or not all(
                    isinstance(tag, str) and tag in tag_ids for tag in value["tags"]
                ):
                    raise ValueError(f"notes JSON field {name!r} references an unknown or malformed tag")
                _parse_datetime(value["created_at"])
                for key in ("deadline", "notified_at", "event_date", "daily_done_at"):
                    if value[key] is not None:
                        if not isinstance(value[key], str):
                            raise ValueError(f"notes JSON field {name!r} contains invalid {key}")
                        _parse_datetime(value[key])
                if value["notify_before"] is not None:
                    if not isinstance(value["notify_before"], str):
                        raise ValueError(
                            f"notes JSON field {name!r} contains invalid notify_before"
                        )
                    _parse_notify_before(value["notify_before"])
                if value["event_date"] is not None and value["deadline"] is not None:
                    raise ValueError(
                        f"notes JSON field {name!r} contains an event with a deadline"
                    )

        print(None, file=sys.stderr)

    def _record_change(self, message: str) -> None:
        if self.sync is not None:
            self.sync.record_change(message)

    def begin_sync_batch(self) -> None:
        """Defer git commits so a run of mutations becomes a single commit."""
        if self.sync is not None:
            self.sync.begin_batch()

    def end_sync_batch(self) -> None:
        """Flush mutations deferred since begin_sync_batch as one commit."""
        if self.sync is not None:
            self.sync.end_batch()

    def _emit_notification_dismissed(self, note_id: str) -> None:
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

    @staticmethod
    def _normalize(note: str, *, multiline: bool = False) -> str:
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
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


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
    instant = created_at or datetime.now(timezone.utc)
    return NoteEntry(
        id=note_id or str(uuid.uuid4()),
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
        dispatch_skills=_normalize_dispatch_skills(dispatch_skills or ()),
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


def _transfer_system_tags(tags: Iterable[str], transferred: bool) -> list[str]:
    """Toggle the reserved transfer tag while preserving future system tags."""
    ordered = [
        tag for tag in tags if tag.casefold() != TRANSFER_NOTE_SYSTEM_TAG
    ]
    if transferred:
        ordered.append(TRANSFER_NOTE_SYSTEM_TAG)
    return ordered


def daily_reset_boundary(now: datetime | None = None) -> datetime:
    """Return the most recent :data:`DAILY_RESET_HOUR` (6 AM local) at or before ``now``.

    Done daily tasks marked before this instant have been reset and count as
    undone again. The boundary is timezone-aware in the local zone.
    """
    local = (now or datetime.now().astimezone()).astimezone()
    boundary = local.replace(
        hour=DAILY_RESET_HOUR, minute=0, second=0, microsecond=0
    )
    if local < boundary:
        boundary -= timedelta(days=1)
    return boundary


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("note timestamps must include a timezone")
    return parsed


def _normalize_deadline(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    parsed = _parse_datetime(value) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        raise ValueError("deadline must include a timezone")
    return parsed.replace(second=0, microsecond=0).isoformat(timespec="minutes")


def _normalize_event_date(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    parsed = _parse_datetime(value) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        raise ValueError("event date must include a timezone")
    return parsed.replace(second=0, microsecond=0).isoformat(timespec="minutes")


@dataclass(frozen=True)
class RecurrenceRule:
    """One parsed recurrence rule: how often an event repeats and on which days.

    Attributes:
        kind: ``"weekly"``, ``"monthly"``, or ``"yearly"``.
        weekdays: ``datetime.weekday()`` indexes for a weekly rule, else empty.
        monthdays: Day-of-month numbers (1-31) for a monthly rule, else empty.
        yeardays: ``(month, day)`` pairs for a yearly rule, else empty.
    """

    kind: str
    weekdays: tuple[int, ...] = ()
    monthdays: tuple[int, ...] = ()
    yeardays: tuple[tuple[int, int], ...] = ()

    def matches(self, day: date) -> bool:
        """Return True when this rule fires on ``day``.

        Args:
            day: The calendar day to test.

        Returns:
            True when the day is named by the rule. Day numbers a month never
            reaches (31 in February) simply do not match, so a monthly rule
            skips that month instead of sliding to another day.
        """
        if self.kind == _RECURRENCE_MONTHLY_PREFIX:
            return day.day in self.monthdays
        if self.kind == _RECURRENCE_YEARLY_PREFIX:
            return (day.month, day.day) in self.yeardays
        return day.weekday() in self.weekdays

    def canonical(self) -> str:
        """Return the stored string form of this rule (e.g. ``"monthly:1,15"``)."""
        if self.kind == _RECURRENCE_MONTHLY_PREFIX:
            selection = ",".join(str(day) for day in self.monthdays)
        elif self.kind == _RECURRENCE_YEARLY_PREFIX:
            selection = ",".join(f"{month:02d}-{day:02d}" for month, day in self.yeardays)
        else:
            selection = ",".join(RECURRENCE_WEEKDAY_CODES[i] for i in self.weekdays)
        return f"{self.kind}:{selection}"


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
    if kind == _RECURRENCE_MONTHLY_PREFIX:
        monthdays: set[int] = set()
        for token in tokens:
            if not token.isdigit() or not 1 <= int(token) <= 31:
                raise ValueError(f"invalid monthly recurrence day: {token!r}")
            monthdays.add(int(token))
        return RecurrenceRule(kind=kind, monthdays=tuple(sorted(monthdays)))
    if kind == _RECURRENCE_YEARLY_PREFIX:
        yeardays: set[tuple[int, int]] = set()
        for token in tokens:
            month_text, dash, day_text = token.partition("-")
            if not dash or not month_text.isdigit() or not day_text.isdigit():
                raise ValueError(f"invalid yearly recurrence day: {token!r}")
            month, day = int(month_text), int(day_text)
            if not 1 <= month <= 12 or not 1 <= day <= 31:
                raise ValueError(f"invalid yearly recurrence day: {token!r}")
            yeardays.add((month, day))
        return RecurrenceRule(kind=kind, yeardays=tuple(sorted(yeardays)))
    if kind != _RECURRENCE_WEEKLY_PREFIX:
        raise ValueError(f"unsupported recurrence rule: {value!r}")
    weekdays: set[int] = set()
    for token in tokens:
        code = token.upper()
        if code not in RECURRENCE_WEEKDAY_CODES:
            raise ValueError(f"unknown recurrence weekday: {token!r}")
        weekdays.add(RECURRENCE_WEEKDAY_CODES.index(code))
    return RecurrenceRule(kind=kind, weekdays=tuple(sorted(weekdays)))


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
    rule = _parse_recurrence_rule(value)
    if rule.kind != _RECURRENCE_WEEKLY_PREFIX:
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
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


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
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        raise ValueError("recurrence bound must be a date or YYYY-MM-DD string")
    text = value.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError as error:
        raise ValueError(f"invalid recurrence bound: {value!r}") from error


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
        return _parse_recurrence_rule(value).canonical()
    else:
        weekdays = set()
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int):
                raise ValueError("recurrence weekdays must be integers 0-6")
            if not 0 <= item < len(RECURRENCE_WEEKDAY_CODES):
                raise ValueError(f"recurrence weekday out of range: {item!r}")
            weekdays.add(item)
        if not weekdays:
            return None
        weekdays = tuple(sorted(weekdays))
    codes = ",".join(RECURRENCE_WEEKDAY_CODES[index] for index in weekdays)
    return f"{_RECURRENCE_WEEKLY_PREFIX}:{codes}"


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
        rule = _parse_recurrence_rule(value)
    except ValueError:
        return ""
    if rule.kind == _RECURRENCE_MONTHLY_PREFIX:
        return "Monthly " + ", ".join(f"{day}." for day in rule.monthdays)
    if rule.kind == _RECURRENCE_YEARLY_PREFIX:
        return "Yearly " + ", ".join(
            f"{day}.{month:02d}." for month, day in rule.yeardays
        )
    return ", ".join(RECURRENCE_WEEKDAY_LABELS[index] for index in rule.weekdays)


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
    first = _parse_recurrence_bound(start)
    last = _parse_recurrence_bound(end)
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
    return timedelta(hours=hours, minutes=minutes, seconds=seconds)


def _normalize_notify_before(value: str | timedelta | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, timedelta):
        if value < timedelta(0):
            raise ValueError("notify_before must not be negative")
        total = int(value.total_seconds())
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    if not isinstance(value, str):
        raise ValueError("notify_before must be HH:MM:SS or a timedelta")
    duration = _parse_notify_before(value)
    return _normalize_notify_before(duration)


def _validate_metadata(
    *, notify: bool, priority: str | None, project: str | None = None,
    tags: list[str] | None = None,
    agent_harness: str | None = None, agent_model: str | None = None,
    agent_effort: str | None = None,
    chronotype: str | None = None,
) -> None:
    """Reject invalid notification, priority, project, tag, and agent values before persistence."""
    if not isinstance(notify, bool):
        raise ValueError("note notify state must be a boolean")
    if priority is not None and priority not in PRIORITIES:
        raise ValueError(f"unknown note priority: {priority!r}")
    if project is not None and not isinstance(project, str):
        raise ValueError("note project must be a stable project id string")
    if tags is not None and (not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags)):
        raise ValueError("note tags must be a list of stable tag id strings")
    if agent_harness is not None and not isinstance(agent_harness, str):
        raise ValueError("note agent_harness must be a launcher string")
    if agent_model is not None and not isinstance(agent_model, str):
        raise ValueError("note agent_model must be a model id string")
    if agent_effort is not None and agent_effort not in _AGENT_EFFORT_LEVELS:
        raise ValueError(f"unknown note agent_effort: {agent_effort!r}")
    if chronotype is not None and chronotype not in CHRONOTYPES:
        raise ValueError(f"unknown note chronotype: {chronotype!r}")


def _validate_agent_preset(
    harness: str, model: str | None, effort: str | None
) -> None:
    """Validate the reusable subset of a note's agent launch configuration."""
    if not isinstance(harness, str) or not harness:
        raise ValueError("agent preset harness must be a non-empty launcher string")
    _validate_metadata(
        notify=True,
        priority=None,
        agent_harness=harness,
        agent_model=model,
        agent_effort=effort,
    )


def _validate_color(color: Any) -> None:
    """Reject anything but three integer RGB channels within 0-255."""
    if (
        not isinstance(color, (list, tuple))
        or len(color) != 3
        or not all(isinstance(channel, int) and not isinstance(channel, bool) for channel in color)
        or not all(0 <= channel <= 255 for channel in color)
    ):
        raise ValueError("project color must be three integers between 0 and 255")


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
    rank = _PRIORITY_RANK.get(entry.priority, len(PRIORITIES))
    deadline = entry.deadline_datetime()
    if deadline is not None:
        return rank, 0, deadline.timestamp()
    event_date = entry.event_date_datetime()
    if event_date is not None:
        return rank, 1, event_date.timestamp()
    return rank, 2, 0.0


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
    moment = (now or datetime.now()).astimezone()
    hour = moment.hour
    band = "night"
    for name in CHRONOTYPES:
        if hour >= _CHRONOTYPE_START_HOURS[name]:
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
    if chronotype not in CHRONOTYPES:
        return len(CHRONOTYPES)
    return (CHRONOTYPES.index(chronotype) - CHRONOTYPES.index(reference)) % len(
        CHRONOTYPES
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
    reference = current_chronotype(now)
    return sorted(
        entries, key=lambda entry: chronotype_distance(entry.chronotype, reference)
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
    base = _active_priority_deadline_key(entry)
    # Notes without a project (or with a project that no longer exists) sort
    # after every assigned project slot, so the quick-assign 1-10 order groups
    # all tagged notes together first.
    project_slot = project_slots.get(entry.project, len(project_slots) + 1)
    tag_slots_here = [tag_slots[tag_id] for tag_id in entry.tags if tag_id in tag_slots]
    # Untagged notes sort after every tagged note within the same project.
    tag_slot = min(tag_slots_here) if tag_slots_here else len(tag_slots) + 1
    recency = -_parse_datetime(entry.created_at).timestamp()
    return (pin_rank,) + base + (project_slot, tag_slot, recency)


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
            released["schedule_started_at"] = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        current.append(released)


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
    store = NotesStore(path=notes_path, collection="blocked_notes", logger=logger)
    store.log_entry(
        "notes_store.py_chain_note_after",
        child_id=child,
        parent_id=parent,
        path=str(store.path),
    )
    with store._lock:
        document = store._read_document()
        child_source: str | None = None
        child_value: dict[str, Any] | None = None
        parent_found = False
        for name in COLLECTIONS:
            if name not in _ACTIVE_COLLECTIONS:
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
