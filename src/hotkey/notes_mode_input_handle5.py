"""Forward project and agent presses to the native notes controller."""
from __future__ import annotations

from evdev import InputEvent

from .. import native
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_input")


def _impl_NotesInputMixin__handle_project_repo(self, event: InputEvent):
    """Route keys inside the repository picker.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "project_repo", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_commit_log(self, event: InputEvent):
    """Route keys inside the commit log.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "commit_log", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_worktree_diff(self, event: InputEvent, ctrl_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Route keys inside the Alt+W worktree-diff breakdown.

    Parameters: self - notes controller; event - private press; ctrl_down - ctrl down state; left_ctrl_down - left ctrl down state; right_ctrl_down - right ctrl down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> ctrl_down={ctrl_down} left_ctrl_down={left_ctrl_down} right_ctrl_down={right_ctrl_down}")
    decision = native.review_module().note_input(
        self, _facade(), "worktree_diff", event.code,
        ctrl=ctrl_down,
        left=left_ctrl_down,
        right=right_ctrl_down,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_note_worktree(self, event: InputEvent):
    """Route keys inside the worktree picker.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "note_worktree", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_transfer(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool, *, alt_down: bool=False):
    """Route keys inside the transfer overlay.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state; alt_down - alt down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock} alt_down={alt_down}")
    decision = native.review_module().note_input(
        self, _facade(), "transfer", event.code,
        shift=shift_down,
        ctrl=ctrl_down,
        caps=caps_lock,
        alt=alt_down,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_agent_untagged_confirmation(self, event, alt_down: bool=False):
    """Resolve or cancel a pending send-untagged-note-to-agent confirmation.

    Parameters: self - notes controller; event - private press; alt_down - alt down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down}")
    decision = native.review_module().note_input(
        self, _facade(), "agent_untagged_confirmation", event.code,
        alt=alt_down,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_model_catalog(self, event: InputEvent):
    """Handle provider/model enablement keys in the Ctrl+Shift+M editor.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "model_catalog", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_agent_preset_pick(self, event: InputEvent):
    """Apply a selected preset to the draft without writing notes yet.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "agent_preset_pick", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_agent_presets(self, event: InputEvent, alt_down: bool):
    """Manage reusable presets without touching selected-note data.

    Parameters: self - notes controller; event - private press; alt_down - alt down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down}")
    decision = native.review_module().note_input(
        self, _facade(), "agent_presets", event.code,
        alt=alt_down,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_agent(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
    """Route keys inside the CLI/model/effort menus of the agent flow.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "agent", event.code,
        shift=shift_down,
        ctrl=ctrl_down,
        caps=caps_lock,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_unpushed_push_menu(self, event: InputEvent, alt_down: bool=False):
    """Navigate branch push targets and open/queue their actions.

    Parameters: self - notes controller; event - private press; alt_down - alt down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down}")
    decision = native.review_module().note_input(
        self, _facade(), "unpushed_push_menu", event.code,
        alt=alt_down,
    )
    print("decision=<route>")
    return decision


