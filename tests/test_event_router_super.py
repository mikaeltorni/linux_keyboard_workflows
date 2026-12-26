"""Desktop shortcuts must survive modal keyboard capture."""

from unittest.mock import MagicMock

import pytest
from evdev import ecodes as key

from src.keyboard.translator import KeyTranslator
from tests.test_command_mode_shift import _enter_command_mode, _make_router
from tests.test_event_router_notes_support import SECTION, _event, _router, _wheel_event


@pytest.mark.parametrize("surface", ["review", "notes", "prefix"])
@pytest.mark.parametrize("first,second", [
    (key.KEY_LEFTMETA, key.KEY_RIGHTSHIFT),
    (key.KEY_LEFTSHIFT, key.KEY_RIGHTMETA),
])
def test_desktop_shortcuts_keep_overlay_open(tmp_path, surface, first, second):
    """Pass screenshots and navigation through without triggering overlay actions.
    Parameters: tmp_path - isolated store, surface - active UI, first and second - modifier order.
    Returns: None.
    """
    print(f"{tmp_path=} {surface=} {first=} {second=}")
    router, _ = _router(tmp_path, notes=["a", "b"])
    if surface == "review":
        router._review = MagicMock(active=True, preparing_open=False)
    else:
        router.route(_event(SECTION, 1))
        if surface == "notes":
            router.route(_event(key.KEY_DOWN, 1))
            router.route(_event(key.KEY_DOWN, 0))
            cursor = router._notes.cursor
    for code, value in [
        (first, 1), (second, 1), (key.KEY_S, 1), (second, 0),
        (first, 0), (key.KEY_S, 2), (key.KEY_S, 0),
        (key.KEY_LEFTMETA, 1), (key.KEY_1, 1), (key.KEY_1, 0),
        (key.KEY_ENTER, 1), (key.KEY_ENTER, 0), (key.KEY_DOWN, 1),
    ]:
        assert router.route(_event(code, value)) == (True, None, None), (code, value)
    assert router.route(_wheel_event(-1)) == (True, None, None)
    for code, value in [(key.KEY_LEFTMETA, 0), (key.KEY_DOWN, 2), (key.KEY_DOWN, 0)]:
        assert router.route(_event(code, value)) == (True, None, None), (code, value)
    assert not router._modifiers.forwarded_down
    if surface == "review":
        router._review.handle_key.assert_not_called()
        router.route(_event(key.KEY_DOWN, 1))
        router._review.handle_key.assert_called_once_with(
            key.KEY_DOWN, shift_down=False, ctrl_down=False, alt_down=False,
        )
    elif surface == "notes":
        assert router.in_notes_mode and router._notes.cursor == cursor
    else:
        assert router._context.active and not router.buffer
    print(None)


@pytest.mark.parametrize("first,second", [
    (key.KEY_LEFTSHIFT, key.KEY_LEFTMETA),
    (key.KEY_LEFTMETA, key.KEY_LEFTSHIFT),
], ids=["shift-first", "super-first"])
def test_command_overlay_desktop_chord_preserves_input_state(first, second):
    """Forward a desktop chord without editing or closing command entry.
    Parameters: first - first modifier pressed; second - second modifier pressed.
    Returns: None.
    """
    print(f"first={first} second={second}")
    router = _make_router(KeyTranslator())
    _enter_command_mode(router)
    for code in (key.KEY_L, key.KEY_S):
        assert router.route(_event(code, 1)) == (False, None, None)
    assert router._command_mode.buffer == "ls"
    overlay_calls = list(router.overlay.calls)
    sequence = [
        (first, 1), (second, 1), (key.KEY_S, 1), (key.KEY_S, 2),
        (key.KEY_S, 0), (second, 0), (first, 0),
    ]
    for code, value in sequence:
        decision = router.route(_event(code, value))
        assert decision == (True, None, None), (first, second, code, value, decision)
        assert router._command_mode.buffer == "ls"
        assert router._command_mode.active
        assert router.overlay.calls == overlay_calls
    assert router.consume_submitted_command() is None
    assert not router._modifiers.forwarded_down
    print(None)


def test_ctrl_super_digit_belongs_only_to_notes_presets(tmp_path):
    """Use one shortcut for desktop selection and a contextual Notes preset.
    Parameters: tmp_path - isolated store.
    Returns: None.
    """
    print(f"{tmp_path=}")
    router, store = _router(tmp_path, notes=["task"])
    store.add_agent_preset("cca", "fable", "low")
    for surface in ("desktop", "notes", "review"):
        if surface == "notes":
            router.route(_event(SECTION, 1))
            router.route(_event(key.KEY_DOWN, 1))
            router.route(_event(key.KEY_DOWN, 0))
        elif surface == "review":
            router._review = MagicMock(active=True, preparing_open=False)
        for code in (key.KEY_RIGHTCTRL, key.KEY_LEFTMETA):
            assert router.route(_event(code, 1))[0], surface
        for value in (1, 2, 0):
            assert router.route(_event(key.KEY_1, value))[0] == (surface != "notes"), surface
        for code in (key.KEY_RIGHTCTRL, key.KEY_LEFTMETA):
            assert router.route(_event(code, 0))[0], surface
        entry = store.read_entries_sorted()[0]
        assert entry.agent_model == (None if surface == "desktop" else "fable"), surface
        assert not router._modifiers.forwarded_down
    print(None)
