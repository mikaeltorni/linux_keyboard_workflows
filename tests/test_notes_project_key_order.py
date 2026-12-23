"""Pin which project-menu action wins when several share a key."""

from types import SimpleNamespace

import pytest
from evdev import ecodes

from src.hotkey.notes_keymap import (
    CLONE_MENU_KEYCODE,
    MERGE_PROJECT_KEYCODE,
    PROJECT_ACTIVITY_LOG_KEYCODE,
    PROJECT_TRELLO_KEYCODE,
    PROJECT_VIBE_KEYCODE,
)
from src.hotkey.notes_mode_input import NotesInputMixin
from tests.notes_key_recorder import KeyRecorder, key_event

SHIFT = {ecodes.KEY_LEFTSHIFT}
SWALLOWED = (False, None, None)


def _press(code, *, shift=(), ctrl=False, alt=False, **state):
    """Send one key to the project menu holding two projects.

    Parameters: code - key code; shift - held Shift keys; ctrl - Ctrl state;
        alt - Alt state; state - controller state overrides.
    Returns: the action reached or raw decision, and the controller.
    """
    print(f"code={code} shift={shift} ctrl={ctrl} alt={alt} state={state}")
    fields = {
        "_projects": [
            SimpleNamespace(id="one", workspace=1),
            SimpleNamespace(id="two", workspace=2),
        ],
        "_project_cursor": 0,
        "overlay": KeyRecorder(),
        "logger": KeyRecorder(),
        **state,
    }
    controller = KeyRecorder(**fields)
    result = NotesInputMixin._handle_project(
        controller, key_event(code), alt_down=alt, ctrl_down=ctrl, shift_down=set(shift)
    )
    print((result, controller))
    return result, controller


@pytest.mark.parametrize(
    ("code", "modifiers", "expected"),
    [
        (ecodes.KEY_1, {}, "_assign_project"),
        (ecodes.KEY_ENTER, {}, "_assign_project"),
        (ecodes.KEY_DELETE, {}, "_arm_project_delete"),
        (ecodes.KEY_A, {}, "_enter_project_config"),
        (ecodes.KEY_F2, {}, "_enter_project_config"),
        (ecodes.KEY_H, {}, "_toggle_project_hidden"),
        (PROJECT_VIBE_KEYCODE, {}, "_toggle_project_vibe"),
        (PROJECT_ACTIVITY_LOG_KEYCODE, {}, "_enter_github_activity"),
        (CLONE_MENU_KEYCODE, {}, "_enter_clone_menu"),
        (PROJECT_TRELLO_KEYCODE, {}, "_enter_trello_menu"),
        (MERGE_PROJECT_KEYCODE, {}, "_arm_project_merge"),
        (ecodes.KEY_P, {"ctrl": True}, "_start_project_prompt"),
        (ecodes.KEY_Z, {"shift": SHIFT}, "_enter_dispatch_prompt_for_project"),
        (ecodes.KEY_I, {}, "_export_project_notes"),
        (ecodes.KEY_DOWN, {"alt": True}, "_reorder_selected_project"),
        (ecodes.KEY_ESC, {}, "_leave_project_menu"),
        (ecodes.KEY_F24, {}, SWALLOWED),
    ],
)
def test_menu_key_reaches_its_action(code, modifiers, expected):
    """Each project-menu key must run its own action.

    Parameters: code - key code; modifiers - held modifiers; expected - action.
    Returns: None.
    """
    print(f"code={code} modifiers={modifiers} expected={expected}")
    assert _press(code, **modifiers)[0] == expected
    print(None)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (ecodes.KEY_ENTER, "_pick_project_merge_destination"),
        (ecodes.KEY_ESC, "_cancel_project_merge"),
        (ecodes.KEY_DELETE, SWALLOWED),
        (ecodes.KEY_1, SWALLOWED),
        (ecodes.KEY_A, SWALLOWED),
    ],
)
def test_merge_destination_pick_owns_every_key(code, expected):
    """Edits must not run while a merge destination is being picked.

    Parameters: code - key code; expected - action.
    Returns: None.
    """
    print(f"code={code} expected={expected}")
    merge = {"stage": "pick_dest"}
    assert _press(code, _pending_project_merge=merge)[0] == expected
    print(None)


@pytest.mark.parametrize(
    ("code", "start", "end"),
    [
        (ecodes.KEY_DOWN, 0, 1),
        (ecodes.KEY_DOWN, 1, 0),
        (ecodes.KEY_UP, 1, 0),
        (ecodes.KEY_UP, 0, 1),
    ],
)
def test_plain_arrows_wrap_the_selection(code, start, end):
    """Up and Down must move the selection and wrap at both ends.

    Parameters: code - arrow key; start - cursor before; end - cursor after.
    Returns: None.
    """
    print(f"code={code} start={start} end={end}")
    result, controller = _press(code, _project_cursor=start)
    assert (result, controller._project_cursor) == (SWALLOWED, end)
    print(None)
