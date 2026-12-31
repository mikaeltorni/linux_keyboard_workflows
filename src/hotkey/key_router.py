"""Run the step that native code chooses for each keyboard event.

``rust/src/hotkey/router.rs`` decides who handles a key. This module tells it
which overlays are open and runs the chosen action on the controllers.

Nothing here prints: it runs on the grabbed input thread, where a blocked
stdout would freeze typing on the whole desktop.

Components:
    - route_event: handle one event and return the decision.
    - Mode, Step: numbers shared with Rust.
"""

from __future__ import annotations

import time
from enum import IntEnum

from evdev import ecodes

from . import notes_keymap
from .wheel_direction import parse_wheel_direction

_FORWARD = (True, None, None)
_SWALLOW = (False, None, None)


class Mode:
    """Bits describing the open overlays, as in the Rust ``mode`` module."""

    NOTES = 1
    REVIEW = 1 << 1
    EDITING_QUESTION = 1 << 2
    HOVER = 1 << 3
    LIVE_HOVER = 1 << 4
    SECTION_KEY = 1 << 5
    TRIGGER = 1 << 6
    HISTORY = 1 << 7
    HISTORY_PENDING = 1 << 8
    COPY_PENDING = 1 << 9
    REVIEW_PREPARING = 1 << 10
    REVIEW_CARD = 1 << 11
    HELP = 1 << 12
    BIND = 1 << 13
    SEARCH = 1 << 14
    COMMAND = 1 << 15
    HAS_NOTES = 1 << 16
    CAPTURING = 1 << 17
    TYPED = 1 << 18
    SUGGESTIONS = 1 << 19
    CONSOLE_KEY = 1 << 20
    QUESTION_KEY = 1 << 21
    REVIEW_KEY = 1 << 22


Step = IntEnum(
    "Step",
    "FORWARD SWALLOW CONTINUE HISTORY CANCEL_HISTORY CANCEL_HISTORY_FORWARD "
    "CONFIRM_COPY CANCEL_COPY CLOSE_REVIEW CLOSE_PREPARING DISMISS_CARD RESET "
    "RESET_FORWARD SKIP_WALKTHROUGH SKIP_QUEUE REVIEW_KEY NOTES HELP BIND SEARCH "
    "COMMAND BRAIN_DUMP CONSOLE ACCEPT START_CAPTURE RESTART_CAPTURE "
    "CAPTURE_ACTION CAPTURE_CHARACTER",
    start=0,
)


def route_event(router, event):
    """Handle one input event.

    Parameters: router - the event router; event - input from a grabbed device.
    Returns: forward flag, optional binding and optional keys to flush.
    """
    router.drain_external_edit_completion()
    router.drain_agent_monitor_refresh()
    if event.type != ecodes.EV_KEY:
        return _route_wheel(router, parse_wheel_direction(event))
    keys = router._modifiers
    question = router._context.question
    modes = (
        (router.in_notes_mode and Mode.NOTES)
        | (router.in_review_mode and Mode.REVIEW)
        | (question.editing and Mode.EDITING_QUESTION)
        | (bool(router._acc_hover_target) and Mode.HOVER)
    )
    console = notes_keymap.console_function_key_action(event.code) if event.value == 1 else None
    console_flags = Mode.CONSOLE_KEY if console else 0
    if console == "code_question":
        console_flags |= Mode.QUESTION_KEY
    elif console == "review_title":
        console_flags |= Mode.REVIEW_KEY
    if console and router._acc_hover_target and time.monotonic() < router._acc_hover_expiry:
        console_flags |= Mode.LIVE_HOVER
    step = keys.begin(event, modes | console_flags)
    if step != Step.CONTINUE:
        return _SWALLOW if step else _FORWARD
    if question.consume(event, keys, router.translator):
        return _SWALLOW
    if (
        event.value == 1
        and event.code in (ecodes.KEY_ESC, notes_keymap.QUEUED_REVIEW_OPEN_KEYCODE)
        and getattr(getattr(router._review, "queued_review_hint", None), "timer", None) is not None
        and router._maybe_handle_queued_review_hint(event)
    ):
        return _SWALLOW
    resume = 0
    while True:
        step = keys.route(event, _open_modes(router, event.code) | console_flags, resume)
        if step <= Step.SWALLOW:
            return _SWALLOW if step else _FORWARD
        if step == Step.CONSOLE:
            decision = router._maybe_handle_console_function_key(event, console)
            resume = 4
        else:
            action, resume = _ACTIONS[step]
            decision = action(router, event)
        # An action with no resume point always settles the key.
        if decision is not None or resume is None:
            return decision


