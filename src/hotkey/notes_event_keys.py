"""Key order of the notes-mode event dispatcher."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from evdev import InputEvent

from .notes_mode_constants import RouteDecision
from .notes_event_global_keys import (
    answer_project_confirmation,
    cycle_project,
    filter_workspace_or_show_worktrees,
    open_event_popup,
    open_quick_capture,
    toggle_help_or_search,
    use_date_popup_or_suspend,
)
from .notes_event_repeat_keys import (
    limit_held_key,
    settle_key_release,
)
from .notes_event_screen_keys import (
    route_agent_screen,
    route_browse_list,
    route_note_screen,
    route_project_screen,
    route_project_setup_screen,
)


class NotesKeyEvent(NamedTuple):
    """One notes-mode key event with its modifiers and forwarding state."""

    event: InputEvent
    shift_down: set[int]
    ctrl_down: bool
    alt_down: bool
    meta_down: bool
    left_alt_down: bool | None
    left_ctrl_down: bool | None
    right_ctrl_down: bool
    caps_lock: bool
    forwarded_down: set[int] | None
    forward: Callable[[InputEvent], RouteDecision] | None


# The order is part of the behavior: hold policy runs before every shortcut,
# global shortcuts before the open screen, and the browse list comes last.
NOTES_EVENT_HANDLERS = (
    settle_key_release,
    limit_held_key,
    use_date_popup_or_suspend,
    cycle_project,
    open_quick_capture,
    toggle_help_or_search,
    filter_workspace_or_show_worktrees,
    answer_project_confirmation,
    open_event_popup,
    route_note_screen,
    route_project_screen,
    route_project_setup_screen,
    route_agent_screen,
    route_browse_list,
)
