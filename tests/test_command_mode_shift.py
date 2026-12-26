"""Tests for Shift handling while typing in the command-entry overlay.

Holding Shift must produce the shifted character of the pressed key (layout
aware), so chained commands like ``cd projects && ls`` can be typed. The
Finnish curated layout maps ``&`` to Shift+6.
"""

import os
import sys
from unittest.mock import MagicMock

from evdev import ecodes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.hotkey.event_router import EventRouter  # noqa: E402
from src.hotkey_binding import HotkeyBinding  # noqa: E402
from src.keyboard.translator import KeyTranslator  # noqa: E402
from src.keyboard.resolver_localectl import LocalectlResolver  # noqa: E402

SECTION = ecodes.KEY_GRAVE


class RecordingOverlay:
    """Overlay double recording lifecycle calls."""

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


def _event(code, value):
    ev = MagicMock()
    ev.type = ecodes.EV_KEY
    ev.code = code
    ev.value = value
    return ev


def _binding():
    return HotkeyBinding(
        sequence="ki",
        action="command_overlay",
        description="Kitty instance",
        script="dist/kitty-single-launcher",
    )


def _make_router(translator):
    return EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[_binding()],
        translator=translator,
        overlay=RecordingOverlay(),
    )


def _enter_command_mode(router):
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    router.route(_event(ecodes.KEY_I, 1))


class TestTranslatorShiftedChars:
    """KeyTranslator must expose layout-aware shifted character lookups."""

    def test_default_uppercase_letters(self):
        translator = KeyTranslator()
        assert translator.keycode_to_shifted_char(ecodes.KEY_A) == "A"

    def test_default_us_shifted_digits(self):
        translator = KeyTranslator()
        assert translator.keycode_to_shifted_char(ecodes.KEY_7) == "&"
        assert translator.keycode_to_shifted_char(ecodes.KEY_1) == "!"

    def test_system_keymap_overrides_defaults(self):
        keymap = LocalectlResolver()._build_keymap("fi")
        translator = KeyTranslator(system_keymap=keymap)
        # Finnish layout: & is Shift+6 and / is Shift+7.
        assert translator.keycode_to_shifted_char(ecodes.KEY_6) == "&"
        assert translator.keycode_to_shifted_char(ecodes.KEY_7) == "/"

    def test_unmapped_keycode_returns_none(self):
        translator = KeyTranslator()
        assert translator.keycode_to_shifted_char(ecodes.KEY_F12) is None


class TestFinnishCuratedShiftedSymbols:
    """The curated fi/se keymap must include the shifted symbol row."""

    def test_fi_keymap_has_command_chaining_symbols(self):
        keymap = LocalectlResolver()._build_keymap("fi")
        assert keymap.char_to_code["&"] == (ecodes.KEY_6, True)
        assert keymap.char_to_code["("] == (ecodes.KEY_8, True)
        assert keymap.char_to_code[")"] == (ecodes.KEY_9, True)
        assert keymap.char_to_code["="] == (ecodes.KEY_0, True)
        assert keymap.char_to_code["!"] == (ecodes.KEY_1, True)
        assert keymap.char_to_code['"'] == (ecodes.KEY_2, True)
        assert keymap.char_to_code["#"] == (ecodes.KEY_3, True)
        assert keymap.char_to_code["%"] == (ecodes.KEY_5, True)
        assert keymap.char_to_code["?"] == (ecodes.KEY_MINUS, True)
        assert keymap.char_to_code["+"] == (ecodes.KEY_MINUS, False)

    def test_fi_translator_types_nordic_letters_and_keeps_apostrophe(self):
        """A real fi KeyTranslator maps dedicated ö/ä/å keys, not the apostrophe."""
        keymap = LocalectlResolver()._build_keymap("fi")
        translator = KeyTranslator(system_keymap=keymap)
        assert translator.keycode_to_char(ecodes.KEY_SEMICOLON) == "ö"
        assert translator.keycode_to_char(ecodes.KEY_APOSTROPHE) == "ä"
        assert translator.keycode_to_char(ecodes.KEY_LEFTBRACE) == "å"
        assert translator.keycode_to_shifted_char(ecodes.KEY_SEMICOLON) == "Ö"
        assert translator.keycode_to_shifted_char(ecodes.KEY_APOSTROPHE) == "Ä"
        assert translator.keycode_to_shifted_char(ecodes.KEY_LEFTBRACE) == "Å"
        assert translator.keycode_to_char(ecodes.KEY_BACKSLASH) == "'"
        assert translator.keycode_to_shifted_char(ecodes.KEY_1) == "!"
        assert translator.keycode_to_shifted_char(ecodes.KEY_2) == '"'
        assert translator.keycode_to_shifted_char(ecodes.KEY_3) == "#"
        assert translator.keycode_to_shifted_char(ecodes.KEY_5) == "%"
        assert translator.keycode_to_shifted_char(ecodes.KEY_6) == "&"
        assert translator.keycode_to_shifted_char(ecodes.KEY_8) == "("
        assert translator.keycode_to_shifted_char(ecodes.KEY_9) == ")"
        assert translator.keycode_to_shifted_char(ecodes.KEY_0) == "="
        assert translator.keycode_to_char(ecodes.KEY_MINUS) == "+"
        assert translator.keycode_to_shifted_char(ecodes.KEY_MINUS) == "?"


