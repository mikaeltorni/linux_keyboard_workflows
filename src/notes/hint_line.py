"""Shared toolbar hint formatting for the notes overlay.

The overlay's footers are built from short key hints ("←/→ month", "c/esc
close"). Joining them lives here so every view — the list, the calendar, the
recurring tab — renders the same separator without importing the notes-mode
controller module (which would create an import cycle).

Extracted from :mod:`src.hotkey.notes_mode` during the notes-monolith
breakdown; behavior is unchanged.
"""

from __future__ import annotations


def join_hint_segments(*segments: str) -> str:
    """Join toolbar hint tokens in display order with a double-space separator.

    Args:
        *segments: Hint tokens, already formatted, in display order.

    Returns:
        The tokens separated by two spaces.
    """
    return "  ".join(segments)
