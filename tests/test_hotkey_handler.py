"""Tests for src/hotkey_handler.py — HotkeyHandler."""

from unittest.mock import MagicMock, patch

import pytest


class TestHotkeyHandler:
    """Test suite for HotkeyHandler."""

    def test_init_stores_action_executor(self):
        """__init__ should store the action executor reference."""
        from src.hotkey.handler import HotkeyHandler

        mock_executor = MagicMock()
        handler = HotkeyHandler(action_executor=mock_executor)
        assert handler.action_executor is mock_executor

    def test_handle_delegates_to_action_executor(self):
        """handle() should delegate to action_executor.execute()."""
        from src.hotkey.handler import HotkeyHandler

        mock_executor = MagicMock()
        handler = HotkeyHandler(action_executor=mock_executor)

        mock_binding = MagicMock(sequence="§a", action="command")
        mock_ui = MagicMock()

        handler.handle(mock_binding, mock_ui)

        mock_executor.execute.assert_called_once_with(mock_binding, mock_ui, command_text=None)

    def test_handle_logs_entry(self):
        """handle() should log entry with binding details."""
        from src.hotkey.handler import HotkeyHandler

        mock_executor = MagicMock()
        handler = HotkeyHandler(action_executor=mock_executor)

        mock_binding = MagicMock(
            sequence="§b",
            action="command",
            path="/some/path",
            command=None,
        )
        mock_ui = MagicMock()

        with patch.object(handler, "log_entry") as mock_log:
            handler.handle(mock_binding, mock_ui)

        assert mock_log.called
        call_kwargs = mock_log.call_args[1] if mock_log.call_args[1] else {}
        # log_entry is called via the BaseComponent pattern — verify it was called
        assert mock_log.called
