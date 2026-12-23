"""Pin which composer action wins when several share a key."""

import pytest
from evdev import ecodes

from src.hotkey.notes_keymap import (
    MODEL_CLEAR_KEYCODE,
    MODEL_CYCLE_BACK_KEYCODE,
    MODEL_PROVIDER_FWD_KEYCODE,
    REASONING_EFFORT_UP_KEYCODE,
)
from src.hotkey.notes_mode_input import NotesInputMixin
from tests.notes_key_recorder import KeyRecorder, key_event

SHIFT = {ecodes.KEY_LEFTSHIFT}
SWALLOWED = (False, None, None)


def _press(code, *, shift=(), ctrl=False, alt=False, meta=False, **state):
    """Send one key to the composer.

    Parameters: code - key code; shift - held Shift keys; ctrl - Ctrl state;
        alt - Alt state; meta - Super state; state - controller state.
    Returns: the action reached or raw decision, and the characters inserted.
    """
    print(f"code={code} shift={shift} ctrl={ctrl} alt={alt} meta={meta}")
    typed = []
    editor = KeyRecorder(apply_editing_key=lambda *args: None, insert=typed.append)
    fields = {
        "_editor": editor,
        "logger": KeyRecorder(),
        "overlay": KeyRecorder(),
        "_event_value": None,
        "_deadline_value": None,
        "_notify_before_value": None,
        "_compose_time_focus": None,
        "_resolve_char": lambda code, shift, caps: chr(code),
        **state,
    }
    result = NotesInputMixin._handle_compose(
        KeyRecorder(**fields), key_event(code), set(shift), ctrl, alt, False, meta
    )
    print((result, typed))
    return result, typed


@pytest.mark.parametrize(
    ("code", "modifiers", "expected"),
    [
        (ecodes.KEY_ENTER, {}, "_save_compose"),
        (ecodes.KEY_ENTER, {"shift": SHIFT}, SWALLOWED),
        (ecodes.KEY_ESC, {}, "_save_compose"),
        (ecodes.KEY_P, {"ctrl": True}, "_enter_project_menu"),
        (ecodes.KEY_U, {"ctrl": True}, "_enter_agent_preset_pick"),
        (ecodes.KEY_I, {"ctrl": True}, "_open_images_for_compose"),
        (ecodes.KEY_1, {"ctrl": True, "meta": True}, "_apply_compose_agent_preset_by_slot"),
        (ecodes.KEY_1, {"alt": True}, "_assign_compose_tag_by_slot"),
        (MODEL_CYCLE_BACK_KEYCODE, {"alt": True}, "_cycle_compose_model"),
        (MODEL_CLEAR_KEYCODE, {"alt": True}, "_clear_compose_model"),
        (MODEL_PROVIDER_FWD_KEYCODE, {"alt": True}, "_skip_compose_provider"),
        (REASONING_EFFORT_UP_KEYCODE, {"alt": True}, "_nudge_compose_reasoning_effort"),
        (ecodes.KEY_D, {"ctrl": True}, SWALLOWED),
    ],
)
def test_chord_wins_over_typing(code, modifiers, expected):
    """A composer chord must act without inserting its character.

    Parameters: code - key code; modifiers - held modifiers; expected - action.
    Returns: None.
    """
    print(f"code={code} modifiers={modifiers} expected={expected}")
    result, typed = _press(code, **modifiers)
    assert result == expected
    assert typed == (["\n"] if code == ecodes.KEY_ENTER and "shift" in modifiers else [])
    print(None)


@pytest.mark.parametrize(
    "code",
    [
        ecodes.KEY_P,
        ecodes.KEY_I,
        ecodes.KEY_1,
        ecodes.KEY_D,
        MODEL_CYCLE_BACK_KEYCODE,
        MODEL_CLEAR_KEYCODE,
        MODEL_PROVIDER_FWD_KEYCODE,
        REASONING_EFFORT_UP_KEYCODE,
    ],
)
def test_plain_chord_key_reaches_the_editor(code):
    """Without modifiers, a chord key must still type its character.

    Parameters: code - key code.
    Returns: None.
    """
    print(f"code={code}")
    result, typed = _press(code)
    assert result == SWALLOWED
    assert typed == [chr(code)]
    print(None)
