"""Forward menu and compose presses to the native notes controller."""
from __future__ import annotations

from evdev import InputEvent

from .. import native
from ..key_routing import UNHANDLED
from .notes_compose_keys import COMPOSE_KEY_HANDLERS, ComposeKeyPress
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_input")


def _impl_NotesInputMixin__handle_compose(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool, meta_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Handle a key while composing a new note.
    Parameters: self - Notes controller, event - private key event, shift_down - held Shift keys, ctrl_down - Ctrl state, alt_down - Alt state, caps_lock - Caps Lock state, meta_down - Super state, left_ctrl_down - left Ctrl state, right_ctrl_down - right Ctrl state.
    Returns: routing decision.
    """
    key = ComposeKeyPress(
        event, event.code, shift_down, ctrl_down, alt_down, caps_lock,
        meta_down, left_ctrl_down, right_ctrl_down,
    )
    return native.review_module().compose_input(self, COMPOSE_KEY_HANDLERS, key, UNHANDLED)


def _impl_NotesInputMixin__handle_filter(self, event: InputEvent, shift_down: set[int]):
    """Route keys inside the unified filter menu.

    Parameters: self - notes controller; event - private press; shift_down - shift down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down}")
    decision = native.review_module().note_input(
        self, _facade(), "filter", event.code,
        shift=shift_down,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_group(self, event: InputEvent):
    """Route keys inside the group management submenu.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "group", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_group_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the group name editor.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "group_config", event.code,
        shift=shift_down,
        ctrl=ctrl_down,
        caps=caps_lock,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_dispatch_skills(self, event: InputEvent):
    """Route keys inside the dispatchable-skill picker.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "dispatch_skills", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_dispatch_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
    """Route keys inside the note-less dispatch-run picker.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "dispatch_prompt", event.code,
        shift=shift_down,
        ctrl=ctrl_down,
        caps=caps_lock,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_group_members(self, event: InputEvent):
    """Route keys inside the group project membership picker.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "group_members", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_tag(self, event: InputEvent, alt_down: bool):
    """Route keys inside the tag selector submenu.

    Parameters: self - notes controller; event - private press; alt_down - alt down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down}")
    decision = native.review_module().note_input(
        self, _facade(), "tag", event.code,
        alt=alt_down,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_tag_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the tag config submenu.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "tag_config", event.code,
        shift=shift_down,
        ctrl=ctrl_down,
        caps=caps_lock,
    )
    print("decision=<route>")
    return decision


