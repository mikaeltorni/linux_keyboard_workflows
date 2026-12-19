"""Tests for test_notes_help: agent scenarios (moved from tests/test_notes_help.py)."""
from __future__ import annotations

from tests.test_notes_help_support import *  # noqa: F401,F403
from tests.test_notes_help_support import _COLUMNS  # noqa: F401



def test_agent_help_documents_codex_instance_override_hotkeys():
    """F1 distinguishes focused-terminal switching from note overrides."""
    agents = next(
        section for section in HELP_SECTIONS if section.title == "AGENTS & MODELS"
    )
    by_key = {entry.keys: entry.action for entry in agents.entries}

    assert "F9 (console)" in by_key
    assert "focused Codex terminal" in by_key["F9 (console)"]
    assert "¨ then 1…9 / 0" in by_key
    assert "Codex account override" in by_key["¨ then 1…9 / 0"]




def test_agent_help_documents_global_context_transfer_hotkey():
    """F1 advertises the title-scoped transfer entry point."""
    agents = next(
        section for section in HELP_SECTIONS if section.title == "AGENTS & MODELS"
    )
    by_key = {entry.keys: entry.action for entry in agents.entries}

    assert "F6 (console)" in by_key
    assert "focused agent window" in by_key["F6 (console)"]
    assert "transfer" in by_key["F6 (console)"].lower()




def test_agent_help_documents_stopped_codex_batch_transfer_hotkey():
    agents = next(section for section in HELP_SECTIONS if section.title == "AGENTS & MODELS")
    by_key = {entry.keys: entry.action for entry in agents.entries}
    assert "F7 (console)" in by_key
    assert "STOPPED" in by_key["F7 (console)"]
    assert "CX account" in by_key["F7 (console)"]




def test_agent_help_documents_global_prompt_copy_hotkey():
    """F1 distinguishes non-destructive prompt copy from context transfer."""
    agents = next(
        section for section in HELP_SECTIONS if section.title == "AGENTS & MODELS"
    )
    by_key = {entry.keys: entry.action for entry in agents.entries}

    assert "F5 (console)" in by_key
    assert "copy" in by_key["F5 (console)"].lower()
    assert "enter" in by_key["F5 (console)"].lower()
    assert "source" in by_key["F5 (console)"].lower()
