"""Clipboard service bindings for the interceptor."""

import sys

from ..native import review_module
from ..service_console import show_message
from .clipboard_commands import ClipboardCommandExecutor
from .clipboard_read import ClipboardReadStrategy, ClipboardReadStrategyBuilder
from .clipboard_write import ClipboardWriteStrategy, ClipboardWriteStrategyBuilder


class ClipboardManager:
    """Expose the native clipboard using the service's injectable providers."""

    def __init__(self, logger=None):
        """Bind the native manager after service startup.
        Parameters: self - manager; logger - optional service diagnostics.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} logger={type(logger).__name__}", file=sys.stderr)
        self.log_entry = logger.log_entry if logger is not None else lambda *a, **k: None
        self.read_builder = ClipboardReadStrategyBuilder(logger=logger)
        self.write_builder = ClipboardWriteStrategyBuilder(logger=logger)
        self.executor = ClipboardCommandExecutor(logger=logger)
        manager = review_module().Clipboard(
            self.read_builder, self.write_builder, self.executor, show_message
        )
        self.read_text = manager.read_text
        self.write_text = manager.write_text
        self._try_read_strategies = manager._try_read_strategies
        self._try_write_strategies = manager._try_write_strategies
        self._warn_read_failure = manager._warn_read_failure
        self._warn_write_failure = manager._warn_write_failure
        print(None, file=sys.stderr)
