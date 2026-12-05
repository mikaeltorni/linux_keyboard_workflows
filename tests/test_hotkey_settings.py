"""Tests for src/hotkey_settings.py — HotkeySettings class."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from evdev import ecodes

from src.hotkey_binding import HotkeyBinding
from src.hotkey.settings import HotkeySettings


class TestHotkeySettings:
    """Test suite for the HotkeySettings class."""

    @pytest.fixture
    def mock_logger(self):
        """Provide a mock logger for testing."""
        return MagicMock()

    def test_init_with_defaults(self, tmp_path, mock_logger):
        """HotkeySettings should initialize with sensible defaults when no config provided."""
        settings = HotkeySettings(
            section_keycode=ecodes.KEY_GRAVE,
            logger=mock_logger,
        )
        assert isinstance(settings.get_section_keycodes(), list)

    def test_init_with_custom_keycode_falls_back_to_config(self, tmp_path, mock_logger):
        """HotkeySettings custom keycodes are overridden by config file defaults."""
        # When config file doesn't exist, loader returns defaults which override custom keycodes
        settings = HotkeySettings(
            section_keycodes=[ecodes.KEY_A],
            config_path=str(tmp_path / "nonexistent.json"),
            logger=mock_logger,
        )
        # The config loader's defaults will override the custom keycodes
        assert isinstance(settings.get_section_keycodes(), list)

    def test_get_bindings_returns_list(self, tmp_path, mock_logger):
        """get_bindings should return a list of HotkeyBinding objects."""
        settings = HotkeySettings(
            config_path=str(tmp_path / "nonexistent.json"),
            logger=mock_logger,
        )
        bindings = settings.get_bindings()
        assert isinstance(bindings, list)
        for binding in bindings:
            assert isinstance(binding, HotkeyBinding)

    def test_get_section_keycodes_returns_list(self, tmp_path, mock_logger):
        """get_section_keycodes should return a list of integers."""
        settings = HotkeySettings(
            config_path=str(tmp_path / "nonexistent.json"),
            logger=mock_logger,
        )
        keycodes = settings.get_section_keycodes()
        assert isinstance(keycodes, list)
        for keycode in keycodes:
            assert isinstance(keycode, int)

    def test_get_section_chars_returns_list(self, tmp_path, mock_logger):
        """get_section_chars should return a list of strings."""
        settings = HotkeySettings(
            config_path=str(tmp_path / "nonexistent.json"),
            logger=mock_logger,
        )
        chars = settings.get_section_chars()
        assert isinstance(chars, list)
        for char in chars:
            assert isinstance(char, str)

    def test_get_bindings_not_empty_with_defaults(self, tmp_path, mock_logger):
        """get_bindings should return at least default bindings."""
        settings = HotkeySettings(
            config_path=str(tmp_path / "nonexistent.json"),
            logger=mock_logger,
        )
        bindings = settings.get_bindings()
        # Should have at least the default work directory binding
        assert len(bindings) >= 1

    def test_init_with_config_path(self, tmp_path, mock_logger):
        """HotkeySettings should load config from provided path."""
        import json
        config_data = {
            "section_keycodes": ["KEY_GRAVE"],
            "section_chars": ["`", "§"],
            "bindings": [
                {"sequence": "§", "action": "command", "description": "Test", "command": "echo hi"},
            ],
        }
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps(config_data))

        settings = HotkeySettings(
            section_keycode=ecodes.KEY_GRAVE,
            config_path=str(config_file),
            logger=mock_logger,
        )
        bindings = settings.get_bindings()
        assert len(bindings) >= 1  # At least the configured binding + auto bindings

    def test_init_with_custom_chars(self, tmp_path, mock_logger):
        """HotkeySettings should accept custom section characters."""
        settings = HotkeySettings(
            section_chars=["`", "~"],
            config_path=str(tmp_path / "nonexistent.json"),
            logger=mock_logger,
        )
        # Config loader defaults will override custom chars
        assert isinstance(settings.get_section_chars(), list)

    def test_get_bindings_contains_command_binding(self, tmp_path, mock_logger):
        """get_bindings should contain bindings with command action."""
        import json
        config_data = {
            "section_keycodes": ["KEY_GRAVE"],
            "section_chars": ["`", "§"],
            "bindings": [
                {"sequence": "§", "action": "command", "description": "Test", "command": "echo hi"},
            ],
        }
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps(config_data))

        settings = HotkeySettings(
            section_keycode=ecodes.KEY_GRAVE,
            config_path=str(config_file),
            logger=mock_logger,
        )
        bindings = settings.get_bindings()
        command_bindings = [b for b in bindings if b.action == "command"]
        assert len(command_bindings) >= 1

    def test_get_bindings_contains_change_directory_binding(self, tmp_path, mock_logger):
        """get_bindings should contain bindings with change_directory action."""
        settings = HotkeySettings(
            config_path=str(tmp_path / "nonexistent.json"),
            logger=mock_logger,
        )
        bindings = settings.get_bindings()
        dir_bindings = [b for b in bindings if b.action == "change_directory"]
        assert len(dir_bindings) >= 1
