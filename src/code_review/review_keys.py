"""Bridge the controller's lazy review phases to the native key handlers."""

from __future__ import annotations

from typing import Any, NamedTuple

from ..key_routing import UNHANDLED
from ..lazy_facade import facade_loader
from .controller_skip import current_prompt, handle_skip_key
from .controller_skip_queue import QueueSkipPrompt, handle_queue_skip_key
from .controller_skip_session import skip_queued_session
from .queue_confirmation import confirm_empty_reviews

# The controller and keymap import each other during service startup.
_facade = facade_loader(__package__, "controller")
_keymap = facade_loader(f"{__package__.rpartition('.')[0]}.hotkey", "notes_keymap")
CONSUMED = (False, None, None)
FORWARDED = (True, None, None)


class ReviewKeyPress(NamedTuple):
    """One review key press with its modifiers and resolved review state."""

    code: int
    ctrl_down: bool
    alt_down: bool
    shift_down: bool
    preview: bool = False
    ordered_candidate: Any = None
