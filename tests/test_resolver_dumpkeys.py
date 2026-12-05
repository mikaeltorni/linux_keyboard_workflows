"""Tests for src/keyboard/resolver_dumpkeys.py — DumpkeysResolver."""

from unittest.mock import MagicMock, patch

import pytest

from src.keyboard.resolver_dumpkeys import DumpkeysResolver


class TestDumpkeysResolve:
    """Tests for the resolve() method."""

    @patch("subprocess.run")
    def test_resolve_file_not_found(self, mock_run):
        mock_run.side_effect = FileNotFoundError()
        resolver = DumpkeysResolver()
        result = resolver.resolve()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_nonzero_returncode(self, mock_run):
        mock_result = MagicMock(returncode=1, stderr="error", stdout="")
        mock_run.return_value = mock_result
        resolver = DumpkeysResolver()
        result = resolver.resolve()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_success(self, mock_run):
        mock_result = MagicMock(
            returncode=0,
            stdout="keycode   2 = a A\nkeycode  12 = slash question",
            stderr="",
        )
        mock_run.return_value = mock_result
        resolver = DumpkeysResolver()
        result = resolver.resolve()
        assert result is not None


class TestDumpkeysParseOutput:
    """Tests for _parse_output method."""

    def test_parse_empty(self):
        resolver = DumpkeysResolver()
        assert resolver._parse_output("") is None

    def test_parse_no_keycode_lines(self):
        resolver = DumpkeysResolver()
        result = resolver._parse_output("some random text\nno keycode here")
        assert result is None

    def test_parse_valid_mappings(self):
        output = """keycode   2 = a A
keycode  12 = slash question
"""
        resolver = DumpkeysResolver()
        result = resolver._parse_output(output)
        assert result is not None
        # dumpkeys uses raw keycode values (no -8 offset like xmodmap)
        assert 2 in result.code_to_char
        assert "a" in result.char_to_code

    def test_parse_skips_invalid_keycodes(self):
        output = """keycode  abc = a A
"""
        resolver = DumpkeysResolver()
        result = resolver._parse_output(output)
        assert result is None


class TestDumpkeysKeysymHelpers:
    """Tests for keysym conversion helpers (shared with Xmodmap)."""

    def test_keysym_to_char_direct(self):
        resolver = DumpkeysResolver()
        assert resolver._keysym_to_char("a") == "a"

    def test_keysym_to_char_map(self):
        resolver = DumpkeysResolver()
        assert resolver._keysym_to_char("space") == " "
        assert resolver._keysym_to_char("slash") == "/"

    def test_keysym_to_char_nordic_letters(self):
        resolver = DumpkeysResolver()
        assert resolver._keysym_to_char("adiaeresis") == "ä"
        assert resolver._keysym_to_char("Adiaeresis") == "Ä"
        assert resolver._keysym_to_char("odiaeresis") == "ö"
        assert resolver._keysym_to_char("Odiaeresis") == "Ö"
        assert resolver._keysym_to_char("aring") == "å"
        assert resolver._keysym_to_char("Aring") == "Å"

    def test_keysym_to_char_none(self):
        resolver = DumpkeysResolver()
        assert resolver._keysym_to_char(None) is None

    def test_keysym_to_char_ignored(self):
        resolver = DumpkeysResolver()
        assert resolver._keysym_to_char("nosymbol") is None
        assert resolver._keysym_to_char("voidsymbol") is None

    def test_normalize_keysym(self):
        resolver = DumpkeysResolver()
        assert resolver._normalize_keysym("SPACE") == "space"
        assert resolver._normalize_keysym(None) is None
        assert resolver._normalize_keysym("nosymbol") is None

    def test_is_direct_keysym_char(self):
        resolver = DumpkeysResolver()
        assert resolver._is_direct_keysym_char("a") is True
        assert resolver._is_direct_keysym_char("") is False
        assert resolver._is_direct_keysym_char("ab") is False

    def test_safe_int_valid(self):
        resolver = DumpkeysResolver()
        assert resolver._safe_int("42") == 42

    def test_safe_int_invalid(self):
        resolver = DumpkeysResolver()
        assert resolver._safe_int("abc") is None
        assert resolver._safe_int("") is None


class TestDumpkeysExtractKeysyms:
    """Tests for _extract_keysyms method."""

    def test_extract_base_only(self):
        resolver = DumpkeysResolver()
        base, shifted = resolver._extract_keysyms(["a"])
        assert base == "a"
        assert shifted is None

    def test_extract_base_and_shifted(self):
        resolver = DumpkeysResolver()
        base, shifted = resolver._extract_keysyms(["a", "A"])
        assert base == "a"
        assert shifted == "A"

    def test_extract_empty(self):
        resolver = DumpkeysResolver()
        base, shifted = resolver._extract_keysyms([])
        assert base is None
        assert shifted is None


class TestDumpkeysValidKeycodes:
    """Tests for _valid_keycodes property."""

    def test_valid_keycodes_contains_key_a(self):
        from evdev import ecodes
        resolver = DumpkeysResolver()
        assert ecodes.KEY_A in resolver._valid_keycodes

    def test_valid_keycodes_is_set(self):
        resolver = DumpkeysResolver()
        assert isinstance(resolver._valid_keycodes, set)
