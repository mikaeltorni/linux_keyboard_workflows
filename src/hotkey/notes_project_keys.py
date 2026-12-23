"""Key order of the notes project-menu screen."""

from __future__ import annotations

from typing import NamedTuple

from evdev import InputEvent

from .notes_project_action_keys import (
    assign_project_or_leave,
    choose_codex_instance,
    edit_project,
    move_project_selection,
    open_project_tool,
    pick_merge_destination,
)
from .notes_project_placement_keys import (
    assign_monitor_or_tile,
    assign_project_workspace,
    clear_project_placement,
)


class ProjectKeyPress(NamedTuple):
    """One project-menu key press with resolved left modifiers and merge state."""

    event: InputEvent
    code: int
    alt_down: bool
    ctrl_down: bool
    shift_down: set[int] | None
    left_alt: bool
    left_ctrl: bool
    right_ctrl_down: bool
    meta_down: bool
    shifts: set[int]
    pending_merge: dict | None


# The order is part of the behavior: the merge destination pick owns every key,
# and workspace chords come before the plain-digit project slots.
PROJECT_KEY_HANDLERS = (
    pick_merge_destination,
    choose_codex_instance,
    assign_project_workspace,
    assign_monitor_or_tile,
    clear_project_placement,
    move_project_selection,
    edit_project,
    open_project_tool,
    assign_project_or_leave,
)
