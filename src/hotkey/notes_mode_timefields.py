"""Popup date/time editing for the notes overlay.

Covers deadline/notify-before/duration adjustment, the bracketed
date/time/duration field cursors used by the centered popup, compose-time focus
recomputation, time removal, and compatibility helpers for older callers.
"""
from .. import native

from datetime import (
    datetime,
    timedelta,
)
from evdev import ecodes
from .notes_mode_constants import (
    DATE_EDITOR_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    RouteDecision,
    _join_hint_segments,
)
from ..notes.notes_store import recurrence_label


class NotesTimeFieldsMixin:
    """Adjust and clear the time fields of the selected or composed note."""

    def _open_compose_date_editor_popup(self) -> RouteDecision:
        """Open F4's popup for the focused compose date/time block.

        A fresh draft has no metadata focus yet, so F4 creates the same
        one-hour event seed as Ctrl+V and immediately puts it in the popup.
        """
        kind = self._compose_time_focus
        if kind not in {"event", "deadline", "notify_before", "schedule"}:
            if self._event_value is None:
                self._event_value = (datetime.now().astimezone() + timedelta(hours=1)).replace(
                    second=0, microsecond=0
                )
                self._event_field = 0
            kind = "event"
            self._compose_time_focus = kind
        return self._open_date_editor_popup(kind, origin="compose")

    def _open_date_editor_popup(
        self,
        kind: str,
        *,
        origin: str,
        note_id: str | None = None,
    ) -> RouteDecision:
        """Open the shared centered date/time editor.

        Args:
            kind: ``event``, ``deadline``, ``notify_before``, or ``schedule``.
            origin: ``view`` for persisted note metadata or ``compose`` for an
                unsaved draft held by the compose editor.
            note_id: Stable selected-note id when the popup edits a list row.

        Returns:
            A swallowed route decision. The popup owns the next key presses and
            uses plain arrows for field selection and adjustment.
        """
        if kind not in {"event", "deadline", "notify_before", "schedule"}:
            raise ValueError(f"unknown date editor kind: {kind}")
        if origin not in {"view", "compose"}:
            raise ValueError(f"unknown date editor origin: {origin}")
        self._date_editor_popup = {
            "kind": kind,
            "origin": origin,
            "note_id": note_id,
            "field": 0,
            "editing_end": False,
            "digits": "",
            # The natural-language prompt starts closed; ``p`` opens it.
            "prompt_active": False,
        }
        self._inline_edit_help_visible = False
        self._date_phrase_status = ""
        self._date_phrase_editor.reset("")
        self.logger.info(
            "notes_mode.py:date_editor_popup_opened",
            kind=kind,
            origin=origin,
            note_id=note_id,
        )
        self._show_date_editor_popup()
        return False, None, None

    def _show_date_editor_popup(self) -> None:
        """Render the current date/time draft in the centered popup surface."""
        popup = self._date_editor_popup
        if popup is None:
            return
        body = self._date_editor_popup_body()
        if self.confirm_overlay is not None:
            self._show_confirmation_popup(body, color=DATE_EDITOR_OVERLAY_COLOR)
            return
        # Tests and headless deployments may not build the second helper. Keep
        # the same interaction usable by temporarily centering the main overlay.
        self.overlay.set_color(DATE_EDITOR_OVERLAY_COLOR)
        self.overlay.show("", centered=True)
        self.overlay.update(body)

    def _date_editor_popup_body(self) -> str:
        """Format the popup fields and its modifier-free keyboard instructions.
        Parameters: self - notes controller.
        Returns: private date editor popup text.
        """
        print(f"self={object.__repr__(self)}")
        popup = self._date_editor_popup or {}
        kind = str(popup.get("kind", "event"))
        origin = str(popup.get("origin", "view"))
        field = int(popup.get("field", 0))
        digits = str(popup.get("digits", ""))
        title = {
            "event": "📅 event date",
            "deadline": "⏰ deadline",
            "notify_before": "🔔 notify before",
            "schedule": "⏳ schedule",
        }[kind]
        entry = self._entry_at_unified_index(self.cursor) if origin == "view" else None
        preview = entry.text if entry is not None else "draft note"
        if len(preview) > 44:
            preview = preview[:41] + "…"
        lines = [f"{title} — «{preview}»"]
        if kind == "event":
            start = self._event_value
            end = self._event_end_value
            editing_end = bool(popup.get("editing_end"))
            if start is not None:
                local = start.astimezone()
                parts = self._bracketed_time_fields(local, None if editing_end else field)
                if digits and not editing_end:
                    parts[field] = f"[{digits}]"
                lines.append(
                    f"{'  ' if editing_end else '▶ '}start {local:%a} "
                    f"{parts[0]}:{parts[1]} {parts[2]}.{parts[3]}.{parts[4]}"
                )
            if end is None:
                lines.append(f"{'▶ ' if editing_end else '  '}end —")
            else:
                local_end = end.astimezone()
                parts = self._bracketed_time_fields(local_end, field if editing_end else None)
                if digits and editing_end:
                    parts[field] = f"[{digits}]"
                lines.append(
                    f"{'▶ ' if editing_end else '  '}end {local_end:%a} "
                    f"{parts[0]}:{parts[1]} {parts[2]}.{parts[3]}.{parts[4]}"
                )
            repeat = recurrence_label(entry.recurrence if entry is not None else None)
            lines.append(f"repeat: {repeat or 'once'}")
            controls = (
                "←/→ field  ↑/↓ adjust  tab or e start/end  "
                "1-7 weekly  m/y monthly/yearly"
            )
            clear = "del clear end/event"
        elif kind == "deadline":
            value = self._deadline_value
            local = value.astimezone() if value is not None else None
            parts = self._bracketed_time_fields(local, field) if local else ("—",) * 5
            if digits:
                parts[field] = f"[{digits}]"
            lines.append(
                f"▶ {local:%a} {parts[0]}:{parts[1]} "
                f"{parts[2]}.{parts[3]}.{parts[4]}" if local else "▶ no deadline"
            )
            controls = "←/→ field  ↑/↓ adjust"
            clear = "del clear deadline"
        elif kind == "notify_before":
            value = self._notify_before_value or timedelta()
            parts = self._bracketed_duration_fields(value, field)
            if digits:
                parts[field] = f"[{digits}]"
            lines.append(f"▶ {parts[0]}:{parts[1]}:{parts[2]}")
            controls = f"←/→ field  ↑/↓ adjust ({NOTIFY_BEFORE_MINUTE_STEP}-min steps)"
            clear = "del clear notify-before"
        else:
            value = self._schedule_value or timedelta()
            parts = self._bracketed_duration_fields(value, field)
            if digits:
                parts[field] = f"[{digits}]"
            lines.append(f"▶ {parts[0]}:{parts[1]}:{parts[2]}")
            controls = "←/→ field  ↑/↓ adjust duration"
            clear = "del clear schedule"
        if popup.get("prompt_active"):
            # The typed prompt replaces the field controls: while it is open
            # every key goes to the phrase line, so advertising arrows would
            # lie.
            lines.extend(self._date_phrase_popup_lines())
            print("result=<private popup>")
            return "\n".join(lines)
        lines.extend(self._date_phrase_popup_lines())
        lines.append(
            _join_hint_segments(
                controls, clear, "p prompt", "enter save", "esc close", "F4 close"
            )
        )
        print("result=<private popup>")
        return "\n".join(lines)

    def _refresh_date_editor_popup(self) -> None:
        """Repaint the popup after a field or recurrence change."""
        if self._date_editor_popup is not None:
            self._show_date_editor_popup()

    def _date_editor_adjust(self, amount: int) -> None:
        """Adjust the popup's focused field and persist or update its draft.
        Parameters: self - notes controller; amount - signed step count.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} amount={amount}")
        popup = self._date_editor_popup
        if popup is None:
            print(None)
            return
        kind = str(popup["kind"])
        field_index = int(popup["field"])
        popup["digits"] = ""
        if kind == "event":
            field_name = self._event_fields[field_index]
            if popup.get("editing_end"):
                if self._event_end_value is None:
                    print(None)
                    return
                value = self._adjust_datetime(self._event_end_value, field_name, amount)
                self._event_end_value = value
                self._persist_date_editor_value(kind, value, end=True)
            elif self._event_value is not None:
                value = self._adjust_datetime(self._event_value, field_name, amount)
                self._event_value = value
                self._persist_date_editor_value(kind, value)
            print(None)
            return
        if kind == "deadline" and self._deadline_value is not None:
            field_name = self._deadline_fields[field_index]
            value = self._adjust_datetime(self._deadline_value, field_name, amount)
            self._deadline_value = value
            self._persist_date_editor_value(kind, value)
        elif kind == "notify_before":
            field_name = self._notify_before_fields[field_index]
            current = self._notify_before_value or timedelta()
            value = self._adjust_notify_before_duration(current, field_name, amount)
            self._notify_before_value = value
            self._persist_date_editor_value(kind, value)
        elif kind == "schedule":
            field_name = self._schedule_fields[field_index]
            current = self._schedule_value or timedelta()
            value = self._adjust_duration(current, field_name, amount)
            self._schedule_value = value
            self._persist_date_editor_value(kind, value)
        self.logger.info(
            "notes_mode.py:date_editor_adjusted",
            kind=kind,
            field=field_index,
            amount=amount,
            origin=popup.get("origin"),
        )
        print(None)

    def _date_editor_type_digit(self, digit: int) -> None:
        """Apply a typed numeric field value without requiring arrow stepping.
        Parameters: self - notes controller; digit - typed number.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} digit={digit}")
        popup = self._date_editor_popup
        if popup is None:
            print(None)
            return
        kind = str(popup["kind"])
        field_index = int(popup["field"])
        calendar = kind in {"event", "deadline"}
        end = kind == "event" and bool(popup.get("editing_end"))
        attribute = "_event_end_value" if end else f"_{kind}_value"
        current = getattr(self, attribute)
        field = getattr(self, f"_{kind}_fields")[field_index]
        month = (current.year, current.month) if calendar and current is not None else None
        popup["digits"], number = native.review_module().time_digit(
            str(popup.get("digits", "")), digit, field, calendar, month,
        )
        if number is not None:
            if calendar:
                if current is None:
                    print(None)
                    return
                value = current.replace(**{field: number})
            else:
                current = current or timedelta()
                total = current.seconds if kind == "notify_before" else int(current.total_seconds())
                value = timedelta(seconds=native.review_module().edit_duration(
                    total, field, number, 1, True,
                ))
            setattr(self, attribute, value)
            if end:
                self._persist_date_editor_value(kind, value, end=True)
            else:
                self._persist_date_editor_value(kind, value)
        self._refresh_date_editor_popup()
        print(None)

    def _persist_date_editor_value(
        self, kind: str, value: datetime | timedelta, *, end: bool = False
    ) -> None:
        """Write a popup change for a browse row; compose keeps it in draft state."""
        popup = self._date_editor_popup
        if popup is None or popup.get("origin") != "view":
            return
        entry = self._entry_at_unified_index(self.cursor)
        if entry is None:
            return
        store = self._active_store_for_cursor()
        index = self._store_index(self.cursor)
        if kind == "event":
            if end:
                store.update_event_end_at(index, value)
            else:
                store.update_event_date_at(index, value)
        elif kind == "deadline":
            store.update_deadline_at(index, value)
        elif kind == "notify_before":
            store.update_notify_before_at(index, value)
        else:
            store.update_schedule_at(index, value)
            self._sync_schedule_collection(entry.id)
        self._reload_active_selection(entry.id)

    def _close_date_editor_popup(self) -> RouteDecision:
        """Close the shared popup and restore the notes list or compose draft."""
        popup = self._date_editor_popup
        if popup is None:
            return False, None, None
        kind = str(popup.get("kind"))
        origin = str(popup.get("origin"))
        self.logger.info(
            "notes_mode.py:date_editor_popup_closed", kind=kind, origin=origin
        )
        self._date_editor_popup = None
        self._date_phrase_status = ""
        self._date_phrase_running = False
        if origin == "view":
            self.mode = "view"
        if origin == "view":
            if kind == "event":
                self._reset_event_editor_state()
            elif kind == "deadline":
                self._deadline_value = None
                self._deadline_field = 0
            elif kind == "notify_before":
                self._notify_before_value = None
                self._notify_before_field = 0
            elif kind == "schedule":
                self._schedule_value = None
                self._schedule_field = 0
        if self.confirm_overlay is not None:
            self._hide_confirm_popup()
        else:
            self.overlay.set_color(self._compose_overlay_color() if self.mode == "compose" else self._resumed_overlay_color())
            self.overlay.update(self._render_text_for_mode(self.mode))
        if kind == "event" and origin == "view" and self._recurrence_window_pending:
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None and entry.is_recurring():
                self._recurrence_window_pending = False
                self._reset_event_editor_state()
                return self._open_recurrence_window_prompt(entry)
        return False, None, None

    def _remove_time(self) -> RouteDecision:
        """Remove the selected note's time straight from the list.

        Mirrors the compose-editor ``Ctrl+T``: for an event note it clears the
        notify-before offset, otherwise it clears the deadline. The event date
        itself (V) is left untouched, matching the compose behaviour.
        """
        if not self.notes:
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            return False, None, None
        source = self._active_store_for_cursor()
        store_index = self._store_index(index)
        if target.event_date_datetime() is not None:
            if target.notify_before_duration() is not None:
                source.update_notify_before_at(store_index, None)
                self._reload_active_selection(target.id)
                self.logger.info(
                    "notes_mode.py:remove_notify_before", note_id=target.id
                )
        else:
            if target.deadline_datetime() is not None:
                source.update_deadline_at(store_index, None)
                self._reload_active_selection(target.id)
                self.logger.info("notes_mode.py:remove_deadline", note_id=target.id)
        self.overlay.update(self._render_view())
        return False, None, None

    def _toggle_inline_edit_help(self) -> RouteDecision:
        """Toggle the F4 under-note key panel for the current inline editor.

        Shared by the event, deadline (T), notify-before (T on events), and
        schedule (Y) editors so each mode gets the same non-intrusive affordance.

        Returns:
            The standard route decision (event swallowed, nothing typed).
        """
        self._inline_edit_help_visible = not self._inline_edit_help_visible
        self.logger.info(
            "notes_mode.py:inline_edit_help_toggle",
            mode=self.mode,
            visible=self._inline_edit_help_visible,
        )
        self.overlay.update(self._render_view())
        return False, None, None

    def _adjust_deadline(self, amount: int) -> None:
        """Increment the selected deadline field, clamping invalid month days."""
        entry = self._entry_at_unified_index(self.cursor)
        if self._deadline_value is None or entry is None:
            return
        field = self._deadline_fields[self._deadline_field]
        value = self._adjust_datetime(self._deadline_value, field, amount)
        self._active_store_for_cursor().update_deadline_at(
            self._store_index(self.cursor), value
        )
        target_id = entry.id
        self._reload_active_selection(target_id)
        self._deadline_value = value

    def _adjust_notify_before(self, amount: int) -> None:
        """Increment the selected notify-before field."""
        entry = self._entry_at_unified_index(self.cursor)
        if self._notify_before_value is None or entry is None:
            return
        field = self._notify_before_fields[self._notify_before_field]
        value = self._adjust_notify_before_duration(
            self._notify_before_value, field, amount
        )
        self._active_store_for_cursor().update_notify_before_at(
            self._store_index(self.cursor), value
        )
        target_id = entry.id
        self._reload_active_selection(target_id)
        self._notify_before_value = value

    @staticmethod
    def _adjust_duration(value: timedelta, field: str, amount: int) -> timedelta:
        """Adjust a duration, wrapping minutes and seconds.
        Parameters: value - current time or duration; field - selected field; amount - signed step count.
        Returns: adjusted value.
        """
        print(f"value={value} field={field} amount={amount}")
        result = timedelta(seconds=native.review_module().edit_duration(
            int(value.total_seconds()), field, amount, 1, False,
        ))
        print(result)
        return result

    @staticmethod
    def _adjust_notify_before_duration(
        value: timedelta, field: str, amount: int
    ) -> timedelta:
        """Adjust one notify-before field, stepping minutes by five at a time.
        Parameters: value - current time or duration; field - selected field; amount - signed step count.
        Returns: adjusted value.
        """
        print(f"value={value} field={field} amount={amount}")
        result = timedelta(seconds=native.review_module().edit_duration(
            int(value.total_seconds()), field, amount, NOTIFY_BEFORE_MINUTE_STEP, False,
        ))
        print(result)
        return result

    @staticmethod
    def _format_duration(value: timedelta) -> tuple[str, str, str]:
        """Return zero-padded hour, minute, and second strings for a duration.
        Parameters: value - current time or duration.
        Returns: padded duration fields.
        """
        print(f"value={value}")
        result = native.review_module().duration_labels(int(value.total_seconds()))
        print(result)
        return result

    def _bracketed_duration_fields(
        self, value: timedelta, active: int | None
    ) -> list[str]:
        """Return H:M:S parts, bracketing the active field when editing."""
        parts = self._format_duration(value)
        return [
            f"[{part}]" if index == active else part
            for index, part in enumerate(parts)
        ]

    @staticmethod
    def _adjust_datetime(value: datetime, field: str, amount: int) -> datetime:
        """Adjust one deadline field, wrapping values and clamping month days.
        Parameters: value - current time or duration; field - selected field; amount - signed step count.
        Returns: adjusted value.
        """
        print(f"value={value} field={field} amount={amount}")
        year, month, day, hour, minute = native.review_module().step_date(
            (value.year, value.month, value.day, value.hour, value.minute), field, amount,
        )
        result = value.replace(year=year, month=month, day=day, hour=hour, minute=minute)
        print(result)
        return result

    def _bracketed_time_fields(
        self, value: datetime, active: int | None
    ) -> list[str]:
        """Return the five zero-padded time parts, bracketing the active field.

        Args:
            value: The datetime whose hour/minute/day/month/year to render.
            active: Index of the field to wrap in ``[]``, or ``None`` for a
                plain (non-editing) render.

        Returns:
            ``[hour, minute, day, month, year]`` as strings, with the field at
            ``active`` wrapped in square brackets.
        """
        values = (
            f"{value.hour:02d}",
            f"{value.minute:02d}",
            f"{value.day:02d}",
            f"{value.month:02d}",
            f"{value.year:04d}",
        )
        return [
            f"[{part}]" if index == active else part
            for index, part in enumerate(values)
        ]

    def _recompute_compose_time_focus(self) -> None:
        """Pick which compose metadata block F4 reopens."""
        if self._notify_before_value is not None:
            self._compose_time_focus = "notify_before"
        elif self._event_value is not None:
            self._compose_time_focus = "event"
        elif self._deadline_value is not None:
            self._compose_time_focus = "deadline"
        elif self._schedule_value is not None:
            self._compose_time_focus = "schedule"
        else:
            self._compose_time_focus = None
