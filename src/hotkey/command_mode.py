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

from collections.abc import Callable

from evdev import InputEvent, ecodes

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
        """Initialize command entry with its translation and UI dependencies.

        Args:
            translator: Layout-aware keycode-to-character translator.
            overlay: Controller rendering the command buffer.
            sound_player: Optional player for the matched binding's sound.
            logger: Debug logger instance used for entry logs.
        """
        self.translator = translator
        self.overlay = overlay
        self.sound_player = sound_player
        self.active = False
        self._editor = LineEditor()
        self._pending_binding: HotkeyBinding | None = None
        self._submitted_command: str | None = None
        self._awaiting = False
        self._frozen_prompt = ""
        self._status_line = ""
        super().__init__(logger)
        self.log_entry("command_mode.py_CommandModeController.__init__")

    @property
    def buffer(self) -> str:
        """Read the command typed so far.

        Parameters: self - command entry.
        Returns: the text.
        """
        return self._editor.buffer

    @property
    def cursor(self) -> int:
        """Read the insertion point.

        Parameters: self - command entry.
        Returns: the number of characters before it.
        """
        return self._editor.cursor

    def enter(self, binding: HotkeyBinding) -> RouteDecision:
        """Start collecting a command for the matched overlay binding.

        Args:
            binding: The matched command-entry binding (a launcher overlay or
                project/global command save action) whose color and sound
                configure the editor.

        Returns:
            A route decision that swallows the triggering key while the overlay
            opens (``(False, None, None)``).
        """
        self.log_entry("command_mode.py_enter", sequence=binding.sequence)
        self.active = True
        self._editor.reset()
        self._pending_binding = binding
        if self.sound_player is not None and binding.sound:
            self.sound_player.play(binding.sound)
        self.overlay.set_color(binding.overlay_color)
        self.overlay.show("", centered=True)
        show_message(
            f"§{binding.sequence} command editor open. "
            "Type a command and press Enter (Esc cancels)."
        )
        return False, None, None

    def handle(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool = False,
        caps_lock: bool = False,
        forwarded_down: set[int] | None = None,
        forward: Callable[[InputEvent], RouteDecision] | None = None,
    ) -> RouteDecision:
        """Process one key event while command entry is active.

        Args:
            event: Incoming evdev key event.
            shift_down: Shift keycodes currently held down.
            ctrl_down: Whether a Ctrl key is currently held, enabling the
                word-wise and line-editing shortcuts.
            caps_lock: Whether Caps Lock is toggled on, so letters are typed in
                upper case without holding Shift (Shift then inverts to lower).
            forwarded_down: Keycodes pressed into the OS before command mode.
            forward: Router callback that forwards and updates held-key state.

        Returns:
            A route decision describing whether to forward the event, execute a
            submitted binding, or swallow the key during command entry.
        """
        self.log_verbose(
            "command_mode.py_handle",
            event=event,
            buffer_length=len(self.buffer),
        )
        # Key releases never edit the buffer, but the release of a key that was
        # forwarded into the OS before command mode opened must still be
        # forwarded so the held key does not get stuck down.
        if event.value == 0:
            if (
                forwarded_down is not None
                and event.code in forwarded_down
                and forward is not None
            ):
                return forward(event)
            return False, None, None

        # event.value is 1 (press) or 2 (autorepeat); both drive line editing so
        # holding a navigation/deletion key repeats it.

        if self._awaiting:
            if event.value != 0 and event.code == ecodes.KEY_ESC:
                self.finish_awaiting()
            return False, None, None

        if self._is_enter_keycode(event.code):
            command = self.buffer
            binding = self._pending_binding
            if not command or binding is None:
                self.reset()
                return False, None, None
            self._submitted_command = command
            if binding.action == "api_command":
                self._enter_awaiting(command, "§ac: generating…")
                return False, binding, None
            self.reset()
            return False, binding, None

        if event.code == ecodes.KEY_ESC:
            self.reset()
            return False, None, None

        if self._editor.apply_editing_key(event.code, ctrl_down):
            self.overlay.update(self._render())
            return False, None, None

        # A printable character: insert it at the cursor. Ctrl-modified keys are
        # treated as shortcuts above, never as text.
        if not ctrl_down:
            char = self._resolve_char(event.code, shift_down, caps_lock)
            if char:
                self._editor.insert(char)
                self.overlay.update(self._render())
        return False, None, None

    def consume_submitted_command(self) -> str | None:
        """Return and clear the most recently submitted command.

        Returns:
            The submitted command string, or ``None`` when none is pending.
        """
        command = self._submitted_command
        self._submitted_command = None
        return command

    @property
    def awaiting(self) -> bool:
        """Return whether the overlay is waiting on an async api_command result."""
        return self._awaiting

    def set_status(self, status: str) -> None:
        """Update the status line shown below the prompt in the green overlay."""
        self._status_line = status
        if self.active or self._awaiting:
            self.overlay.update(self._render())

    def finish_awaiting(self) -> None:
        """Close the api_command overlay after generation completes or is cancelled."""
        self.log_entry("command_mode.py_finish_awaiting")
        self._awaiting = False
        self._frozen_prompt = ""
        self._status_line = ""
        self.reset()

    def _enter_awaiting(self, prompt: str, status: str) -> None:
        """Keep the colored overlay open while an api_command generation runs."""
        self.log_entry("command_mode.py_enter_awaiting", prompt=prompt, status=status)
        self._awaiting = True
        self._frozen_prompt = prompt
        self._status_line = status
        self._editor.reset()
        self.overlay.update(self._render())

    def reset(self) -> None:
        """Cancel command entry and restore the overlay's default appearance."""
        self.log_entry("command_mode.py_reset", active=self.active)
        if not self.active and not self._awaiting:
            return
        self.active = False
        self._awaiting = False
        self._editor.reset()
        self._frozen_prompt = ""
        self._status_line = ""
        self._pending_binding = None
        self.overlay.set_color(None)
        self.overlay.hide()

    def _render(self) -> str:
        """Return the buffer text with the caret glyph at the cursor position."""
        if self._awaiting:
            body = self._frozen_prompt
        else:
            body = self._editor.render()
        if self._status_line:
            return f"{body}\n{self._status_line}"
        return body

    def _resolve_char(
        self, keycode: int, shift_down: set[int], caps_lock: bool = False
    ) -> str | None:
        """Resolve the character for a keycode given Shift and Caps Lock state.

        Caps Lock only affects letters: with it on, a letter comes out upper
        case, and holding Shift inverts back to lower case (matching how a
        terminal behaves). Non-letter keys are governed by Shift alone, so
        ``Caps Lock + 6`` still yields ``6`` rather than its shifted symbol.

        Args:
            keycode: The pressed evdev key code to resolve.
            shift_down: The set of Shift key codes currently held.
            caps_lock: Whether Caps Lock is toggled on.

        Returns:
            The resolved character, or ``None`` when the key produces no text.
        """
        self.log_verbose(
            "command_mode.py__resolve_char",
            keycode=keycode,
            caps_lock=caps_lock,
        )
        base = self.translator.keycode_to_char(keycode)
        shifted = self.translator.keycode_to_shifted_char(keycode)

        if caps_lock and base is not None and base.isalpha():
            # Caps Lock XOR Shift decides the letter case.
            upper = shifted if shifted is not None else base.upper()
            return base if shift_down else upper

        if shift_down and shifted:
            return shifted
        return base

    @staticmethod
    def _is_enter_keycode(keycode: int) -> bool:
        """Return whether the keycode represents main or keypad Enter.

        Args:
            keycode: The evdev key code to test.

        Returns:
            ``True`` for the main or keypad Enter key codes.
        """
        return keycode in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
