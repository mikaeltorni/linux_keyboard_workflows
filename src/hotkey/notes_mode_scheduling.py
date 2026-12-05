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


class NotesSchedulingMixin:
    """Event timeline, event editing, recurrence, and schedule runners."""

    def _timeline_axis_hours(
        self, when: datetime, now: datetime, duration: float
    ) -> float:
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

    def _refresh_event_timeline(self) -> None:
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
        now = datetime.now().astimezone()
        duration_hours = max(int(self._timeline_hours), 1)
        within = timedelta(hours=duration_hours)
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
        spans: list[tuple[datetime, datetime | None, str]] = [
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
        items: list[TimelineItem] = []
        for start, end, text in spans:
            start_local = start.astimezone()
            end_local = end.astimezone() if end is not None else None
            items.append(
                TimelineItem(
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
                TimelineItem(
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
        self._event_timeline_text = timeline_payload(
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

    def _cycle_timeline_window(self, direction: str) -> RouteDecision:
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
            direction = TIMELINE_DEFAULT_DIRECTION
        if self._timeline_direction != direction:
            self._timeline_direction = direction
            self._timeline_hours = TIMELINE_WINDOW_STEP_HOURS
        else:
            self._timeline_hours = min(
                self._timeline_hours + TIMELINE_WINDOW_STEP_HOURS,
                TIMELINE_WINDOW_MAX_HOURS,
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

    def _sync_schedule_collection(self, note_id: str) -> None:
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

    def _remove_event(self) -> RouteDecision:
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

    def _selected_recurrence_weekdays(self) -> list[int]:
        """Return the selected note's repeat weekdays as ``weekday()`` indexes."""
        entry = self._entry_at_unified_index(self.cursor)
        if entry is None:
            return []
        return list(entry.recurrence_weekdays())

    def _write_event_recurrence(self, weekdays: list[int]) -> None:
        """Persist ``weekdays`` as the selected note's weekly recurrence rule.

        Args:
            weekdays: ``datetime.weekday()`` indexes to repeat on. An empty list
                clears the rule, so the note becomes a one-off event again.
        """
        rule = (
            f"weekly:{','.join(RECURRENCE_WEEKDAY_CODES[d] for d in sorted(weekdays))}"
            if weekdays
            else None
        )
        self._write_event_recurrence_rule(rule)

    def _toggle_event_weekday(self, weekday: int) -> None:
        """Add or remove one weekday from the selected note's repeat rule.

        Args:
            weekday: ``datetime.weekday()`` index (0 = Monday … 6 = Sunday).
        """
        weekdays = self._selected_recurrence_weekdays()
        if weekday in weekdays:
            weekdays.remove(weekday)
        else:
            weekdays.append(weekday)
        self._write_event_recurrence(weekdays)

    def _clear_event_recurrence(self) -> None:
        """Drop the selected note's repeat rule, leaving a single-shot event."""
        self._write_event_recurrence([])

    def _write_event_recurrence_rule(self, rule: str | None) -> None:
        """Persist ``rule`` verbatim as the selected note's recurrence.

        Shared low-level writer behind every frequency (weekly, monthly and
        yearly) so the bounds popup, logging and reload behave identically no
        matter which key created the rule.

        Args:
            rule: A stored recurrence string such as ``"monthly:10"``, or
                ``None`` to clear the rule.
        """
        if not self.notes:
            return
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            return
        source = self._active_store_for_cursor()
        had_rule = bool(target.recurrence)
        source.update_recurrence_at(self._store_index(index), rule)
        self._reload_active_selection(target.id)
        # A brand-new rule triggers the optional-bounds popup when this editor
        # visit ends; clearing the rule cancels that offer again.
        if rule is None:
            self._recurrence_window_pending = False
        elif not had_rule:
            self._recurrence_window_pending = True
        self.logger.info(
            "notes_mode.py:event_recurrence_set", note_id=target.id, rule=rule
        )

    def _toggle_event_frequency(self, kind: str) -> None:
        """Toggle a monthly or yearly repeat derived from the event's own date.

        ``m`` repeats the event on its day of the month and ``y`` on its month
        and day, so neither key needs extra input. Pressing the same key while
        that exact rule is already stored clears it, and any other stored rule
        (weekly or the other frequency) is replaced: one event carries one
        frequency.

        Args:
            kind: ``"monthly"`` or ``"yearly"``.
        """
        entry = self._entry_at_unified_index(self.cursor)
        if entry is None:
            return
        moment = entry.event_date_datetime()
        if moment is None:
            self.logger.info(
                "notes_mode.py:event_frequency_skipped", kind=kind, reason="no_date"
            )
            return
        local = moment.astimezone()
        rule = (
            f"monthly:{local.day}"
            if kind == "monthly"
            else f"yearly:{local.month:02d}-{local.day:02d}"
        )
        self._write_event_recurrence_rule(None if entry.recurrence == rule else rule)

    def _reset_event_editor_state(self) -> None:
        """Forget the event popup's draft values and field cursor."""
        self._event_value = None
        self._event_end_value = None
        self._event_editing_end = False
        self._event_field = 0
        self._inline_edit_help_visible = False

    def _open_recurrence_window_prompt(self, entry: NoteEntry) -> RouteDecision:
        """Ask, in the centred popup, for a rule's optional day bounds.

        Both bounds are optional and independent: the popup opens with whatever
        the note already stores (usually nothing), Tab switches between the
        "from" and "until" day, ↑/↓ adjust the focused date part, Delete clears
        a bound back to open, Enter saves and Esc skips the whole question.

        Args:
            entry: The recurring note whose window is being edited. Its event
                date seeds an empty bound so ↑/↓ always have a day to move.

        Returns:
            The standard route decision (event swallowed, nothing typed).
        """
        self.log_entry("notes_mode.py_open_recurrence_window_prompt")
        moment = entry.event_date_datetime()
        self._recurrence_window = {
            "note_id": entry.id,
            "start": entry.recurrence_start_date(),
            "end": entry.recurrence_end_date(),
            "seed": (
                moment.date()
                if moment is not None
                else datetime.now().astimezone().date()
            ),
            "editing_end": False,
            "field": 0,
            "error": None,
        }
        self.mode = "recurrence_window"
        self.overlay.update(self._render_view())
        self._show_recurrence_window_popup()
        self.logger.info(
            "notes_mode.py:recurrence_window_prompt_opened",
            note_id=entry.id,
            rule=entry.recurrence,
        )
        return False, None, None

    def _recurrence_window_body(self) -> str:
        """Format the recurrence-window popup text for the current draft."""
        draft = self._recurrence_window or {}
        entry = self._entry_at_unified_index(self.cursor)
        text = entry.text if entry is not None else ""
        preview = text if len(text) <= 40 else text[:37] + "…"
        rule = recurrence_label(entry.recurrence) if entry is not None else ""
        parts = []
        for key, label in (("start", "from"), ("end", "until")):
            value = draft.get(key)
            focused = draft.get("editing_end", False) is (key == "end")
            if value is None:
                shown = "—"
            else:
                pieces = [f"{value:%d}", f"{value:%m}", f"{value:%Y}"]
                if focused:
                    index = int(draft.get("field", 0))
                    pieces[index] = f"[{pieces[index]}]"
                shown = ".".join(pieces)
            marker = "▸" if focused else " "
            parts.append(f"{marker}{label} {shown}")
        header = f"🔁 repeat window — «{preview}»"
        if rule:
            header = f"{header} {rule}"
        lines = [header, "   ".join(parts)]
        if draft.get("error"):
            lines.append(f"⚠ {draft['error']}")
        lines.append(
            _join_hint_segments(
                "↑↓-adjust",
                "←→-day/month/year",
                "tab-from/until",
                "del-clear",
                "enter-save",
                "esc-skip",
            )
        )
        return "\n".join(lines)

    def _show_recurrence_window_popup(self) -> None:
        """Render the current recurrence-window draft in the centred popup."""
        if self.confirm_overlay is None or self._recurrence_window is None:
            return
        self._show_confirmation_popup(
            self._recurrence_window_body(), color=RECURRENCE_WINDOW_OVERLAY_COLOR
        )

    def _adjust_recurrence_window(self, amount: int) -> None:
        """Move the focused bound's day, month, or year by ``amount``.

        An empty bound is seeded from the event's own day first, so the first
        ↑ press turns "open" into a concrete date the user can then tune.

        Args:
            amount: ``+1`` or ``-1``; applied to the focused date part.
        """
        draft = self._recurrence_window
        if draft is None:
            return
        key = "end" if draft.get("editing_end") else "start"
        current = draft.get(key)
        if current is None:
            draft[key] = draft["seed"]
            draft["error"] = None
            return
        field = self._recurrence_window_fields[int(draft.get("field", 0))]
        # Reuse the deadline editor's wrap/clamp rules so a bound's day, month,
        # and year behave exactly like every other date field in this UI.
        moment = datetime(current.year, current.month, current.day)
        draft[key] = self._adjust_datetime(moment, field, amount).date()
        draft["error"] = None

    def _save_recurrence_window(self) -> RouteDecision:
        """Persist the drafted bounds on the selected note and close the popup.

        Returns:
            The standard route decision. An inverted range (start after end) is
            rejected by the store; the popup then stays up with the warning so
            the user can fix it instead of silently losing the answer.
        """
        draft = self._recurrence_window
        if draft is None:
            return self._close_recurrence_window()
        entry = self._entry_at_unified_index(self.cursor)
        if entry is None:
            return self._close_recurrence_window()
        start = draft.get("start")
        end = draft.get("end")
        try:
            self._active_store_for_cursor().update_recurrence_window_at(
                self._store_index(self.cursor), start, end
            )
        except ValueError as error:
            draft["error"] = str(error)
            self.logger.warn(
                "notes_mode.py:recurrence_window_rejected",
                note_id=entry.id,
                error=str(error),
            )
            self._show_recurrence_window_popup()
            return False, None, None
        self._reload_active_selection(entry.id)
        self.logger.info(
            "notes_mode.py:recurrence_window_saved",
            note_id=entry.id,
            start=start.isoformat() if start else None,
            end=end.isoformat() if end else None,
        )
        return self._close_recurrence_window()

    def _close_recurrence_window(self) -> RouteDecision:
        """Dismiss the recurrence-window popup and return to the browse list.

        Returns:
            The standard route decision (event swallowed, nothing typed).
        """
        self._recurrence_window = None
        self._recurrence_window_pending = False
        self.mode = "view"
        self._hide_confirm_popup()
        self.overlay.update(self._render_view())
        return False, None, None




    def _remove_schedule(self) -> RouteDecision:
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

    @property
    def reset_scheduling_available(self) -> bool:
        """Return whether the ``R`` reset-scheduling affordance is offered.

        Only true once a reset-schedule provider is wired (the agentic-cli-status
        taskbar service is installed); otherwise ``R`` is hidden from the hint
        and does nothing.
        """
        return self._reset_schedule is not None

    def _toggle_reset_schedule(self) -> RouteDecision:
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
        """
        if self._reset_schedule is None or not self.notes:
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            return False, None, None
        # Toggle off: an already scheduled note is disarmed by clearing it,
        # matching Ctrl+Y and "pressing R again while in the scheduled menu".
        if target.schedule_duration_value() is not None:
            return self._remove_schedule()
        # OpenRouter pins its model server-side, so an oa note is launchable with
        # no explicitly persisted model id — mirror run_due_schedules' rule.
        model_id = target.agent_model or (
            "stealth/ox-alpha" if target.agent_harness == "oa" else None
        )
        if not (target.agent_harness and model_id):
            return self._warn_reset_schedule(
                "⚠ select a model first (u) to schedule for the next reset"
            )
        now = datetime.now(timezone.utc)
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
            return self._warn_reset_schedule(
                f"⚠ no rate-limit reset time available for {cli}"
            )
        # Fire the whole minute after the reset instant so the limit has truly
        # rolled over before the note launches ("fired off the next minute").
        fire_at = reset_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
        duration = fire_at - now
        if duration <= timedelta(0):
            duration = timedelta(minutes=1)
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
        return False, None, None

    def _toggle_continue_schedule(self) -> RouteDecision:
        """Arm or disarm a Done note to resume its own agent at the next reset.

        Shift+R on a Done note whose agent window still exists arms a relative
        schedule exactly like plain ``R`` does for todo notes, but a schedule
        living on a *done* note means "continue", not "launch": when it comes
        due :meth:`_run_due_continues` types ``continue`` into that note's own
        tmux session, so only that window is affected and the original
        conversation (worktree, context, plan) carries on. Pressing Shift+R
        again disarms it. Refusals (no linked window, no known reset instant)
        are shown as the same red centered warning plain ``R`` uses.
        """
        aux_store = self._aux_store()
        if self.list_kind != "done" or aux_store is None or not self.entries:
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
            return False, None, None
        if not self._note_registry_link(target.id):
            return self._warn_reset_schedule(
                "⚠ no agent window is linked to this note"
            )
        if self._reset_schedule is None or not target.agent_harness:
            return self._warn_reset_schedule(
                "⚠ no rate-limit reset time available for this note"
            )
        now = datetime.now(timezone.utc)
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
            return self._warn_reset_schedule(
                f"⚠ no rate-limit reset time available for {cli}"
            )
        # Fire the whole minute after the reset instant, mirroring plain R.
        fire_at = reset_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
        duration = fire_at - now
        if duration <= timedelta(0):
            duration = timedelta(minutes=1)
        aux_store.update_schedule_at(index, duration)
        self.logger.info(
            "notes_mode.py:continue_schedule_armed",
            note_id=target.id,
            harness=target.agent_harness,
            reset_at=reset_at.isoformat(),
            fire_at=fire_at.isoformat(),
        )
        self._refresh_after_mutation(is_history=True)
        return False, None, None

    def _run_due_continues(self, now: datetime) -> int:
        """Type ``continue`` into every armed Done note whose reset has passed.

        A schedule on a Done note is a continue-resume request (see
        :meth:`_toggle_continue_schedule`), so this never launches an agent: it
        resolves the note's own tmux session from the Agent Command Center
        session registry and sends the keystrokes there, leaving every other
        window untouched. The schedule is consumed before delivery so a dead or
        unreachable window cannot re-fire on every scheduler tick.

        Args:
            now: UTC instant the scheduler is evaluating.

        Returns:
            Number of notes whose agent window actually received ``continue``.
        """
        store = self.done_store
        if store is None:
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
        return fired

    def _warn_reset_schedule(self, message: str) -> RouteDecision:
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

    def _adjust_schedule(self, amount: int) -> None:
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

    def _toggle_event_end_editing(self) -> None:
        """Switch the event popup between its start and end time.

        Turning on end editing for a note with no end time yet seeds the end at
        one hour after the start and persists it, so the popup immediately has
        a value to adjust. Toggling off simply returns focus to the start.
        """
        if self._event_editing_end:
            self._event_editing_end = False
            self._event_field = 0
            return
        entry = self._entry_at_unified_index(self.cursor)
        if self._event_value is None or entry is None:
            return
        if self._event_end_value is None:
            self._event_end_value = (self._event_value + timedelta(hours=1)).replace(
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

    def _adjust_event_date(self, amount: int) -> None:
        """Increment the active (start or end) event date/time field.

        Writes each change straight to the store: the start via
        :meth:`NotesStore.update_event_date_at`, the end via
        :meth:`NotesStore.update_event_end_at`, so the row and the pinned
        timeline reflect the edit on the next render.
        """
        entry = self._entry_at_unified_index(self.cursor)
        if entry is None:
            return
        field = self._event_fields[self._event_field]
        store = self._active_store_for_cursor()
        store_index = self._store_index(self.cursor)
        if self._event_editing_end:
            if self._event_end_value is None:
                return
            value = self._adjust_datetime(self._event_end_value, field, amount)
            store.update_event_end_at(store_index, value)
            self._reload_active_selection(entry.id)
            self._event_end_value = value
            return
        if self._event_value is None:
            return
        value = self._adjust_datetime(self._event_value, field, amount)
        store.update_event_date_at(store_index, value)
        self._reload_active_selection(entry.id)
        self._event_value = value

    def _shift_calendar_month(self, delta: int) -> None:
        """Move the shown calendar month by ``delta``, rolling over the year."""
        month = self._calendar_month + delta
        if month < 1:
            month = 12
            self._calendar_year -= 1
        elif month > 12:
            month = 1
            self._calendar_year += 1
        self._calendar_month = month

    def _calendar_month_occurrences(self) -> list[EventOccurrence]:
        """Return the recurring instances falling inside the shown month.

        Returns:
            The instances inside the shown month, earliest first.
        """
        return _month_occurrences(
            self.store, self._calendar_year, self._calendar_month
        )





    def _recurring_week_bounds(self) -> tuple[datetime, datetime]:
        """Return the shown week's local [Monday 00:00, Sunday 23:59:59] span."""
        return _week_bounds(self._recurring_week_offset)


    def _scheduled_count(self) -> int:
        """Return how many scheduled rows are currently shown."""
        return len(self.scheduled_entries)

    def run_due_schedules(self, now: datetime | None = None) -> int:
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
        current = now or datetime.now(timezone.utc)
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
                        PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: moved.id,
                        PHRASE_AUTOMATION_NOTES_FILE_ENV: str(self.in_progress_store.path),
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

    def set_reset_schedule_provider(self, provider) -> None:
        """Register the agentic-cli-status reset-schedule reader.

        When a provider is registered the browse list offers ``R`` to arm the
        selected note so it fires the minute after its coding agent's rate-limit
        next resets. When it stays ``None`` (the taskbar service is not
        installed) the affordance is hidden and ``R`` does nothing.
        """
        self._reset_schedule = provider
