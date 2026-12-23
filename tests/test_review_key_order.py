"""Pin which review action owns a key when several could take it."""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from evdev import ecodes

from src.code_review.controller import CodeReviewController
from src.hotkey.notes_keymap import (
    REVIEW_AGENT_KEYCODE,
    REVIEW_CLOSE_KEYCODE,
    REVIEW_DECLINE_KEYCODE,
    REVIEW_PUSH_KEYCODE,
)
from tests.notes_key_recorder import KeyRecorder

SWALLOWED = (False, None, None)


def _press(code, *, ctrl=False, alt=False, shift=False, **state):
    """Send one key to a review of two files.

    Parameters: code - key code; ctrl - Ctrl state; alt - Alt state; shift -
        Shift state; state - controller state overrides.
    Returns: the raw key decision and the names of the actions called.
    """
    print(f"code={code} ctrl={ctrl} alt={alt} shift={shift} state={state}")
    calls = []

    def action(name, result=None):
        """Build an action that records its call.

        Parameters: name - recorded name; result - value the action returns.
        Returns: the recording action.
        """
        print(f"name={name} result={result}")

        def record(*args, **kwargs):
            """Record one call.

            Parameters: args - positional values; kwargs - named values.
            Returns: the configured result.
            """
            print(f"args={args} kwargs={kwargs}")
            calls.append((name, *args))
            print(result)
            return result

        print(record)
        return record

    fields = {
        "_lock": nullcontext(),
        "active": True,
        "preparing_open": False,
        "loading": False,
        "accepting": False,
        "confirm_accept": False,
        "workspace": SimpleNamespace(
            files=("a", "b"), published_files=(), viewing_published=False
        ),
        "sessions": (),
        "line_index": 1,
        "file_index": 1,
        "pending_completion": None,
        "pending_vibe_complete": None,
        "_skip_prompt": None,
        "_queue_skip_prompt": None,
        "_generation": 1,
        "_decline_generation": None,
        "_edits": (),
        "_push_review": False,
        "_push_candidate": None,
        "_required_close": False,
        "_completion_review": False,
        "_vibe_confirm_ui": False,
        "_vibe_result_visible": False,
        "_file": lambda: ("one", "two", "three"),
        "_current_file_pages_complete": lambda: False,
        "_final_review_push_candidate": lambda: None,
        "_handle_delivery_choice": lambda *args: False,
        "_handle_pending_completion_key": action("complete", "completed"),
        "_present": lambda: None,
        "_mark_current_page_visited": lambda: None,
        **{
            name: action(name, "result")
            for name in (
                "_advance_or_accept",
                "_jump_to_agent",
                "_push_from_close_confirmation",
                "_start_side_push",
                "_switch_file",
                "_switch_session",
                "close",
                "open_editor",
                "request_decline",
            )
        },
        **state,
    }
    result = CodeReviewController.handle_key(
        KeyRecorder(**fields), code, ctrl_down=ctrl, alt_down=alt, shift_down=shift
    )
    print((result, calls))
    return result, calls


@pytest.mark.parametrize(
    ("code", "modifiers", "state", "expected"),
    [
        (ecodes.KEY_ESC, {}, {}, ("result", [("close",)])),
        (ecodes.KEY_ESC, {}, {"active": False}, (SWALLOWED, [])),
        (ecodes.KEY_ESC, {}, {"_decline_generation": 1}, (SWALLOWED, [])),
        (ecodes.KEY_LEFT, {"alt": True}, {}, (SWALLOWED, [("_switch_file", -1)])),
        (ecodes.KEY_DOWN, {"alt": True}, {}, (SWALLOWED, [("_switch_session", 1)])),
        (ecodes.KEY_DOWN, {"alt": True}, {"accepting": True}, (SWALLOWED, [])),
        (REVIEW_AGENT_KEYCODE, {}, {}, (SWALLOWED, [("_jump_to_agent",)])),
        (REVIEW_DECLINE_KEYCODE, {}, {}, (SWALLOWED, [("request_decline",)])),
        (REVIEW_PUSH_KEYCODE, {}, {}, ("result", [("_start_side_push",)])),
        (
            REVIEW_PUSH_KEYCODE,
            {},
            {"_final_review_push_candidate": lambda: "candidate"},
            (SWALLOWED, [("_push_from_close_confirmation", "candidate")]),
        ),
        (ecodes.KEY_ENTER, {}, {"loading": True}, (SWALLOWED, [])),
        (ecodes.KEY_ESC, {}, {"_vibe_result_visible": True}, ((True, None, None), [])),
    ],
)
def test_key_reaches_the_owning_action(code, modifiers, state, expected):
    """Prompts and busy states must win over delivery and navigation.

    Parameters: code - key code; modifiers - held modifiers; state - review
        state; expected - decision and called actions.
    Returns: None.
    """
    print(f"code={code} modifiers={modifiers} state={state} expected={expected}")
    assert _press(code, **modifiers, **state) == expected
    print(None)


@pytest.mark.parametrize(
    ("candidate", "code", "forwarded"),
    [
        ("candidate", REVIEW_CLOSE_KEYCODE, ecodes.KEY_ENTER),
        (None, REVIEW_CLOSE_KEYCODE, REVIEW_CLOSE_KEYCODE),
        (None, ecodes.KEY_ENTER, ecodes.KEY_ENTER),
        ("candidate", ecodes.KEY_ESC, ecodes.KEY_ESC),
    ],
)
def test_pending_completion_receives_the_key(candidate, code, forwarded):
    """The close key must finish without a push only when a push is offered.

    Parameters: candidate - offered push; code - pressed key; forwarded - key
        given to the pending completion.
    Returns: None.
    """
    print(f"candidate={candidate} code={code} forwarded={forwarded}")
    result = _press(
        code,
        pending_completion="note",
        _final_review_push_candidate=lambda: candidate,
    )
    assert result == ("completed", [("complete", forwarded)])
    print(None)
