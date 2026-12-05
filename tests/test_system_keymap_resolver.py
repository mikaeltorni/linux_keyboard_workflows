"""Tests for src/keyboard/keymap_resolver.py — SystemKeymapResolver and ResolvedKeymap."""

import os
from unittest.mock import MagicMock, patch

import pytest

from src.keyboard.keymap_resolver import (
    IGNORED_KEYSYMS,
    KEYSYM_SYMBOL_MAP,
    ResolvedKeymap,
    SystemKeymapResolver,
)


class TestResolvedKeymap:
    """Tests for the ResolvedKeymap dataclass."""

    def test_init_with_mappings(self):
        code_to_char = {32: " ", 44: ","}
        char_to_code = {" ": (32, False), ",": (44, False)}
        rm = ResolvedKeymap(code_to_char=code_to_char, char_to_code=char_to_code)
        assert rm.code_to_char == code_to_char
        assert rm.char_to_code == char_to_code

    def test_resolved_keymap_not_frozen(self):
        """ResolvedKeymap is a regular dataclass (not frozen), so assignment works."""
        rm = ResolvedKeymap(code_to_char={}, char_to_code={})
        rm.code_to_char = {1: "x"}
        assert rm.code_to_char == {1: "x"}


class TestSystemKeymapResolverInit:
    """Tests for SystemKeymapResolver initialization."""

    def test_init_with_no_logger(self):
        resolver = SystemKeymapResolver()
        assert resolver._valid_keycodes is not None
        assert len(resolver._valid_keycodes) > 0

    def test_init_with_provided_logger(self):
        mock_logger = MagicMock()
        resolver = SystemKeymapResolver(logger=mock_logger)
        assert resolver.logger == mock_logger


class TestSystemKeymapResolverResolve:
    """Tests for the resolve() method."""

    @patch.object(SystemKeymapResolver, "_resolve_from_localectl", return_value=None)
    @patch.object(SystemKeymapResolver, "_resolve_from_xmodmap", return_value=None)
    @patch.object(SystemKeymapResolver, "_resolve_from_dumpkeys", return_value=None)
    def test_resolve_all_fail_returns_none(self, mock_dumpkeys, mock_xmodmap, mock_localectl):
        resolver = SystemKeymapResolver()
        result = resolver.resolve()
        assert result is None

    @patch.object(SystemKeymapResolver, "_resolve_from_localectl")
    def test_resolve_first_success_returns_mapping(self, mock_localectl):
        expected = ResolvedKeymap(code_to_char={}, char_to_code={})
        mock_localectl.return_value = expected
        resolver = SystemKeymapResolver()
        result = resolver.resolve()
        assert result is expected
        mock_localectl.assert_called_once()


class TestSystemKeymapResolverLocalectl:
    """Tests for _resolve_from_localectl and related methods."""

    def test_parse_localectl_layout_fi(self):
        output = "X11 Layout: fi\nX11 Model: pc105"
        resolver = SystemKeymapResolver()
        result = resolver._parse_localectl_layout(output)
        assert result == "fi"

    def test_parse_localectl_layout_multiple(self):
        output = "X11 Layout: fi,us\nX11 Model: pc105"
        resolver = SystemKeymapResolver()
        result = resolver._parse_localectl_layout(output)
        assert result == "fi"

    def test_parse_localectl_layout_no_match(self):
        output = "System Locale: LANG=en_US.UTF-8\nVC Keymap: us"
        resolver = SystemKeymapResolver()
        result = resolver._parse_localectl_layout(output)
        assert result is None

    @patch("subprocess.run")
    def test_resolve_from_localectl_file_not_found(self, mock_run):
        mock_run.side_effect = FileNotFoundError()
        resolver = SystemKeymapResolver()
        result = resolver._resolve_from_localectl()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_from_localectl_nonzero_returncode(self, mock_run):
        mock_result = MagicMock(returncode=1, stderr="error", stdout="")
        mock_run.return_value = mock_result
        resolver = SystemKeymapResolver()
        result = resolver._resolve_from_localectl()
        assert result is None

    def test_build_known_layout_keymap_unsupported(self):
        resolver = SystemKeymapResolver()
        result = resolver._build_known_layout_keymap("us")
        assert result is None

    def test_build_known_layout_keymap_fi(self):
        resolver = SystemKeymapResolver()
        result = resolver._build_known_layout_keymap("fi")
        assert result is not None
        assert isinstance(result, ResolvedKeymap)
        assert " " in result.char_to_code
        assert "§" in result.char_to_code

    def test_build_known_layout_keymap_se(self):
        resolver = SystemKeymapResolver()
        result = resolver._build_known_layout_keymap("se")
        assert result is not None
        assert isinstance(result, ResolvedKeymap)


