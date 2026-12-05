"""Tests for src/keystroke_emitter.py — KeystrokeEmitter."""

from unittest.mock import MagicMock, patch

import pytest

from evdev import ecodes


class TestKeystrokeEmitter:
    """Test suite for KeystrokeEmitter."""

    def test_init_stores_translator(self):
        """__init__ should store the translator reference."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        emitter = KeystrokeEmitter(translator=mock_translator)
        assert emitter.translator is mock_translator

    def test_emit_keycodes_presses_and_releases_each_code(self):
        """emit_keycodes should emit press/release pairs for each keycode."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        emitter = KeystrokeEmitter(translator=mock_translator)

        mock_ui = MagicMock()
        keycodes = [ecodes.KEY_A, ecodes.KEY_B]

        emitter.emit_keycodes(mock_ui, keycodes)

        # Each keycode should produce: press(1), release(0) — 2 writes per code
        assert mock_ui.write.call_count == len(keycodes) * 2

    def test_emit_keycodes_no_shift(self):
        """emit_keycodes should not emit shift keys for normal keycodes."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        emitter = KeystrokeEmitter(translator=mock_translator)

        mock_ui = MagicMock()
        emitter.emit_keycodes(mock_ui, [ecodes.KEY_A])

        # Verify no shift key writes
        shift_writes = [
            call for call in mock_ui.write.call_args_list
            if call[0][1] == ecodes.KEY_LEFTSHIFT
        ]
        assert len(shift_writes) == 0

    def test_type_text_types_each_character(self):
        """type_text should translate and emit each character."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        # Simulate 'a' -> (KEY_A, False), 'B' -> (KEY_B, True)
        mock_translator.char_to_keycode.side_effect = lambda c: {
            "a": (ecodes.KEY_A, False),
            "B": (ecodes.KEY_B, True),
        }.get(c, None)

        emitter = KeystrokeEmitter(translator=mock_translator)
        mock_ui = MagicMock()

        emitter.type_text(mock_ui, "aB")

        # 'a': no shift -> 2 writes (press, release)
        # 'B': shift press + key press + key release + shift release -> 4 writes
        assert mock_ui.write.call_count == 6  # 2 + 4

    def test_type_text_with_enter_appends_enter(self):
        """type_text with append_enter=True should emit Enter after text."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, False)

        emitter = KeystrokeEmitter(translator=mock_translator)
        mock_ui = MagicMock()

        emitter.type_text(mock_ui, "x", append_enter=True)

        # 'x': 2 writes + Enter: 2 writes = 4 total
        assert mock_ui.write.call_count == 4

    def test_type_text_skips_untranslatable_chars(self):
        """type_text should skip characters that return None from translator."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        # Only 'a' is translatable; '?' returns None
        mock_translator.char_to_keycode.side_effect = lambda c: {
            "a": (ecodes.KEY_A, False),
            "?": None,
        }.get(c, None)

        emitter = KeystrokeEmitter(translator=mock_translator)
        mock_ui = MagicMock()

        emitter.type_text(mock_ui, "a?")

        # Only 'a' should be emitted (2 writes)
        assert mock_ui.write.call_count == 2

    def _shift_writes(self, mock_ui):
        """Return the list of LEFTSHIFT write calls recorded on the mock ui."""
        return [
            call for call in mock_ui.write.call_args_list
            if call[0][1] == ecodes.KEY_LEFTSHIFT
        ]

    def test_type_text_with_caps_lock_inverts_shift_for_letters(self):
        """With Caps Lock on, lowercase letters must add Shift to stay lowercase."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        # 'a' -> lowercase keycode, no shift in the config.
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, False)

        emitter = KeystrokeEmitter(translator=mock_translator)
        emitter.set_caps_lock_reader(lambda: True)
        mock_ui = MagicMock()

        emitter.type_text(mock_ui, "a")

        # Caps Lock would otherwise uppercase 'a'; compensation adds Shift so
        # the kernel still yields lowercase 'a' (matching the config).
        assert len(self._shift_writes(mock_ui)) == 2  # shift press + release

    def test_type_text_with_caps_lock_inverts_uppercase_letter(self):
        """With Caps Lock on, an uppercase config letter must drop its Shift."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        # 'A' -> keycode with shift required in the config.
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, True)

        emitter = KeystrokeEmitter(translator=mock_translator)
        emitter.set_caps_lock_reader(lambda: True)
        mock_ui = MagicMock()

        emitter.type_text(mock_ui, "A")

        # Caps Lock already uppercases; adding Shift would lowercase it, so
        # compensation drops the Shift to keep the configured uppercase 'A'.
        assert len(self._shift_writes(mock_ui)) == 0

    def test_type_text_with_caps_lock_leaves_non_letters_untouched(self):
        """Caps Lock does not affect digits/symbols, so Shift must be unchanged."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        # '_' -> requires shift; Caps Lock must not change that.
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_MINUS, True)

        emitter = KeystrokeEmitter(translator=mock_translator)
        emitter.set_caps_lock_reader(lambda: True)
        mock_ui = MagicMock()

        emitter.type_text(mock_ui, "_")

        assert len(self._shift_writes(mock_ui)) == 2  # shift kept as configured

    def test_type_text_without_reader_assumes_caps_lock_off(self):
        """No reader registered means Caps Lock is treated as off (no inversion)."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, False)

        emitter = KeystrokeEmitter(translator=mock_translator)
        mock_ui = MagicMock()

        emitter.type_text(mock_ui, "a")

        assert len(self._shift_writes(mock_ui)) == 0

    def test_type_text_sleeps_between_characters_by_default(self):
        """type_text should pause after each emitted char to avoid drops."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, False)

        emitter = KeystrokeEmitter(translator=mock_translator, key_delay_seconds=0.004)
        mock_ui = MagicMock()

        with patch("src.keystroke_emitter.time.sleep") as mock_sleep:
            emitter.type_text(mock_ui, "abc")

        # One sleep per emitted character.
        assert mock_sleep.call_count == 3
        assert all(call.args[0] == 0.004 for call in mock_sleep.call_args_list)

    def test_type_text_skips_sleep_when_delay_is_zero(self):
        """A zero delay should disable the inter-keystroke pause entirely."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, False)

        emitter = KeystrokeEmitter(translator=mock_translator, key_delay_seconds=0)
        mock_ui = MagicMock()

        with patch("src.keystroke_emitter.time.sleep") as mock_sleep:
            emitter.type_text(mock_ui, "abc")

        mock_sleep.assert_not_called()

    def test_type_text_allows_per_call_delay_override(self):
        """A call-specific delay should override the emitter default."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, False)

        emitter = KeystrokeEmitter(translator=mock_translator, key_delay_seconds=0.004)
        mock_ui = MagicMock()

        with patch("src.keystroke_emitter.time.sleep") as mock_sleep:
            emitter.type_text(mock_ui, "abc", key_delay_seconds=0.001)

        assert mock_sleep.call_count == 3
        assert all(call.args[0] == 0.001 for call in mock_sleep.call_args_list)

    def test_type_text_waits_for_focus_before_first_character(self):
        """An initial delay must elapse before any synthetic key is emitted."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, False)
        emitter = KeystrokeEmitter(translator=mock_translator, key_delay_seconds=0.004)
        events = []
        mock_ui = MagicMock()
        mock_ui.write.side_effect = lambda *args: events.append(("write", args))

        with patch(
            "src.keystroke_emitter.time.sleep",
            side_effect=lambda delay: events.append(("sleep", delay)),
        ):
            emitter.type_text(mock_ui, "a", initial_delay_seconds=0.02)

        assert events[0] == ("sleep", 0.02)
        assert events[1][0] == "write"

    def test_caps_lock_reader_exception_does_not_block_typing(self):
        """A faulty reader must not raise; typing falls back to no inversion."""
        from src.keystroke_emitter import KeystrokeEmitter

        mock_translator = MagicMock()
        mock_translator.char_to_keycode.return_value = (ecodes.KEY_A, False)

        emitter = KeystrokeEmitter(translator=mock_translator)
        emitter.set_caps_lock_reader(MagicMock(side_effect=OSError("device gone")))
        mock_ui = MagicMock()

        emitter.type_text(mock_ui, "a")

        assert len(self._shift_writes(mock_ui)) == 0
