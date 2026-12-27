"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_scheduling.py (SRP split): calendar.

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
    KBW_IN_PROGRESS_NOTE_ID_ENV,
    KBW_NOTES_FILE_ENV,
    RECURRENCE_WINDOW_OVERLAY_COLOR,
    RouteDecision,
    TIMELINE_DEFAULT_DIRECTION,
    TIMELINE_WINDOW_MAX_HOURS,
    TIMELINE_WINDOW_STEP_HOURS,
)

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_scheduling")


def _impl_NotesSchedulingMixin__toggle_event_end_editing(self):
    """Switch the event popup between its start and end time.

    Turning on end editing for a note with no end time yet seeds the end at
    one hour after the start and persists it, so the popup immediately has
    a value to adjust. Toggling off simply returns focus to the start.
    Parameters: self - notes controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    if self._event_editing_end:
        self._event_editing_end = False
        self._event_field = 0
        print(None)
        return
    entry = self._entry_at_unified_index(self.cursor)
    if self._event_value is None or entry is None:
        print(None)
        return
    if self._event_end_value is None:
        self._event_end_value = (self._event_value + _facade().timedelta(hours=1)).replace(
            second=0, microsecond=0
        )
        self._active_store_for_cursor().update_event_end_at(
            self._store_index(self.cursor), self._event_end_value
        )
        self._reload_active_selection(entry.id)
    self._event_editing_end = True
    self._event_field = 0
    self.logger.info(
        "notes_mode.py:event_edit_end",
        note_id=entry.id,
        event_end=self._event_end_value.isoformat(),
    )
    print(None)


def _impl_NotesSchedulingMixin__adjust_event_date(self, amount: int):
    """Increment the active (start or end) event date/time field.

    Writes each change straight to the store: the start via
    :meth:`NotesStore.update_event_date_at`, the end via
    :meth:`NotesStore.update_event_end_at`, so the row and the pinned
    timeline reflect the edit on the next render.
    Parameters: self - notes controller; amount - signed field steps.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} amount={amount}")
    entry = self._entry_at_unified_index(self.cursor)
    if entry is None:
        print(None)
        return
    field = self._event_fields[self._event_field]
    store = self._active_store_for_cursor()
    store_index = self._store_index(self.cursor)
    if self._event_editing_end:
        if self._event_end_value is None:
            print(None)
            return
        value = self._adjust_datetime(self._event_end_value, field, amount)
        store.update_event_end_at(store_index, value)
        self._reload_active_selection(entry.id)
        self._event_end_value = value
        print(None)
        return
    if self._event_value is None:
        print(None)
        return
    value = self._adjust_datetime(self._event_value, field, amount)
    store.update_event_date_at(store_index, value)
    self._reload_active_selection(entry.id)
    self._event_value = value
    print(None)


def _impl_NotesSchedulingMixin__shift_calendar_month(self, delta: int):
    """Move the shown calendar month by ``delta``, rolling over the year.
    Parameters: self - notes controller; delta - month step.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} delta={delta}")
    month = self._calendar_month + delta
    if month < 1:
        month = 12
        self._calendar_year -= 1
    elif month > 12:
        month = 1
        self._calendar_year += 1
    self._calendar_month = month
    print(None)


def _impl_NotesSchedulingMixin__calendar_month_occurrences(self):
    """Return the recurring instances falling inside the shown month.

    Returns:
        The instances inside the shown month, earliest first.
    """
    return _facade()._month_occurrences(
        self.store, self._calendar_year, self._calendar_month
    )


def _impl_NotesSchedulingMixin__recurring_week_bounds(self):
    """Return the shown week's local [Monday 00:00, Sunday 23:59:59] span."""
    return _facade()._week_bounds(self._recurring_week_offset)


def _impl_NotesSchedulingMixin__scheduled_count(self):
    """Return how many scheduled rows are currently shown."""
    return len(self.scheduled_entries)


