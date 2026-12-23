"""Composer keys that assign a project, agent, model, or tag.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in ``COMPOSE_KEY_HANDLERS`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def choose_draft_agent_or_tag(self, key):
    """Open the project, preset, or tag menu, or change the model.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.ctrl_down and key.code == _facade().ecodes.KEY_P:
        return self._enter_project_menu("compose")
    if key.ctrl_down and key.code == _facade().ecodes.KEY_U:
        return self._enter_agent_preset_pick()
    # Alt+K / Alt+L fast-cycle the draft's agent model across every
    # provider, mirroring the browse-list shortcut, so the note being
    # written can change model/provider without opening the Ctrl+U preset
    # picker. The Alt requirement is explicit: plain k/l must keep typing
    # into the note text.
    if key.alt_down and key.code in (_facade().MODEL_CYCLE_BACK_KEYCODE, _facade().MODEL_CYCLE_FWD_KEYCODE):
        direction = "back" if key.code == _facade().MODEL_CYCLE_BACK_KEYCODE else "forward"
        return self._cycle_compose_model(direction)
    # Alt+Backspace clears the draft's agent model+provider in one press,
    # mirroring :meth:`_clear_selected_model` for the browse list. Plain
    # Backspace must keep deleting a character in the note text, so the Alt
    # requirement is explicit.
    if key.alt_down and key.code == _facade().MODEL_CLEAR_KEYCODE:
        return self._clear_compose_model()
    # Alt+I / Alt+O skip the draft's provider back/forward, mirroring the
    # browse-list shortcut and sharing its keycode constants so a future
    # remap changes both menus at once. Same explicit Alt requirement:
    # plain i/o must keep typing into the note text.
    if key.alt_down and key.code in (
        _facade().MODEL_PROVIDER_BACK_KEYCODE,
        _facade().MODEL_PROVIDER_FWD_KEYCODE,
    ):
        direction = (
            "back" if key.code == _facade().MODEL_PROVIDER_BACK_KEYCODE else "forward"
        )
        return self._skip_compose_provider(direction)
    # Alt+, / Alt+. nudge the draft's reasoning effort down/up one rung,
    # mirroring the browse-list shortcut. Same explicit Alt requirement:
    # plain comma/dot must keep typing into the note text.
    if key.alt_down and key.code in (
        _facade().REASONING_EFFORT_DOWN_KEYCODE,
        _facade().REASONING_EFFORT_UP_KEYCODE,
    ):
        direction = "down" if key.code == _facade().REASONING_EFFORT_DOWN_KEYCODE else "up"
        return self._nudge_compose_reasoning_effort(direction)
    if key.ctrl_down and key.shift_down and key.code == _facade().ecodes.KEY_G:
        return self._enter_tag_menu("compose")
    # Ctrl+Super+digit applies the agent preset in that slot to the draft,
    # mirroring the browse list and inline text editor so the model slot is
    # reachable the same way in every note-text context. Kept off Shift+digit
    # (which types "!" "@" …) and checked before the Ctrl/Alt digit slots so
    # a lone Super never falls through to project/tag assignment or typing.
    if key.meta_down:
        return self._apply_compose_agent_preset_by_slot(_facade()._PROJECT_DIGIT_SLOTS[key.code])
    # Alt+digit quick-tags before the Ctrl+digit project assignment: both
    # share the number row, and a held Alt must not be swallowed into a
    # project slot (Ctrl+Alt+1 would also type "!" if editing). Mirrors the
    # browse-list Alt+digit quick-tag so the editor works the same way.
    if key.code in _facade()._ALT_DIGIT_SLOTS and key.alt_down:
        return self._assign_compose_tag_by_slot(_facade()._ALT_DIGIT_SLOTS[key.code])
    return UNHANDLED


def assign_project_or_toggle_notification(self, key):
    """Assign a project slot, or toggle the notification.

    Parameters: self - controller; key - composer key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.ctrl_down and key.code in _facade()._PROJECT_DIGIT_SLOTS:
        # Left Ctrl → projects 1–10; Right Ctrl alone → 11–20; both → Left.
        left_ctrl = (
            key.ctrl_down and not key.right_ctrl_down
            if key.left_ctrl_down is None
            else key.left_ctrl_down
        )
        slot = _facade().project_quick_assign_slot(
            _facade()._PROJECT_DIGIT_SLOTS[key.code],
            left_ctrl_down=left_ctrl,
            right_ctrl_down=key.right_ctrl_down,
        )
        self.logger.info(
            "notes_mode.py:compose_project_slot_bank",
            digit_slot=_facade()._PROJECT_DIGIT_SLOTS[key.code],
            absolute_slot=slot,
            left_ctrl=left_ctrl,
            right_ctrl=key.right_ctrl_down,
        )
        return self._assign_compose_project_by_slot(slot)
    if key.ctrl_down and key.code == _facade().ecodes.KEY_N and (
        self._deadline_value is not None or self._notify_before_value is not None
    ):
        self._compose_notify = not self._compose_notify
        self.logger.info(
            "notes_mode.py:compose_notification",
            enabled=self._compose_notify,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    return UNHANDLED
