"""Tests for the categorized F1 hotkey help catalog and its paging."""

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
    filter_help_sections,
    help_columns,
    help_match_count,
    help_page_count,
    help_pages,
    render_event_edit_help_lines,
    render_help_page,
    render_terminal_help_page,
    render_inline_edit_help_lines,
    render_key_grid,
    terminal_help_page_count,
)
from src.hotkey.notes_help import HelpEntry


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


def test_task_split_reprompt_key_is_documented():
    task_flow = next(section for section in HELP_SECTIONS if section.title == "TASK FLOW")
    assert any(
        entry.keys == "R (split review)" and "instructions" in entry.action
        for entry in task_flow.entries
    )


def test_task_split_hotkey_is_documented():
    section = next(section for section in HELP_SECTIONS if section.title == "TASK FLOW")
    assert any(entry.keys == "F12" and "split" in entry.action for entry in section.entries)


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


def test_note_help_documents_simple_prompt_copy_hotkey():
    """F1 advertises Shift+C as the non-mutating Notes-menu copy."""
    notes = next(
        section for section in HELP_SECTIONS if section.title == "NOTE EDITING"
    )
    by_key = {entry.keys: entry.action for entry in notes.entries}

    assert "Shift+C" in by_key
    assert "/goal" in by_key["Shift+C"]
    assert "enter" in by_key["Shift+C"].lower()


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


def test_git_section_documents_worktree_master_merge():
    """O / Shift+O merge primary/master into in-progress worktrees."""
    git = next(section for section in HELP_SECTIONS if section.title == "GIT")
    by_key = {entry.keys: entry.action.lower() for entry in git.entries}
    assert "O" in by_key
    assert "Shift+O" in by_key
    assert "merge" in by_key["O"]
    assert "primary" in by_key["O"] or "master" in by_key["O"]
    assert "worktree" in by_key["O"]
    assert "merge" in by_key["Shift+O"]
    assert "primary" in by_key["Shift+O"] or "master" in by_key["Shift+O"]
    assert "in-progress" in by_key["Shift+O"] or "every" in by_key["Shift+O"]


def test_git_section_documents_unpushed_overview():
    git = next(section for section in HELP_SECTIONS if section.title == "GIT")
    assert any(entry.keys == "Ctrl+Shift+U" and "unpushed" in entry.action for entry in git.entries)


def test_git_section_documents_direct_push_and_manual_review_controls():
    """The catalog documents direct hotkeys and retained manual review controls."""
    git = next(section for section in HELP_SECTIONS if section.title == "GIT")
    by_key = {entry.keys: entry.action for entry in git.entries}
    action = by_key["Ctrl+Shift+P"]
    private_action = by_key["Ctrl+Alt+P"]
    assert "instantly" in action
    assert "current branch" in action
    assert "Enter" not in action
    assert "instantly" in private_action
    assert "current branch" in private_action
    assert "verified-private" in private_action
    assert "page" in by_key["  PgUp/PgDn"]
    assert "hunk" in by_key["  PgUp/PgDn"]
    assert "file" in by_key["  Alt+←/→"]
    assert "hold" in by_key["  ↑/↓"]
    assert "check" in by_key["  →"]
    assert "pages" in by_key["  →"]
    assert "finish" in by_key["  Enter"]
    assert "push" in by_key["  Enter"]
    assert "without moving" in by_key["  P (side menu)"]
    assert "without Git review" in by_key["  Enter (no Git history)"]
    assert "checked" in by_key["  Enter"]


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


def test_project_codex_picker_documented():
    """Project account assignment is discoverable in both help catalogs."""
    assert any(e.keys == "P then ¨" for section in HELP_SECTIONS for e in section.entries)
    assert any(e.keys == "¨" for e in PROJECT_MENU_HELP_ENTRIES)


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


def test_clipboard_clone_phrase_is_documented():
    """Find the clipboard clone sequence in the section-prefix catalog.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    section = next(section for section in HELP_SECTIONS if section.title == "§ PREFIX COMBOS")
    assert any(entry.keys == "§gcl" and "clone" in entry.action for entry in section.entries)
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


def test_review_return_catalog():
    """Check the system shortcut in the Git catalog.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_hotkeys import HOTKEYS
    assert any(item.keys == "Super+J" and "return to review" in item.action for item in HOTKEYS)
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
