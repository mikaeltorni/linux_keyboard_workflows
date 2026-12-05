"""Tests for the EventRouter command-entry mode used by command_overlay bindings.

Matching a ``command_overlay`` binding (e.g. §ki / §km) must not execute it
immediately. Instead the router plays the binding's sound, recolors the overlay
and enters a second capture phase where typed characters build a free-form
command. Enter submits the command, Backspace edits it, and Escape cancels.
"""

import os
import sys
from unittest.mock import MagicMock

from evdev import ecodes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.hotkey.event_router import EventRouter  # noqa: E402
from src.hotkey_binding import HotkeyBinding  # noqa: E402


class RecordingOverlay:
    """Overlay double recording lifecycle and color calls in order."""

    def __init__(self):
        self.calls = []

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def set_color(self, color):
        self.calls.append(("set_color", color))

    def shutdown(self):
        self.calls.append(("shutdown",))


SECTION = ecodes.KEY_GRAVE
CHAR_MAP = {
    ecodes.KEY_K: "k",
    ecodes.KEY_I: "i",
    ecodes.KEY_M: "m",
    ecodes.KEY_L: "l",
    ecodes.KEY_S: "s",
    ecodes.KEY_SPACE: " ",
}


def _event(code, value):
    ev = MagicMock()
    ev.type = ecodes.EV_KEY
    ev.code = code
    ev.value = value
    return ev


def _binding(sequence="ki", color="rgba(255, 111, 60, 0.9)", sound="sounds/kitten.mp3"):
    return HotkeyBinding(
        sequence=sequence,
        action="command_overlay",
        description="Kitty instance",
        script="scripts/kitty_single_launcher.py",
        overlay_color=color,
        sound=sound,
    )


def _make_router(overlay, bindings, sound_player=None):
    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: CHAR_MAP.get(code)
    return EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=bindings,
        translator=translator,
        overlay=overlay,
        sound_player=sound_player,
    )


def _enter_command_mode(router):
    """Drive §ki so the router lands in command mode."""
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    return router.route(_event(ecodes.KEY_I, 1))


def test_command_overlay_match_does_not_execute_binding_immediately():
    """Matching §ki must enter command mode instead of returning the binding."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    forward, binding, flush = _enter_command_mode(router)
    assert forward is False and binding is None and flush is None
    assert router.in_command_mode is True


def test_command_overlay_match_plays_sound_and_recolors_overlay():
    """Entering command mode must play the binding sound and apply its color."""
    overlay = RecordingOverlay()
    sound_player = MagicMock()
    router = _make_router(overlay, [_binding()], sound_player=sound_player)
    _enter_command_mode(router)
    sound_player.play.assert_called_once_with("sounds/kitten.mp3")
    assert ("set_color", "rgba(255, 111, 60, 0.9)") in overlay.calls
    assert ("show", "", True) in overlay.calls


def test_typed_characters_update_colored_overlay():
    """Characters typed in command mode must be swallowed and shown."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    _enter_command_mode(router)
    forward, binding, flush = router.route(_event(ecodes.KEY_L, 1))
    router.route(_event(ecodes.KEY_S, 1))
    assert forward is False and binding is None and flush is None
    assert ("update", "ls█") in overlay.calls


def test_enter_submits_command_and_returns_binding():
    """Enter must finish command mode, returning the binding plus typed text."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    _enter_command_mode(router)
    router.route(_event(ecodes.KEY_L, 1))
    router.route(_event(ecodes.KEY_S, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))
    assert forward is False and flush is None
    assert binding is not None and binding.action == "command_overlay"
    assert router.consume_submitted_command() == "ls"
    assert router.in_command_mode is False
    # Color must be reset and overlay hidden when leaving command mode.
    assert ("set_color", None) in overlay.calls
    assert overlay.calls[-1] == ("hide",)


def test_backspace_edits_command_buffer():
    """Backspace must delete the last buffered character, not cancel."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    _enter_command_mode(router)
    router.route(_event(ecodes.KEY_L, 1))
    router.route(_event(ecodes.KEY_S, 1))
    forward, _, _ = router.route(_event(ecodes.KEY_BACKSPACE, 1))
    assert forward is False
    assert ("update", "l█") in overlay.calls
    forward, binding, _ = router.route(_event(ecodes.KEY_ENTER, 1))
    assert binding is not None
    assert router.consume_submitted_command() == "l"


def test_escape_cancels_command_mode():
    """Escape must abandon the command without executing anything."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    _enter_command_mode(router)
    router.route(_event(ecodes.KEY_L, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_ESC, 1))
    assert forward is False and binding is None and flush is None
    assert router.in_command_mode is False
    assert router.consume_submitted_command() is None


def test_enter_with_empty_buffer_cancels():
    """Enter on an empty command must cancel instead of submitting."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    _enter_command_mode(router)
    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))
    assert forward is False and binding is None and flush is None
    assert router.in_command_mode is False


def test_spaces_are_captured_in_command():
    """Commands with spaces (e.g. 'ls -l') must be buffered verbatim."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    _enter_command_mode(router)
    router.route(_event(ecodes.KEY_L, 1))
    router.route(_event(ecodes.KEY_S, 1))
    router.route(_event(ecodes.KEY_SPACE, 1))
    router.route(_event(ecodes.KEY_L, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert router.consume_submitted_command() == "ls l"


def test_regular_bindings_still_execute_directly():
    """Non-command_overlay bindings must keep their immediate execution path."""
    overlay = RecordingOverlay()
    plain = HotkeyBinding(sequence="m", action="type_command", description="", command="x")
    router = _make_router(overlay, [plain])
    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_M, 1))
    assert binding is plain
    assert router.in_command_mode is False


def _button_event(code, value):
    ev = MagicMock()
    ev.type = ecodes.EV_KEY
    ev.code = code
    ev.value = value
    return ev


def test_mouse_button_forwards_while_command_mode_open():
    """A click must reach the desktop, not be swallowed, while the colored
    command-entry overlay is open."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    _enter_command_mode(router)
    assert router.in_command_mode is True
    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert (forward, binding, flush) == (True, None, None)
    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 0))
    assert forward is True


def test_command_entry_routes_ctrl_word_deletion():
    """Delete the previous command word through the public router.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    overlay = RecordingOverlay()
    router = _make_router(overlay, [_binding()])
    _enter_command_mode(router)
    router.route(_event(ecodes.KEY_L, 1))
    router.route(_event(ecodes.KEY_SPACE, 1))
    router.route(_event(ecodes.KEY_S, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_W, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    assert router._command_mode.buffer == "l "
    assert router.in_command_mode
    print(None)
