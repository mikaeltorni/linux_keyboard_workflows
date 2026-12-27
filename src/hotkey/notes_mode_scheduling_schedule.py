"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_scheduling.py (SRP split): schedule.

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


def _impl_NotesSchedulingMixin__remove_event(self):
    """Remove the selected event date and its notify-before offset.

    Event dates and notify-before durations form one metadata feature. A
    direct ``Ctrl+E`` removal therefore clears both fields, matching the
    compose editor's event toggle and preventing an orphaned notification
    offset from remaining on an undated note.

    Returns:
        A route decision that keeps the browse list open.
    """
    if not self.notes:
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None or target.event_date_datetime() is None:
        self.logger.info("notes_mode.py:remove_event_noop")
        return False, None, None
    source = self._active_store_for_cursor()
    store_index = self._store_index(index)
    source.update_event_date_at(store_index, None)
    if target.notify_before_duration() is not None:
        source.update_notify_before_at(store_index, None)
    self._reload_active_selection(target.id)
    self.logger.info("notes_mode.py:remove_event", note_id=target.id)
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesSchedulingMixin__remove_schedule(self):
    """Remove the selected note's relative schedule straight from the list.

    Mirrors the compose-editor ``Ctrl+Y`` toggling behaviour: a configured
    schedule is cleared immediately, the row stops showing ``Sch:`` and the
    schedule countdown is cancelled. The list re-renders but the cursor
    stays on the same list row it was on before the removal; the note may
    move out of the Scheduled tab, and the selection follows the row, not
    the note.
    """
    if not self.notes:
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        return False, None, None
    if target.schedule_duration_value() is not None:
        self._active_store_for_cursor().update_schedule_at(
            self._store_index(index), None
        )
        self._sync_schedule_collection(target.id)
        self._reload_preserving_selection()
        self.logger.info("notes_mode.py:remove_schedule", note_id=target.id)
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesSchedulingMixin_reset_scheduling_available(self):
    """Return whether the ``R`` reset-scheduling affordance is offered.

    Only true once a reset-schedule provider is wired (the agentic-cli-status
    taskbar service is installed); otherwise ``R`` is hidden from the hint
    and does nothing.
    """
    return self._reset_schedule is not None


