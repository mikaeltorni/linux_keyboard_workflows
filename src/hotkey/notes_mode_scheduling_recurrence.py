"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_scheduling.py (SRP split): recurrence.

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


def _impl_NotesSchedulingMixin__selected_recurrence_weekdays(self):
    """Return the selected note's repeat weekdays as ``weekday()`` indexes.
    Parameters: self - notes controller.
    Returns: selected weekday indexes.
    """
    print(f"self={object.__repr__(self)}")
    entry = self._entry_at_unified_index(self.cursor)
    if entry is None:
        result = []
        print(result)
        return result
    result = list(entry.recurrence_weekdays())
    print(result)
    return result


def _impl_NotesSchedulingMixin__write_event_recurrence(self, weekdays: list[int]):
    """Persist ``weekdays`` as the selected note's weekly recurrence rule.
    Parameters: self - notes controller; weekdays - repeat day indexes.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} weekdays={weekdays}")
    rule = (
        f"weekly:{','.join(_facade().RECURRENCE_WEEKDAY_CODES[d] for d in sorted(weekdays))}"
        if weekdays
        else None
    )
    self._write_event_recurrence_rule(rule)
    print(None)


def _impl_NotesSchedulingMixin__toggle_event_weekday(self, weekday: int):
    """Add or remove one weekday from the selected note's repeat rule.
    Parameters: self - notes controller; weekday - weekday index.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} weekday={weekday}")
    weekdays = self._selected_recurrence_weekdays()
    if weekday in weekdays:
        weekdays.remove(weekday)
    else:
        weekdays.append(weekday)
    self._write_event_recurrence(weekdays)
    print(None)


def _impl_NotesSchedulingMixin__clear_event_recurrence(self):
    """Drop the selected note's repeat rule, leaving a single-shot event.
    Parameters: self - notes controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    self._write_event_recurrence([])
    print(None)


def _impl_NotesSchedulingMixin__write_event_recurrence_rule(self, rule: str | None):
    """Persist ``rule`` verbatim as the selected note's recurrence.

    Shared low-level writer behind every frequency (weekly, monthly and
    yearly) so the bounds popup, logging and reload behave identically no
    matter which key created the rule.
    Parameters: self - notes controller; rule - stored repeat rule or None.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} rule={rule}")
    if not self.notes:
        print(None)
        return
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        print(None)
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
    print(None)


def _impl_NotesSchedulingMixin__toggle_event_frequency(self, kind: str):
    """Toggle a monthly or yearly repeat derived from the event's own date.

    ``m`` repeats the event on its day of the month and ``y`` on its month
    and day, so neither key needs extra input. Pressing the same key while
    that exact rule is already stored clears it, and any other stored rule
    (weekly or the other frequency) is replaced: one event carries one
    frequency.
    Parameters: self - notes controller; kind - repeat frequency.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} kind={kind}")
    entry = self._entry_at_unified_index(self.cursor)
    if entry is None:
        print(None)
        return
    moment = entry.event_date_datetime()
    if moment is None:
        self.logger.info(
            "notes_mode.py:event_frequency_skipped", kind=kind, reason="no_date"
        )
        print(None)
        return
    local = moment.astimezone()
    rule = (
        f"monthly:{local.day}"
        if kind == "monthly"
        else f"yearly:{local.month:02d}-{local.day:02d}"
    )
    self._write_event_recurrence_rule(None if entry.recurrence == rule else rule)
    print(None)


def _impl_NotesSchedulingMixin__reset_event_editor_state(self):
    """Forget the event popup's draft values and field cursor.
    Parameters: self - notes controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    self._event_value = None
    self._event_end_value = None
    self._event_editing_end = False
    self._event_field = 0
    self._inline_edit_help_visible = False
    print(None)


