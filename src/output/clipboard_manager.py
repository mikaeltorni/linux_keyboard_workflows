"""Cross-desktop clipboard helper for reading and writing plain text.

This module provides a high-level ClipboardManager that orchestrates read/write
strategy builders and command execution utilities to interact with the system
clipboard across multiple desktop environments (Wayland, X11, macOS, etc.).

Modules:
    - clipboard_read: ClipboardReadStrategy dataclass + strategy builder for reading.
    - clipboard_write: ClipboardWriteStrategy dataclass + strategy builder for writing.
    - clipboard_commands: ClipboardCommandExecutor for safe subprocess execution.
"""

from ..service_console import show_message
from .clipboard_commands import ClipboardCommandExecutor
from .clipboard_read import ClipboardReadStrategy, ClipboardReadStrategyBuilder
from .clipboard_write import ClipboardWriteStrategy, ClipboardWriteStrategyBuilder


class ClipboardManager:
    """Provides read/write access to the system clipboard for text payloads.

    Orchestrates strategy builders and command execution to try multiple
    clipboard utilities in priority order until one succeeds.

    Attributes:
        read_builder: Strategy builder for constructing read attempts.
        write_builder: Strategy builder for constructing write attempts.
        executor: Command executor for running external clipboard utilities.
    """

    def __init__(self, logger=None):
        """
        Initialize the clipboard helper with debug logging.

        Args:
            logger: Debug logger instance used for entry logs.
        """
        self.log_entry = (
            logger.log_entry if logger is not None else lambda *a, **k: None
        )
        self.read_builder = ClipboardReadStrategyBuilder(logger=logger)
        self.write_builder = ClipboardWriteStrategyBuilder(logger=logger)
        self.executor = ClipboardCommandExecutor(logger=logger)
        self.log_entry("clipboard_manager.py_ClipboardManager.__init__")

    def read_text(self) -> str | None:
        """Attempt to read UTF-8 text from the clipboard using common utilities.

        Tries Wayland (wl-paste) first, then X11 (xclip/xsel), and finally a Tk
        or Gtk fallback. Returns None if no method succeeds.

        Returns:
            Clipboard text on success, None on failure.
        """
        self.log_entry("clipboard_manager.py_read_text")
        content, attempted = self._try_read_strategies(self.read_builder.build_all(self.executor.read_command))
        if content is not None:
            return content
        self._warn_read_failure(attempted)
        return None

    def write_text(self, text: str) -> bool:
        """Attempt to write UTF-8 text to the clipboard using common utilities.

        Tries Wayland (wl-copy) first, then X11 (xclip/xsel), and finally a Tk
        or Gtk fallback. Returns True when any method succeeds.

        Args:
            text: The text to write to the clipboard.

        Returns:
            True on success, False if no method succeeded.
        """
        self.log_entry(
            "clipboard_manager.py_write_text",
            text_length=len(text),
        )
        success, attempted = self._try_write_strategies(self.write_builder.build_all(text, self.executor.write_command))
        if success:
            return True
        self._warn_write_failure(attempted)
        return False

    def _try_read_strategies(
        self, strategies: list[ClipboardReadStrategy]
    ) -> tuple[str | None, list[str]]:
        """Attempt each read strategy and return the first successful result.

        Args:
            strategies: Ordered list of ClipboardReadStrategy instances to try.

        Returns:
            Tuple of (clipboard text or None, list of attempted strategy names).
        """
        self.log_entry(
            "clipboard_manager.py__try_read_strategies",
            strategy_count=len(strategies),
        )
        attempted: list[str] = []
        for strategy in strategies:
            try:
                content = strategy.reader()
            except Exception:
                attempted.append(f"{strategy.name}:error")
                continue
            if content is not None:
                return content, attempted
            attempted.append(f"{strategy.name}:missing")
        return None, attempted

    def _try_write_strategies(
        self, strategies: list[ClipboardWriteStrategy]
    ) -> tuple[bool, list[str]]:
        """Attempt each write strategy and return True once one succeeds.

        Args:
            strategies: Ordered list of ClipboardWriteStrategy instances to try.

        Returns:
            Tuple of (success boolean, list of attempted strategy names).
        """
        self.log_entry(
            "clipboard_manager.py__try_write_strategies",
            strategy_count=len(strategies),
        )
        attempted: list[str] = []
        for strategy in strategies:
            try:
                if strategy.writer():
                    return True, attempted
            except Exception:
                attempted.append(f"{strategy.name}:error")
                continue
            attempted.append(f"{strategy.name}:missing")
        return False, attempted

    def _warn_read_failure(self, attempted: list[str]) -> None:
        """Log a warning when no clipboard reader succeeds.

        Args:
            attempted: List of strategy names that were tried.
        """
        self.log_entry(
            "clipboard_manager.py__warn_read_failure",
            attempted_count=len(attempted),
        )
        show_message(
            "Warning: Could not read clipboard text (no compatible clipboard utility found). "
            f"Tried: {', '.join(attempted)}"
        )

    def _warn_write_failure(self, attempted: list[str]) -> None:
        """Log a warning when no clipboard writer succeeds.

        Args:
            attempted: List of strategy names that were tried.
        """
        self.log_entry(
            "clipboard_manager.py__warn_write_failure",
            attempted_count=len(attempted),
        )
        show_message(
            "Warning: Could not update clipboard text (no compatible clipboard utility found). "
            f"Tried: {', '.join(attempted)}"
        )
