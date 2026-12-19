"""Tests for test_notes_help: task scenarios (moved from tests/test_notes_help.py)."""
from __future__ import annotations

from tests.test_notes_help_support import *  # noqa: F401,F403
from tests.test_notes_help_support import _COLUMNS  # noqa: F401



def test_task_split_reprompt_key_is_documented():
    task_flow = next(section for section in HELP_SECTIONS if section.title == "TASK FLOW")
    assert any(
        entry.keys == "R (split review)" and "instructions" in entry.action
        for entry in task_flow.entries
    )




def test_task_split_hotkey_is_documented():
    section = next(section for section in HELP_SECTIONS if section.title == "TASK FLOW")
    assert any(entry.keys == "F12" and "split" in entry.action for entry in section.entries)




def test_task_flow_documents_editable_handoff_picker():
    """The handoff catalog exposes text editing and vertical-only selection."""
    task_flow = next(
        section for section in HELP_SECTIONS if section.title == "TASK FLOW"
    )
    action = next(
        entry.action
        for entry in task_flow.entries
        if entry.keys == "Ctrl+Alt+Enter"
    )
    assert "type extra" in action
    assert "↑↓" in action
    assert "←→" in action




def test_task_review_exit_keys_are_documented():
    """List cancellation keys for original restore and task review screens.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "cancel" in entries.get("Backspace (restore original)", "")
    assert "cancel" in entries.get("← (AI review)", "")
    assert "close" in entries.get("Esc (backlog)", "")
    print(None)
