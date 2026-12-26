"""Manage free-form command entry after a command-overlay binding matches.

The command overlay behaves like a small single-line console input: text is
collected into a buffer with an insertion cursor, and the usual terminal
editing shortcuts work so commands can be written and corrected efficiently:

    Movement
        Left / Right            move the cursor one character
        Ctrl+Left / Ctrl+Right  move the cursor one word
        Home / Ctrl+A           jump to the start of the line
        End / Ctrl+E            jump to the end of the line
        Ctrl+B / Ctrl+F         back / forward one character (readline style)

    Deletion
        Backspace               delete the character before the cursor
        Delete / Ctrl+D         delete the character after the cursor
        Ctrl+Backspace / Ctrl+W delete the word before the cursor
        Ctrl+Delete             delete the word after the cursor
        Ctrl+U                  delete from the cursor to the start of line
        Ctrl+K                  delete from the cursor to the end of line
        Ctrl+H                  same as Backspace (readline style)

Holding a navigation or deletion key repeats it (key autorepeat is honoured),
so the cursor can be moved across long commands quickly.

Caps Lock is honoured while typing so ALL-CAPS commands and environment-variable
names (``MAKEFLAGS``, ``DEBUG=1``) can be entered without holding Shift: with
Caps Lock on, letters come out upper case and Shift inverts individual letters
back to lower case, exactly as a terminal behaves.
"""

import sys

from ..native import review_module

from ..base_component import BaseComponent
from ..hotkey_binding import HotkeyBinding
from ..keyboard.translator import KeyTranslator
from ..overlay.overlay_protocol import OverlayController
from ..service_console import show_message
from .line_editor import LineEditor

RouteDecision = tuple[bool, HotkeyBinding | None, list[int] | None]


class CommandModeController(BaseComponent):
    """Collect and submit text typed into the colored command overlay."""

    def __init__(
        self,
        translator: KeyTranslator,
        overlay: OverlayController,
        sound_player=None,
        logger=None,
    ):
        """Connect the native command controller to the service.
        Parameters: self - controller; translator - keyboard layout; overlay - command display;
            sound_player - optional sound output; logger - service diagnostics.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} translator={type(translator).__name__} "
              f"overlay={type(overlay).__name__} sound_player={type(sound_player).__name__} "
              f"logger={type(logger).__name__}", file=sys.stderr)
        super().__init__(logger)
        self.translator = translator
        self.overlay = overlay
        self.sound_player = sound_player
        self._editor = LineEditor()
        self._entry = review_module().CommandEntry(
            translator, overlay, self._editor, show_message, sound_player
        )
        self.handle = self._entry.handle
        self.enter = self._entry.enter
        self.reset = self._entry.reset
        self.set_status = self._entry.set_status
        self.finish_awaiting = self._entry.finish_awaiting
        self.consume_submitted_command = self._entry.consume_submitted_command
        self._enter_awaiting = self._entry._enter_awaiting
        self._render = self._entry._render
        print(None, file=sys.stderr)

    active = property(lambda self: self._entry.active,
                      lambda self, value: setattr(self._entry, "active", value))
    awaiting = property(lambda self: self._entry.awaiting)
    buffer = property(lambda self: self._editor.buffer)
    cursor = property(lambda self: self._editor.cursor)
