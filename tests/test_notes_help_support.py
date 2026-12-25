"""Shared helpers for tests/test_notes_help_*.py (split from tests/test_notes_help.py)."""
from __future__ import annotations



import pytest



from src.hotkey.notes_help import (
    _COLUMNS,
    DEADLINE_EDIT_HELP_ENTRIES,
    EVENT_EDIT_HELP_ENTRIES,
    HELP_HINT,
    HELP_SECTIONS,
    INLINE_EDIT_HELP_MODES,
    PROJECT_MENU_HELP_ENTRIES,
    TERMINAL_HELP_SECTIONS,
    render_event_edit_help_lines,
    render_help_page,
    render_terminal_help_page,
    render_inline_edit_help_lines,
    render_key_grid,
)
from tests.help_layout import filter_help_sections, help_match_count, help_page_count, help_pages, terminal_help_page_count


from src.hotkey.notes_help import HelpEntry
