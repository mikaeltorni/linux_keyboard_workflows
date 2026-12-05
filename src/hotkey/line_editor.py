"""Reusable single-line text editor with terminal-style editing shortcuts.

This isolates the buffer/cursor bookkeeping shared by overlay text-entry modes
(the colored command overlay and the notes compose overlay) so the navigation
and deletion shortcuts behave identically everywhere. It holds no UI or routing
state: callers feed it key codes and read back ``buffer``/``cursor`` plus a
rendered string with a caret glyph.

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

Components:
    - LineEditor: Mutable buffer/cursor state plus editing-key application.
"""

from __future__ import annotations

from evdev import ecodes

# Glyph rendered at the insertion point so the cursor position is visible. A
# thin vertical block is used instead of "|" so it is not confused with a
# literal pipe character typed into a shell command.
CARET = "█"  # █ full block (no blank on either side)


class LineEditor:
    """A single editable line of text with an insertion cursor."""

    def __init__(self, text: str = "") -> None:
        """Initialize the editor with optional starting text.

        Args:
            text: Initial buffer contents; the cursor starts at its end.
        """
        self.buffer = text
        self.cursor = len(text)

    def reset(self, text: str = "") -> None:
        """Replace the buffer and move the cursor to its end.

        Args:
            text: New buffer contents.
        """
        self.buffer = text
        self.cursor = len(text)

    def insert(self, char: str) -> None:
        """Insert ``char`` at the cursor and advance past it.

        Args:
            char: The text to insert (usually a single character).
        """
        self.buffer = self.buffer[: self.cursor] + char + self.buffer[self.cursor :]
        self.cursor += len(char)

    def apply_editing_key(self, keycode: int, ctrl_down: bool) -> bool:
        """Apply a cursor-movement or deletion key.

        Args:
            keycode: The pressed evdev key code.
            ctrl_down: Whether a Ctrl key is held, selecting the word-wise and
                line-editing variants of the navigation keys.

        Returns:
            True when the key was handled as an editing command (so no literal
            character should be inserted), False otherwise.
        """
        end = len(self.buffer)

        if keycode == ecodes.KEY_LEFT:
            self.cursor = self._word_left() if ctrl_down else max(0, self.cursor - 1)
            return True
        if keycode == ecodes.KEY_RIGHT:
            self.cursor = self._word_right() if ctrl_down else min(end, self.cursor + 1)
            return True
        if keycode == ecodes.KEY_HOME:
            self.cursor = 0
            return True
        if keycode == ecodes.KEY_END:
            self.cursor = end
            return True
        if keycode == ecodes.KEY_BACKSPACE:
            self._delete_range(self._word_left() if ctrl_down else self.cursor - 1, self.cursor)
            return True
        if keycode == ecodes.KEY_DELETE:
            self._delete_range(self.cursor, self._word_right() if ctrl_down else self.cursor + 1)
            return True

        if not ctrl_down:
            return False

        # Readline-style Ctrl shortcuts (only meaningful with Ctrl held).
        if keycode == ecodes.KEY_A:
            self.cursor = 0
            return True
        if keycode == ecodes.KEY_E:
            self.cursor = end
            return True
        if keycode == ecodes.KEY_B:
            self.cursor = max(0, self.cursor - 1)
            return True
        if keycode == ecodes.KEY_F:
            self.cursor = min(end, self.cursor + 1)
            return True
        if keycode == ecodes.KEY_W:
            self._delete_range(self._word_left(), self.cursor)
            return True
        if keycode == ecodes.KEY_U:
            self._delete_range(0, self.cursor)
            return True
        if keycode == ecodes.KEY_K:
            self._delete_range(self.cursor, end)
            return True
        if keycode == ecodes.KEY_D:
            self._delete_range(self.cursor, self.cursor + 1)
            return True
        if keycode == ecodes.KEY_H:
            self._delete_range(self.cursor - 1, self.cursor)
            return True
        return False

    def render(self) -> str:
        """Return the buffer text with the caret glyph at the cursor position."""
        return self.buffer[: self.cursor] + CARET + self.buffer[self.cursor :]

    def _delete_range(self, start: int, stop: int) -> None:
        """Delete ``buffer[start:stop]`` (clamped) and place the cursor at the cut.

        Args:
            start: Inclusive start index (clamped to the buffer bounds).
            stop: Exclusive end index (clamped to the buffer bounds).
        """
        start = max(0, min(start, len(self.buffer)))
        stop = max(0, min(stop, len(self.buffer)))
        if start >= stop:
            return
        self.buffer = self.buffer[:start] + self.buffer[stop:]
        self.cursor = start

    def _word_left(self) -> int:
        """Return the cursor index one word to the left of the current cursor."""
        index = self.cursor
        while index > 0 and self.buffer[index - 1].isspace():
            index -= 1
        while index > 0 and not self.buffer[index - 1].isspace():
            index -= 1
        return index

    def _word_right(self) -> int:
        """Return the cursor index one word to the right of the current cursor."""
        index = self.cursor
        end = len(self.buffer)
        while index < end and self.buffer[index].isspace():
            index += 1
        while index < end and not self.buffer[index].isspace():
            index += 1
        return index