def _impl_NotesSchedulingMixin__toggle_reset_schedule(self):
    """Arm or disarm the selected note to fire when its CLI next resets.

    Pressing ``R`` on an unscheduled note reads the next rate-limit reset for
    that note's coding agent from the agentic-cli-status snapshot and arms a
    relative schedule so the note fires the minute after the reset — when the
    allowance has actually rolled over. Codex notes use the CX selected on
    the note or its project. With no CX selected, the account that has the
    most usable 5-hour room is used (a full 5-hour window counts as 20% of
    the weekly budget). A fleet that has fully reset stays on CX1. The
    schedule waits on the window that is actually exhausted (weekly before
    an earlier empty 5-hour rollover). Pressing
    ``R`` again on an already scheduled note removes the schedule, mirroring
    the ``Ctrl+Y`` toggle, so the same key both arms and disarms (including
    from the Scheduled tab).

    Arming requires a selected model so the background scheduler can launch
    the note when it comes due; without one (or when no reset instant is
    published for the note's CLI) a red centered warning is shown instead of
    arming, matching the Shift+Delete confirmation styling. In-progress
    rows keep any resulting schedule metadata in the running-task
    collection rather than moving into the Scheduled tab.
    Parameters: self - notes controller.
    Returns: route decision for the selected note.
    """
    print(f"self={object.__repr__(self)}")
    if self._reset_schedule is None or not self.notes:
        print((False, None, None))
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        print((False, None, None))
        return False, None, None
    # Toggle off: an already scheduled note is disarmed by clearing it,
    # matching Ctrl+Y and "pressing R again while in the scheduled menu".
    if target.schedule_duration_value() is not None:
        result = self._remove_schedule()
        print(result)
        return result
    # OpenRouter pins its model server-side, so an oa note is launchable with
    # no explicitly persisted model id — mirror run_due_schedules' rule.
    model_id = target.agent_model or (
        "stealth/ox-alpha" if target.agent_harness == "oa" else None
    )
    if not (target.agent_harness and model_id):
        result = self._warn_reset_schedule(
            "⚠ select a model first (u) to schedule for the next reset"
        )
        print(result)
        return result
    now = _facade().datetime.now(_facade().timezone.utc)
    codex_instance = (
        self._effective_codex_instance(target)
        if target.agent_harness == "ca"
        else None
    )
    reset_at = self._reset_schedule.next_reset_for(
        target.agent_harness, now, codex_instance=codex_instance
    )
    if reset_at is None:
        cli = (
            self._reset_schedule.cli_for_harness(target.agent_harness)
            or target.agent_harness
        )
        result = self._warn_reset_schedule(
            f"⚠ no rate-limit reset time available for {cli}"
        )
        print(result)
        return result
    # Fire the whole minute after the reset instant so the limit has truly
    # rolled over before the note launches ("fired off the next minute").
    fire_at = reset_at.replace(second=0, microsecond=0) + _facade().timedelta(minutes=1)
    duration = fire_at - now
    if duration <= _facade().timedelta(0):
        duration = _facade().timedelta(minutes=1)
    source = self._active_store_for_cursor()
    source.update_schedule_at(self._store_index(index), duration)
    self._sync_schedule_collection(target.id)
    self._reload_active_selection(target.id)
    self.logger.info(
        "notes_mode.py:reset_schedule_armed",
        note_id=target.id,
        harness=target.agent_harness,
        codex_instance=codex_instance,
        reset_at=reset_at.isoformat(),
        fire_at=fire_at.isoformat(),
    )
    self.overlay.update(self._render_view())
    print((False, None, None))
    return False, None, None


def _impl_NotesSchedulingMixin__toggle_continue_schedule(self):
    """Arm or disarm a Done note to resume its own agent at the next reset.

    Shift+R on a Done note whose agent window still exists arms a relative
    schedule exactly like plain ``R`` does for todo notes, but a schedule
    living on a *done* note means "continue", not "launch": when it comes
    due :meth:`_run_due_continues` types ``continue`` into that note's own
    tmux session, so only that window is affected and the original
    conversation (worktree, context, plan) carries on. Pressing Shift+R
    again disarms it. Refusals (no linked window, no known reset instant)
    are shown as the same red centered warning plain ``R`` uses.
    Parameters: self - notes controller.
    Returns: route decision for the selected note.
    """
    print(f"self={object.__repr__(self)}")
    aux_store = self._aux_store()
    if self.list_kind != "done" or aux_store is None or not self.entries:
        print((False, None, None))
        return False, None, None
    index = min(self.cursor, len(self.entries) - 1)
    target = self.entries[index]
    # Toggle off: an already armed done note is disarmed by clearing it.
    if target.schedule_duration_value() is not None:
        aux_store.clear_schedule_at(index)
        self.log_entry(
            "notes_mode.py:continue_schedule_disarmed", note_id=target.id
        )
        self._refresh_after_mutation(is_history=True)
        print((False, None, None))
        return False, None, None
    if not self._note_registry_link(target.id):
        result = self._warn_reset_schedule(
            "⚠ no agent window is linked to this note"
        )
        print(result)
        return result
    if self._reset_schedule is None or not target.agent_harness:
        result = self._warn_reset_schedule(
            "⚠ no rate-limit reset time available for this note"
        )
        print(result)
        return result
    now = _facade().datetime.now(_facade().timezone.utc)
    codex_instance = (
        self._effective_codex_instance(target)
        if target.agent_harness == "ca"
        else None
    )
    reset_at = self._reset_schedule.next_reset_for(
        target.agent_harness, now, codex_instance=codex_instance
    )
    if reset_at is None:
        cli = (
            self._reset_schedule.cli_for_harness(target.agent_harness)
            or target.agent_harness
        )
        result = self._warn_reset_schedule(
            f"⚠ no rate-limit reset time available for {cli}"
        )
        print(result)
        return result
    # Fire the whole minute after the reset instant, mirroring plain R.
    fire_at = reset_at.replace(second=0, microsecond=0) + _facade().timedelta(minutes=1)
    duration = fire_at - now
    if duration <= _facade().timedelta(0):
        duration = _facade().timedelta(minutes=1)
    aux_store.update_schedule_at(index, duration)
    self.logger.info(
        "notes_mode.py:continue_schedule_armed",
        note_id=target.id,
        harness=target.agent_harness,
        reset_at=reset_at.isoformat(),
        fire_at=fire_at.isoformat(),
    )
    self._refresh_after_mutation(is_history=True)
    print((False, None, None))
    return False, None, None