def _impl_NotesSchedulingMixin_run_due_schedules(self, now: datetime | None=None):
    """Clear expired schedules and launch every fully configured one.

    This is called from the scheduler worker, never from the grabbed evdev
    loop.  Due instants are derived from persisted wall-clock timestamps,
    so an expiry missed while the computer was off is launched on startup.
    Chained children live in ``blocked_notes`` and have no start instant,
    therefore their relative timer remains frozen until release.

    Parameters: self - controller; now - optional UTC instant for deterministic tests.
    Returns: number of launched or continued schedules.
    """
    print(f"self={object.__repr__(self)} now={now}")
    current = now or _facade().datetime.now(_facade().timezone.utc)
    # Done notes armed with Shift+R resume their own window instead of
    # launching anything, so they run even when no in-progress store exists.
    continued = self._run_due_continues(current)
    if self.in_progress_store is None:
        print(continued)
        return continued
    # The Scheduled tab is the primary home of counting-down notes; todo
    # notes still carrying a schedule (written before the tab existed or
    # added by compose) are scanned too so nothing is left behind.
    source_stores = [
        store for store in (self.scheduled_store, self.store) if store is not None
    ]
    due_pairs = [
        (source, entry)
        for source in source_stores
        for entry in source.read_entries_sorted()
        if (due := entry.schedule_due_at()) is not None and due <= current
    ]
    if not due_pairs:
        print(continued)
        return continued
    launched = continued
    refreshed_view = False
    for source, entry in due_pairs:
        # OpenRouter owns a fixed model server-side, so legacy OA notes do
        # not need a separately persisted model id to be schedulable.
        model_id = entry.agent_model or (
            "stealth/ox-alpha" if entry.agent_harness == "oa" else None
        )
        launchable = bool(entry.agent_harness and model_id)
        entries = source.read_entries_sorted()
        index = next((i for i, value in enumerate(entries) if value.id == entry.id), None)
        if index is None:
            continue
        due = entry.schedule_due_at()
        if launchable:
            moved = source.move_at_to(
                index, "in_progress_notes", clear_schedule=True
            )
            if moved is None:
                continue
            model_flag = self._agent_model_flag_for(moved.agent_harness, moved.agent_model)
            effort_flag = self._agent_effort_flag_for(moved.agent_harness, moved.agent_effort, moved.agent_model)
            self._launch_agent_now(
                moved.agent_harness,
                model_flag,
                effort_flag,
                moved.text,
                self._resolve_agent_path_for_note(moved),
                extra_env={
                    _facade().KBW_IN_PROGRESS_NOTE_ID_ENV: moved.id,
                    _facade().KBW_NOTES_FILE_ENV: str(self.in_progress_store.path),
                },
                entry=moved,
            )
            self.log_entry(
                "notes_mode.py:scheduled_launch",
                note_id=moved.id,
                due=due.isoformat() if due else None,
                harness=moved.agent_harness,
                model=moved.agent_model,
            )
            launched += 1
        else:
            # An unlaunchable due note loses its consumed timer; if it sat
            # on the Scheduled tab it returns to the todo list, since a
            # note without a schedule has no business staying there.
            if source is self.scheduled_store:
                cleared = source.move_at_to(index, "current_notes", clear_schedule=True)
            else:
                cleared = source.clear_schedule_at(index)
            if cleared is None:
                continue
            self.log_entry(
                "notes_mode.py:scheduled_cleared",
                note_id=cleared.id,
                due=due.isoformat() if due else None,
            )
        if self.active and self.mode == "view":
            self._reload_active_lists()
            refreshed_view = True
    if refreshed_view:
        self.overlay.update(self._render_view())
    self._refresh_live_browse_ticks()
    print(launched)
    return launched


def _impl_NotesSchedulingMixin_set_reset_schedule_provider(self, provider):
    """Register the agentic-cli-status reset-schedule reader.

    When a provider is registered the browse list offers ``R`` to arm the
    selected note so it fires the minute after its coding agent's rate-limit
    next resets. When it stays ``None`` (the taskbar service is not
    installed) the affordance is hidden and ``R`` does nothing.
    """
    self._reset_schedule = provider


