"""Forward project and backlog keys to the native notes controller."""
from __future__ import annotations

from evdev import InputEvent

from .. import native
from ..key_routing import UNHANDLED
from ..lazy_facade import facade_loader
from .notes_project_keys import PROJECT_KEY_HANDLERS, ProjectKeyPress

_facade = facade_loader(__package__, "notes_mode_input")


def _impl_NotesInputMixin__handle_project(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False, shift_down: set[int] | None=None, left_alt_down: bool | None=None, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False, meta_down: bool=False):
    """Route keys inside the project selector submenu.

    ↑/↓ move the selector, Alt+↑/↓ reorder one row, Ctrl+Alt+↑/↓
    reorder to the top/bottom, →/Enter assign, and 1-9/0 assign a slot.
    Left Ctrl+Left Shift+Left Alt+1-9/0 and Right Ctrl+1-9/0 assign a
    workspace, a adds a new project, F2 edits the selected one, Del arms a
    red type-the-project-name confirmation that removes the definition (and
    strips note/group/filter refs) only when the typed name matches exactly,
    N opens the deterministic repository rename editor (Notes tag unchanged),
    M arms a merge of the highlighted project (pick destination then
    confirm popup; Esc cancels with no data change), p generates/updates
    its NOTES-repo system-prompt Markdown and copies the body to the
    clipboard, Ctrl+P updates without clipboard, i compresses the project's
    notes into a comprehensive key-features list (Qwen Flash) on the
    clipboard, Ctrl+I copies the full raw project history without LLM
    compression, Shift+Z runs dispatch skills against the highlighted
    project (skills → context → launch, no project stage), and
    ←/Esc/Backspace go back without changes.

    Parameters: self - Notes controller; event - key event; alt_down - Alt state;
        ctrl_down - Ctrl state; shift_down - held Shift keys; left_alt_down - Left Alt state;
        left_ctrl_down - Left Ctrl state; right_ctrl_down - Right Ctrl state; meta_down - Super state.
    Returns: the routing decision for the pressed key.
    """
    return native.review_module().project_input(
        self, ProjectKeyPress, PROJECT_KEY_HANDLERS, UNHANDLED, event,
        alt_down, ctrl_down, shift_down, left_alt_down, left_ctrl_down,
        right_ctrl_down, meta_down,
    )


def _impl_NotesInputMixin__handle_github_activity(self, event: InputEvent):
    """Close the read-only GitHub activity log back to projects.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "github_activity", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_merge_confirmation(self, event: InputEvent):
    """Resolve or cancel the project-merge confirmation popup.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "project_merge_confirmation", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_delete_confirmation(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Resolve, cancel, or edit the type-name project delete confirmation.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "project_delete_confirmation", event.code, shift=shift_down, ctrl=ctrl_down, caps=caps_lock
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_export(self, event: InputEvent):
    """Handle the project-export compress progress/result screen.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "project_export", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_prompt(self, event: InputEvent):
    """Handle the project-prompt progress/result screen.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "project_prompt", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_original_restore_confirmation(self, event):
    """Resolve or cancel a pending F9 restore-original confirmation.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "original_restore_confirmation", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_goal_refinement(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool):
    """Route clarification entry and text-only acceptance keys.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; alt_down - alt down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "goal_refinement", event.code, shift=shift_down, ctrl=ctrl_down, alt=alt_down, caps=caps_lock
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_task_split(self, event: InputEvent):
    """Accept a ready split with Enter or close it without changing notes.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    decision = native.review_module().note_input(
        self, _facade(), "task_split", event.code,
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_backlog_review(self, event: InputEvent, ctrl_down: bool, alt_down: bool, shift_down: set[int]):
    """Navigate the captured todo queue or start one AI review action.

    Parameters: self - notes controller; event - private press; ctrl_down - ctrl down state; alt_down - alt down state; shift_down - shift down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> ctrl_down={ctrl_down} alt_down={alt_down} shift_down={shift_down}")
    decision = native.review_module().note_input(
        self, _facade(), "backlog_review", event.code, ctrl=ctrl_down, alt=alt_down, shift=shift_down
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_task_split_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool):
    """Edit, submit, or cancel the centered task-split revision prompt.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; alt_down - alt down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "task_split_prompt", event.code, shift=shift_down, ctrl=ctrl_down, alt=alt_down, caps=caps_lock
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the project config submenu.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "project_config", event.code, shift=shift_down, ctrl=ctrl_down, caps=caps_lock
    )
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_rename(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Edit, submit, or cancel the dedicated project rename screen.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    decision = native.review_module().note_input(
        self, _facade(), "project_rename", event.code, shift=shift_down, ctrl=ctrl_down, caps=caps_lock
    )
    print("decision=<route>")
    return decision
