"""Reusable multi-line text editor for the inline note-editing overlay.

This extends :class:`~src.hotkey.line_editor.LineEditor` so a note can be
composed and edited *inline* — with real line breaks — without ever launching a
separate window (VS Code). It keeps the same public surface the compose overlay
already drives (``buffer``/``cursor``/``reset``/``insert``/``render`` and
``apply_editing_key``), so it is a drop-in replacement for the single-line
editor.

The buffer is stored flat, with ``"\\n"`` characters marking line breaks, so all
of the character/word deletion and horizontal movement logic in ``LineEditor``
(Backspace, Delete, Ctrl+W/Ctrl+H, Left/Right, word moves) keeps working across
line boundaries unchanged. Only the keys whose meaning differs on a grid are
overridden here:

    Newline
        Insert ``"\\n"``      via :meth:`insert` (the compose handler binds
                              Shift+Enter to this so plain Enter still saves)

    Vertical movement
        Up / Down             move to the same column on the adjacent line;
                              returns ``False`` at the first/last line so the
                              caller can fall through to another action (the
                              compose overlay peeks the notes list there)

    Line-relative editing
        Home / End            jump to the start / end of the current line
        Ctrl+Home / Ctrl+End  jump to the start / end of the whole note
        Ctrl+A / Ctrl+E       start / end of the current line (readline style)
        Ctrl+U / Ctrl+K       delete to the start / end of the current line

Components:
    - MultiLineEditor: LineEditor plus line-aware navigation and deletion.
"""

from __future__ import annotations

from evdev import ecodes

from .line_editor import LineEditor


class MultiLineEditor(LineEditor):
    """A ``LineEditor`` whose buffer may span multiple ``"\\n"``-separated lines."""

    def apply_editing_key(self, keycode: int, ctrl_down: bool) -> bool:
        """Apply a navigation/deletion key, honoring line structure.

        Args:
            keycode: The pressed evdev key code.
            ctrl_down: Whether a Ctrl key is held, selecting the word-wise and
                whole-note variants of the navigation keys.

        Returns:
            True when the key was handled (so no literal character is
            inserted). Up at the first line and Down at the last line return
            False so the caller can take over (e.g. peek the notes list),
            matching the single-line editor's "unhandled arrow" contract.
        """
        if keycode == ecodes.KEY_UP:
            return self._move_vertical(-1)
        if keycode == ecodes.KEY_DOWN:
            return self._move_vertical(1)

        if keycode == ecodes.KEY_HOME:
            self.cursor = 0 if ctrl_down else self._line_start()
            return True
        if keycode == ecodes.KEY_END:
            self.cursor = len(self.buffer) if ctrl_down else self._line_end()
            return True

        if ctrl_down and keycode == ecodes.KEY_A:
            self.cursor = self._line_start()
            return True
        if ctrl_down and keycode == ecodes.KEY_E:
            self.cursor = self._line_end()
            return True
        if ctrl_down and keycode == ecodes.KEY_U:
            self._delete_range(self._line_start(), self.cursor)
            return True
        if ctrl_down and keycode == ecodes.KEY_K:
            self._delete_range(self.cursor, self._line_end())
            return True

        return super().apply_editing_key(keycode, ctrl_down)

    def _line_start(self) -> int:
        """Return the buffer index of the start of the cursor's current line."""
        newline = self.buffer.rfind("\n", 0, self.cursor)
        return newline + 1  # -1 (no newline) -> 0, the buffer start.

    def _line_end(self) -> int:
        """Return the buffer index of the end of the cursor's current line."""
        newline = self.buffer.find("\n", self.cursor)
        return len(self.buffer) if newline == -1 else newline

    def _move_vertical(self, direction: int) -> bool:
        """Move the cursor to the same column on the line above/below.

        Args:
            direction: -1 to move up one line, +1 to move down one line.

        Returns:
            True when the cursor moved to an adjacent line; False when already
            on the first line (moving up) or the last line (moving down), so
            the caller can handle the arrow itself.
        """
        line_start = self._line_start()
        column = self.cursor - line_start

        if direction < 0:
            if line_start == 0:
                return False  # Already on the first line.
            prev_start = self.buffer.rfind("\n", 0, line_start - 1) + 1
            prev_len = (line_start - 1) - prev_start
            self.cursor = prev_start + min(column, prev_len)
            return True

        line_end = self._line_end()
        if line_end == len(self.buffer):
            return False  # Already on the last line.
        next_start = line_end + 1
        next_newline = self.buffer.find("\n", next_start)
        next_end = len(self.buffer) if next_newline == -1 else next_newline
        next_len = next_end - next_start
        self.cursor = next_start + min(column, next_len)
        return True