def _impl_NotesSchedulingMixin__open_recurrence_window_prompt(self, entry: NoteEntry):
    """Ask, in the centred popup, for a rule's optional day bounds.

    Both bounds are optional and independent: the popup opens with whatever
    the note already stores (usually nothing), Tab switches between the
    "from" and "until" day, ↑/↓ adjust the focused date part, Delete clears
    a bound back to open, Enter saves and Esc skips the whole question.
    Parameters: self - notes controller; entry - selected note.
    Returns: swallow decision.
    """
    print(f"self={object.__repr__(self)} entry=<private>")
    self.log_entry("notes_mode.py_open_recurrence_window_prompt")
    moment = entry.event_date_datetime()
    self._recurrence_window = {
        "note_id": entry.id,
        "start": entry.recurrence_start_date(),
        "end": entry.recurrence_end_date(),
        "seed": (
            moment.date()
            if moment is not None
            else _facade().datetime.now().astimezone().date()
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
    result = (False, None, None)
    print(result)
    return result


def _impl_NotesSchedulingMixin__recurrence_window_body(self):
    """Format the recurrence-window popup text for the current draft.
    Parameters: self - notes controller.
    Returns: popup text.
    """
    print(f"self={object.__repr__(self)}")
    draft = self._recurrence_window or {}
    entry = self._entry_at_unified_index(self.cursor)
    text = entry.text if entry is not None else ""
    preview = text if len(text) <= 40 else text[:37] + "…"
    rule = _facade().recurrence_label(entry.recurrence) if entry is not None else ""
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
        _facade()._join_hint_segments(
            "↑↓-adjust",
            "←→-day/month/year",
            "tab-from/until",
            "del-clear",
            "enter-save",
            "esc-skip",
        )
    )
    result = '\n'.join(lines)
    print("result=<private popup>")
    return result


def _impl_NotesSchedulingMixin__show_recurrence_window_popup(self):
    """Render the current recurrence-window draft in the centred popup.
    Parameters: self - notes controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    if self.confirm_overlay is None or self._recurrence_window is None:
        print(None)
        return
    self._show_confirmation_popup(
        self._recurrence_window_body(), color=_facade().RECURRENCE_WINDOW_OVERLAY_COLOR
    )
    print(None)


def _impl_NotesSchedulingMixin__adjust_recurrence_window(self, amount: int):
    """Move the focused bound's day, month, or year by ``amount``.

    An empty bound is seeded from the event's own day first, so the first
    ↑ press turns "open" into a concrete date the user can then tune.
    Parameters: self - notes controller; amount - signed field steps.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} amount={amount}")
    draft = self._recurrence_window
    if draft is None:
        print(None)
        return
    key = "end" if draft.get("editing_end") else "start"
    current = draft.get(key)
    if current is None:
        draft[key] = draft["seed"]
        draft["error"] = None
        print(None)
        return
    field = self._recurrence_window_fields[int(draft.get("field", 0))]
    # Reuse the deadline editor's wrap/clamp rules so a bound's day, month,
    # and year behave exactly like every other date field in this UI.
    moment = _facade().datetime(current.year, current.month, current.day)
    draft[key] = self._adjust_datetime(moment, field, amount).date()
    draft["error"] = None
    print(None)


def _impl_NotesSchedulingMixin__save_recurrence_window(self):
    """Persist the drafted bounds on the selected note and close the popup.
    Parameters: self - notes controller.
    Returns: route decision.
    """
    print(f"self={object.__repr__(self)}")
    draft = self._recurrence_window
    if draft is None:
        result = self._close_recurrence_window()
        print(result)
        return result
    entry = self._entry_at_unified_index(self.cursor)
    if entry is None:
        result = self._close_recurrence_window()
        print(result)
        return result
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
        result = (False, None, None)
        print(result)
        return result
    self._reload_active_selection(entry.id)
    self.logger.info(
        "notes_mode.py:recurrence_window_saved",
        note_id=entry.id,
        start=start.isoformat() if start else None,
        end=end.isoformat() if end else None,
    )
    result = self._close_recurrence_window()
    print(result)
    return result


def _impl_NotesSchedulingMixin__close_recurrence_window(self):
    """Dismiss the recurrence-window popup and return to the browse list.
    Parameters: self - notes controller.
    Returns: swallow decision.
    """
    print(f"self={object.__repr__(self)}")
    self._recurrence_window = None
    self._recurrence_window_pending = False
    self.mode = "view"
    self._hide_confirm_popup()
    self.overlay.update(self._render_view())
    result = (False, None, None)
    print(result)
    return result