def _route_wheel(router, direction):
    """Send a wheel step to the open overlay, and other motion to the desktop.

    Parameters: router - the event router; direction - "up", "down" or None.
    Returns: the decision.
    """
    if direction is None or router._modifiers.meta_pressed:
        return _FORWARD
    if router._prompt_history_active:
        router._scroll_focused_prompt_history(3 if direction == "down" else -3)
        return _SWALLOW
    return router._handle_wheel_event(direction) or _FORWARD


def _open_modes(router, code: int) -> int:
    """Describe the open overlays and the pressed key for native code.

    Parameters: router - the event router; code - the pressed key.
    Returns: the ``Mode`` bits.
    """
    review, notes, context = router._review, router._notes, router._context
    bind, search = router._bind_directory, router._saved_command_search
    modes = Mode.SUGGESTIONS if router.show_sequence_overlay else 0
    if code in router.section_keycodes:
        modes |= Mode.SECTION_KEY | Mode.TRIGGER
    elif router.section_chars and router.translator.keycode_to_char(code) in router.section_chars:
        modes |= Mode.TRIGGER
    if context.active:
        modes |= Mode.CAPTURING
    if context.buffer:
        modes |= Mode.TYPED
    if review is not None:
        if review.active:
            modes |= Mode.REVIEW
            if getattr(review, "input_passthrough", False) is True:
                modes |= Mode.REVIEW_CARD
        if getattr(review, "preparing_open", False) is True:
            modes |= Mode.REVIEW_PREPARING
    if notes is not None:
        modes |= Mode.HAS_NOTES | Mode.NOTES if notes.active else Mode.HAS_NOTES
    if router._prompt_history_active:
        modes |= Mode.HISTORY
    if router._prompt_history_pending:
        modes |= Mode.HISTORY_PENDING
    if router._pending_focused_prompt_copy_title is not None:
        modes |= Mode.COPY_PENDING
    if router._section_help_active:
        modes |= Mode.HELP
    if bind is not None and bind.active:
        modes |= Mode.BIND
    if search is not None and search.active:
        modes |= Mode.SEARCH
    if router._command_mode.active:
        modes |= Mode.COMMAND
    return modes


def _cancel_history(router, event):
    """Close the prompt history and drop the key.

    Parameters: router - the event router; event - the key event.
    Returns: the decision.
    """
    router._close_focused_prompt_history()
    return _SWALLOW


def _cancel_history_forward(router, event):
    """Close the prompt history and keep the key.

    Parameters: router - the event router; event - the key event.
    Returns: the decision.
    """
    router._close_focused_prompt_history()
    return router._forward(event)


def _close_review(router, event):
    """Close the review that is still loading.

    Parameters: router - the event router; event - the key event.
    Returns: the review's decision.
    """
    return router._review.close()


def _close_preparing(router, event):
    """Close the loading review so that the section key can start a capture.

    Parameters: router - the event router; event - the key event.
    Returns: None, to ask again.
    """
    router._review.close()


def _dismiss_card(router, event):
    """Close the review result card so that the section key can start a capture.

    Parameters: router - the event router; event - the key event.
    Returns: None, to ask again.
    """
    router.log_entry("event_router.py_dismiss_review_result_for_section", keycode=event.code)
    router._review.close()


def _reset(router, event):
    """Cancel the capture and drop the key.

    Parameters: router - the event router; event - the key event.
    Returns: the decision.
    """
    router.log_entry("event_router.py_capture_cancelled", keycode=event.code)
    router._reset()
    return _SWALLOW


def _reset_forward(router, event):
    """Cancel the capture and send the key.

    Parameters: router - the event router; event - the key event.
    Returns: the decision.
    """
    router._reset()
    return router._forward(event)


def _skip_queue(router, event):
    """Skip the whole review queue when that is allowed.

    Parameters: router - the event router; event - the key event.
    Returns: the review's decision.
    """
    if router._review.queue_skip_enabled():
        return router._review.skip_queue()
    return _review_key(router, event)


def _review_key(router, event):
    """Send a key to the open review.

    Parameters: router - the event router; event - the key event.
    Returns: the review's decision.
    """
    keys = router._modifiers
    return router._review.handle_key(
        event.code,
        shift_down=bool(keys.shift_down),
        ctrl_down=keys.ctrl_pressed,
        alt_down=keys.alt_pressed,
    )


