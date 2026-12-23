"""Pin which browse-list action wins when several shortcuts share a key."""

import pytest
from evdev import ecodes

from src.hotkey.notes_mode_input import NotesInputMixin
from src.hotkey.notes_keymap import CODEX_INSTANCE_KEYCODE
from tests.notes_key_recorder import KeyRecorder, key_event

SHIFT = {ecodes.KEY_LEFTSHIFT}


def _press(code, *, shift=(), ctrl=False, alt=False, **state):
    """Send one key to the browse-list handler.

    Parameters: code - key code; shift - held Shift keys; ctrl - Ctrl state;
        alt - Alt state; state - controller state overrides.
    Returns: the action reached, or the raw routing decision.
    """
    print(f"code={code} shift={shift} ctrl={ctrl} alt={alt} state={state}")
    fields = {
        "list_kind": "active",
        "notes": ["first", "second"],
        "cursor": 0,
        "reset_scheduling_available": True,
        "_auto_shutdown": object(),
        "_daily_box_shown": False,
        "_marked_ids": set(),
        "_return_paginated": False,
        "_draft_pending": False,
        "_cursor_section": lambda: "todo",
        "_empty_keep_keys": lambda: {ecodes.KEY_ESC},
        **state,
    }
    result = NotesInputMixin._handle_view(
        KeyRecorder(**fields), key_event(code), set(shift), ctrl, alt
    )
    print(result)
    return result


@pytest.mark.parametrize(
    ("code", "modifiers", "expected"),
    [
        (ecodes.KEY_C, {"ctrl": True, "alt": True}, "_copy_selected_to_todo"),
        (ecodes.KEY_C, {"ctrl": True}, "_copy_selected"),
        (ecodes.KEY_C, {}, "_enter_calendar"),
        (ecodes.KEY_T, {"ctrl": True}, "_remove_time"),
        (ecodes.KEY_T, {}, "_enter_time_editor"),
        (ecodes.KEY_V, {"ctrl": True, "shift": SHIFT}, "_open_images_for_selected"),
        (ecodes.KEY_V, {"ctrl": True}, "_paste_from_clipboard"),
        (ecodes.KEY_D, {"ctrl": True}, "_duplicate_selected"),
        (ecodes.KEY_D, {}, "_toggle_daily_view"),
        (ecodes.KEY_S, {"alt": True}, "_toggle_auto_shutdown"),
        (ecodes.KEY_S, {}, "_enter_filter"),
        (ecodes.KEY_G, {"ctrl": True}, "_enter_group_menu"),
        (ecodes.KEY_G, {"shift": SHIFT}, "_enter_tag_menu"),
        (ecodes.KEY_ENTER, {"ctrl": True}, "_select"),
        (ecodes.KEY_ENTER, {"alt": True}, "_promote_todo_to_in_progress_and_agent"),
        (ecodes.KEY_ENTER, {}, "_promote_todo_to_in_progress_and_agent"),
        (ecodes.KEY_ENTER, {"shift": SHIFT}, "_enter_transfer_mode"),
        (ecodes.KEY_ESC, {}, "_esc_close_active_browse"),
        (ecodes.KEY_LEFT, {}, "enter_compose"),
        (ecodes.KEY_F24, {}, (False, None, None)),
    ],
)
def test_modified_key_reaches_its_own_action(code, modifiers, expected):
    """A plain shortcut must not take a chord that has its own action.

    Parameters: code - key code; modifiers - held modifiers; expected - action.
    Returns: None.
    """
    print(f"code={code} modifiers={modifiers} expected={expected}")
    assert _press(code, **modifiers) == expected
    print(None)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"_pending_delete": "id"}, "_handle_delete_confirmation"),
        ({"_pending_paste": "text"}, "_handle_paste_confirmation"),
        ({"_chain_pick": "id"}, "_handle_chain_pick"),
        (
            {"_pending_delete": "id", "_chain_pick": "id", "notes": []},
            "_handle_delete_confirmation",
        ),
        ({"notes": []}, (False, None, None)),
        ({}, "_enter_calendar"),
    ],
)
def test_open_popup_takes_the_key_before_list_shortcuts(state, expected):
    """Popups, then the empty list, must swallow a normal shortcut.

    Parameters: state - controller state; expected - action or decision.
    Returns: None.
    """
    print(f"state={state} expected={expected}")
    assert _press(ecodes.KEY_C, **state) == expected
    print(None)


@pytest.mark.parametrize(
    ("section", "code", "expected"),
    [
        ("in_progress", ecodes.KEY_ENTER, "_open_agent_session"),
        ("in_progress", ecodes.KEY_RIGHT, "_mark_done"),
        ("blocked", ecodes.KEY_RIGHT, "_promote_todo_to_in_progress_route"),
    ],
)
def test_section_selects_the_advance_action(section, code, expected):
    """The section under the cursor must select the advance action.

    Parameters: section - cursor section; code - key code; expected - action.
    Returns: None.
    """
    print(f"section={section} code={code} expected={expected}")
    assert _press(code, _cursor_section=lambda: section) == expected
    print(None)


def test_history_ignores_active_only_shortcuts():
    """Drill-in history must not open the per-note Codex instance menu.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert _press(CODEX_INSTANCE_KEYCODE) == "open_codex_instance_override_menu"
    assert _press(CODEX_INSTANCE_KEYCODE, list_kind="history") == (False, None, None)
    print(None)
