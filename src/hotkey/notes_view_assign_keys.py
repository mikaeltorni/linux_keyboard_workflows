"""Browse-list keys that assign a model, priority, project, or tag.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in the browse-list order try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def adjust_note_agent(self, key):
    """Change the model, provider, priority, or reasoning effort.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Alt+K / Alt+L fast-cycle the selected note's agent model across every
    # provider (see _MODEL_CYCLE). The keys are only meaningful under Alt,
    # so the Alt requirement is explicit: plain K toggles night mode and
    # plain L sets low priority, and neither must be swallowed here.
    if (
        not key.is_history
        and key.alt_down
        and key.code in (_facade().MODEL_CYCLE_BACK_KEYCODE, _facade().MODEL_CYCLE_FWD_KEYCODE)
    ):
        direction = (
            "back" if key.code == _facade().MODEL_CYCLE_BACK_KEYCODE else "forward"
        )
        return self._cycle_selected_model(direction)
    # Alt+Backspace instantly clears the selected note's agent model and
    # provider — the same cleared slot Alt+K wraps around to — so a long
    # model catalog does not have to be stepped through to reach "no
    # model". Plain Backspace closes the browse overlay, so the Alt
    # requirement is explicit and the close branch below never sees it.
    if (
        not key.is_history
        and key.alt_down
        and key.code == _facade().MODEL_CLEAR_KEYCODE
    ):
        return self._clear_selected_model()
    # Alt+I / Alt+O skip the rest of the current provider's models and land
    # on the adjacent provider. Plain I remains the card-image action and
    # plain O remains unbound, so the Alt requirement is explicit.
    if (
        not key.is_history
        and key.alt_down
        and key.code in (_facade().MODEL_PROVIDER_BACK_KEYCODE, _facade().MODEL_PROVIDER_FWD_KEYCODE)
    ):
        direction = (
            "back"
            if key.code == _facade().MODEL_PROVIDER_BACK_KEYCODE
            else "forward"
        )
        return self._skip_selected_provider(direction)
    if not key.is_history and key.code in _facade().PRIORITY_KEYS:
        return self._set_selected_priority(_facade().PRIORITY_KEYS[key.code], sweep_code=key.code)
    # Alt+, / Alt+. fast-nudge the selected note's reasoning effort up/down
    # the canonical ladder. The keys are only meaningful under Alt, so the
    # Alt requirement is explicit (comma/dot unmodified are not bound here
    # and would otherwise be swallowed by the trailing no-op return).
    if (
        not key.is_history
        and key.alt_down
        and key.code in (_facade().REASONING_EFFORT_DOWN_KEYCODE, _facade().REASONING_EFFORT_UP_KEYCODE)
    ):
        direction = (
            "down" if key.code == _facade().REASONING_EFFORT_DOWN_KEYCODE else "up"
        )
        return self._nudge_selected_reasoning_effort(direction)
    return UNHANDLED


def assign_project_or_tag(self, key):
    """Open the project menu or assign a project, preset, or tag.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if not key.is_history and key.code == _facade().ecodes.KEY_P:
        return self._enter_project_menu("view")
    # Alt+digit quick-tags before the plain-digit project branch: both
    # share the number row, and a held Alt must not be swallowed into
    # a project slot assignment.
    if not key.is_history and key.code in _facade()._ALT_DIGIT_SLOTS and key.alt_down:
        return self._assign_tag_by_slot(_facade()._ALT_DIGIT_SLOTS[key.code], key.code)
    # Agent-preset/model slot: Ctrl+Super+digit only. Shift+digit is deliberately
    # left free (it does not select a model) so it can stay consistent with
    # the inline note editor, where Shift+digit must type "!" "@" … and can
    # never double as a model slot. A held Shift also falls through past the
    # plain-digit project branch below so it does nothing in the browse list.
    if key.meta_down:
        return self._apply_agent_preset_by_slot(_facade()._PROJECT_DIGIT_SLOTS[key.code])
    if (
        not key.is_history
        and key.code in _facade()._PROJECT_DIGIT_SLOTS
        and not key.shift_down
    ):
        # Plain digit and Left Ctrl+digit → projects 1–10; Right Ctrl alone
        # → projects 11–20. Both Ctrl held uses the Left bank.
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
            "notes_mode.py:view_project_slot_bank",
            digit_slot=_facade()._PROJECT_DIGIT_SLOTS[key.code],
            absolute_slot=slot,
            left_ctrl=left_ctrl,
            right_ctrl=key.right_ctrl_down,
        )
        return self._assign_project_by_slot(slot, key.code)
    if not key.is_history and key.code == _facade().ecodes.KEY_G:
        if key.ctrl_down:
            return self._enter_group_menu()
        if key.shift_down:
            return self._enter_tag_menu("view")
    return UNHANDLED
