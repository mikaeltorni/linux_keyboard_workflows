"""Tests for test_notes_help: misc2 scenarios (moved from tests/test_notes_help.py)."""
from __future__ import annotations

from tests.test_notes_help_support import *  # noqa: F401,F403
from tests.test_notes_help_support import _COLUMNS  # noqa: F401



@pytest.mark.parametrize(
    ("keys", "meaning"),
    [
        ("← / Home / End (bind / saved search)", "cursor"),
        ("→ (bind directory)", "cursor"),
        ("Backspace / Del (bind / saved search)", "character"),
        ("Ctrl+← / → / Backspace / Del (bind / saved search)", "word"),
        ("Ctrl+A / E / B / F (bind / saved search)", "cursor"),
        ("Ctrl+U / K / W (bind / saved search)", "delete"),
        ("Ctrl+D / H (bind / saved search)", "delete"),
    ],
)
def test_external_search_and_binding_editing_is_in_both_catalogs(keys, meaning):
    """Describe directory-binding and saved-command query editing controls.

    Parameters: keys - displayed shortcut; meaning - expected action text.
    Returns: None.
    """
    print(f"keys={keys}, meaning={meaning}")
    for sections in (HELP_SECTIONS, TERMINAL_HELP_SECTIONS):
        assert any(entry.keys == keys and meaning in entry.action.lower() for section in sections for entry in section.entries), keys
    print(None)




def test_focused_prompt_copy_confirmation_is_in_both_catalogs():
    """Expose focused prompt copy confirmation controls in both catalogs.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    for sections in (HELP_SECTIONS, TERMINAL_HELP_SECTIONS):
        assert any(
            entry.keys == "Enter / Esc (focused prompt copy)"
            and "confirm" in entry.action and "cancel" in entry.action
            for section in sections for entry in section.entries
        )
    print(None)




def test_cx_quick_assignment_describes_project_and_note_scope():
    """Explain which target the CX quick assignment changes.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = [entry for section in HELP_SECTIONS for entry in section.entries
               if entry.keys == "Ctrl+Shift+1…9 / 0"]
    assert len(entries) == 1
    assert "project default" in entries[0].action
    assert "untagged" in entries[0].action
    print(None)




def test_clone_owner_editing_is_searchable_in_git_help():
    """Find all shared clone-owner editing controls under the Git category.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    matches = filter_help_sections("clone owner")
    git = next(section for section in matches if section.title == "GIT")
    keys = {entry.keys for entry in git.entries}
    assert {
        "← / → / Home / End (clone owner)",
        "Backspace / Del (clone owner)",
        "Ctrl+→ / Backspace / Del (clone owner)",
        "Ctrl+A / E / B (clone owner)",
        "Ctrl+U / K / W (clone owner)",
        "Ctrl+D / H (clone owner)",
    } <= keys
    print(None)




def test_done_confirmation_documents_backspace_behavior():
    """Describe Backspace separately from the normal review close action.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = [entry for section in HELP_SECTIONS for entry in section.entries
               if entry.keys.endswith("(Done)")]
    assert any("Backspace" in entry.keys and "Esc closes" in entry.action for entry in entries)
    print(None)




def test_confirmation_backspace_is_documented():
    """List Backspace as a Notes confirmation cancellation key.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert any("Backspace" in entry.keys and "confirmation" in entry.keys and "cancel" in entry.action
               for section in HELP_SECTIONS for entry in section.entries)
    print(None)




def test_image_manager_close_and_cancel_are_documented():
    """Describe both keys for exiting the image manager and canceling removal.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert any(entry.keys == "Esc / ← (images)" and "cancel" in entry.action
               for section in HELP_SECTIONS for entry in section.entries)
    print(None)




def test_untagged_agent_prompt_keys_are_documented():
    """Explain project selection and cancellation in the untagged prompt.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "project" in entries.get("Enter (untagged prompt)", "")
    assert "cancel" in entries.get("Esc / Backspace (untagged prompt)", "")
    print(None)




def test_search_help_explains_browse_filter_scope():
    """Describe how active-note search interacts with the browse filter.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = [entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == "Ctrl+F"]
    assert len(entries) == 1
    assert "bypass" in entries[0].action and "S filter" in entries[0].action
    print(None)




def test_github_activity_exit_keys_are_documented():
    """Describe the keys that return from GitHub activity to projects.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert any(entry.keys == "Enter / Esc / ← / Backspace (activity)" and "project" in entry.action
               for section in HELP_SECTIONS for entry in section.entries)
    print(None)




def test_clipboard_clone_phrase_is_documented():
    """Find the clipboard clone sequence in the section-prefix catalog.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    section = next(section for section in HELP_SECTIONS if section.title == "§ PREFIX COMBOS")
    assert any(entry.keys == "§gcl" and "clone" in entry.action for entry in section.entries)
    print(None)




def test_review_return_catalog():
    """Check the system shortcut in the Git catalog.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_hotkeys import HOTKEYS
    assert any(item.keys == "Ctrl+Super+J" and "return to review" in item.action for item in HOTKEYS)
    assert any(item.keys == "A (review)" and "agent terminal" in item.action for item in HOTKEYS)
    assert any(item.keys == "D (review)" and "decline file" in item.action for item in HOTKEYS)
    print(None)




def test_review_subject_catalog():
    """Expose commit paging in the Git catalog.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert any(entry.keys == "Tab (review)" and "commit subjects" in entry.action
               for section in HELP_SECTIONS if section.title == "GIT" for entry in section.entries)
    print(None)




def test_cli_review_arrows():
    """Keep both uses of the Ctrl arrows discoverable.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_hotkeys import HOTKEYS
    action = next(item.action for item in HOTKEYS if item.keys == "Ctrl+↑ / Ctrl+↓ (review)")
    assert "CLI worktrees" in action and "scroll faster" in action
    print(None)
