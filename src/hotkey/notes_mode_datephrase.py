"""Natural-language date prompt inside the notes date-editor popup.

Pressing ``p`` in the F4/V date popup swaps its field controls for a one-line
prompt. The typed phrase ("next tuesday 15-17", "in 3 days", "2h before") is
resolved by :mod:`src.notes.date_phrase`: the offline grammar answers instantly
on the hotkey thread, and anything it cannot parse goes to a background worker
that asks the model for a ``set_event_date``/``set_duration`` tool call. The
worker result is drained back on the hotkey thread, exactly like goal
refinement, so nothing but the hotkey thread touches the overlay.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from evdev import ecodes

from ..notes.date_phrase import (
    DURATION_KINDS,
    STATUS_EMPTY,
    STATUS_OK_RESULT,
    DatePhraseResult,
)
from .notes_mode_constants import RouteDecision
from .notes_keymap import DATE_PHRASE_PROMPT_KEYCODE

#: Key that opens the prompt from any date-editor popup kind.
DATE_PHRASE_KEYCODE = DATE_PHRASE_PROMPT_KEYCODE


class NotesDatePhraseMixin:
    """Typed-phrase date entry for the shared date/time popup."""

    def _open_date_phrase_prompt(self) -> RouteDecision:
        """Swap the popup's field controls for the phrase prompt."""
        popup = self._date_editor_popup
        if popup is None:
            return False, None, None
        popup["prompt_active"] = True
        self._date_phrase_editor.reset("")
        self._date_phrase_status = ""
        self._date_phrase_running = False
        self.logger.info(
            "notes_mode_datephrase.py:prompt_opened", kind=str(popup.get("kind"))
        )
        self._refresh_date_editor_popup()
        return False, None, None

    def _close_date_phrase_prompt(self, status: str = "") -> RouteDecision:
        """Return to field editing, optionally leaving a status line behind."""
        popup = self._date_editor_popup
        if popup is not None:
            popup["prompt_active"] = False
        self._date_phrase_status = status
        self._date_phrase_running = False
        self._refresh_date_editor_popup()
        return False, None, None

    def _handle_date_phrase_prompt(
        self,
        event,
        *,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool = False,
    ) -> RouteDecision:
        """Route keys while the phrase prompt owns the popup.

        Enter resolves the phrase, Esc returns to the arrow-key fields, and
        every other key edits the single prompt line through the shared
        :class:`~src.hotkey.line_editor.LineEditor` shortcuts.

        Args:
            event: Incoming evdev key event (key-down or autorepeat).
            shift_down: Shift keycodes currently held (character resolution).
            ctrl_down: Whether Ctrl is held (word-wise editing variants).
            caps_lock: Whether Caps Lock is toggled on.

        Returns:
            A swallow decision; the popup repaints after every edit.
        """
        code = event.code
        if code == ecodes.KEY_ESC:
            self.logger.info("notes_mode_datephrase.py:prompt_cancelled")
            return self._close_date_phrase_prompt()
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._submit_date_phrase()
        if self._date_phrase_editor.apply_editing_key(code, ctrl_down):
            self._refresh_date_editor_popup()
            return False, None, None
        char = " " if code == ecodes.KEY_SPACE else self._resolve_char(
            code, shift_down, caps_lock
        )
        if char:
            self._date_phrase_editor.insert(char)
            self._refresh_date_editor_popup()
        return False, None, None

    def _date_phrase_current_value(self) -> datetime | None:
        """Return the popup's current datetime, reused for its time of day."""
        popup = self._date_editor_popup or {}
        kind = str(popup.get("kind", "event"))
        if kind == "event":
            return self._event_end_value if popup.get("editing_end") else self._event_value
        if kind == "deadline":
            return self._deadline_value
        return None

    def _submit_date_phrase(self) -> RouteDecision:
        """Resolve the typed phrase, offline first and off-thread if needed."""
        popup = self._date_editor_popup
        if popup is None:
            return False, None, None
        phrase = self._date_phrase_editor.buffer.strip()
        kind = str(popup.get("kind", "event"))
        if not phrase:
            return self._close_date_phrase_prompt()
        now = datetime.now().astimezone().replace(second=0, microsecond=0)
        current = self._date_phrase_current_value()
        local = self.date_phrase_service.parse(
            phrase, kind=kind, now=now, current=current, allow_model=False
        )
        if local.status == STATUS_OK_RESULT:
            self.logger.info(
                "notes_mode_datephrase.py:parsed_locally", kind=kind, phrase=phrase
            )
            self._apply_date_phrase_result(local)
            return False, None, None
        if local.status == STATUS_EMPTY:
            return self._close_date_phrase_prompt()
        # Offline grammar came up short: hand the phrase to the model worker and
        # keep the prompt open with a progress line.
        self._date_phrase_running = True
        self._date_phrase_status = "🤖 asking the model…"
        self._refresh_date_editor_popup()

        def _run() -> None:
            try:
                result = self.date_phrase_service.parse(
                    phrase, kind=kind, now=now, current=current
                )
            except Exception as error:  # defensive worker boundary
                self.logger.error(
                    "notes_mode_datephrase.py:worker_failed", error=str(error)
                )
                result = DatePhraseResult("error", detail=str(error))
            self._queue_date_phrase_result(result)

        self._date_phrase_thread_runner(_run)
        return False, None, None

    def _queue_date_phrase_result(self, result: DatePhraseResult) -> None:
        """Publish a worker result and wake the interceptor event loop."""
        with self._date_phrase_lock:
            self._date_phrase_pending = result
        if self._external_edit_wakeup is not None:
            self._external_edit_wakeup()

    def drain_date_phrase_result(self) -> None:
        """Apply a finished phrase parse on the hotkey thread."""
        with self._date_phrase_lock:
            pending = self._date_phrase_pending
            self._date_phrase_pending = None
        if pending is None:
            return
        self._date_phrase_running = False
        if self._date_editor_popup is None:
            # The popup closed while the model was thinking; drop the answer.
            return
        if pending.status == STATUS_OK_RESULT:
            self._apply_date_phrase_result(pending)
            return
        self._date_phrase_status = f"⚠ {pending.detail or 'could not read that date'}"
        self.logger.warn(
            "notes_mode_datephrase.py:parse_failed",
            status=pending.status,
            detail=pending.detail,
        )
        self._refresh_date_editor_popup()

    def _apply_date_phrase_result(self, result: DatePhraseResult) -> None:
        """Write a resolved phrase into the popup's field and close the prompt."""
        popup = self._date_editor_popup
        if popup is None:
            return
        kind = str(popup.get("kind", "event"))
        if kind in DURATION_KINDS:
            self._apply_date_phrase_duration(kind, result.duration)
        else:
            self._apply_date_phrase_datetime(kind, result)
        if str(popup.get("origin")) == "compose":
            self._recompute_compose_time_focus()
        self.logger.info(
            "notes_mode_datephrase.py:applied",
            kind=kind,
            phrase_source=result.source,
            start=result.start.isoformat() if result.start else "",
            end=result.end.isoformat() if result.end else "",
            duration=str(result.duration) if result.duration else "",
        )
        self._close_date_phrase_prompt(status=self._date_phrase_applied_status(result))

    def _apply_date_phrase_duration(
        self, kind: str, duration: timedelta | None
    ) -> None:
        """Store a parsed notify-before/schedule duration."""
        if duration is None:
            return
        if kind == "notify_before":
            self._notify_before_value = duration
        else:
            self._schedule_value = duration
        self._persist_date_editor_value(kind, duration)

    @staticmethod
    def _localize_phrase_datetime(value: datetime | None) -> datetime | None:
        """Return ``value`` with a timezone, assuming local time when naive.

        The store refuses naive datetimes, so a model answer that came back
        without an offset must be anchored here rather than crashing the
        hotkey thread.
        """
        if value is None or value.tzinfo is not None:
            return value
        return value.astimezone()

    def _apply_date_phrase_datetime(self, kind: str, result: DatePhraseResult) -> None:
        """Store a parsed event start/end or deadline."""
        start = self._localize_phrase_datetime(result.start)
        end = self._localize_phrase_datetime(result.end)
        if start is None:
            return
        popup = self._date_editor_popup or {}
        if kind == "deadline":
            self._deadline_value = start
            self._persist_date_editor_value(kind, start)
            return
        if popup.get("editing_end"):
            # The end field is focused, so the phrase names the end only.
            self._event_end_value = start
            self._persist_date_editor_value(kind, start, end=True)
            return
        self._event_value = start
        self._persist_date_editor_value(kind, start)
        if end is not None:
            self._event_end_value = end
            self._persist_date_editor_value(kind, end, end=True)

    def _date_phrase_applied_status(self, result: DatePhraseResult) -> str:
        """Return the one-line confirmation shown after a phrase is applied."""
        badge = "🤖" if result.source == "model" else "⚡"
        if result.duration is not None:
            total = int(result.duration.total_seconds() // 60)
            return f"{badge} set {total // 60:02d}:{total % 60:02d}"
        if result.start is None:
            return ""
        local = result.start.astimezone()
        text = f"{badge} set {local:%a %d.%m. %H:%M}"
        if result.end is not None:
            text = f"{text}–{result.end.astimezone():%H:%M}"
        return text

    def _date_phrase_popup_lines(self) -> list[str]:
        """Return the popup rows for the prompt, or the last status line."""
        popup = self._date_editor_popup or {}
        if not popup.get("prompt_active"):
            return [self._date_phrase_status] if self._date_phrase_status else []
        lines = [f"💬 {self._date_phrase_editor.render()}"]
        if self._date_phrase_running:
            lines.append(self._date_phrase_status or "🤖 asking the model…")
        elif self._date_phrase_status:
            lines.append(self._date_phrase_status)
        else:
            lines.append("e.g. next tuesday 15-17 · tomorrow 9 · in 3 days · 26.9.")
        lines.append("enter apply  esc back to fields")
        return lines
