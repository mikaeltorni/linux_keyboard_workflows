"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/notes_store.py (SRP split): NoteEntry.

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
        return _facade()._parse_datetime(self.edited_at or self.created_at)

    def schedule_duration_value(self) -> timedelta | None:
        """Return the relative schedule duration, or ``None`` when unscheduled."""
        return _facade()._parse_notify_before(self.schedule_duration) if self.schedule_duration else None

    def schedule_due_at(self) -> datetime | None:
        """Return the wall-clock expiry instant once this schedule is unlocked."""
        duration = self.schedule_duration_value()
        if duration is None or self.schedule_started_at is None:
            return None
        return _facade()._parse_datetime(self.schedule_started_at) + duration

    def deadline_datetime(self) -> datetime | None:
        """Return the timezone-aware deadline, or ``None`` for an undated note."""
        return _facade()._parse_datetime(self.deadline) if self.deadline else None

    def event_date_datetime(self) -> datetime | None:
        """Return the timezone-aware event date, or ``None`` when unset."""
        return _facade()._parse_datetime(self.event_date) if self.event_date else None

    def event_end_datetime(self) -> datetime | None:
        """Return the timezone-aware event end, or ``None`` when the event is a point."""
        return _facade()._parse_datetime(self.event_end) if self.event_end else None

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
            return _facade()._parse_recurrence_rule(self.recurrence)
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
        return _facade()._parse_recurrence_bound(self.recurrence_start)

    def recurrence_end_date(self) -> date | None:
        """Return the last day the recurrence may fire, or None when unbounded.

        Returns:
            The parsed ``recurrence_end`` date, or ``None`` when the note sets no
            upper bound or the stored value is unreadable by this checkout.
        """
        return _facade()._parse_recurrence_bound(self.recurrence_end)

    def is_recurring(self) -> bool:
        """Return True when this note is an event repeating on a readable rule."""
        return self.event_date is not None and self.recurrence_rule() is not None

    def notify_before_duration(self) -> timedelta | None:
        """Return the notify-before offset as a duration, or ``None`` when unset."""
        return _facade()._parse_notify_before(self.notify_before) if self.notify_before else None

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
            and notify_at.astimezone(_facade().timezone.utc) <= now.astimezone(_facade().timezone.utc)
        )

    def is_daily_done(self, now: datetime | None = None) -> bool:
        """Return whether this daily task is marked done within the current day.

        The day boundary is the most recent :data:`DAILY_RESET_HOUR` (6 AM local)
        instant at or before ``now``; a ``daily_done_at`` earlier than that has
        been reset and the task counts as undone again.
        """
        if not self.daily or self.daily_done_at is None:
            return False
        marked = _facade()._parse_datetime(self.daily_done_at).astimezone()
        return marked >= _facade().daily_reset_boundary(now)

