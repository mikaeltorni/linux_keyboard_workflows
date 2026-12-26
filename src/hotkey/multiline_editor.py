"""Multi-line text editor for notes edited inside the overlay."""

from __future__ import annotations

from .line_editor import LineEditor


class MultiLineEditor(LineEditor):
    """A ``LineEditor`` whose text may hold newlines.

    Up and Down keep the column and report False on the first and last line, so
    the caller can use the key. Home, End, Ctrl+A/E and Ctrl+U/K work within the
    current line; Ctrl+Home and Ctrl+End reach the ends of the text.
    """

    MULTILINE = True