class TestSystemKeymapResolverXmodmap:
    """Tests for _resolve_from_xmodmap and related methods."""

    @patch("subprocess.run")
    def test_resolve_from_xmodmap_no_display(self, mock_run):
        with patch.dict(os.environ, {}, clear=True):
            os.environ["DISPLAY"] = ""
            resolver = SystemKeymapResolver()
            result = resolver._resolve_from_xmodmap()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_from_xmodmap_file_not_found(self, mock_run):
        with patch.dict(os.environ, {"DISPLAY": ":0"}):
            mock_run.side_effect = FileNotFoundError()
            resolver = SystemKeymapResolver()
            result = resolver._resolve_from_xmodmap()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_from_xmodmap_nonzero_returncode(self, mock_run):
        with patch.dict(os.environ, {"DISPLAY": ":0"}):
            mock_result = MagicMock(returncode=1, stderr="error", stdout="")
            mock_run.return_value = mock_result
            resolver = SystemKeymapResolver()
            result = resolver._resolve_from_xmodmap()
        assert result is None

    def test_parse_xmodmap_output_empty(self):
        resolver = SystemKeymapResolver()
        result = resolver._parse_xmodmap_output("")
        assert result is None

    def test_parse_xmodmap_output_valid(self):
        output = """keycode  10 = a A
keycode  26 = slash question
"""
        resolver = SystemKeymapResolver()
        result = resolver._parse_xmodmap_output(output)
        assert result is not None
        assert isinstance(result, ResolvedKeymap)


class TestSystemKeymapResolverDumpkeys:
    """Tests for _resolve_from_dumpkeys and related methods."""

    @patch("subprocess.run")
    def test_resolve_from_dumpkeys_file_not_found(self, mock_run):
        mock_run.side_effect = FileNotFoundError()
        resolver = SystemKeymapResolver()
        result = resolver._resolve_from_dumpkeys()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_from_dumpkeys_nonzero_returncode(self, mock_run):
        mock_result = MagicMock(returncode=1, stderr="error", stdout="")
        mock_run.return_value = mock_result
        resolver = SystemKeymapResolver()
        result = resolver._resolve_from_dumpkeys()
        assert result is None

    def test_parse_dumpkeys_output_empty(self):
        resolver = SystemKeymapResolver()
        result = resolver._parse_dumpkeys_output("")
        assert result is None


class TestSystemKeymapResolverHelpers:
    """Tests for helper methods."""

    def test_keysym_to_char_direct(self):
        resolver = SystemKeymapResolver()
        assert resolver._keysym_to_char("a") == "a"

    def test_keysym_to_char_map(self):
        resolver = SystemKeymapResolver()
        assert resolver._keysym_to_char("space") == " "
        assert resolver._keysym_to_char("slash") == "/"
        assert resolver._keysym_to_char("backslash") == "\\"

    def test_keysym_to_char_none(self):
        resolver = SystemKeymapResolver()
        assert resolver._keysym_to_char(None) is None

    def test_keysym_to_char_ignored(self):
        resolver = SystemKeymapResolver()
        assert resolver._keysym_to_char("nosymbol") is None
        assert resolver._keysym_to_char("voidsymbol") is None

    def test_normalize_keysym(self):
        resolver = SystemKeymapResolver()
        assert resolver._normalize_keysym("SPACE") == "space"
        assert resolver._normalize_keysym(None) is None
        assert resolver._normalize_keysym("nosymbol") is None

    def test_is_direct_keysym_char(self):
        resolver = SystemKeymapResolver()
        assert resolver._is_direct_keysym_char("a") is True
        assert resolver._is_direct_keysym_char(" ") is True
        assert resolver._is_direct_keysym_char("") is False
        assert resolver._is_direct_keysym_char("ab") is False

    def test_safe_int_valid(self):
        resolver = SystemKeymapResolver()
        assert resolver._safe_int("42") == 42

    def test_safe_int_invalid(self):
        resolver = SystemKeymapResolver()
        assert resolver._safe_int("abc") is None
        assert resolver._safe_int("") is None


class TestConstants:
    """Tests for module-level constants."""

    def test_keysym_symbol_map_has_space(self):
        assert KEYSYM_SYMBOL_MAP["space"] == " "

    def test_ignored_keysyms(self):
        assert "nosymbol" in IGNORED_KEYSYMS
        assert "voidsymbol" in IGNORED_KEYSYMS
