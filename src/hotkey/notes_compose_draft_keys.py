"""Composer keys that save, flag, illustrate, or type the draft.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in ``COMPOSE_KEY_HANDLERS`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def save_or_rank_draft(self, key):
    """Save the draft, or change its priority or pin.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        # Shift+Enter inserts a real line break so multi-line notes are
        # composed and edited inline; plain Enter still saves, so the two
        # never collide.
        if key.shift_down:
            self._editor.insert("\n")
            self.logger.info("notes_mode.py:compose_newline")
            self.overlay.update(self._render_compose())
            return False, None, None
        # Alt+Enter saves exactly like Enter and then immediately runs the
        # browse list's Alt+Enter send on the note that was just written, so
        # a draft reaches an agent without a save/reopen/press-again detour.
        return self._save_compose(send_to_agent=key.alt_down)
    # Esc behaves like Enter: persist the draft (or edit) instead of
    # discarding it, so the user never loses the note being written.
    if key.code == _facade().ecodes.KEY_ESC:
        return self._save_compose()
    if key.ctrl_down and key.code in _facade().PRIORITY_KEYS:
        priority = _facade().PRIORITY_KEYS[key.code]
        self._compose_priority = (
            None if self._compose_priority == priority else priority
        )
        self.logger.info(
            "notes_mode.py:compose_priority",
            priority=self._compose_priority,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    if (
        key.ctrl_down
        and not key.alt_down
        and not key.shift_down
        and not key.meta_down
        and key.code == _facade().COMPOSE_PIN_KEYCODE
    ):
        self._compose_pinned = not self._compose_pinned
        self.logger.info(
            "notes_mode.py:compose_pin", pinned=self._compose_pinned
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    return UNHANDLED


def open_images_or_toggle_event(self, key):
    """Open the draft images, or add or remove its event.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Plain I remains ordinary note text. Ctrl+I opens the draft image
    # manager, avoiding a collision with typing "i" in the editor.
    if key.ctrl_down and key.code == _facade().ecodes.KEY_I:
        return self._open_images_for_compose()
    if key.ctrl_down and key.code == _facade().ecodes.KEY_V:
        if self._event_value is None:
            self._event_value = (
                _facade().datetime.now().astimezone() + _facade().timedelta(hours=1)
            ).replace(second=0, microsecond=0)
            self._event_field = 0
            self._deadline_value = None
            self._deadline_field = 0
            self._compose_time_focus = "event"
            self.logger.info(
                "notes_mode.py:compose_event_added",
                event_date=self._event_value.isoformat(),
            )
            return self._open_date_editor_popup("event", origin="compose")
        else:
            self._event_value = None
            self._event_field = 0
            self._notify_before_value = None
            self._notify_before_field = 0
            self._recompute_compose_time_focus()
            self.logger.info("notes_mode.py:compose_event_removed")
        self.overlay.update(self._render_compose())
        return False, None, None
    return UNHANDLED


def toggle_draft_flags(self, key):
    """Toggle the daily, night-mode, or no-agent flag.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Ctrl+Shift+D flags the note being written as a recurring daily task
    # (moved off bare Ctrl+D, which now duplicates a selected note in the
    # browse list). The [DAILY] badge appears at the start of the compose
    # line; pressing it again clears the flag.
    if key.ctrl_down and key.shift_down and key.code == _facade().ecodes.KEY_D:
        self._compose_daily = not self._compose_daily
        self.logger.info(
            "notes_mode.py:compose_daily", daily=self._compose_daily
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    # Bare Ctrl+D is a no-op swallow in compose mode: it must not type "d"
    # into the editor (the line editor would delete the char after the
    # caret), so it is consumed without doing anything.
    if key.ctrl_down and key.code == _facade().ecodes.KEY_D:
        return False, None, None
    if key.ctrl_down and key.code == _facade().ecodes.KEY_K:
        # Toggle autonomous night mode: when on, the launched/handed-off
        # agent is told to finish the work without asking the user any
        # architecture or approach questions.
        self._compose_night_mode = not self._compose_night_mode
        self.logger.info(
            "notes_mode.py:compose_night_mode",
            night_mode=self._compose_night_mode,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    if (
        key.ctrl_down
        and not key.alt_down
        and not key.shift_down
        and key.code == _facade().CANNOT_ONE_AGENT_KEYCODE
    ):
        # Toggle "cannot be done with one agent" on the draft: robot+stop
        # badge in the compose line; send-to-agent after save will confirm.
        # Blocked when the draft's project default already forces the mark.
        if self._project_cannot_one_agent(self._compose_project):
            return self._show_cannot_one_override_popup()
        self._compose_cannot_one_agent = not self._compose_cannot_one_agent
        self.logger.info(
            "notes_mode.py:compose_cannot_one_agent",
            cannot_one_agent=self._compose_cannot_one_agent,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    return UNHANDLED


def edit_compose_text(self, key):
    """Move the caret, edit, or type a character.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Up/Down move the caret between lines of a multi-line note. At the
    # first line (Up) or last line (Down) the editor reports the move as
    # unhandled, so the arrow falls through to peeking the saved notes list
    # while the current draft is held for return — preserving the peek
    # gesture for single-line notes.
    if key.code in (_facade().ecodes.KEY_DOWN, _facade().ecodes.KEY_UP) and not key.ctrl_down:
        if self._editor.apply_editing_key(key.code, key.ctrl_down):
            self.overlay.update(self._render_compose())
            return False, None, None
        return self._browse_from_compose(from_top=key.code == _facade().ecodes.KEY_DOWN)
    if self._editor.apply_editing_key(key.code, key.ctrl_down):
        self.overlay.update(self._render_compose())
        return False, None, None
    if not key.ctrl_down:
        char = self._resolve_char(key.code, key.shift_down, key.caps_lock)
        if char:
            self._editor.insert(char)
            self.overlay.update(self._render_compose())
    return UNHANDLED
