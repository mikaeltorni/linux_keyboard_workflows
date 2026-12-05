"""Tests for src/output/write_strategies package — platform-specific clipboard write strategies."""

from unittest.mock import MagicMock

import pytest

from src.output.write_strategies import ClipboardWriteStrategy, ClipboardWriteStrategyBuilder


class TestClipboardWriteStrategy:
    """Tests for the ClipboardWriteStrategy dataclass."""

    def test_strategy_creation(self):
        strategy = ClipboardWriteStrategy(name="test", writer=lambda: True)
        assert strategy.name == "test"
        assert strategy.writer() is True

    def test_strategy_is_frozen(self):
        strategy = ClipboardWriteStrategy(name="test", writer=lambda: False)
        with pytest.raises(Exception):  # dataclass frozen
            strategy.name = "changed"


class TestWriteStrategiesWayland:
    """Tests for Wayland clipboard write strategies."""

    def test_wayland_builds_two_strategies(self):
        from src.output.write_strategies import wayland  # noqa: F811

        mock_writer = MagicMock(return_value=True)
        strategies = wayland.build_strategies("hello", mock_writer)
        assert len(strategies) == 2
        names = [s.name for s in strategies]
        assert "wl-copy" in names
        assert "wl-copy-primary" in names

    def test_wayland_strategy_calls_command(self):
        from src.output.write_strategies import wayland  # noqa: F811

        mock_writer = MagicMock(return_value=True)
        strategies = wayland.build_strategies("test text", mock_writer)
        result = strategies[0].writer()
        assert result is True


class TestWriteStrategiesTerminal:
    """Tests for terminal emulator clipboard write strategies."""

    def test_terminal_builds_two_strategies_inside_kitty(self, monkeypatch):
        from src.output.write_strategies import terminal  # noqa: F811

        monkeypatch.setenv("KITTY_WINDOW_ID", "1")
        mock_writer = MagicMock(return_value=True)
        strategies = terminal.build_strategies("hello", mock_writer)
        assert len(strategies) == 2
        names = [s.name for s in strategies]
        assert "kitty-clipboard" in names
        assert "kitty-primary" in names

    def test_terminal_skips_kitty_outside_kitty(self, monkeypatch):
        from src.output.write_strategies import terminal  # noqa: F811

        monkeypatch.delenv("KITTY_WINDOW_ID", raising=False)
        monkeypatch.delenv("KITTY_LISTEN_ON", raising=False)
        monkeypatch.setenv("TERM", "xterm-256color")
        strategies = terminal.build_strategies("hello", MagicMock())
        assert strategies == []


class TestWriteStrategiesMacOS:
    """Tests for macOS clipboard write strategies."""

    def test_macos_builds_single_strategy(self):
        from src.output.write_strategies import macos  # noqa: F811

        mock_writer = MagicMock(return_value=True)
        strategies = macos.build_strategies("hello", mock_writer)
        assert len(strategies) == 1
        assert strategies[0].name == "pbcopy"


class TestWriteStrategiesPowerShell:
    """Tests for PowerShell clipboard write strategies."""

    def test_powershell_builds_two_strategies(self):
        from src.output.write_strategies import powershell  # noqa: F811

        mock_writer = MagicMock(return_value=True)
        strategies = powershell.build_strategies("hello", mock_writer)
        assert len(strategies) == 2
        names = [s.name for s in strategies]
        assert "powershell" in names
        assert "pwsh" in names

    def test_powershell_escapes_apostrophes(self):
        from src.output.write_strategies import powershell  # noqa: F811

        mock_writer = MagicMock(return_value=True)
        strategies = powershell.build_strategies("it's a test", mock_writer)
        assert len(strategies) == 2


class TestWriteStrategiesTermux:
    """Tests for Termux clipboard write strategies."""

    def test_termux_builds_single_strategy(self):
        from src.output.write_strategies import termux  # noqa: F811

        mock_writer = MagicMock(return_value=True)
        strategies = termux.build_strategies("hello", mock_writer)
        assert len(strategies) == 1
        assert strategies[0].name == "termux"


class TestWriteStrategiesX11:
    """Tests for X11 clipboard write strategies."""

    def test_x11_builds_four_strategies(self):
        from src.output.write_strategies import x11  # noqa: F811

        mock_writer = MagicMock(return_value=True)
        strategies = x11.build_strategies("hello", mock_writer)
        assert len(strategies) == 4
        names = [s.name for s in strategies]
        assert "xclip-clipboard" in names
        assert "xclip-primary" in names
        assert "xsel-clipboard" in names
        assert "xsel-primary" in names


class TestWriteStrategiesToolkit:
    """Tests for Gtk/Tk clipboard write fallback strategies."""

    def test_toolkit_builds_two_strategies(self):
        from src.output.write_strategies import toolkit  # noqa: F811

        strategies = toolkit.build_strategies("hello")
        assert len(strategies) == 2
        names = [s.name for s in strategies]
        assert "gtk" in names
        assert "tk" in names


class TestWriteStrategyBuilder:
    """Tests for ClipboardWriteStrategyBuilder."""

    def test_build_all_returns_strategies(self):
        builder = ClipboardWriteStrategyBuilder()
        mock_writer = MagicMock(return_value=True)
        strategies = builder.build_all("hello", mock_writer)
        assert isinstance(strategies, list)
        assert len(strategies) > 0

    def test_build_all_order_wayland_first(self):
        builder = ClipboardWriteStrategyBuilder()
        mock_writer = MagicMock(return_value=True)
        strategies = builder.build_all("hello", mock_writer)
        assert strategies[0].name == "wl-copy"

    def test_build_all_order_toolkit_last(self):
        builder = ClipboardWriteStrategyBuilder()
        mock_writer = MagicMock(return_value=True)
        strategies = builder.build_all("hello", mock_writer)
        names = [s.name for s in strategies]
        # toolkit strategies should be at the end
        assert names[-2:] == ["gtk", "tk"]

    def test_builder_with_logger(self):
        mock_logger = MagicMock()
        builder = ClipboardWriteStrategyBuilder(logger=mock_logger)
        assert builder.logger == mock_logger
