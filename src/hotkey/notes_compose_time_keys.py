"""Composer keys that add, select, or adjust the draft times.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in ``COMPOSE_KEY_HANDLERS`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def toggle_deadline_or_schedule(self, key):
    """Cycle the deadline and reminder, or toggle the schedule.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.ctrl_down and key.code == _facade().ecodes.KEY_T:
        popup_kind = None
        if self._event_value is not None:
            if self._notify_before_value is None:
                self._notify_before_value = _facade().timedelta(hours=1)
                self._notify_before_field = 0
                self._compose_notify = True
                self._compose_time_focus = "notify_before"
                popup_kind = "notify_before"
                self.logger.info("notes_mode.py:compose_notify_before_added")
            else:
                self._notify_before_value = None
                self._notify_before_field = 0
                self._compose_notify = True
                self._recompute_compose_time_focus()
                self.logger.info("notes_mode.py:compose_notify_before_removed")
        elif self._deadline_value is None:
            self._deadline_value = (
                _facade().datetime.now().astimezone() + _facade().timedelta(hours=1)
            ).replace(second=0, microsecond=0)
            self._deadline_field = 0
            self._compose_notify = True
            self._compose_time_focus = "deadline"
            popup_kind = "deadline"
            self.logger.info(
                "notes_mode.py:compose_deadline_added",
                deadline=self._deadline_value.isoformat(),
            )
        else:
            self._deadline_value = None
            self._deadline_field = 0
            self._compose_notify = True
            self._recompute_compose_time_focus()
            self.logger.info("notes_mode.py:compose_deadline_removed")
        if popup_kind is not None:
            return self._open_date_editor_popup(popup_kind, origin="compose")
        self.overlay.update(self._render_compose())
        return False, None, None
    if key.ctrl_down and key.code == _facade().ecodes.KEY_Y:
        popup_kind = None
        if self._schedule_value is None:
            self._schedule_value = _facade().timedelta(hours=1)
            self._schedule_field = 0
            self._compose_time_focus = "schedule"
            popup_kind = "schedule"
            self.logger.info("notes_mode.py:compose_schedule_added")
        else:
            self._schedule_value = None
            self._schedule_field = 0
            self._recompute_compose_time_focus()
            self.logger.info("notes_mode.py:compose_schedule_removed")
        if popup_kind is not None:
            return self._open_date_editor_popup(popup_kind, origin="compose")
        self.overlay.update(self._render_compose())
        return False, None, None
    return UNHANDLED


def select_time_field(self, key):
    """Select the previous or next field of the focused time.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.alt_down and key.code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        direction = -1 if key.code == _facade().ecodes.KEY_LEFT else 1
        focus = self._compose_time_focus
        if focus == "notify_before" and self._notify_before_value is not None:
            self._notify_before_field = (
                self._notify_before_field + direction
            ) % len(self._notify_before_fields)
        elif focus == "event" and self._event_value is not None:
            self._event_field = (
                self._event_field + direction
            ) % len(self._event_fields)
        elif focus == "deadline" and self._deadline_value is not None:
            self._deadline_field = (
                self._deadline_field + direction
            ) % len(self._deadline_fields)
        elif focus == "schedule" and self._schedule_value is not None:
            self._schedule_field = (
                self._schedule_field + direction
            ) % len(self._schedule_fields)
        self.overlay.update(self._render_compose())
        return False, None, None
    return UNHANDLED


def adjust_time_field(self, key):
    """Raise or lower the selected field of the focused time.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.alt_down and key.code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        amount = 1 if key.code == _facade().ecodes.KEY_UP else -1
        focus = self._compose_time_focus
        if focus == "notify_before" and self._notify_before_value is not None:
            field = self._notify_before_fields[self._notify_before_field]
            self._notify_before_value = self._adjust_notify_before_duration(
                self._notify_before_value, field, amount
            )
            self.logger.info(
                "notes_mode.py:compose_notify_before_adjusted",
                field=field,
                minute_step=_facade().NOTIFY_BEFORE_MINUTE_STEP,
                notify_before=str(self._notify_before_value),
            )
        elif focus == "event" and self._event_value is not None:
            field = self._event_fields[self._event_field]
            self._event_value = self._adjust_datetime(
                self._event_value, field, amount
            )
            self.logger.info(
                "notes_mode.py:compose_event_adjusted",
                field=field,
                event_date=self._event_value.isoformat(),
            )
        elif focus == "deadline" and self._deadline_value is not None:
            field = self._deadline_fields[self._deadline_field]
            self._deadline_value = self._adjust_datetime(
                self._deadline_value, field, amount
            )
            self.logger.info(
                "notes_mode.py:compose_deadline_adjusted",
                field=field,
                deadline=self._deadline_value.isoformat(),
            )
        elif focus == "schedule" and self._schedule_value is not None:
            field = self._schedule_fields[self._schedule_field]
            self._schedule_value = self._adjust_duration(
                self._schedule_value, field, amount
            )
            self.logger.info(
                "notes_mode.py:compose_schedule_adjusted",
                field=field,
                schedule=str(self._schedule_value),
            )
        self.overlay.update(self._render_compose())
        return False, None, None
    return UNHANDLED
