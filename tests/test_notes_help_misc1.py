"""Tests for test_notes_help: misc1 scenarios (moved from tests/test_notes_help.py)."""
from __future__ import annotations

from tests.test_notes_help_support import *  # noqa: F401,F403
from tests.test_notes_help_support import _COLUMNS  # noqa: F401



def test_every_documented_key_is_unique_within_its_category():
    for section in HELP_SECTIONS:
        keys = [entry.keys for entry in section.entries]
        assert len(keys) == len(set(keys)), section.title




def test_core_keys_are_documented():
    documented = {
        entry.keys
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    for keys in ("F2", "F1", "Esc"):
        assert any(keys in shown for shown in documented), keys




def test_message_navigation_is_documented_in_notes_and_terminal_help():
    """Both help surfaces explain the Ctrl+arrow history navigation."""
    for catalog in (HELP_SECTIONS, TERMINAL_HELP_SECTIONS):
        assert any(
            entry.keys == "Ctrl+↑/↓ (history)" and "message" in entry.action
            for section in catalog for entry in section.entries
        )
        assert any(
            entry.keys == "Mouse wheel (history)" and "scroll" in entry.action
            for section in catalog for entry in section.entries
        )




def test_backlog_review_hotkey_is_documented():
    section = next(section for section in HELP_SECTIONS if section.title == "TASK FLOW")
    assert any(
        entry.keys == "Ctrl+F12" and "every todo" in entry.action
        for entry in section.entries
    )




def test_section_prefix_catalog_documents_direct_special_combinations():
    """The F1 sheet lists every direct special route after the § prefix."""
    section = next(
        section for section in HELP_SECTIONS if section.title == "§ PREFIX COMBOS"
    )
    documented = {entry.keys: entry.action for entry in section.entries}

    expected = {
        "§ then F1",
        "F4 (console)",
        "§ then →",
        "§ then Ctrl+→",
        "§ then Ctrl+←",
        "§ then ←",
        "§ then ↑ / ↓",
        "§ then Home",
        "F10 (console)",
        "F5 (console)",
        "F6 (console)",
        "F8 (console)",
        "F9 (console)",
        "F11 (console)",
        "F12 (console)",
        "§ then Esc",
    }
    assert expected <= documented.keys()
    assert "end" in documented["F4 (console)"].lower()




def test_terminal_help_catalog_excludes_notes_menu_shortcuts():
    """The direct §+F1 sheet only advertises terminal interactions."""
    titles = [section.title for section in TERMINAL_HELP_SECTIONS]
    assert titles == ["TERMINAL INTERACTION"]

    text = render_terminal_help_page(0, row_budget=40)
    assert "TERMINAL HOTKEYS" in text
    assert "F4 (console)" in text
    assert "§ then →" in text
    assert "F8 (console)" in text
    assert "§ then ↓" not in text
    assert "§ then wheel" not in text
    assert "NOTES HOTKEYS" not in text
    assert terminal_help_page_count(40) == 1




def test_note_help_documents_simple_prompt_copy_hotkey():
    """F1 advertises Shift+C as the non-mutating Notes-menu copy."""
    notes = next(
        section for section in HELP_SECTIONS if section.title == "NOTE EDITING"
    )
    by_key = {entry.keys: entry.action for entry in notes.entries}

    assert "Shift+C" in by_key
    assert "/goal" in by_key["Shift+C"]
    assert "enter" in by_key["Shift+C"].lower()




def test_pages_respect_the_row_budget():
    budget = 20
    pages = help_pages(budget)
    assert pages
    for page in pages:
        # Header, spacer and footer chrome are reserved by the renderer.
        assert len(page) <= budget - 3
        assert len(render_help_page(0, budget).splitlines()) <= budget




def test_a_generous_budget_fits_everything_on_one_page():
    assert help_page_count(500) == 1
    text = render_help_page(0, 500)
    assert "page" not in text.splitlines()[0]
    for section in HELP_SECTIONS:
        assert section.title in text




def test_page_index_is_clamped_and_counted():
    budget = 16
    count = help_page_count(budget)
    assert count > 1
    first = render_help_page(0, budget)
    assert f"1/{count}" in first.splitlines()[0]
    # Out-of-range indices clamp to the last page instead of raising.
    assert render_help_page(999, budget) == render_help_page(count - 1, budget)
    assert render_help_page(-5, budget) == first




def test_footer_names_the_closing_and_paging_keys():
    footer = render_help_page(0, 16).splitlines()[-1]
    assert "F1" in footer and "Esc" in footer
    assert "page" in footer




def test_columns_are_filled_before_a_new_page_starts():
    # A short overlay forces several columns; every page but the last must use
    # every column before content spills onto the next page.
    budget = 16
    columns = help_columns(budget)
    assert len(columns) > _COLUMNS
    pages = help_pages(budget)
    assert len(pages) == help_page_count(budget)
    used = [
        sum(1 for start in range(_COLUMNS) if start < len(columns))
        for _ in pages
    ]
    assert used[0] == _COLUMNS
    # Column packing never exceeds the per-column body budget.
    for column in columns:
        assert len(column) <= budget - 3




def test_page_body_renders_columns_side_by_side():
    budget = 16
    columns = help_columns(budget)
    body = render_help_page(0, budget).splitlines()
    first_cells = [column[0] for column in columns[:_COLUMNS]]
    # The first row of every column of page 1 shares one rendered line.
    top_row = next(line for line in body if first_cells[0].strip() in line)
    for cell in first_cells:
        assert cell.strip() in top_row
    # Side-by-side rows are wider than any single column's content.
    assert len(top_row) > max(len(cell) for cell in first_cells)




def test_hint_pointer_mentions_f1():
    assert "F1" in HELP_HINT




def test_event_edit_help_panel_lists_alt_arrow_and_finish_keys():
    """The popup's compact compatibility panel is not the full F1 sheet."""
    lines = render_event_edit_help_lines()
    text = "\n".join(lines)
    assert "event edit keys" in text.lower()
    assert "NOTES HOTKEYS" not in text
    assert EVENT_EDIT_HELP_ENTRIES
    for entry in EVENT_EDIT_HELP_ENTRIES:
        assert entry.keys in text
        assert entry.action in text




def test_date_popup_controls_are_documented_in_the_f1_catalog():
    """The reusable popup opener and plain-arrow controls stay discoverable."""
    catalog = "\n".join(
        f"{entry.keys} {entry.action}"
        for section in HELP_SECTIONS
        for entry in section.entries
    )
    assert "F4" in catalog
    assert "date editor popup" in catalog.lower()
    assert "← / →" in catalog
    assert "↑ / ↓" in catalog




def test_inline_edit_help_covers_time_and_schedule_modes():
    """Check the inline help panels for each time editor.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert INLINE_EDIT_HELP_MODES == {
        "event",
        "deadline",
        "notify_before",
        "schedule",
    }
    for mode in INLINE_EDIT_HELP_MODES:
        text = "\n".join(render_inline_edit_help_lines(mode))
        assert "F4" in text
        assert "NOTES HOTKEYS" not in text
        assert "Alt+← / Alt+→" in text
        assert "Alt+↑ / Alt+↓" in text
    deadline = "\n".join(render_inline_edit_help_lines("deadline"))
    assert "time edit keys" in deadline.lower()
    assert any("day" in e.action for e in DEADLINE_EDIT_HELP_ENTRIES)
    assert render_inline_edit_help_lines("view") == []
    print(None)




def test_legacy_inline_panels_describe_their_actual_controls():
    """Show Alt-modified adjustment keys and the panel-hide action.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    for mode in INLINE_EDIT_HELP_MODES:
        text = "\n".join(render_inline_edit_help_lines(mode))
        assert "Alt+← / Alt+→" in text, mode
        assert "Alt+↑ / Alt+↓" in text, mode
        assert "hide inline help" in text, mode
        assert "type the" not in text, mode
    print(None)




def test_render_key_grid_fills_columns_top_down():
    """Entries flow down column 1 first, then column 2 — like the F1 sheet."""
    entries = [HelpEntry(f"k{i}", f"act{i}") for i in range(6)]
    lines = render_key_grid(entries, columns=2, indent="")
    assert len(lines) == 3
    assert lines[0].startswith("k0")
    assert "act3" in lines[0]
    assert lines[2].startswith("k2") and "act5" in lines[2]




def test_render_key_grid_aligns_actions_per_column():
    """Each column pads its own key width so actions align within a column."""
    entries = [HelpEntry("a", "one"), HelpEntry("longkey", "two")]
    lines = render_key_grid(entries, columns=1, indent="")
    assert lines[0].startswith("a      ")
    assert lines[1].startswith("longkey")
    assert lines[0].index("one") == lines[1].index("two") == 9




def test_render_key_grid_handles_empty_and_indent():
    assert render_key_grid([]) == []
    lines = render_key_grid([HelpEntry("x", "y")], columns=4, indent="   ")
    assert lines == ["   x  y"]




def test_filter_matches_key_and_description_case_insensitively():
    sections = filter_help_sections("SCHEDUL")
    assert sections
    hits = [entry for section in sections for entry in section.entries]
    assert hits
    for section in sections:
        for entry in section.entries:
            blob = f"{section.title} {entry.keys} {entry.action}".lower()
            assert "schedul" in blob
    # Sections that keep no entry are dropped entirely.
    assert all(section.entries for section in sections)




def test_filter_terms_are_anded_and_order_independent():
    forward = filter_help_sections("ctrl agent")
    backward = filter_help_sections("agent ctrl")
    assert help_match_count("ctrl agent") == help_match_count("agent ctrl")
    assert [s.title for s in forward] == [s.title for s in backward]
    for section in forward:
        for entry in section.entries:
            blob = f"{section.title} {entry.keys} {entry.action}".lower()
            assert "ctrl" in blob and "agent" in blob




def test_empty_query_returns_whole_catalog():
    assert tuple(filter_help_sections("   ")) == tuple(HELP_SECTIONS)
    assert help_match_count("") == sum(len(s.entries) for s in HELP_SECTIONS)




def test_no_match_query_yields_empty_catalog_and_zero_count():
    assert list(filter_help_sections("zzzznotakey")) == []
    assert help_match_count("zzzznotakey") == 0




def test_search_page_shows_query_caret_and_match_count():
    text = render_help_page(0, row_budget=20, query="agent", search_active=True)
    assert "Search: agent" in text
    assert f"({help_match_count('agent')} matches)" in text
    # The live search box replaces the paging footer with editing hints.
    assert "Esc" in text and HELP_HINT not in text




def test_no_match_page_explains_itself_and_keeps_paging_footer():
    text = render_help_page(0, row_budget=20, query="zzzznotakey", search_active=False)
    assert "no hotkey matches" in text
    assert "Ctrl+F search" in text




def test_filtered_catalog_pages_are_smaller_than_the_full_one():
    full = help_page_count(row_budget=12)
    filtered = help_page_count(row_budget=12, query="agent")
    assert 1 <= filtered <= full




def test_bulk_reopen_help_documents_background_behavior():
    from src.hotkey.notes_help import HELP_SECTIONS
    assert any(entry.keys == "Ctrl+Shift+R" and "background" in entry.action
               for section in HELP_SECTIONS for entry in section.entries)




def test_codex_number_shortcut_documented():
    assert any(e.keys == "Ctrl+Shift+1…9 / 0" for section in HELP_SECTIONS for e in section.entries)
    assert any(e.keys == "ctrl+shift+1-9 / 0" for e in PROJECT_MENU_HELP_ENTRIES)




def test_github_activity_log_is_documented_in_project_and_f1_catalogs():
    project_keys = {entry.keys for entry in PROJECT_MENU_HELP_ENTRIES}
    assert "l" in project_keys
    assert any(
        entry.keys == "P then L" and "activity" in entry.action
        for section in HELP_SECTIONS
        for entry in section.entries
    )




def test_help_documents_super_section_desktop_passthrough():
    entries = [entry for section in HELP_SECTIONS for entry in section.entries]
    assert any(entry.keys == "Super+§" and "bypass § capture" in entry.action
               for entry in entries)




def test_f3_history_merge_is_documented_in_both_help_catalogs():
    """Advertise the history-scoped F3 toggle on notes and terminal help.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    for catalog in (HELP_SECTIONS, TERMINAL_HELP_SECTIONS):
        assert any(entry.keys == "F3 (history)" and "merge" in entry.action
                   for section in catalog for entry in section.entries)
    print(None)




def test_acc_session_binding_is_in_help():
    """Keep the session binding chord discoverable in the help catalog.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_help import HELP_SECTIONS

    assert any(entry.keys == "Ctrl+Shift+B" and "session" in entry.action.lower()
               for section in HELP_SECTIONS for entry in section.entries)
    print(None)




def test_acc_completion_dismissal_is_in_help():
    """Document how to dismiss a selected ACC completion alert.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_help import HELP_SECTIONS

    assert any(entry.keys == "Esc (completion alert)" and "dismiss" in entry.action.lower()
               for section in HELP_SECTIONS for entry in section.entries)
    print(None)




def test_legacy_time_close_keys_are_in_both_help_surfaces():
    """Expose the alternate close keys in F1 and each inline editor panel.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    catalog = "\n".join(f"{entry.keys} {entry.action}" for section in HELP_SECTIONS for entry in section.entries)
    assert "Backspace / KP Enter (legacy time)" in catalog
    for mode in INLINE_EDIT_HELP_MODES:
        panel = "\n".join(render_inline_edit_help_lines(mode))
        assert "Backspace / KP Enter" in panel, mode
    print(None)




@pytest.mark.parametrize(
    ("keys", "meaning"),
    [
        ("← / → / Home / End (phrase / owner)", "cursor"),
        ("Backspace / Del (phrase / owner)", "character"),
        ("Ctrl+→ / Backspace / Del (phrase / owner)", "word"),
        ("Ctrl+← (date phrase)", "word"),
        ("Ctrl+F (date phrase)", "cursor"),
        ("Ctrl+A / E / B (phrase / owner)", "cursor"),
        ("Ctrl+U / K / W (phrase / owner)", "delete"),
        ("Ctrl+D / H (phrase / owner)", "delete"),
    ],
)
def test_shared_phrase_and_owner_editing_is_in_f1(keys, meaning):
    """Describe shared single-line editing actions in their two contexts.

    Parameters: keys - displayed key combination; meaning - expected action text.
    Returns: None.
    """
    print(f"keys={keys}, meaning={meaning}")
    assert any(entry.keys == keys and meaning in entry.action.lower() for section in HELP_SECTIONS for entry in section.entries), keys
    print(None)




@pytest.mark.parametrize(
    ("keys", "meaning"),
    [
        ("← / → / Home / End (prompt text)", "cursor"),
        ("Backspace / Del (prompt text)", "character"),
        ("Ctrl+→ / Backspace / Del (prompt text)", "word"),
        ("Ctrl+← (goal / split prompt)", "word"),
        ("Ctrl+A / E / B (prompt text)", "cursor"),
        ("Ctrl+U / K / W (prompt text)", "delete"),
        ("Ctrl+D / H (prompt text)", "delete"),
    ],
)
def test_prompt_text_editing_is_in_f1(keys, meaning):
    """Describe editing controls used by the supported prompt fields.

    Parameters: keys - displayed shortcut; meaning - expected action text.
    Returns: None.
    """
    print(f"keys={keys}, meaning={meaning}")
    assert any(entry.keys == keys and meaning in entry.action.lower() for section in HELP_SECTIONS for entry in section.entries), keys
    print(None)




@pytest.mark.parametrize(
    ("keys", "meaning"),
    [
        ("→ / Home / End (handoff / transfer)", "cursor"),
        ("Backspace / Del (handoff / transfer)", "character"),
        ("Ctrl+→ / Backspace / Del (handoff / transfer)", "word"),
        ("Ctrl+A / E / B (handoff / transfer)", "cursor"),
        ("Ctrl+U / K / W (handoff / transfer)", "delete"),
        ("Ctrl+D / H (handoff / transfer)", "delete"),
    ],
)
def test_handoff_and_transfer_text_editing_is_in_f1(keys, meaning):
    """Describe shared editing controls without obscuring transfer cancellation.

    Parameters: keys - displayed shortcut; meaning - expected action text.
    Returns: None.
    """
    print(f"keys={keys}, meaning={meaning}")
    assert any(entry.keys == keys and meaning in entry.action.lower() for section in HELP_SECTIONS for entry in section.entries), keys
    print(None)




@pytest.mark.parametrize(
    ("keys", "meaning"),
    [
        ("← / → / Home / End (setup / delete name)", "cursor"),
        ("Backspace / Del (setup / delete name)", "character"),
        ("Ctrl+→ / Backspace / Del (setup / delete name)", "word"),
        ("Ctrl+← (delete name)", "word"),
        ("Ctrl+A / E / B (setup / delete name)", "cursor"),
        ("Ctrl+U / K / W (setup / delete name)", "delete"),
        ("Ctrl+D / H (setup / delete name)", "delete"),
    ],
)
def test_setup_and_delete_name_editing_is_in_f1(keys, meaning):
    """Describe the clone setup and project deletion text fields.

    Parameters: keys - displayed shortcut; meaning - expected action text.
    Returns: None.
    """
    print(f"keys={keys}, meaning={meaning}")
    assert any(entry.keys == keys and meaning in entry.action.lower() for section in HELP_SECTIONS for entry in section.entries), keys
    print(None)




def test_ctrl_escape_documents_date_popup_exception():
    """Explain that the modal date editor handles Ctrl+Escape itself.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entry = next(entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == "Ctrl+Esc")
    assert "date popup" in entry.action
    print(None)




def test_ctrl_escape_documents_nested_date_phrase_exception():
    """Distinguish closing the phrase editor from closing its parent popup.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entry = next(entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == "Ctrl+Esc")
    assert "phrase" in entry.action
    print(None)




def test_enter_catalog_distinguishes_marked_and_single_notes():
    """Explain Enter's different marked and unmarked list actions.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "marked" in entries["Enter (marked)"]
    assert "todo" in entries["Enter (single)"]
    assert "live" in entries["Enter (single)"]
    print(None)




def test_ctrl_escape_documents_acc_picker_precedence():
    """Identify Ctrl+Escape's cancellation behavior in the ACC picker.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entry = next(entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == "Ctrl+Esc (ACC picker)")
    assert "cancel" in entry.action
    print(None)




def test_acc_picker_backspace_is_documented():
    """Show Backspace as an ACC session picker cancellation key.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "cancel" in entries.get("Esc / ← / Backspace (ACC picker)", "")
    print(None)




def test_chain_pick_backspace_is_documented():
    """Show Backspace as a chain-pick cancellation key.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "cancel" in entries.get("Esc / Backspace (chain pick)", "")
    print(None)




def test_preset_manager_navigation_and_exit_are_documented():
    """List movement and exit keys for the saved-preset manager.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "select" in entries.get("↑ / ↓ (preset manager)", "")
    assert "close" in entries.get("Esc / ← (preset manager)", "")
    print(None)




def test_browse_i_describes_project_and_image_fallback():
    """Describe both project export and the image fallback on I.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    assert "features" in entries.get("I", "")
    assert "images" in entries.get("I", "")
    print(None)




def test_remaining_contextual_controls_are_in_help():
    """List the audited terminal and secondary-list navigation controls.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    notes = {entry.keys: entry.action for section in HELP_SECTIONS for entry in section.entries}
    terminal = {entry.keys: entry.action for section in TERMINAL_HELP_SECTIONS for entry in section.entries}
    for entries in (notes, terminal):
        assert "page" in entries.get("← / → (terminal F1)", "")
        assert "close" in entries.get("Backspace (terminal F1)", "")
    assert "note" in notes.get("← (phrase suggestions)", "")
    assert "daily" in notes.get("← / Esc / Backspace (secondary lists)", "")
    assert "active" in notes.get("← / Esc / Backspace (secondary lists)", "")
    print(None)




def test_delete_catalog_explains_confirmation_and_done_behavior():
    """Distinguish confirmation-protected deletion from immediate Done removal.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    sections = {section.title: {entry.keys: entry.action for entry in section.entries} for section in HELP_SECTIONS}
    assert "confirm" in sections["NOTE EDITING"]["Shift+Del"]
    archive = sections["ARCHIVE & DONE LISTS"]["Del"]
    assert "confirm" in archive and "done" in archive and "immediate" in archive
    print(None)




def test_compose_notification_help_names_required_time():
    """Explain the time settings required for draft notification toggling.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entry = next(entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == "Ctrl+N (compose)")
    assert "deadline" in entry.action and "notify-before" in entry.action
    print(None)




def test_compose_event_help_explains_deadline_replacement():
    """Warn that adding an event to a draft clears its deadline.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entry = next(entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == "Ctrl+V (compose)")
    assert "deadline" in entry.action and "clear" in entry.action
    print(None)




def test_compose_event_help_explains_notify_before_removal():
    """Explain that removing a draft event clears its notification offset.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entry = next(entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == "Ctrl+V (compose)")
    assert "notify-before" in entry.action
    print(None)




@pytest.mark.parametrize(
    ("keys", "meaning"),
    [
        ("Enter / Esc (command entry)", "submit"),
        ("← / → / Home / End (command entry)", "cursor"),
        ("Backspace / Del (command entry)", "character"),
        ("Ctrl+← / → / Backspace / Del (command entry)", "word"),
        ("Ctrl+A / E / B / F (command entry)", "cursor"),
        ("Ctrl+U / K / W (command entry)", "delete"),
        ("Ctrl+D / H (command entry)", "delete"),
    ],
)
def test_command_entry_controls_are_in_both_f1_catalogs(keys, meaning):
    """Expose command-entry controls in Notes and terminal help.

    Parameters: keys - displayed shortcut; meaning - expected action text.
    Returns: None.
    """
    print(f"keys={keys}, meaning={meaning}")
    for sections in (HELP_SECTIONS, TERMINAL_HELP_SECTIONS):
        assert any(entry.keys == keys and meaning in entry.action.lower() for section in sections for entry in section.entries), keys
    print(None)
