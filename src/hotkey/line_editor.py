"""Text editors shared by every overlay that accepts typing.

The text and cursor live in native code (``rust/src/hotkey/editor.rs``), which
also decides what each movement and deletion key does. Python keeps a handle, so
a key press passes two numbers instead of the text.

Keys: Left/Right, Home/End, Backspace and Delete work by character, or by word
with Ctrl. Ctrl+A/E/B/F move, and Ctrl+W/U/K/D/H delete, as in a terminal.

Components:
    - LineEditor: one line of text and its cursor.
"""

from __future__ import annotations

import ctypes
from functools import lru_cache

from ..native import LIBRARY

# Glyph rendered at the insertion point so the cursor position is visible.
# A thin vertical block is used instead of "|" so it is not confused with a
# literal pipe character typed into a shell command.
CARET = "█"  # full block (no blank on either side)

_CODEC = ("utf-32-le", "surrogatepass")


class _View(ctypes.Structure):
    """An editor's text and cursor, as described by `kbw_editor_view`."""

    _fields_ = [
        ("text", ctypes.c_void_p),
        ("length", ctypes.c_size_t),
        ("cursor", ctypes.c_size_t),
    ]


@lru_cache(maxsize=1)
def _library() -> ctypes.PyDLL:
    """Load the native editor functions once.

    ``PyDLL`` keeps the interpreter lock during a call, which both avoids the
    cost of releasing it and keeps other threads away from the same editor.

    Parameters: none.
    Returns: the library with its functions declared.
    """
    library = ctypes.PyDLL(str(LIBRARY))
    handle, size = ctypes.c_void_p, ctypes.c_size_t
    for name, result, *arguments in (
        ("new", handle, ctypes.c_bool),
        ("free", None, handle),
        ("set_text", None, handle, ctypes.c_char_p, size),
        ("insert", None, handle, ctypes.c_char_p, size),
        ("view", None, handle, ctypes.POINTER(_View)),
        ("set_cursor", None, handle, size),
        ("key", ctypes.c_bool, handle, ctypes.c_uint16, ctypes.c_bool),
    ):
        function = getattr(library, f"kbw_editor_{name}")
        function.restype = result
        function.argtypes = arguments
    return library


class LineEditor:
    """A single editable line of text with an insertion cursor."""

    MULTILINE = False
    _handle = None

    def __init__(self, text: str = "") -> None:
        """Create an editor with the cursor after its text.

        Parameters: self - the editor; text - initial content.
        Returns: None.
        """
        self._native = _library()
        self._handle = self._native.kbw_editor_new(self.MULTILINE)
        self._text: str | None = ""
        self._cursor: int | None = 0
        if text:
            self.insert(text)

    def __del__(self) -> None:
        """Release the native editor.

        Parameters: self - the editor.
        Returns: None.
        """
        if self._handle is not None:
            self._native.kbw_editor_free(self._handle)
            self._handle = None

    @property
    def buffer(self) -> str:
        """Read the text.

        Parameters: self - the editor.
        Returns: the text.
        """
        if self._text is None:
            self._read()
        return self._text

    @buffer.setter
    def buffer(self, text: str) -> None:
        """Replace the text, keeping the cursor inside it.

        Parameters: self - the editor; text - new content.
        Returns: None.
        """
        self._native.kbw_editor_set_text(self._handle, text.encode(*_CODEC), len(text))
        self._text = text
        self._cursor = None

    @property
    def cursor(self) -> int:
        """Read the cursor.

        Parameters: self - the editor.
        Returns: the number of characters before it.
        """
        if self._cursor is None:
            self._read()
        return self._cursor

    def _read(self) -> None:
        """Copy the text and cursor from the native editor.

        Parameters: self - the editor.
        Returns: None.
        """
        view = _View()
        self._native.kbw_editor_view(self._handle, view)
        self._text = ctypes.string_at(view.text, view.length * 4).decode(*_CODEC)
        self._cursor = view.cursor

    @cursor.setter
    def cursor(self, cursor: int) -> None:
        """Move the cursor, keeping it inside the text.

        Parameters: self - the editor; cursor - the wanted position.
        Returns: None.
        """
        self._native.kbw_editor_set_cursor(self._handle, max(0, cursor))
        self._cursor = None

    def reset(self, text: str = "") -> None:
        """Replace the text and move the cursor to its end.

        Parameters: self - the editor; text - new content.
        Returns: None.
        """
        self.buffer = text
        self.cursor = len(text)

    def insert(self, char: str) -> None:
        """Insert text at the cursor and step past it.

        Parameters: self - the editor; char - the text, usually one character.
        Returns: None.
        """
        self._native.kbw_editor_insert(self._handle, char.encode(*_CODEC), len(char))
        self._text = self._cursor = None

    def apply_editing_key(self, keycode: int, ctrl_down: bool) -> bool:
        """Apply a movement or deletion key.

        Parameters: self - the editor; keycode - evdev code; ctrl_down - whether
            Ctrl is held.
        Returns: True when the key was used, so nothing is typed.
        """
        self._text = self._cursor = None
        return self._native.kbw_editor_key(self._handle, keycode, bool(ctrl_down))

    def render(self) -> str:
        """Show the text with the caret at the cursor.

        Parameters: self - the editor.
        Returns: the text to draw.
        """
        text, cursor = self.buffer, self.cursor
        return text[:cursor] + CARET + text[cursor:]
