"""Scheduling, event editing, and recurrence behavior for the notes overlay.

Split out of ``notes_mode.py`` to keep the controller focused on browse and
compose flow. :class:`NotesSchedulingMixin` owns four related groups of
methods that the controller mixes in:

* **Event timeline** - axis math, payload refresh, and window cycling for the
  timeline strip drawn beside scheduled notes.
* **Event editing** - creating, removing, and adjusting an event's date/end,
  plus the calendar month/recurring week cursors.
* **Recurrence** - weekday and frequency toggles, the recurrence rule writer,
  and the recurrence-window prompt with its own overlay color.
* **Schedules** - reset/continue schedule toggles, the due-schedule runners
  invoked by the tick loop, and schedule collection syncing.

Every method here is called through ``self`` on ``NotesModeController`` and
relies on controller state (``self._notes``, ``self._store``, ``self._overlay``);
the mixin is not usable standalone.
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

from .notes_mode_scheduling_calendar import _impl_NotesSchedulingMixin__adjust_event_date, _impl_NotesSchedulingMixin__calendar_month_occurrences, _impl_NotesSchedulingMixin__recurring_week_bounds, _impl_NotesSchedulingMixin__scheduled_count, _impl_NotesSchedulingMixin__shift_calendar_month, _impl_NotesSchedulingMixin__toggle_event_end_editing, _impl_NotesSchedulingMixin_run_due_schedules, _impl_NotesSchedulingMixin_set_reset_schedule_provider
from .notes_mode_scheduling_recurrence import _impl_NotesSchedulingMixin__adjust_recurrence_window, _impl_NotesSchedulingMixin__clear_event_recurrence, _impl_NotesSchedulingMixin__close_recurrence_window, _impl_NotesSchedulingMixin__open_recurrence_window_prompt, _impl_NotesSchedulingMixin__recurrence_window_body, _impl_NotesSchedulingMixin__reset_event_editor_state, _impl_NotesSchedulingMixin__save_recurrence_window, _impl_NotesSchedulingMixin__selected_recurrence_weekdays, _impl_NotesSchedulingMixin__show_recurrence_window_popup, _impl_NotesSchedulingMixin__toggle_event_frequency, _impl_NotesSchedulingMixin__toggle_event_weekday, _impl_NotesSchedulingMixin__write_event_recurrence, _impl_NotesSchedulingMixin__write_event_recurrence_rule
from .notes_mode_scheduling_schedule import _impl_NotesSchedulingMixin__adjust_schedule, _impl_NotesSchedulingMixin__remove_event, _impl_NotesSchedulingMixin__remove_schedule, _impl_NotesSchedulingMixin__run_due_continues, _impl_NotesSchedulingMixin__toggle_continue_schedule, _impl_NotesSchedulingMixin__toggle_reset_schedule, _impl_NotesSchedulingMixin__warn_reset_schedule, _impl_NotesSchedulingMixin_reset_scheduling_available
from .notes_mode_scheduling_timeline import _impl_NotesSchedulingMixin__cycle_timeline_window, _impl_NotesSchedulingMixin__refresh_event_timeline, _impl_NotesSchedulingMixin__sync_schedule_collection, _impl_NotesSchedulingMixin__timeline_axis_hours



class NotesSchedulingMixin:
    """Event timeline, event editing, recurrence, and schedule runners."""
    def _timeline_axis_hours(self, when: datetime, now: datetime, duration: float):
        return _impl_NotesSchedulingMixin__timeline_axis_hours(self, when, now, duration)
    def _refresh_event_timeline(self):
        return _impl_NotesSchedulingMixin__refresh_event_timeline(self)
    def _cycle_timeline_window(self, direction: str):
        return _impl_NotesSchedulingMixin__cycle_timeline_window(self, direction)
    def _sync_schedule_collection(self, note_id: str):
        return _impl_NotesSchedulingMixin__sync_schedule_collection(self, note_id)
    def _remove_event(self):
        return _impl_NotesSchedulingMixin__remove_event(self)
    def _selected_recurrence_weekdays(self):
        return _impl_NotesSchedulingMixin__selected_recurrence_weekdays(self)
    def _write_event_recurrence(self, weekdays: list[int]):
        return _impl_NotesSchedulingMixin__write_event_recurrence(self, weekdays)
    def _toggle_event_weekday(self, weekday: int):
        return _impl_NotesSchedulingMixin__toggle_event_weekday(self, weekday)
    def _clear_event_recurrence(self):
        return _impl_NotesSchedulingMixin__clear_event_recurrence(self)
    def _write_event_recurrence_rule(self, rule: str | None):
        return _impl_NotesSchedulingMixin__write_event_recurrence_rule(self, rule)
    def _toggle_event_frequency(self, kind: str):
        return _impl_NotesSchedulingMixin__toggle_event_frequency(self, kind)
    def _reset_event_editor_state(self):
        return _impl_NotesSchedulingMixin__reset_event_editor_state(self)
    def _open_recurrence_window_prompt(self, entry: NoteEntry):
        return _impl_NotesSchedulingMixin__open_recurrence_window_prompt(self, entry)
    def _recurrence_window_body(self):
        return _impl_NotesSchedulingMixin__recurrence_window_body(self)
    def _show_recurrence_window_popup(self):
        return _impl_NotesSchedulingMixin__show_recurrence_window_popup(self)
    def _adjust_recurrence_window(self, amount: int):
        return _impl_NotesSchedulingMixin__adjust_recurrence_window(self, amount)
    def _save_recurrence_window(self):
        return _impl_NotesSchedulingMixin__save_recurrence_window(self)
    def _close_recurrence_window(self):
        return _impl_NotesSchedulingMixin__close_recurrence_window(self)
    def _remove_schedule(self):
        return _impl_NotesSchedulingMixin__remove_schedule(self)
    @property
    def reset_scheduling_available(self):
        return _impl_NotesSchedulingMixin_reset_scheduling_available(self)
    def _toggle_reset_schedule(self):
        return _impl_NotesSchedulingMixin__toggle_reset_schedule(self)
    def _toggle_continue_schedule(self):
        return _impl_NotesSchedulingMixin__toggle_continue_schedule(self)
    def _run_due_continues(self, now: datetime):
        return _impl_NotesSchedulingMixin__run_due_continues(self, now)
    def _warn_reset_schedule(self, message: str):
        return _impl_NotesSchedulingMixin__warn_reset_schedule(self, message)
    def _adjust_schedule(self, amount: int):
        return _impl_NotesSchedulingMixin__adjust_schedule(self, amount)
    def _toggle_event_end_editing(self):
        return _impl_NotesSchedulingMixin__toggle_event_end_editing(self)
    def _adjust_event_date(self, amount: int):
        return _impl_NotesSchedulingMixin__adjust_event_date(self, amount)
    def _shift_calendar_month(self, delta: int):
        return _impl_NotesSchedulingMixin__shift_calendar_month(self, delta)
    def _calendar_month_occurrences(self):
        return _impl_NotesSchedulingMixin__calendar_month_occurrences(self)
    def _recurring_week_bounds(self):
        return _impl_NotesSchedulingMixin__recurring_week_bounds(self)
    def _scheduled_count(self):
        return _impl_NotesSchedulingMixin__scheduled_count(self)
    def run_due_schedules(self, now: datetime | None=None):
        return _impl_NotesSchedulingMixin_run_due_schedules(self, now)
    def set_reset_schedule_provider(self, provider):
        return _impl_NotesSchedulingMixin_set_reset_schedule_provider(self, provider)
