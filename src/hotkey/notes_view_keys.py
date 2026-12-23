"""Key order of the notes browse list."""

from __future__ import annotations

from typing import Any, NamedTuple

from evdev import InputEvent

from .notes_view_advance_keys import (
    advance_note,
    retreat_or_leave_view,
    send_note_with_enter,
)
from .notes_view_assign_keys import (
    adjust_note_agent,
    assign_project_or_tag,
)
from .notes_view_list_keys import (
    edit_or_expand_note,
    filter_or_mark_notes,
    manage_or_dispatch_note,
    move_view_selection,
    sort_or_page_view,
)
from .notes_view_note_keys import (
    configure_note_flags,
    copy_note_or_open_planner,
    edit_note_time,
    open_images_or_export,
    retry_or_schedule_reset,
    start_agent_workflow,
)
from .notes_view_popup_keys import (
    answer_view_popup,
    pick_instance_or_leave_empty_list,
    run_repository_action,
)


class ViewKeyPress(NamedTuple):
    """One browse-list key press with its modifiers and list state."""

    event: InputEvent
    code: int
    shift_down: set[int]
    ctrl_down: bool
    alt_down: bool
    meta_down: bool
    left_ctrl_down: bool | None
    right_ctrl_down: bool
    is_active: bool
    is_history: bool


# The order is part of the behavior: earlier handlers shadow later ones that
# share a key, and popups swallow keys before any list shortcut sees them.
VIEW_KEY_HANDLERS = (
    answer_view_popup,
    run_repository_action,
    pick_instance_or_leave_empty_list,
    open_images_or_export,
    edit_note_time,
    start_agent_workflow,
    retry_or_schedule_reset,
    copy_note_or_open_planner,
    configure_note_flags,
    adjust_note_agent,
    assign_project_or_tag,
    filter_or_mark_notes,
    move_view_selection,
    edit_or_expand_note,
    sort_or_page_view,
    manage_or_dispatch_note,
    advance_note,
    send_note_with_enter,
    retreat_or_leave_view,
)


def view_key_press(
    controller: Any,
    event: InputEvent,
    shift_down: set[int],
    ctrl_down: bool,
    alt_down: bool,
    meta_down: bool,
    left_ctrl_down: bool | None,
    right_ctrl_down: bool,
) -> ViewKeyPress:
    """Combine a key event with its modifiers and the shown list.

    Parameters: controller - notes controller; event - evdev event; shift_down -
        held Shift keys; ctrl_down - Ctrl state; alt_down - Alt state;
        meta_down - Super state; left_ctrl_down - left Ctrl state;
        right_ctrl_down - right Ctrl state.
    Returns: the key press passed to every browse-list handler.
    """
    return ViewKeyPress(
        event=event,
        code=event.code,
        shift_down=shift_down,
        ctrl_down=ctrl_down,
        alt_down=alt_down,
        meta_down=meta_down,
        left_ctrl_down=left_ctrl_down,
        right_ctrl_down=right_ctrl_down,
        # The daily-task list edits notes in the active stash, so it behaves
        # like the active list (is_history False) but is not the main list
        # (is_active False), which only changes back-out navigation.
        is_active=controller.list_kind == "active",
        # The used-notes history and the done-tasks list share the drill-in
        # behavior, so both count as "history" for the view-level key handling.
        is_history=controller.list_kind not in ("active", "daily"),
    )
