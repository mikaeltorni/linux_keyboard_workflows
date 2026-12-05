"""Tests for src/output/read_strategies package — platform-specific clipboard read strategies."""

from unittest.mock import MagicMock

import pytest

from src.output.read_strategies import ClipboardReadStrategy, ClipboardReadStrategyBuilder


class TestClipboardReadStrategy:
    """Tests for the ClipboardReadStrategy dataclass."""

    def test_strategy_creation(self):
        strategy = ClipboardReadStrategy(name="test", reader=lambda: "hello")
        assert strategy.name == "test"
        assert strategy.reader() == "hello"

    def test_strategy_is_frozen(self):
        strategy = ClipboardReadStrategy(name="test", reader=lambda: None)
        with pytest.raises(Exception):  # dataclass frozen
            strategy.name = "changed"


class TestReadStrategiesEnv:
    """Tests for environment variable read strategies."""

    def test_env_strategy_reads_variable(self, monkeypatch):
        from src.output.read_strategies import env  # noqa: F811

        monkeypatch.setenv("PHRASE_AUTOMATION_CLIPBOARD", "  hello world  ")
        strategies = env.build_strategies()
        assert len(strategies) == 1
        assert strategies[0].name == "env"
        assert strategies[0].reader() == "hello world"

    def test_env_strategy_empty_variable(self, monkeypatch):
        from src.output.read_strategies import env  # noqa: F811

        monkeypatch.setenv("PHRASE_AUTOMATION_CLIPBOARD", "")
        strategies = env.build_strategies()
        assert strategies[0].reader() is None


class TestReadStrategiesWayland:
    """Tests for Wayland clipboard read strategies."""

    def test_wayland_builds_four_strategies(self):
        from src.output.read_strategies import wayland  # noqa: F811

        mock_reader = MagicMock(return_value="test")
        strategies = wayland.build_strategies(mock_reader)
        assert len(strategies) == 4
        names = [s.name for s in strategies]
        assert "wl-paste" in names
        assert "wl-paste-primary" in names

    def test_wayland_strategy_calls_command(self):
        from src.output.read_strategies import wayland  # noqa: F811

        mock_reader = MagicMock(return_value="hello")
        strategies = wayland.build_strategies(mock_reader)
        result = strategies[0].reader()
        assert result == "hello"
        mock_reader.assert_called()


class TestReadStrategiesTerminal:
    """Tests for terminal emulator clipboard read strategies."""

    def test_terminal_builds_two_strategies_inside_kitty(self, monkeypatch):
        from src.output.read_strategies import terminal  # noqa: F811

        monkeypatch.setenv("KITTY_WINDOW_ID", "1")
        mock_reader = MagicMock(return_value="test")
        strategies = terminal.build_strategies(mock_reader)
        assert len(strategies) == 2
        names = [s.name for s in strategies]
        assert "kitty-clipboard" in names
        assert "kitty-primary" in names

    def test_terminal_skips_kitty_outside_kitty(self, monkeypatch):
        from src.output.read_strategies import terminal  # noqa: F811

        monkeypatch.delenv("KITTY_WINDOW_ID", raising=False)
        monkeypatch.delenv("KITTY_LISTEN_ON", raising=False)
        monkeypatch.setenv("TERM", "xterm-256color")
        strategies = terminal.build_strategies(MagicMock())
        assert strategies == []


class TestReadStrategiesMacOS:
    """Tests for macOS clipboard read strategies."""

    def test_macos_builds_single_strategy(self):
        from src.output.read_strategies import macos  # noqa: F811

        mock_reader = MagicMock(return_value="macos clip")
        strategies = macos.build_strategies(mock_reader)
        assert len(strategies) == 1
        assert strategies[0].name == "pbpaste"


class TestReadStrategiesPowerShell:
    """Tests for PowerShell clipboard read strategies."""

    def test_powershell_builds_two_strategies(self):
        from src.output.read_strategies import powershell  # noqa: F811

        mock_reader = MagicMock(return_value="ps clip")
        strategies = powershell.build_strategies(mock_reader)
        assert len(strategies) == 2
        names = [s.name for s in strategies]
        assert "powershell" in names
        assert "pwsh" in names


class TestReadStrategiesTermux:
    """Tests for Termux clipboard read strategies."""

    def test_termux_builds_single_strategy(self):
        from src.output.read_strategies import termux  # noqa: F811

        mock_reader = MagicMock(return_value="termux clip")
        strategies = termux.build_strategies(mock_reader)
        assert len(strategies) == 1
        assert strategies[0].name == "termux"


class TestReadStrategiesX11:
    """Tests for X11 clipboard read strategies."""

    def test_x11_builds_four_strategies(self):
        from src.output.read_strategies import x11  # noqa: F811

        mock_reader = MagicMock(return_value="x11 clip")
        strategies = x11.build_strategies(mock_reader)
        assert len(strategies) == 4
        names = [s.name for s in strategies]
        assert "xclip-clipboard" in names
        assert "xclip-primary" in names
        assert "xsel-clipboard" in names
        assert "xsel-primary" in names


class TestReadStrategiesToolkit:
    """Tests for Gtk/Tk clipboard read fallback strategies."""

    def test_toolkit_builds_two_strategies(self):
        from src.output.read_strategies import toolkit  # noqa: F811

        strategies = toolkit.build_strategies()
        assert len(strategies) == 2
        names = [s.name for s in strategies]
        assert "gtk" in names
        assert "tk" in names


class TestReadStrategyBuilder:
    """Tests for ClipboardReadStrategyBuilder."""

    def test_build_all_returns_strategies(self):
        builder = ClipboardReadStrategyBuilder()
        mock_reader = MagicMock(return_value=None)
        strategies = builder.build_all(mock_reader)
        assert isinstance(strategies, list)
        assert len(strategies) > 0

    def test_build_all_order_env_first(self):
        builder = ClipboardReadStrategyBuilder()
        from src.output.read_strategies import env  # noqa: F811

        mock_reader = MagicMock(return_value=None)
        strategies = builder.build_all(mock_reader)
        assert strategies[0].name == "env"

    def test_build_all_order_toolkit_last(self):
        builder = ClipboardReadStrategyBuilder()
        mock_reader = MagicMock(return_value=None)
        strategies = builder.build_all(mock_reader)
        names = [s.name for s in strategies]
        # toolkit strategies should be at the end
        assert names[-2:] == ["gtk", "tk"]

    def test_builder_with_logger(self):
        mock_logger = MagicMock()
        builder = ClipboardReadStrategyBuilder(logger=mock_logger)
        assert builder.logger == mock_logger