class TestCommandModeShift:
    """Command mode must honor held Shift keys when buffering characters."""

    def test_shifted_chars_are_buffered(self):
        """Typing Shift+6 twice on fi must buffer '&&', not '66'."""
        keymap = LocalectlResolver()._build_keymap("fi")
        translator = KeyTranslator(system_keymap=keymap)
        router = _make_router(translator)
        _enter_command_mode(router)

        router.route(_event(ecodes.KEY_L, 1))
        router.route(_event(ecodes.KEY_S, 1))
        router.route(_event(ecodes.KEY_SPACE, 1))
        router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
        router.route(_event(ecodes.KEY_6, 1))
        router.route(_event(ecodes.KEY_6, 1))
        router.route(_event(ecodes.KEY_LEFTSHIFT, 0))
        router.route(_event(ecodes.KEY_SPACE, 1))
        router.route(_event(ecodes.KEY_L, 1))
        router.route(_event(ecodes.KEY_S, 1))
        router.route(_event(ecodes.KEY_ENTER, 1))

        assert router.consume_submitted_command() == "ls && ls"

    def test_uppercase_letters_are_buffered(self):
        translator = KeyTranslator()
        router = _make_router(translator)
        _enter_command_mode(router)

        router.route(_event(ecodes.KEY_RIGHTSHIFT, 1))
        router.route(_event(ecodes.KEY_L, 1))
        router.route(_event(ecodes.KEY_RIGHTSHIFT, 0))
        router.route(_event(ecodes.KEY_S, 1))
        router.route(_event(ecodes.KEY_ENTER, 1))

        assert router.consume_submitted_command() == "Ls"

    def test_shift_release_restores_base_chars(self):
        """A released Shift must not keep producing shifted characters."""
        translator = KeyTranslator()
        router = _make_router(translator)
        _enter_command_mode(router)

        router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
        router.route(_event(ecodes.KEY_LEFTSHIFT, 0))
        router.route(_event(ecodes.KEY_L, 1))
        router.route(_event(ecodes.KEY_ENTER, 1))

        assert router.consume_submitted_command() == "l"

    def test_caps_lock_buffers_uppercase_letters(self):
        """With Caps Lock on, letters are buffered upper case without Shift."""
        translator = KeyTranslator()
        router = _make_router(translator)
        _enter_command_mode(router)

        router.route(_event(ecodes.KEY_CAPSLOCK, 1))
        router.route(_event(ecodes.KEY_L, 1))
        router.route(_event(ecodes.KEY_S, 1))
        router.route(_event(ecodes.KEY_ENTER, 1))

        assert router.consume_submitted_command() == "LS"

    def test_caps_lock_shift_inverts_to_lowercase(self):
        """Shift held while Caps Lock is on inverts that letter to lower case."""
        translator = KeyTranslator()
        router = _make_router(translator)
        _enter_command_mode(router)

        router.route(_event(ecodes.KEY_CAPSLOCK, 1))
        router.route(_event(ecodes.KEY_L, 1))
        router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
        router.route(_event(ecodes.KEY_S, 1))
        router.route(_event(ecodes.KEY_LEFTSHIFT, 0))
        router.route(_event(ecodes.KEY_ENTER, 1))

        assert router.consume_submitted_command() == "Ls"

    def test_caps_lock_does_not_shift_digits(self):
        """Caps Lock only affects letters, leaving digits and symbols alone."""
        translator = KeyTranslator()
        router = _make_router(translator)
        _enter_command_mode(router)

        router.route(_event(ecodes.KEY_CAPSLOCK, 1))
        router.route(_event(ecodes.KEY_D, 1))
        router.route(_event(ecodes.KEY_MINUS, 1))
        router.route(_event(ecodes.KEY_1, 1))
        router.route(_event(ecodes.KEY_ENTER, 1))

        assert router.consume_submitted_command() == "D-1"

    def test_caps_lock_toggles_off(self):
        """A second Caps Lock press turns it back off, restoring lower case."""
        translator = KeyTranslator()
        router = _make_router(translator)
        _enter_command_mode(router)

        router.route(_event(ecodes.KEY_CAPSLOCK, 1))
        router.route(_event(ecodes.KEY_L, 1))
        router.route(_event(ecodes.KEY_CAPSLOCK, 1))
        router.route(_event(ecodes.KEY_S, 1))
        router.route(_event(ecodes.KEY_ENTER, 1))

        assert router.consume_submitted_command() == "Ls"

    def test_shift_press_is_forwarded_without_touching_buffer(self):
        """Forward Shift while keeping command entry empty and unsubmitted.
        Parameters: self - test case.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        translator = KeyTranslator()
        router = _make_router(translator)
        _enter_command_mode(router)

        assert router.route(_event(ecodes.KEY_LEFTSHIFT, 1)) == (True, None, None)
        assert router.route(_event(ecodes.KEY_LEFTSHIFT, 0)) == (True, None, None)
        assert router._command_mode.buffer == ""
        assert router.route(_event(ecodes.KEY_ENTER, 1)) == (False, None, None)
        assert router.consume_submitted_command() is None
        assert not router._modifiers.forwarded_down
        print(None)
