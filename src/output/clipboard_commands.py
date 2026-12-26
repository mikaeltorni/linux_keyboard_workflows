"""Native command bindings for custom clipboard providers."""
import sys

from ..base_component import BaseComponent
from ..native import review_module


class ClipboardCommandExecutor(BaseComponent):
    """Expose the native clipboard command functions."""

    COMMAND_TIMEOUT = 1.5

    def __init__(self, logger=None):
        """Load the compiled commands on first use.
        Parameters: self - executor; logger - optional service diagnostics.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} logger={type(logger).__name__}", file=sys.stderr)
        super().__init__(logger)
        module = review_module()
        self.read_command = module.read_command
        self.write_command = module.write_command
        print(None, file=sys.stderr)
