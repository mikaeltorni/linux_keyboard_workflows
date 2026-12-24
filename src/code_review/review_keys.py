"""Key order of the review screen."""

from __future__ import annotations

from typing import Any, NamedTuple

from .controller_skip_session import skip_queued_session
from .queue_confirmation import confirm_empty_reviews
from .review_delivery_keys import (
    answer_pending_completion,
    answer_vibe_confirmation,
    close_review,
    close_while_loading,
    confirm_push_review,
    dismiss_vibe_result,
    skip_required_review,
    start_push,
    swallow_while_busy,
)
from .review_history_keys import (
    choose_delivery,
    keep_history_read_only,
    toggle_published_history,
)
from .review_navigation_keys import (
    decline_file,
    handle_empty_review,
    jump_to_agent,
    move_in_diff,
    skip_completion_review,
    switch_file,
    switch_session,
    switch_worktree,
)
from .review_prompt_keys import (
    answer_decline_prompt,
    answer_skip_prompt,
    approve_edits,
    close_while_preparing,
    swallow_when_inactive,
)


class ReviewKeyPress(NamedTuple):
    """One review key press with its modifiers and resolved review state."""

    code: int
    ctrl_down: bool
    alt_down: bool
    shift_down: bool
    preview: bool = False
    ordered_candidate: Any = None


# The order is part of the behavior: a prompt owns the keyboard before history,
# then delivery, and navigation comes last.
PROMPT_KEY_HANDLERS = (
    swallow_when_inactive,
    answer_skip_prompt,
    close_while_preparing,
    answer_decline_prompt,
    approve_edits,
)
HISTORY_KEY_HANDLERS = (
    toggle_published_history,
    keep_history_read_only,
    choose_delivery,
)
# These need the delivery candidate, which is resolved only when a key gets here.
REVIEW_KEY_HANDLERS = (
    skip_queued_session,
    confirm_empty_reviews,
    confirm_push_review,
    dismiss_vibe_result,
    start_push,
    skip_required_review,
    close_while_loading,
    answer_vibe_confirmation,
    answer_pending_completion,
    close_review,
    swallow_while_busy,
    skip_completion_review,
    switch_worktree,
    switch_session,
    handle_empty_review,
    decline_file,
    jump_to_agent,
    switch_file,
    move_in_diff,
)
