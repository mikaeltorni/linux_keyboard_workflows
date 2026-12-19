"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_scheduling.py (SRP split): timeline.

The facade notes_mode_scheduling.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from ..notes.calendar_view import (
    month_occurrences as _month_occurrences,
    week_bounds as _week_bounds,
)
from ..notes.notes_store import (
    EventOccurrence,
    NoteEntry,
    RECURRENCE_WEEKDAY_CODES,
    recurrence_label,
)
from ..overlay.notes_display import TimelineItem, timeline_payload
from .notes_mode_constants import (
    _join_hint_segments,
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    PHRASE_AUTOMATION_NOTES_FILE_ENV,
    RECURRENCE_WINDOW_OVERLAY_COLOR,
    RouteDecision,
    TIMELINE_DEFAULT_DIRECTION,
    TIMELINE_WINDOW_MAX_HOURS,
    TIMELINE_WINDOW_STEP_HOURS,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_scheduling (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_scheduling module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_scheduling')


def _impl_NotesSchedulingMixin__timeline_axis_hours(self, when: datetime, now: datetime, duration: float):
    """Map an absolute instant onto the active window's 0..duration axis.

    For a *next* window the axis is hours from ``now`` (0 = now, duration =
    horizon). For a *past* window the axis is hours from the left edge
    (furthest past), so left-to-right always runs older → newer.

    Args:
        when: Instant to place (timezone-aware preferred).
        now: Window reference instant (same zone as ``when`` ideally).
        duration: Active window length in hours.

    Returns:
        Axis position clamped to ``[0, duration]``.
    """
    offset = (when - now).total_seconds() / 3600.0
    if self._timeline_direction == "past":
        # offset is ≤ 0 inside the past window; shift so left = furthest past.
        return min(max(duration + offset, 0.0), duration)
    return min(max(offset, 0.0), duration)


def _impl_NotesSchedulingMixin__refresh_event_timeline(self):
    """Recompute the cached rolling timeline block from the store.

    Reads events and deadlines in the active past/next window (a disk read)
    and caches a one-line payload so every subsequent render can prepend it
    without touching the store. An *event* is a dated note (``event_date``,
    optionally spanning to ``event_end``); a *deadline* is a due note with
    no event date. Membership is a rolling window measured from *now* — not
    a calendar day. Placement uses a 0..duration axis (past remaps negative
    offsets so furthest-past is left). Default open omits an empty next-24h
    frame; after the user cycles, empty windows still emit a titled frame.

    Recurring notes are rules, not single events: the store excludes their
    templates from the window queries, so their concrete instances inside
    the window are expanded here and placed exactly like plain events.
    """
    now = _facade().datetime.now().astimezone()
    duration_hours = max(int(self._timeline_hours), 1)
    within = _facade().timedelta(hours=duration_hours)
    duration = float(duration_hours)
    if self._timeline_direction == "past":
        event_entries = self.store.read_past_events(now, within=within)
        deadline_entries = self.store.read_past_deadlines(now, within=within)
        window_start, window_end = now - within, now
    else:
        event_entries = self.store.read_upcoming_events(now, within=within)
        deadline_entries = self.store.read_upcoming_deadlines(
            now, within=within
        )
        window_start, window_end = now, now + within
    spans: list[tuple[_facade().datetime, _facade().datetime | None, str]] = [
        (start, entry.event_end_datetime(), entry.text)
        for entry in event_entries
        if (start := entry.event_date_datetime()) is not None
    ]
    spans.extend(
        (occurrence.start, occurrence.end, occurrence.entry.text)
        for occurrence in self.store.recurring_occurrences(
            window_start, window_end
        )
    )
    spans.sort(key=lambda span: (span[0], span[2]))
    items: list[_facade().TimelineItem] = []
    for start, end, text in spans:
        start_local = start.astimezone()
        end_local = end.astimezone() if end is not None else None
        items.append(
            _facade().TimelineItem(
                kind="event",
                start_hours=self._timeline_axis_hours(
                    start_local, now, duration
                ),
                end_hours=(
                    self._timeline_axis_hours(end_local, now, duration)
                    if end_local is not None
                    else None
                ),
                start_label=start_local.strftime("%H:%M"),
                end_label=end_local.strftime("%H:%M") if end_local else None,
                text=text,
            )
        )
    for entry in deadline_entries:
        due = entry.deadline_datetime()
        if due is None:
            continue
        due_local = due.astimezone()
        items.append(
            _facade().TimelineItem(
                kind="deadline",
                start_hours=self._timeline_axis_hours(
                    due_local, now, duration
                ),
                end_hours=None,
                start_label=due_local.strftime("%H:%M"),
                end_label=None,
                text=entry.text,
            )
        )
    items.sort(key=lambda item: item.start_hours)
    # Ship items + window metadata as a one-line payload rather than a
    # pre-rendered box: only the GTK overlay helper knows the real monospace
    # character budget, so it expands this into the full-width framed
    # calendar (see :func:`format_notes_overlay_text`). Height is
    # deterministic, so the list can still reserve the right row count.
    force_empty = self._timeline_user_cycled and not items
    self._event_timeline_text = _facade().timeline_payload(
        items,
        direction=self._timeline_direction,
        hours=duration_hours,
        force_empty=force_empty,
    )
    self._event_timeline_items = len(items)
    self.log_entry(
        "notes_mode.py__refresh_event_timeline",
        events=sum(1 for i in items if i.kind == "event"),
        deadlines=sum(1 for i in items if i.kind == "deadline"),
        direction=self._timeline_direction,
        hours=duration_hours,
        force_empty=force_empty,
    )


def _impl_NotesSchedulingMixin__cycle_timeline_window(self, direction: str):
    """Step the pinned event timeline through successive past/next horizons.

    Each press on the same side adds :data:`TIMELINE_WINDOW_STEP_HOURS`
    (24h), clamped at :data:`TIMELINE_WINDOW_MAX_HOURS`. Switching side
    restarts at 24h on the new side. Always non-blocking: only recomputes
    the cache and re-renders the browse overlay.

    Args:
        direction: ``"past"`` (``[``) or ``"next"`` (``]``).

    Returns:
        A swallow decision after re-rendering the list with the new window.
    """
    if direction not in ("past", "next"):
        direction = _facade().TIMELINE_DEFAULT_DIRECTION
    if self._timeline_direction != direction:
        self._timeline_direction = direction
        self._timeline_hours = _facade().TIMELINE_WINDOW_STEP_HOURS
    else:
        self._timeline_hours = min(
            self._timeline_hours + _facade().TIMELINE_WINDOW_STEP_HOURS,
            _facade().TIMELINE_WINDOW_MAX_HOURS,
        )
    self._timeline_user_cycled = True
    self.logger.info(
        "notes_mode.py:cycle_timeline_window",
        direction=self._timeline_direction,
        hours=self._timeline_hours,
    )
    self._refresh_event_timeline()
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesSchedulingMixin__sync_schedule_collection(self, note_id: str):
    """Keep a note's collection in step with its relative schedule.

    Setting a schedule on a todo note moves it into the Scheduled tab
    (timer intact); clearing the schedule of a Scheduled-tab note returns
    it to the todo list. In-progress notes may still be edited, but they
    are never moved into ``scheduled_notes``; their schedule metadata stays
    with the running task. Notes in other blocks (blocked) are left where
    they are, and without a scheduled store this is a no-op.

    Args:
        note_id: Stable id of the note whose schedule was just written.
    """
    if self.scheduled_store is None:
        return
    if self.in_progress_store is not None:
        for entry in self.in_progress_store.read_entries_sorted():
            if entry.id == note_id:
                if entry.schedule_duration is not None:
                    self.logger.info(
                        "notes_mode.py:schedule_collection_rejected_in_progress",
                        note_id=note_id,
                    )
                return
    for index, entry in enumerate(self.store.read_entries_sorted()):
        if entry.id == note_id:
            if entry.schedule_duration is not None:
                self.store.move_at_to(index, "scheduled_notes")
                self.log_entry(
                    "notes_mode.py__schedule_note", note_id=note_id
                )
            return
    for index, entry in enumerate(self.scheduled_store.read_entries_sorted()):
        if entry.id == note_id:
            if entry.schedule_duration is None:
                self.scheduled_store.move_at_to(index, "current_notes")
                self.log_entry(
                    "notes_mode.py__unschedule_note", note_id=note_id
                )
            return


