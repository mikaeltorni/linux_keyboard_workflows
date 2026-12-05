"""Clipboard write strategy builder — assembles all platform strategies."""

from ...base_component import BaseComponent


class ClipboardWriteStrategyBuilder(BaseComponent):
    """Builds prioritized lists of clipboard write strategies for all supported platforms."""

    def __init__(self, logger=None):
        """
        Initialize the strategy builder with debug logging.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.log_entry("write_strategies/builder.py_ClipboardWriteStrategyBuilder.__init__")

    def build_all(self, text, command_writer):  # noqa: ANN202, ANN001, ANN002
        """Return the full prioritized list of clipboard write strategies.

        Args:
            text: The text to write to the clipboard.
            command_writer: Function that writes text by executing a command.

        Returns:
            Ordered list of ClipboardWriteStrategy instances, from most preferred to fallback.
        """
        self.log_entry(
            "write_strategies/builder.py_build_all",
            text_length=len(text),
        )
        return (
            self._build_wayland_strategies(text, command_writer)
            + self._build_terminal_strategies(text, command_writer)
            + self._build_macos_strategies(text, command_writer)
            + self._build_powershell_strategies(text, command_writer)
            + self._build_termux_strategies(text, command_writer)
            + self._build_x11_strategies(text, command_writer)
            + self._build_toolkit_strategies(text)
        )

    def _build_wayland_strategies(self, text, command_writer):  # noqa: ANN202, ANN001, ANN002
        """Return clipboard write strategies for Wayland utilities.

        Args:
            text: The text to write to the clipboard.
            command_writer: Callable that writes text by executing a command.

        Returns:
            Ordered list of Wayland clipboard write strategies.
        """
        self.log_entry("write_strategies/builder.py__build_wayland_strategies")
        from . import wayland  # noqa: F811

        return wayland.build_strategies(text, command_writer)

    def _build_terminal_strategies(self, text, command_writer):  # noqa: ANN202, ANN001, ANN002
        """Return clipboard write strategies for terminal emulators.

        Args:
            text: The text to write to the clipboard.
            command_writer: Callable that writes text by executing a command.

        Returns:
            Ordered list of terminal clipboard write strategies.
        """
        self.log_entry("write_strategies/builder.py__build_terminal_strategies")
        from . import terminal  # noqa: F811

        return terminal.build_strategies(text, command_writer)

    def _build_macos_strategies(self, text, command_writer):  # noqa: ANN202, ANN001, ANN002
        """Return clipboard write strategies for macOS utilities.

        Args:
            text: The text to write to the clipboard.
            command_writer: Callable that writes text by executing a command.

        Returns:
            Ordered list of macOS clipboard write strategies.
        """
        self.log_entry("write_strategies/builder.py__build_macos_strategies")
        from . import macos  # noqa: F811

        return macos.build_strategies(text, command_writer)

    def _build_powershell_strategies(self, text, command_writer):  # noqa: ANN202, ANN001, ANN002
        """Return clipboard write strategies for PowerShell environments.

        Args:
            text: The text to write to the clipboard.
            command_writer: Callable that writes text by executing a command.

        Returns:
            Ordered list of PowerShell clipboard write strategies.
        """
        self.log_entry("write_strategies/builder.py__build_powershell_strategies")
        from . import powershell  # noqa: F811

        return powershell.build_strategies(text, command_writer)

    def _build_termux_strategies(self, text, command_writer):  # noqa: ANN202, ANN001, ANN002
        """Return clipboard write strategies for Termux environments.

        Args:
            text: The text to write to the clipboard.
            command_writer: Callable that writes text by executing a command.

        Returns:
            Ordered list of Termux clipboard write strategies.
        """
        self.log_entry("write_strategies/builder.py__build_termux_strategies")
        from . import termux  # noqa: F811

        return termux.build_strategies(text, command_writer)

    def _build_x11_strategies(self, text, command_writer):  # noqa: ANN202, ANN001, ANN002
        """Return clipboard write strategies for X11 utilities.

        Args:
            text: The text to write to the clipboard.
            command_writer: Callable that writes text by executing a command.

        Returns:
            Ordered list of X11 clipboard write strategies.
        """
        self.log_entry("write_strategies/builder.py__build_x11_strategies")
        from . import x11  # noqa: F811

        return x11.build_strategies(text, command_writer)

    def _build_toolkit_strategies(self, text):  # noqa: ANN202, ANN002
        """Return clipboard write strategies for Gtk/Tk fallbacks.

        Args:
            text: The text to write to the clipboard.

        Returns:
            Ordered list of Gtk/Tk fallback clipboard write strategies.
        """
        self.log_entry("write_strategies/builder.py__build_toolkit_strategies")
        from . import toolkit  # noqa: F811

        return toolkit.build_strategies(text)
