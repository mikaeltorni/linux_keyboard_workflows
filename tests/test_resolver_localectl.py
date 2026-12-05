"""Tests for src/keyboard/resolver_localectl.py — LocalectlResolver."""

from unittest.mock import MagicMock, patch

import pytest

from src.keyboard.resolver_localectl import LocalectlResolver


class TestLocalectlResolverInit:
    """Tests for LocalectlResolver initialization."""

    def test_init_default(self):
        resolver = LocalectlResolver()
        assert resolver.SUPPORTED_LAYOUTS == {"fi", "se"}

    def test_init_with_logger(self):
        mock_logger = MagicMock()
        resolver = LocalectlResolver(logger=mock_logger)
        assert resolver.logger == mock_logger


class TestLocalectlResolve:
    """Tests for the resolve() method."""

    @patch("subprocess.run")
    def test_resolve_success(self, mock_run):
        mock_result = MagicMock(
            returncode=0,
            stdout="X11 Layout: fi\nX11 Model: pc105",
            stderr="",
        )
        mock_run.return_value = mock_result
        resolver = LocalectlResolver()
        result = resolver.resolve()
        assert result is not None
        assert " " in result.char_to_code

    @patch("subprocess.run")
    def test_resolve_file_not_found(self, mock_run):
        mock_run.side_effect = FileNotFoundError()
        resolver = LocalectlResolver()
        result = resolver.resolve()
        assert result is None

    @patch("subprocess.run")
    def test_resolve_nonzero_returncode(self, mock_run):
        mock_result = MagicMock(returncode=1, stderr="error", stdout="")
        mock_run.return_value = mock_result
        resolver = LocalectlResolver()
        result = resolver.resolve()
        assert result is None


class TestLocalectlParseLayout:
    """Tests for _parse_layout method."""

    def test_parse_fi(self):
        output = "X11 Layout: fi\nX11 Model: pc105"
        resolver = LocalectlResolver()
        assert resolver._parse_layout(output) == "fi"

    def test_parse_se(self):
        output = "X11 Layout: se\nX11 Model: pc105"
        resolver = LocalectlResolver()
        assert resolver._parse_layout(output) == "se"

    def test_parse_multiple(self):
        output = "X11 Layout: fi,us\nX11 Model: pc105"
        resolver = LocalectlResolver()
        assert resolver._parse_layout(output) == "fi"

    def test_parse_uppercase(self):
        output = "X11 Layout: FI\nX11 Model: pc105"
        resolver = LocalectlResolver()
        assert resolver._parse_layout(output) == "fi"

    def test_parse_no_match(self):
        output = "System Locale: LANG=en_US.UTF-8\nVC Keymap: us"
        resolver = LocalectlResolver()
        assert resolver._parse_layout(output) is None

    def test_parse_empty(self):
        resolver = LocalectlResolver()
        assert resolver._parse_layout("") is None


class TestLocalectlBuildKeymap:
    """Tests for _build_keymap method."""

    def test_build_unsupported_layout(self):
        resolver = LocalectlResolver()
        assert resolver._build_keymap("us") is None
        assert resolver._build_keymap("de") is None

    def test_build_fi(self):
        resolver = LocalectlResolver()
        result = resolver._build_keymap("fi")
        assert result is not None
        assert " " in result.char_to_code
        assert "§" in result.char_to_code
        assert "<" in result.char_to_code

    def test_build_se(self):
        resolver = LocalectlResolver()
        result = resolver._build_keymap("se")
        assert result is not None
        # Swedish and Finnish share the same curated keymap
        assert " " in result.char_to_code
        assert "§" in result.char_to_code

    def test_build_fi_has_shifted_mappings(self):
        resolver = LocalectlResolver()
        result = resolver._build_keymap("fi")
        # Check shifted mappings exist
        assert "/" in result.char_to_code  # shift+slash
        assert "_" in result.char_to_code  # shift+slash
        assert ":" in result.char_to_code  # shift+dot
        assert ";" in result.char_to_code  # shift+comma
        assert "*" in result.char_to_code  # shift+backslash
        assert "±" in result.char_to_code  # shift+grave
        assert ">" in result.char_to_code  # shift+102nd

    def test_build_fi_maps_nordic_letter_keys(self):
        """Dedicated ö/ä/å keys type those letters; apostrophe stays on backslash."""
        from evdev import ecodes

        keymap = LocalectlResolver()._build_keymap("fi")
        assert keymap.code_to_char[ecodes.KEY_SEMICOLON] == "ö"
        assert keymap.code_to_char[ecodes.KEY_APOSTROPHE] == "ä"
        assert keymap.code_to_char[ecodes.KEY_LEFTBRACE] == "å"
        assert keymap.code_to_char[ecodes.KEY_BACKSLASH] == "'"
        assert keymap.char_to_code["ö"] == (ecodes.KEY_SEMICOLON, False)
        assert keymap.char_to_code["Ö"] == (ecodes.KEY_SEMICOLON, True)
        assert keymap.char_to_code["ä"] == (ecodes.KEY_APOSTROPHE, False)
        assert keymap.char_to_code["Ä"] == (ecodes.KEY_APOSTROPHE, True)
        assert keymap.char_to_code["å"] == (ecodes.KEY_LEFTBRACE, False)
        assert keymap.char_to_code["Å"] == (ecodes.KEY_LEFTBRACE, True)
        assert keymap.char_to_code["'"] == (ecodes.KEY_BACKSLASH, False)

    def test_build_se_shares_nordic_letter_keys(self):
        from evdev import ecodes

        fi = LocalectlResolver()._build_keymap("fi")
        se = LocalectlResolver()._build_keymap("se")
        for keycode in (
            ecodes.KEY_SEMICOLON,
            ecodes.KEY_APOSTROPHE,
            ecodes.KEY_LEFTBRACE,
            ecodes.KEY_BACKSLASH,
        ):
            assert se.code_to_char[keycode] == fi.code_to_char[keycode]
        for letter in "öäåÖÄÅ'":
            assert se.char_to_code[letter] == fi.char_to_code[letter]
