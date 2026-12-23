"""Key order of the notes composer screen."""

from __future__ import annotations

from typing import NamedTuple

from evdev import InputEvent

from .notes_compose_assign_keys import (
    assign_project_or_toggle_notification,
    choose_draft_agent_or_tag,
)
from .notes_compose_draft_keys import (
    edit_compose_text,
    open_images_or_toggle_event,
    save_or_rank_draft,
    toggle_draft_flags,
)
from .notes_compose_time_keys import (
    adjust_time_field,
    select_time_field,
    toggle_deadline_or_schedule,
)


class ComposeKeyPress(NamedTuple):
    """One composer key press with its modifiers."""

    event: InputEvent
    code: int
    shift_down: set[int]
    ctrl_down: bool
    alt_down: bool
    caps_lock: bool
    meta_down: bool
    left_ctrl_down: bool | None
    right_ctrl_down: bool


# The order is part of the behavior: chords come before the text editor, which
# takes every key that is left.
COMPOSE_KEY_HANDLERS = (
    save_or_rank_draft,
    toggle_deadline_or_schedule,
    open_images_or_toggle_event,
    toggle_draft_flags,
    choose_draft_agent_or_tag,
    assign_project_or_toggle_notification,
    select_time_field,
    adjust_time_field,
    edit_compose_text,
)
