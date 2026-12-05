"""Clipboard read strategy builder — assembles all platform strategies."""

from ...base_component import BaseComponent


class ClipboardReadStrategyBuilder(BaseComponent):
    """Builds prioritized lists of clipboard read strategies for all supported platforms."""

    def __init__(self, logger=None):
        """
        Initialize the strategy builder with debug logging.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.log_entry("read_strategies/builder.py_ClipboardReadStrategyBuilder.__init__")

    def build_all(self, command_reader):  # noqa: ANN001
        """Return the full prioritized list of clipboard read strategies.

        Args:
            command_reader: Function that reads clipboard text by executing a command.

        Returns:
            Ordered list of ClipboardReadStrategy instances, from most preferred to fallback.
        """
        self.log_entry("read_strategies/builder.py_build_all")
        return (
            self._build_env_strategies()
            + self._build_wayland_strategies(command_reader)
            + self._build_terminal_strategies(command_reader)
            + self._build_macos_strategies(command_reader)
            + self._build_powershell_strategies(command_reader)
            + self._build_termux_strategies(command_reader)
            + self._build_x11_strategies(command_reader)
            + self._build_toolkit_strategies()
        )

    def _build_env_strategies(self):  # noqa: ANN202
        """Return clipboard read strategies sourced from environment variables.

        Returns:
            Ordered list of environment-variable clipboard read strategies.
        """
        self.log_entry("read_strategies/builder.py__build_env_strategies")
        from . import env  # noqa: F811

        return env.build_strategies()

    def _build_wayland_strategies(self, command_reader):  # noqa: ANN202, ANN001
        """Return clipboard read strategies for Wayland utilities.

        Args:
            command_reader: Callable that reads text by executing a command.

        Returns:
            Ordered list of Wayland clipboard read strategies.
        """
        self.log_entry("read_strategies/builder.py__build_wayland_strategies")
        from . import wayland  # noqa: F811

        return wayland.build_strategies(command_reader)

    def _build_terminal_strategies(self, command_reader):  # noqa: ANN202, ANN001
        """Return clipboard read strategies for terminal emulators.

        Args:
            command_reader: Callable that reads text by executing a command.

        Returns:
            Ordered list of terminal clipboard read strategies.
        """
        self.log_entry("read_strategies/builder.py__build_terminal_strategies")
        from . import terminal  # noqa: F811

        return terminal.build_strategies(command_reader)

    def _build_macos_strategies(self, command_reader):  # noqa: ANN202, ANN001
        """Return clipboard read strategies for macOS utilities.

        Args:
            command_reader: Callable that reads text by executing a command.

        Returns:
            Ordered list of macOS clipboard read strategies.
        """
        self.log_entry("read_strategies/builder.py__build_macos_strategies")
        from . import macos  # noqa: F811

        return macos.build_strategies(command_reader)

    def _build_powershell_strategies(self, command_reader):  # noqa: ANN202, ANN001
        """Return clipboard read strategies for PowerShell environments.

        Args:
            command_reader: Callable that reads text by executing a command.

        Returns:
            Ordered list of PowerShell clipboard read strategies.
        """
        self.log_entry("read_strategies/builder.py__build_powershell_strategies")
        from . import powershell  # noqa: F811

        return powershell.build_strategies(command_reader)

    def _build_termux_strategies(self, command_reader):  # noqa: ANN202, ANN001
        """Return clipboard read strategies for Termux environments.

        Args:
            command_reader: Callable that reads text by executing a command.

        Returns:
            Ordered list of Termux clipboard read strategies.
        """
        self.log_entry("read_strategies/builder.py__build_termux_strategies")
        from . import termux  # noqa: F811

        return termux.build_strategies(command_reader)

    def _build_x11_strategies(self, command_reader):  # noqa: ANN202, ANN001
        """Return clipboard read strategies for X11 utilities.

        Args:
            command_reader: Callable that reads text by executing a command.

        Returns:
            Ordered list of X11 clipboard read strategies.
        """
        self.log_entry("read_strategies/builder.py__build_x11_strategies")
        from . import x11  # noqa: F811

        return x11.build_strategies(command_reader)

    def _build_toolkit_strategies(self):  # noqa: ANN202
        """Return clipboard read strategies for Gtk/Tk fallbacks.

        Returns:
            Ordered list of Gtk/Tk fallback clipboard read strategies.
        """
        self.log_entry("read_strategies/builder.py__build_toolkit_strategies")
        from . import toolkit  # noqa: F811

        return toolkit.build_strategies()