def _notes(router, event):
    """Send a key to the open notes list or editor.

    Parameters: router - the event router; event - the key event.
    Returns: the decision.
    """
    keys = router._modifiers
    return router._notes.handle(
        event,
        shift_down=keys.shift_down,
        ctrl_down=keys.ctrl_pressed,
        alt_down=keys.alt_pressed,
        meta_down=keys.meta_pressed,
        left_alt_down=keys.left_alt_pressed,
        left_ctrl_down=keys.left_ctrl_pressed,
        right_ctrl_down=keys.right_ctrl_pressed,
        caps_lock=keys.caps_lock,
        forwarded_down=keys.forwarded_down,
        forward=router._forward,
    )


def _text_mode(name: str):
    """Choose the overlay that takes typed text.

    Parameters: name - the router attribute that holds the overlay.
    Returns: the action that sends a key to it.
    """
    def action(router, event):
        """Send a key to the overlay.

        Parameters: router - the event router; event - the key event.
        Returns: the decision.
        """
        keys = router._modifiers
        return getattr(router, name).handle(
            event,
            shift_down=keys.shift_down,
            ctrl_down=keys.ctrl_pressed,
            caps_lock=keys.caps_lock,
            forwarded_down=keys.forwarded_down,
            forward=router._forward,
        )
    return action


def _restart_capture(router, event):
    """Start the capture again with nothing typed.

    Parameters: router - the event router; event - the section key event.
    Returns: the decision.
    """
    router.log_entry("event_router.py_capture_section_restart", keycode=event.code)
    router._reset()
    return router._start_capture(event.code)


def _capture_action(router, event):
    """Try the actions bound to a captured key, then type it.

    Parameters: router - the event router; event - the key event.
    Returns: the decision.
    """
    code = event.code
    decision = None
    if code == ecodes.KEY_LEFT and router._modifiers.ctrl_pressed:
        decision = router._maybe_open_todo_quick_compose()
    if decision is None:
        decision = router._maybe_open_review(code)
    # Home acts on the note of the focused console. Without such a note it
    # opens the notes list like the other keys.
    if decision is None and code in notes_keymap.SECTION_WINDOW_NOTE_ACTION_KEYCODES:
        decision = router._maybe_run_window_note_action(code)
    for attempt in (router._maybe_open_section_help, router._maybe_open_notes,
                    router._maybe_navigate_suggestions):
        if decision is None:
            decision = attempt(code)
    return _capture_character(router, event) if decision is None else decision


def _capture_character(router, event):
    """Add the key's character to the capture.

    Parameters: router - the event router; event - the key event.
    Returns: the decision.
    """
    return router._capture_character(event.code)


# Each step's action, and where native code resumes when it returns None.
_ACTIONS = {
    Step.HISTORY: (lambda router, event: router._handle_focused_prompt_history(event), None),
    Step.CANCEL_HISTORY: (_cancel_history, None),
    Step.CANCEL_HISTORY_FORWARD: (_cancel_history_forward, None),
    Step.CONFIRM_COPY: (lambda router, event: router._settle_focused_prompt_copy(True), None),
    Step.CANCEL_COPY: (lambda router, event: router._settle_focused_prompt_copy(False), None),
    Step.CLOSE_REVIEW: (_close_review, None),
    Step.CLOSE_PREPARING: (_close_preparing, 1),
    Step.DISMISS_CARD: (_dismiss_card, 2),
    Step.RESET: (_reset, None),
    Step.RESET_FORWARD: (_reset_forward, None),
    Step.SKIP_WALKTHROUGH: (lambda router, event: router._review.skip_walkthrough(), None),
    Step.SKIP_QUEUE: (_skip_queue, None),
    Step.REVIEW_KEY: (_review_key, None),
    Step.NOTES: (_notes, None),
    Step.HELP: (lambda router, event: router._handle_section_help(event), None),
    Step.BIND: (_text_mode("_bind_directory"), None),
    Step.SEARCH: (_text_mode("_saved_command_search"), None),
    Step.COMMAND: (_text_mode("_command_mode"), None),
    Step.BRAIN_DUMP: (lambda router, event: router._open_global_brain_dump(), 3),
    Step.ACCEPT: (lambda router, event: router._handle_enter(event), None),
    Step.START_CAPTURE: (lambda router, event: router._start_capture(event.code), None),
    Step.RESTART_CAPTURE: (_restart_capture, None),
    Step.CAPTURE_ACTION: (_capture_action, None),
    Step.CAPTURE_CHARACTER: (_capture_character, None),
}
