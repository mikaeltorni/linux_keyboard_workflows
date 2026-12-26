"""Keep the service's key translator API backed by a native session table."""

import sys

from ..base_component import BaseComponent
from ..native import review_module
from .keymap_resolver import ResolvedKeymap


class KeyTranslator(BaseComponent):
    """Provide silent lookups on the grabbed input thread."""

    def __init__(self, system_keymap: ResolvedKeymap | None = None, logger=None):
        """Create a native translation table for the configured keyboard.
        Parameters: self - translator; system_keymap - detected layout; logger - service diagnostics.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} system_keymap={type(system_keymap).__name__} logger={type(logger).__name__}", file=sys.stderr)
        super().__init__(logger)
        self.system_keymap = system_keymap
        self._layout = review_module().Translation(
            list(system_keymap.code_to_char.items()) if system_keymap else [],
            list(system_keymap.char_to_code.items()) if system_keymap else [],
        )
        print(None, file=sys.stderr)

    def keycode_to_char(self, keycode: int) -> str | None:
        """Read a base character without blocking key forwarding.
        Parameters: self - translator; keycode - evdev code.
        Returns: base character or None.
        """
        return self._layout.keycode_to_char(keycode)

    def keycode_to_shifted_char(self, keycode: int) -> str | None:
        """Read a shifted character without blocking key forwarding.
        Parameters: self - translator; keycode - evdev code.
        Returns: shifted character or None.
        """
        return self._layout.keycode_to_shifted_char(keycode)

    def char_to_keycode(self, char: str) -> tuple[int, bool] | None:
        """Find a typing stroke without logging the user's text.
        Parameters: self - translator; char - character to emit.
        Returns: evdev code and shift flag, or None.
        """
        return self._layout.char_to_keycode(char)