def _impl_NotesSchedulingMixin__run_due_continues(self, now: datetime):
    """Type ``continue`` into every armed Done note whose reset has passed.

    A schedule on a Done note is a continue-resume request (see
    :meth:`_toggle_continue_schedule`), so this never launches an agent: it
    resolves the note's own tmux session from the Agent Command Center
    session registry and sends the keystrokes there, leaving every other
    window untouched. The schedule is consumed before delivery so a dead or
    unreachable window cannot re-fire on every scheduler tick.

    Parameters: self - notes controller. now - UTC scheduler instant.
    Returns: number of successful continuations.
    """
    print(f"self={object.__repr__(self)} now={now}")
    store = self.done_store
    if store is None:
        print(0)
        return 0
    fired = 0
    consumed = 0
    for entry in list(store.read_entries_sorted()):
        due = entry.schedule_due_at()
        if due is None or due > now:
            continue
        entries = store.read_entries_sorted()
        index = next(
            (i for i, value in enumerate(entries) if value.id == entry.id), None
        )
        if index is None:
            continue
        store.clear_schedule_at(index)
        consumed += 1
        session: str | None = None
        try:
            session = self._continue_agent(
                entry.id, harness=entry.agent_harness, logger=self.logger
            )
        except OSError as error:  # tmux/binary trouble, never fatal here
            self.logger.error(
                "notes_mode.py:continue_resume_failed",
                note_id=entry.id,
                error=str(error),
            )
        self.log_entry(
            "notes_mode.py:continue_resume",
            note_id=entry.id,
            harness=entry.agent_harness,
            due=due.isoformat(),
            session=session,
        )
        if session is not None:
            fired += 1
    if consumed and self.active and self.mode == "view" and self.list_kind == "done":
        self._refresh_after_mutation(is_history=True)
    print(fired)
    return fired


def _impl_NotesSchedulingMixin__warn_reset_schedule(self, message: str):
    """Show a red centered warning that ``R`` could not arm the note.

    The warning is transient: it uses the shared danger-confirmation popup
    when one is wired (identical dark-red styling to Shift+Delete) and is
    dismissed by the next key press. Without a dedicated popup overlay the
    message falls back to a footer line on the notes list.
    """
    self._pending_reset_warning = message
    self.logger.info("notes_mode.py:reset_schedule_warn", message=message)
    if self.confirm_overlay is not None:
        self._show_confirmation_popup(message)
    else:
        self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesSchedulingMixin__adjust_schedule(self, amount: int):
    """Increment the selected schedule field, writing immediately."""
    entry = self._entry_at_unified_index(self.cursor)
    if self._schedule_value is None or entry is None:
        return
    field = self._schedule_fields[self._schedule_field]
    value = self._adjust_duration(self._schedule_value, field, amount)
    self._active_store_for_cursor().update_schedule_at(
        self._store_index(self.cursor), value
    )
    target_id = entry.id
    self._sync_schedule_collection(target_id)
    self._reload_active_selection(target_id)
    self._schedule_value = value


