"""Tests for test_notes_help: project scenarios (moved from tests/test_notes_help.py)."""
from __future__ import annotations

from tests.test_notes_help_support import *  # noqa: F401,F403
from tests.test_notes_help_support import _COLUMNS  # noqa: F401



def test_project_menu_help_entries_cover_core_actions():
    """The project submenu catalog documents its real bindings, no duplicates."""
    keys = [e.keys for e in PROJECT_MENU_HELP_ENTRIES]
    assert len(keys) == len(set(keys))
    text = " ".join(f"{e.keys} {e.action}" for e in PROJECT_MENU_HELP_ENTRIES)
    for needle in (
        "reorder",
        "add",
        "edit",
        "repo",
        "rename",
        "merge",
        "delete",
        "back",
    ):
        assert needle in text
    assert any(
        entry.keys == "n" and "rename repo" in entry.action
        for entry in PROJECT_MENU_HELP_ENTRIES
    )
    assert all(e.keys and e.action for e in PROJECT_MENU_HELP_ENTRIES)




def test_project_menu_shift_v_public_override_is_documented():
    """Shift+V public-repo vibe override appears in the F1 catalog and project grid.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    documented = {
        entry.keys: entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    assert "P then Shift+V" in documented
    assert "public repo" in documented["P then Shift+V"]
    print(None)




def test_project_menu_grid_is_multi_column_and_compact():
    """The catalog renders as ~4 short columns, not one cluttered hint line."""
    lines = render_key_grid(PROJECT_MENU_HELP_ENTRIES, columns=4)
    assert 1 < len(lines) <= 8
    assert all(line.startswith("   ") for line in lines)




def test_project_workspace_digit_range_is_documented():
    """Show the Right Ctrl workspace range in the project menu and F1.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert any(
        entry.keys == "rctrl+1-9,0" and "W1–W10" in entry.action
        for entry in PROJECT_MENU_HELP_ENTRIES
    )
    assert any(
        entry.keys == "P then Right Ctrl+1…9 / 0" and "1–10" in entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    )
    print(None)




def test_project_codex_picker_documented():
    """Project account assignment is discoverable in both help catalogs."""
    assert any(e.keys == "P then ¨" for section in HELP_SECTIONS for e in section.entries)
    assert any(e.keys == "¨" for e in PROJECT_MENU_HELP_ENTRIES)




def test_project_slot_banks_are_clear_in_f1():
    """Describe the first and second project banks in list and compose views.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "1–10" in entries["Ctrl+1…9 / 0 (list)"]
    assert "1–10" in entries["Ctrl+1…9 / 0 (compose)"]
    assert "11–20" in entries["Right Ctrl+1…9 / 0 (compose)"]
    print(None)




@pytest.mark.parametrize(
    ("keys", "meaning"),
    [
        ("→ / Home / End (names)", "cursor"),
        ("← (project / tag name)", "cursor"),
        ("Backspace / Del (names)", "character"),
        ("Ctrl+← / → / Backspace / Del (names)", "word"),
        ("Ctrl+A / E / B (names)", "cursor"),
        ("Ctrl+U / K / W (names)", "delete"),
        ("Ctrl+D / H (names)", "delete"),
    ],
)
def test_project_tag_and_group_name_editing_is_in_f1(keys, meaning):
    """Describe the shared name-editor controls in F1.

    Parameters: keys - displayed shortcut; meaning - expected action text.
    Returns: None.
    """
    print(f"keys={keys}, meaning={meaning}")
    assert any(entry.keys == keys and meaning in entry.action.lower() for section in HELP_SECTIONS for entry in section.entries), keys
    print(None)




def test_project_one_agent_and_merge_right_are_documented():
    """Expose the project policy and merge-destination shortcut in help.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "destination" in entries.get("↑ / ↓ / → / Enter (project merge)", "")
    assert "project default" in entries.get("Ctrl+X (in P)", "")
    assert any(entry.keys == "ctrl+x" and "cannot-one-agent" in entry.action for entry in PROJECT_MENU_HELP_ENTRIES)
    print(None)




def test_project_progress_exit_keys_are_documented():
    """Describe Backspace and the completed-result Enter action.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "return" in entries.get("Backspace (project progress)", "")
    assert "finished" in entries.get("Enter (project result)", "")
    print(None)




def test_project_edge_reorder_is_documented():
    """Expose both project edge moves in F1 and the project menu key grid.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "top/bottom" in entries.get("P then Ctrl+Alt+↑ / Ctrl+Alt+↓", "")
    assert any(entry.keys == "ctrl+alt+↑↓" and "top/bottom" in entry.action
               for entry in PROJECT_MENU_HELP_ENTRIES)
    print(None)
