"""Tests for bare F10 bind-directory routing through EventRouter."""

from __future__ import annotations

from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.event_router import EventRouter
from src.hotkey_binding import HotkeyBinding

SECTION = ecodes.KEY_GRAVE
CHAR_MAP = {
    ecodes.KEY_K: "k",
    ecodes.KEY_L: "l",
    ecodes.KEY_O: "o",
    ecodes.KEY_Q: "q",
    ecodes.KEY_W: "w",
}


def _event(code, value=1):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def _router(tmp_path, *, cwd="/tmp/terminal", bind_calls=None):
    bind_calls = bind_calls if bind_calls is not None else []

    def bind_runner(sequence, path, config_path, replace=False):
        bind_calls.append((sequence, path, config_path))
        return 0

    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: CHAR_MAP.get(code)
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = MagicMock()
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
        overlay=overlay,
        config_path=str(tmp_path / "default.json"),
        cwd_resolver=lambda: cwd,
        bind_runner=bind_runner,
    )
    return router, overlay, bind_calls


def test_f10_opens_bind_directory(tmp_path):
    router, overlay, _ = _router(tmp_path, cwd="/tmp/cwd")
    forward, binding, flush = router.route(_event(ecodes.KEY_F10, 1))

    assert (forward, binding, flush) == (False, None, None)
    assert router.in_bind_directory_mode is True
    rendered = overlay.update.call_args[0][0]
    assert "/tmp/cwd" in rendered


def test_section_then_page_up_no_longer_opens_bind_directory(tmp_path):
    """The old §+Page Up chord flushed when bind-directory moved to bare F10."""
    router, _, _ = _router(tmp_path, cwd="/tmp/cwd")
    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_PAGEUP, 1))

    assert (forward, binding) == (False, None)
    assert flush == [ecodes.KEY_PAGEUP]
    assert router.in_bind_directory_mode is False


def test_bind_directory_enter_submits_via_bind_runner(tmp_path):
    router, overlay, bind_calls = _router(tmp_path, cwd="/tmp/cwd")
    router.route(_event(ecodes.KEY_F10, 1))
    for code in (ecodes.KEY_L, ecodes.KEY_O, ecodes.KEY_Q, ecodes.KEY_W):
        router.route(_event(code, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))

    assert bind_calls == [("loqw", "/tmp/cwd", str(tmp_path / "default.json"))]
    assert router.in_bind_directory_mode is False
    overlay.hide.assert_called()


def test_page_up_after_sequence_char_does_not_open_bind_directory(tmp_path):
    binding = HotkeyBinding(
        sequence="kd",
        action="type_command",
        description="x",
        command="x",
    )
    router, _, _ = _router(tmp_path)
    router.bindings = [binding]
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    forward, _, flush = router.route(_event(ecodes.KEY_F10, 1))

    assert router.in_bind_directory_mode is False
    assert flush is not None


def test_page_up_without_function_key_forwards_normally(tmp_path):
    router, _, _ = _router(tmp_path)
    forward, binding, flush = router.route(_event(ecodes.KEY_PAGEUP, 1))
    assert forward is True
    assert router.in_bind_directory_mode is False

def test_directory_binding_routes_ctrl_word_deletion(tmp_path):
    """Delete a typed binding word through the public input router.

    Parameters: tmp_path - isolated configuration directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, _, _ = _router(tmp_path)
    router.route(_event(ecodes.KEY_F10))
    router.route(_event(ecodes.KEY_L))
    router.route(_event(ecodes.KEY_O))
    router.route(_event(ecodes.KEY_LEFTCTRL))
    router.route(_event(ecodes.KEY_W))
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    assert router.in_bind_directory_mode
    assert router._bind_directory._editor.buffer == ""
    print(None)
