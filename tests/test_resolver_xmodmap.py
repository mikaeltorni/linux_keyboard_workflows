"""Tests for src/keyboard/resolver_xmodmap.py — XmodmapResolver."""

import os
from unittest.mock import MagicMock, patch

import pytest

from src.keyboard.resolver_xmodmap import XmodmapResolver


class TestXmodmapResolve:
    """Tests for the resolve() method."""

    def test_resolve_no_display(self):
        with patch.dict(os.environ, {}, clear=True):
            if "DISPLAY" in os.environ:
                del os.environ["DISPLAY"]
            resolver = XmodmapResolver()
            result = resolver.resolve()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_file_not_found(self, mock_run):
        with patch.dict(os.environ, {"DISPLAY": ":0"}):
            mock_run.side_effect = FileNotFoundError()
            resolver = XmodmapResolver()
            result = resolver.resolve()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_nonzero_returncode(self, mock_run):
        with patch.dict(os.environ, {"DISPLAY": ":0"}):
            mock_result = MagicMock(returncode=1, stderr="error", stdout="")
            mock_run.return_value = mock_result
            resolver = XmodmapResolver()
            result = resolver.resolve()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_success(self, mock_run):
        with patch.dict(os.environ, {"DISPLAY": ":0"}):
            mock_result = MagicMock(
                returncode=0,
                stdout="keycode  10 = a A\nkeycode  26 = slash question",
                stderr="",
            )
            mock_run.return_value = mock_result
            resolver = XmodmapResolver()
            result = resolver.resolve()
        assert result is not None


class TestXmodmapParseOutput:
    """Tests for _parse_output method."""

    def test_parse_empty(self):
        resolver = XmodmapResolver()
        assert resolver._parse_output("") is None

    def test_parse_no_keycode_lines(self):
        resolver = XmodmapResolver()
        result = resolver._parse_output("some random text\nno keycode here")
        assert result is None

    def test_parse_valid_mappings(self):
        output = """keycode  10 = a A
keycode  26 = slash question
"""
        resolver = XmodmapResolver()
        result = resolver._parse_output(output)
        assert result is not None
        # keycode 10 in xmodmap -> evdev keycode 2 (10-8=2)
        assert 2 in result.code_to_char
        assert "a" in result.char_to_code

    def test_parse_skips_invalid_keycodes(self):
        output = """keycode  abc = a A
"""
        resolver = XmodmapResolver()
        result = resolver._parse_output(output)
        assert result is None


class TestXmodmapKeysymHelpers:
    """Tests for keysym conversion helpers."""

    def test_keysym_to_char_direct(self):
        resolver = XmodmapResolver()
        assert resolver._keysym_to_char("a") == "a"
        assert resolver._keysym_to_char("Z") == "Z"

    def test_keysym_to_char_map(self):
        resolver = XmodmapResolver()
        assert resolver._keysym_to_char("space") == " "
        assert resolver._keysym_to_char("slash") == "/"
        assert resolver._keysym_to_char("backslash") == "\\"

    def test_keysym_to_char_nordic_letters(self):
        """Named adiaeresis/odiaeresis/aring keysyms preserve letter case."""
        resolver = XmodmapResolver()
        assert resolver._keysym_to_char("adiaeresis") == "ä"
        assert resolver._keysym_to_char("Adiaeresis") == "Ä"
        assert resolver._keysym_to_char("odiaeresis") == "ö"
        assert resolver._keysym_to_char("Odiaeresis") == "Ö"
        assert resolver._keysym_to_char("aring") == "å"
        assert resolver._keysym_to_char("Aring") == "Å"

    def test_parse_nordic_letter_keysyms(self):
        """xmodmap named Nordic keysyms land on the dedicated ISO keys."""
        from evdev import ecodes

        output = """keycode  34 = aring Aring
keycode  47 = odiaeresis Odiaeresis
keycode  48 = adiaeresis Adiaeresis
"""
        resolver = XmodmapResolver()
        result = resolver._parse_output(output)
        assert result is not None
        assert result.code_to_char[ecodes.KEY_LEFTBRACE] == "å"
        assert result.code_to_char[ecodes.KEY_SEMICOLON] == "ö"
        assert result.code_to_char[ecodes.KEY_APOSTROPHE] == "ä"
        assert result.char_to_code["Å"] == (ecodes.KEY_LEFTBRACE, True)
        assert result.char_to_code["Ö"] == (ecodes.KEY_SEMICOLON, True)
        assert result.char_to_code["Ä"] == (ecodes.KEY_APOSTROPHE, True)

    def test_keysym_to_char_none(self):
        resolver = XmodmapResolver()
        assert resolver._keysym_to_char(None) is None

    def test_keysym_to_char_ignored(self):
        resolver = XmodmapResolver()
        assert resolver._keysym_to_char("nosymbol") is None
        assert resolver._keysym_to_char("voidsymbol") is None
        assert resolver._keysym_to_char("no_mod") is None

    def test_normalize_keysym(self):
        resolver = XmodmapResolver()
        assert resolver._normalize_keysym("SPACE") == "space"
        assert resolver._normalize_keysym(None) is None
        assert resolver._normalize_keysym("nosymbol") is None

    def test_is_direct_keysym_char(self):
        resolver = XmodmapResolver()
        assert resolver._is_direct_keysym_char("a") is True
        assert resolver._is_direct_keysym_char(" ") is True
        assert resolver._is_direct_keysym_char("") is False
        assert resolver._is_direct_keysym_char("ab") is False

    def test_safe_int_valid(self):
        resolver = XmodmapResolver()
        assert resolver._safe_int("42") == 42

    def test_safe_int_invalid(self):
        resolver = XmodmapResolver()
        assert resolver._safe_int("abc") is None
        assert resolver._safe_int("") is None


class TestXmodmapExtractKeysyms:
    """Tests for _extract_keysyms method."""

    def test_extract_base_only(self):
        resolver = XmodmapResolver()
        base, shifted = resolver._extract_keysyms(["a"])
        assert base == "a"
        assert shifted is None

    def test_extract_base_and_shifted(self):
        resolver = XmodmapResolver()
        base, shifted = resolver._extract_keysyms(["a", "A"])
        assert base == "a"
        assert shifted == "A"

    def test_extract_empty(self):
        resolver = XmodmapResolver()
        base, shifted = resolver._extract_keysyms([])
        assert base is None
        assert shifted is None


class TestXmodmapValidKeycodes:
    """Tests for _valid_keycodes property."""

    def test_valid_keycodes_contains_key_a(self):
        from evdev import ecodes
        resolver = XmodmapResolver()
        assert ecodes.KEY_A in resolver._valid_keycodes

    def test_valid_keycodes_contains_key_space(self):
        from evdev import ecodes
        resolver = XmodmapResolver()
        assert ecodes.KEY_SPACE in resolver._valid_keycodes

    def test_valid_keycodes_is_set(self):
        resolver = XmodmapResolver()
        assert isinstance(resolver._valid_keycodes, set)
