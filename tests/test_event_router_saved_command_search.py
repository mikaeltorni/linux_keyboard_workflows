"""Integration tests for the reserved §e saved-command search trigger."""

from __future__ import annotations

from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.event_router import EventRouter
from src.saved_command_store import SavedCommandStore

SECTION = ecodes.KEY_GRAVE


def _event(code, value=1):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def test_section_e_opens_saved_command_search_when_e_is_unbound(tmp_path):
    """The reserved trigger must not flush ``e`` back into the terminal."""
    store = SavedCommandStore(tmp_path / "saved_commands.json")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = {ecodes.KEY_E: "e"}.get
    overlay = MagicMock()
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
        overlay=overlay,
        saved_command_store=store,
    )
    router._saved_command_search.project_path_resolver = lambda: "/projects/web"

    router.route(_event(SECTION))
    forward, binding, flush = router.route(_event(ecodes.KEY_E))

    assert (forward, binding, flush) == (False, None, None)
    assert router.in_saved_command_search_mode is True
    assert router.buffer == ""


def test_saved_command_search_requests_pointer_wheel_capture(tmp_path):
    """The interceptor should attach wheel routing while the §e list is open."""
    store = SavedCommandStore(tmp_path / "saved_commands.json")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = {ecodes.KEY_E: "e"}.get
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
        overlay=MagicMock(),
        saved_command_store=store,
    )
    router._saved_command_search.project_path_resolver = lambda: "/projects/web"

    router.route(_event(SECTION))
    router.route(_event(ecodes.KEY_E))

    assert router.wheel_capture_active is True


def test_saved_command_search_routes_ctrl_word_deletion(tmp_path):
    """Delete the previous query word through the public input router.

    Parameters: tmp_path - isolated saved-command directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    store = SavedCommandStore(tmp_path / "saved_commands.json")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = {ecodes.KEY_E: "e", ecodes.KEY_L: "l", ecodes.KEY_O: "o"}.get
    router = EventRouter(section_keycodes=[SECTION], section_chars=[], bindings=[], translator=translator, overlay=MagicMock(), saved_command_store=store)
    router._saved_command_search.project_path_resolver = lambda: "/projects/example"
    router.route(_event(SECTION))
    router.route(_event(ecodes.KEY_E))
    router.route(_event(ecodes.KEY_L))
    router.route(_event(ecodes.KEY_O))
    router.route(_event(ecodes.KEY_LEFTCTRL))
    router.route(_event(ecodes.KEY_W))
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    assert router.in_saved_command_search_mode
    assert router._saved_command_search._editor.buffer == ""
    print(None)
