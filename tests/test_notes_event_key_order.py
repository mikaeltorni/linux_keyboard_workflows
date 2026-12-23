"""Pin the order of hold policy, global shortcuts, and screen routing."""

import pytest
from evdev import ecodes

from src.hotkey.notes_keymap import BRAIN_DUMP_KEYCODE, HELP_KEYCODE
from src.hotkey.notes_mode_input import NotesInputMixin
from tests.notes_key_recorder import KeyRecorder, key_event

SWALLOWED = (False, None, None)


def _press(code, *, value=1, ctrl=False, alt=False, forwarded=None, forward=None, **state):
    """Send one event to the notes dispatcher.

    Parameters: code - key code; value - press state; ctrl - Ctrl state; alt -
        Alt state; forwarded - keys already forwarded; forward - forwarding
        callback; state - controller state overrides.
    Returns: the action reached, or the raw routing decision.
    """
    print(f"code={code} value={value} ctrl={ctrl} alt={alt} state={state}")
    fields = {
        "active": True,
        "mode": "view",
        "list_kind": "active",
        "logger": KeyRecorder(),
        "_goal_accept_enter_held": False,
        "_browse_move_fired": set(),
        "_browse_move_press_depth": {},
        "_browse_move_cool_until": {},
        "_browse_move_suppression_logged": set(),
        "_sweep_code": None,
        "_external_edit_in_progress": False,
        "_is_browse_collection_move_key": lambda *args, **kwargs: False,
        "_autorepeat_allowed": lambda *args, **kwargs: True,
        "_text_entry_active": lambda: False,
        **state,
    }
    result = NotesInputMixin.handle(
        KeyRecorder(**fields),
        key_event(code, value),
        set(),
        ctrl,
        alt,
        forwarded_down=forwarded,
        forward=forward,
    )
    print(result)
    return result


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("view", "_handle_view"),
        ("compose", "_handle_compose"),
        ("text_edit", "_handle_text_edit"),
        ("project", "_handle_project"),
        ("project_config", "_handle_project_config"),
        ("clone_setup", "_handle_clone_setup"),
        ("worktree_diff", "_handle_worktree_diff"),
        ("codex_instance", "_handle_codex_instance"),
    ],
)
def test_plain_key_reaches_the_open_screen(mode, expected):
    """A key without a global meaning must reach the open screen.

    Parameters: mode - open screen; expected - screen handler.
    Returns: None.
    """
    print(f"mode={mode} expected={expected}")
    assert _press(ecodes.KEY_Q, mode=mode) == expected
    print(None)


@pytest.mark.parametrize(
    ("press", "expected"),
    [
        ({"code": ecodes.KEY_ESC, "ctrl": True}, "suspend_session"),
        ({"code": ecodes.KEY_ESC}, "_handle_view"),
        ({"code": ecodes.KEY_LEFT, "ctrl": True}, "enter_todo_quick_compose"),
        ({"code": BRAIN_DUMP_KEYCODE, "alt": True}, "enter_brain_dump_compose"),
        ({"code": HELP_KEYCODE}, "_enter_help"),
        ({"code": HELP_KEYCODE, "mode": "help"}, "_exit_help"),
        ({"code": ecodes.KEY_F, "ctrl": True}, "_toggle_search"),
        ({"code": ecodes.KEY_F, "ctrl": True, "mode": "compose"}, SWALLOWED),
        (
            {"code": ecodes.KEY_ESC, "ctrl": True, "_date_editor_popup": "event"},
            "_handle_date_editor_popup",
        ),
        (
            {"code": ecodes.KEY_Q, "mode": "project", "_pending_project_delete": "id"},
            "_handle_project_delete_confirmation",
        ),
        (
            {"code": HELP_KEYCODE, "_external_edit_in_progress": True},
            "_handle_view",
        ),
    ],
)
def test_global_shortcut_order(press, expected):
    """Popups, then global shortcuts, must win over the open screen.

    Parameters: press - key and state; expected - action.
    Returns: None.
    """
    print(f"press={press} expected={expected}")
    assert _press(**press) == expected
    print(None)


@pytest.mark.parametrize(
    "state",
    [
        {"active": False},
        {"value": 2, "_sweep_code": ecodes.KEY_Q},
        {"value": 2, "_autorepeat_allowed": lambda *args, **kwargs: False},
        {"value": 0},
        {"code": ecodes.KEY_ENTER, "_goal_accept_enter_held": True},
    ],
)
def test_policy_swallows_the_event_before_any_screen(state):
    """Inactive, repeated, and released keys must not reach a screen.

    Parameters: state - event and controller state.
    Returns: None.
    """
    print(f"state={state}")
    assert _press(**{"code": ecodes.KEY_Q, **state}) == SWALLOWED
    print(None)


def test_release_of_a_forwarded_key_is_forwarded():
    """A key forwarded before notes opened must also be released outside.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    forward = lambda event: ("forwarded", event.code)
    code = ecodes.KEY_Q
    assert _press(code, value=0, forwarded={code}, forward=forward) == ("forwarded", code)
    assert _press(code, value=0, forwarded=set(), forward=forward) == SWALLOWED
    print(None)
