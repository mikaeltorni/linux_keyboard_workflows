"""Tests for test_notes_help: catalog scenarios (moved from tests/test_notes_help.py)."""
from __future__ import annotations

from tests.test_notes_help_support import *  # noqa: F401,F403
from tests.test_notes_help_support import _COLUMNS  # noqa: F401



def test_catalog_is_categorized_and_non_empty():
    titles = [section.title for section in HELP_SECTIONS]
    assert "NOTE EDITING" in titles
    # Categories are upper-case names and every one documents at least one key.
    for section in HELP_SECTIONS:
        assert section.title == section.title.upper()
        assert section.entries
        for entry in section.entries:
            assert entry.keys.strip()
            assert entry.action.strip()




def test_catalog_modifier_chords_match_shipped_handlers():
    """Documented modifier chords must match the real notes key paths.

    Spot-checks the high-risk entries where a wrong modifier (plain vs Ctrl,
    Ctrl vs Ctrl+Shift) would mislead the user on the F1 sheet.
    """
    documented = {
        entry.keys: entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    # Model catalog is Ctrl+Shift+M — plain Ctrl+M is medium priority in the
    # list / inline editor, so the sheet must not claim bare Ctrl+M.
    assert "Ctrl+Shift+M" in documented
    assert "Ctrl+M" not in documented
    assert "model catalog" in documented["Ctrl+Shift+M"]
    # Event: plain E edits; Ctrl+E removes (never the reverse).
    assert documented["E"].startswith("open")
    assert "popup" in documented["E"]
    assert "remove" in documented["Ctrl+E"]
    # Schedule / time clear chords keep their Ctrl modifier.
    assert "Ctrl+T" in documented["T"]
    assert "Ctrl+Y" in documented["Y"]
    # Bench keys shipped as F6/F7 must be on the main sheet.
    assert "F6" in documented and "bench" in documented["F6"].lower()
    assert "F7" in documented and "bench" in documented["F7"].lower()
    # External editor stays Ctrl+Shift+E (not plain E or bare Ctrl+E).
    assert "VS Code" in documented["Ctrl+Shift+E"]
    # Workspace views deliberately split the old Ctrl+W behavior: plain Ctrl+W
    # hides unprojected tasks, while Ctrl+Shift+W includes them.
    assert "hide tasks with no project" in documented["Ctrl+W"]
    assert "including tasks with no project" in documented["Ctrl+Shift+W"]




def test_catalog_documents_pin_and_night_mode():
    """J/K browse bindings must appear so the sheet stays the single reference."""
    documented = {
        entry.keys: entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    assert "pin" in documented["J"].lower()
    assert "pin" in documented["Ctrl+J (compose)"].lower()
    assert "note being written" in documented["Ctrl+J (compose)"].lower()
    assert "night" in documented["K"].lower()




def test_catalog_documents_cannot_one_agent_ctrl_x():
    """Ctrl+X mark-not-doable-with-one-agent must stay in the F1 catalog."""
    documented = {
        entry.keys: entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    assert "Ctrl+X" in documented
    assert "one agent" in documented["Ctrl+X"].lower()
