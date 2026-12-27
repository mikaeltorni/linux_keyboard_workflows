"""Forward typed editor presses to the native notes controller.

Keep the dynamic keymap and asynchronous worker queue on the Python side.
Help runs on the input thread and must not emit diagnostics.
"""
from __future__ import annotations

from evdev import InputEvent

from .. import native
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_input")


def _impl_NotesInputMixin__handle_text_edit(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, meta_down: bool, caps_lock: bool, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Route a key while editing the selected note's text inline in the list.

    Parameters: self - controller; event - private key event; shift_down - held Shift keys; ctrl_down - ctrl down state; alt_down - alt down state; meta_down - meta down state; caps_lock - Caps Lock state; left_ctrl_down - left ctrl down state; right_ctrl_down - right ctrl down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down} meta_down={meta_down} caps_lock={caps_lock} left_ctrl_down={left_ctrl_down} right_ctrl_down={right_ctrl_down}")
    decision = native.review_module().note_input(
        self, _facade(), 'text_edit', event.code,
        shift=shift_down,
        ctrl=ctrl_down,
        alt=alt_down,
        meta=meta_down,
        caps=caps_lock,
        left=left_ctrl_down,
        right=right_ctrl_down,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_images(self, event: InputEvent, ctrl_down: bool, shift_down: set[int]):
    """Route image-manager navigation, picker, paste, and removal controls.

    Parameters: self - controller; event - private key event; ctrl_down - ctrl down state; shift_down - held Shift keys.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> ctrl_down={ctrl_down} shift_down={shift_down}")
    decision = native.review_module().note_input(
        self, _facade(), 'images', event.code,
        ctrl=ctrl_down,
        shift=shift_down,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_image_confirmation(self, event: InputEvent):
    """Confirm or cancel removal of the selected copied image attachment.

    Parameters: self - controller; event - private key event.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'image_confirmation', event.code,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_paste_confirmation(self, event):
    """Resolve or cancel a pending paste-from-clipboard confirmation.

    Parameters: self - controller; event - private key event.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'paste_confirmation', event.code,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_delete_confirmation(self, event):
    """Resolve or cancel a pending permanent-delete confirmation.

    Parameters: self - controller; event - private key event.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'delete_confirmation', event.code,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_cannot_one_agent_confirmation(self, event):
    """Resolve or cancel a pending cannot-one-agent send confirmation.

    Parameters: self - controller; event - private key event.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'cannot_one_agent_confirmation', event.code,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_unpushed_push_confirmation(self, event):
    """Resolve or cancel a pending public unpushed-push confirmation.

    Parameters: self - controller; event - private key event.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'unpushed_push_confirmation', event.code,
        enqueue=lambda candidate: self._unpushed_push_thread_runner(
            lambda: self._execute_unpushed_push(candidate)
        ),
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_deadline(self, event: InputEvent, alt_down: bool):
    """Compatibility fallback for the selected note's date/time popup.

    Parameters: self - controller; event - private key event; alt_down - alt down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down}")
    decision = native.review_module().note_input(
        self, _facade(), 'deadline', event.code,
        alt=alt_down,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_notify_before(self, event: InputEvent, alt_down: bool):
    """Edit an event note's notify-before offset inline.

    Parameters: self - controller; event - private key event; alt_down - alt down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down}")
    decision = native.review_module().note_input(
        self, _facade(), 'notify_before', event.code,
        alt=alt_down,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_recurrence_window(self, event: InputEvent):
    """Route one key inside the optional recurrence-window popup.

    Parameters: self - controller; event - private key event.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'recurrence_window', event.code,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_event_editor(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False, shift_down: set[int] | None=None):
    """Edit the selected note's event date inline, writing each change immediately.

    Parameters: self - controller; event - private key event; alt_down - alt down state; ctrl_down - ctrl down state; shift_down - held Shift keys.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down} ctrl_down={ctrl_down} shift_down={shift_down}")
    decision = native.review_module().note_input(
        self, _facade(), 'event', event.code,
        alt=alt_down,
        ctrl=ctrl_down,
        shift=shift_down,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_schedule_editor(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False):
    """Edit the selected note's relative schedule inline, writing each change.

    Parameters: self - controller; event - private key event; alt_down - alt down state; ctrl_down - ctrl down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down} ctrl_down={ctrl_down}")
    decision = native.review_module().note_input(
        self, _facade(), 'schedule', event.code,
        alt=alt_down,
        ctrl=ctrl_down,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_help(self, event: InputEvent, shift_down: set[int] | None=None, ctrl_down: bool=False, caps_lock: bool=False):
    """Navigate or close help without waiting for the renderer.

    Parameters: self - controller; event - private key event; shift_down - held Shift keys; ctrl_down - ctrl down state; caps_lock - Caps Lock state.
    Returns: the key routing decision.
    """
    decision = native.review_module().note_input(
        self, _facade(), 'help', event.code,
        shift=shift_down,
        ctrl=ctrl_down,
        caps=caps_lock,
    )
    return decision


def _impl_NotesInputMixin__handle_help_search(self, event: InputEvent, shift_down: set[int], caps_lock: bool):
    """Edit the help filter and queue the newest matching page.

    Parameters: self - controller; event - private key event; shift_down - held Shift keys; caps_lock - Caps Lock state.
    Returns: the key routing decision.
    """
    decision = native.review_module().note_input(
        self, _facade(), 'help_search', event.code,
        shift=shift_down,
        caps=caps_lock,
    )
    return decision


def _impl_NotesInputMixin__handle_calendar(self, event: InputEvent):
    """Navigate the calendar: arrows move month/year, c/Esc close.

    Parameters: self - controller; event - private key event.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'calendar', event.code,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_recurring(self, event: InputEvent):
    """Navigate the recurring tab: ←/→ move a week, F3/Esc close.

    Parameters: self - controller; event - private key event.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'recurring', event.code,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_chain_pick(self, code: int):
    """Handle a key while a picked-up note hovers for chaining.

    Parameters: self - controller; code - private key code.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} code=<private>")
    decision = native.review_module().note_input(
        self, _facade(), 'chain_pick', code,
    )
    print("decision=<private route>")
    return decision


def _impl_NotesInputMixin__handle_retry_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys while the Ctrl+R retry-context popup is open.

    Parameters: self - controller; event - private key event; shift_down - held Shift keys; ctrl_down - ctrl down state; caps_lock - Caps Lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), 'retry_prompt', event.code,
        shift=shift_down,
        ctrl=ctrl_down,
        caps=caps_lock,
    )
    print("decision=<private route>")
    return decision
