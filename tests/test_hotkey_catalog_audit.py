"""Regression checks for actionable Notes controls in the F1 catalog."""

import pytest

from src.hotkey.notes_help import HELP_SECTIONS, render_help_page, help_page_count


@pytest.mark.parametrize(
    ("keys", "description"),
    [
        ("Ctrl+H / M / L (list)", "priority"),
        ("↑ / ↓ (legacy time)", "selection"),
        ("F4 (legacy time)", "help"),
        ("← (review)", "previous"),
        ("Esc / Backspace (review)", "close"),
        ("↑ / ↓ (clone lists)", "select"),
        ("← / Backspace (clone progress)", "background"),
        ("Ctrl+V (clone owner)", "paste"),
        ("→ (Trello)", "select"),
        ("↑ / ↓ (inline edit)", "line"),
        ("Ctrl+U / Ctrl+K (summary edit)", "line"),
        ("Ctrl+D (summary edit)", "delete"),
        ("↑ / ↓ (project menu)", "select"),
        ("← / Esc / Backspace (projects)", "back"),
        ("← / Esc / Backspace (project merge)", "cancel"),
        ("Backspace (ACC / merge picker)", "cancel"),
        ("Backspace (date popup)", "close"),
        ("Ctrl+T (time popup)", "clear"),
        ("Ctrl+Y (schedule popup)", "clear"),
        ("Q / Backspace (F1)", "filter"),
        ("Backspace / Del (search)", "character"),
        ("Backspace (calendar)", "close"),
        ("Backspace (recurring tab)", "close"),
        ("Backspace (recurrence bounds)", "cancel"),
        ("↑ / ↓ / → (filter)", "select"),
        ("↑ / ↓ (group / tag menus)", "select"),
        ("← / Esc / Backspace (group / tag)", "back"),
        ("→ / Enter (tag menu)", "toggle"),
        ("↑ / ↓ / → / Enter (repo / worktree)", "choose"),
        ("← / Esc / Backspace (repo / tree)", "cancel"),
        ("↑ / ↓ (group members)", "select"),
        ("← / Esc / Backspace (group members)", "back"),
        ("↑ / ↓ (skill picker)", "select"),
        ("← / Esc / Backspace (skill picker)", "discard"),
        ("↑ / ↓ (commit log / worktree diff)", "row"),
        ("← / Esc / Backspace (log / diff)", "back"),
        ("↑ / ↓ / → / Enter (model catalog)", "harness"),
        ("Esc / ← (model catalog)", "back"),
        ("↑ / ↓ / → / Enter (preset picker)", "preset"),
        ("Esc / ← (preset picker)", "cancel"),
        ("↑ / ↓ / → / Enter (agent picker)", "option"),
        ("Esc / ← / Backspace (agent picker)", "back"),
        ("Space (dispatch picker)", "toggle"),
        ("↑ / ↓ (dispatch picker)", "select"),
        ("Mouse wheel (saved commands)", "command"),
        ("↑ / ↓ / → (saved commands)", "command"),
        ("Enter / Esc (saved commands)", "command"),
        ("Enter / Esc (bind directory)", "binding"),
        ("Esc / ← (project progress)", "project"),
        ("Enter (goal questions)", "answers"),
        ("Enter / Esc (split prompt)", "cancel"),
        ("← / Backspace / Esc (Done)", "progress"),
        ("P then 1…9 / 0", "assign"),
        ("P then → / Enter", "assign"),
        ("↑ / ↓ / → / Enter (project merge)", "destination"),
        ("Enter / Esc (project merge)", "confirm"),
        ("Enter / Esc (project delete)", "name"),
        ("Enter / Esc (restore original)", "restore"),
        ("Right Ctrl+1…9 / 0 (Alt+W)", "project"),
        ("Alt+I / Alt+O (transfer)", "provider"),
        ("Alt+, / Alt+. (transfer)", "effort"),
        ("Alt+Backspace (transfer)", "model"),
        ("↑ / ↓ / Enter (transfer)", "worktree"),
        ("Esc / ← (transfer)", "cancel"),
        ("← / → (recurrence bounds)", "field"),
        ("↑ / ↓ (recurrence bounds)", "adjust"),
        ("Enter / Esc (recurrence bounds)", "save"),
        ("↑ / ↓ (images)", "image"),
        ("Enter / Esc (image removal)", "confirm"),
        ("Enter / Esc (confirmation)", "cancel"),
        ("↑ / ↓ / Enter (chain pick)", "chain"),
        ("Enter / Esc (retry prompt)", "retry"),
        ("Enter / Esc (group editor)", "save"),
        ("← (group editor)", "discard"),
        ("Space / → / Enter (group members)", "toggle"),
        ("1…9 / 0 (tag menu)", "tag"),
        ("↑ / ↓ (project / tag editor)", "field"),
        ("0…9 / Backspace (colour)", "channel"),
        ("Enter / Esc (project rename)", "cancel"),
        ("Enter (in progress)", "session"),
        ("→ (blocked)", "todo"),
        ("F (blocked)", "done"),
        ("Mouse wheel (notes lists)", "selection"),
        ("Mouse wheel (phrase suggestions)", "suggestion"),
        ("Ctrl+H / M / L (inline edit)", "priority"),
        ("Ctrl+1…9 / 0 (inline edit)", "project"),
        ("Right Ctrl+1…9 / 0 (inline edit)", "11"),
        ("Ctrl+Super+1…9 / 0 (inline edit)", "preset"),
        ("Alt+1…9 / 0 (inline edit)", "tag"),
        ("Alt+K / Alt+L (inline edit)", "model"),
        ("Alt+I / Alt+O (inline edit)", "provider"),
        ("Alt+, / Alt+. (inline edit)", "effort"),
        ("Enter / Esc (date phrase)", "apply"),
        ("Space / → (clone browser)", "select"),
        ("Enter / Esc (skill picker)", "save"),
        ("Enter / Esc (filter)", "apply"),
        ("← / Backspace (filter)", "cancel"),
        ("Esc / F3 (recurring tab)", "close"),
        ("Esc / C (calendar)", "close"),
        ("↑ / ↓ (history)", "row"),
        ("PgUp / PgDn (history)", "page"),
        ("Home / End (history)", "start"),
        ("Esc (history)", "close"),
        ("1…9 / 0 (agent picker)", "option"),
        ("1…9 / 0 (preset picker)", "preset"),
        ("Shift+↑ / ↓ (dispatch picker)", "toggle"),
        ("Shift+Space (dispatch picker)", "space"),
        ("Enter / Esc (dispatch picker)", "stage"),
        ("← / → / Enter (backlog)", "task"),
        ("Enter / Esc (AI review)", "accept"),
        ("Ctrl+← (list)", "progress"),
        ("← / → (unpushed overview)", "page"),
        ("Esc / Backspace (unpushed overview)", "close"),
        ("Alt+← / → (inline time)", "field"),
        ("Alt+↑ / ↓ (inline time)", "adjust"),
        ("↑ / ↓ / Enter (CX picker)", "account"),
        ("Esc / Backspace (CX picker)", "close"),
        ("↑ / ↓ / Enter (ACC picker)", "session"),
        ("Esc / ← / Backspace (ACC picker)", "cancel"),
        ("↑ / ↓ / Enter (merge picker)", "agent"),
        ("Esc / ← (merge picker)", "cancel"),
        ("↑ / ↓ / Enter (Trello)", "select"),
        ("← / Backspace / Esc (Trello)", "back"),
        ("Enter / Esc (clone owner)", "owner"),
        ("Alt+Enter (untagged prompt)", "uncategorized"),
        ("Alt+R (untagged prompt)", "folder"),
        ("R (agent project picker)", "repo"),
        ("Space (group members)", "project"),
        ("Del (worktree picker)", "clear"),
        ("Del (project repo picker)", "unlink"),
        ("R (project / tag colour)", "random"),
        ("← / → (project / tag colour)", "colour"),
        ("Enter / Esc (project / tag editor)", "save"),
        ("R (clone setup)", "colour"),
        ("↑ / ↓ / Tab (clone setup)", "field"),
        ("Enter / Esc (clone setup)", "skip"),
        ("Enter / → (clone favourites)", "load"),
        ("Esc / ← / Backspace (clone lists)", "back"),
        ("Esc (clone progress)", "background"),
        ("Y", "toggle"),
        ("N", "deadline"),
        ("Ctrl+V", "confirm"),
        ("Enter / Esc (inline edit)", "save"),
        ("Enter / Esc (summary edit)", "discard"),
        ("← / → (note text)", "cursor"),
        ("Ctrl+← / Ctrl+→ (note text)", "word"),
        ("Ctrl+A / Ctrl+E (note text)", "line"),
        ("Ctrl+W (note text)", "word"),
        ("Home / End (note text)", "line"),
        ("Ctrl+Home / Ctrl+End (note text)", "note"),
        ("Ctrl+Backspace / Ctrl+Del (note text)", "word"),
        ("Ctrl+U / Ctrl+K (inline edit)", "line"),
        ("Ctrl+B (note text)", "cursor"),
        ("Ctrl+D (inline edit)", "delete"),
        ("Ctrl+H (summary edit)", "delete"),
        ("Ctrl+§", "cancel"),
        ("§ then E (unbound)", "search"),
        ("↑ / ↓ / → (phrase suggestions)", "suggestion"),
        ("Alt+Enter (todo / blocked)", "agent"),
        ("Ctrl+Enter", "paste"),
        ("Shift+Enter (inline edit)", "line"),
        ("A (images)", "image"),
        ("Ctrl+Shift+V (images)", "clipboard"),
        ("Del (images)", "confirm"),
        ("Esc / Backspace (chain pick)", "unblock"),
        ("Space / → (skill picker)", "toggle"),
        ("Tab (dispatch picker)", "toggle"),
        ("Alt+Shift+← (global)", "brain"),
        ("Numpad 1…9 / 0 (daily box)", "done"),
        ("R (clone browser)", "refresh"),
        ("L (clone browser)", "link"),
        ("A / Del (clone favourites)", "favourite"),
        ("Space (clone favourites)", "select"),
        ("Del (Trello workspace)", "unbind"),
        ("1…9 / 0 (Trello workspace)", "workspace"),
        ("Tab (recurrence bounds)", "start"),
        ("Del (recurrence bounds)", "clear"),
        ("Home (recurring tab)", "current"),
        ("← / → (calendar)", "month"),
        ("↑ / ↓ (calendar)", "year"),
        ("Alt+↑ / Alt+↓ (review)", "session"),
        ("Ctrl+Alt+↑ / Ctrl+Alt+↓ (review)", "worktree"),
        ("Ctrl+↑ / Ctrl+↓ (review)", "scroll"),
        ("Ctrl+Shift+↑ / Ctrl+Shift+↓ (review)", "file"),
        ("Ctrl+Shift+E (review)", "cursor"),
        ("Enter / Esc (compose)", "save"),
        ("Shift+Enter (compose)", "line"),
        ("Alt+Enter (compose)", "agent"),
        ("Ctrl+H / M / L (compose)", "priority"),
        ("Ctrl+T (compose)", "deadline"),
        ("Ctrl+Y (compose)", "schedule"),
        ("Ctrl+V (compose)", "event"),
        ("Ctrl+I (compose)", "image"),
        ("Ctrl+P (compose)", "project"),
        ("Ctrl+U (compose)", "preset"),
        ("Ctrl+Shift+G (compose)", "tag"),
        ("Ctrl+N (compose)", "notification"),
        ("Ctrl+X (compose)", "one agent"),
        ("Alt+K / Alt+L (compose)", "model"),
        ("Alt+I / Alt+O (compose)", "provider"),
        ("Alt+Backspace (compose)", "model"),
        ("Alt+, / Alt+. (compose)", "effort"),
        ("Ctrl+Super+1…9 / 0 (compose)", "preset"),
        ("Alt+1…9 / 0 (compose)", "tag"),
        ("↑ / ↓ (compose)", "browse"),
        ("Ctrl+1…9 / 0 (compose)", "project"),
        ("Alt+← / → (compose time)", "field"),
        ("Alt+↑ / ↓ (compose time)", "adjust"),
        ("Ctrl+U", "manage"),
        ("Ctrl+U then A / E", "preset"),
        ("Ctrl+U then Del", "preset"),
        ("Ctrl+U then Alt+↑ / Alt+↓", "reorder"),
        ("Ctrl+Shift+M then Space", "model"),
        ("Ctrl+Shift+M then A / N", "models"),
        ("Ctrl+Shift+M then R", "refresh"),
        ("P then C then R", "refresh"),
        ("Alt+W then Ctrl+R", "refresh"),
        ("Alt+W then Ctrl+← / Ctrl+→", "page"),
        ("P then A / F2", "project"),
        ("P then R", "repo"),
        ("P then H", "hidden"),
        ("P then V", "vibe"),
        ("P then T", "trello"),
        ("P then C", "commit"),
        ("P then P / Ctrl+P", "prompt"),
        ("P then I / Ctrl+I", "history"),
        ("P then Shift+Z", "skill"),
        ("P then Alt+↑ / Alt+↓", "reorder"),
        ("P then Ctrl+Shift+Alt+1…9 / 0", "workspace"),
        ("P then Right Ctrl+1…9 / 0", "workspace"),
        ("P then Ctrl+Alt+1…6", "monitor"),
        ("P then Ctrl+Alt+R / L / T / B", "tile"),
        ("P then Ctrl+Shift+Alt+Del", "workspace"),
        ("P then Ctrl+Alt+Del", "placement"),
        ("P then Del", "delete"),
        ("Shift+G then A / E", "tag"),
        ("Shift+G then Alt+↑ / Alt+↓", "reorder"),
        ("Shift+G then Alt+← / Alt+→", "page"),
        ("Shift+G then Del", "delete"),
        ("Ctrl+G then A / E", "group"),
        ("Ctrl+G then → / Enter", "member"),
        ("Ctrl+G then Del", "delete"),
        ("S then Tab / Shift+Tab", "categor"),
        ("S then Space", "filter"),
        ("S then Del", "filter"),
        ("Ctrl+Esc", "park"),
        ("Ctrl+↑ / Ctrl+↓", "jump"),
        ("Ctrl+Shift+↑ / Ctrl+Shift+↓", "section"),
        ("Right Ctrl+1…9 / 0", "11"),
        ("Alt+S", "shutdown"),
        ("Z", "skill"),
        ("Shift+Z", "skill"),
        ("Shift+R (done)", "continue"),
        ("Ctrl+Shift+D (compose)", "daily"),
        ("Ctrl+K (compose)", "night"),
        ("Alt+←", "brain"),
        ("← / → (F1)", "page"),
        ("Enter / Esc (F1 search)", "filter"),
        ("← / → / Home / End (search)", "cursor"),
        ("Enter / Esc (search)", "filter"),
        ("1…9 / 0 (filter)", "slot"),
        ("P (date popup)", "words"),
        ("0…9 (time popup)", "digit"),
        ("Del (date popup)", "clear"),
        ("Enter / Esc / F4 (date popup)", "close"),
        ("Tab / E (event popup)", "start"),
        ("M / Y (event popup)", "monthly"),
        ("W (event popup)", "recurrence"),
    ],
)
def test_notes_f1_catalog_includes_contextual_actions(keys, description):
    """Expose the confirmed controls and their meaning in rendered F1 pages.

    Parameters: keys - expected chord and context; description - expected action text.
    Returns: None.
    """
    print(f"keys={keys}, description={description}")
    entries = [entry for section in HELP_SECTIONS for entry in section.entries]
    assert any(entry.keys == keys and description in entry.action.lower() for entry in entries), keys
    pages = "\n".join(render_help_page(page, row_budget=40) for page in range(help_page_count(40)))
    assert keys in pages, keys
    print(None)


def test_project_menu_grid_matches_trello_and_selection_controls():
    """Describe Trello without claiming Ctrl+Right forces a review.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_help import PROJECT_MENU_HELP_ENTRIES

    entries = {entry.keys: entry.action for entry in PROJECT_MENU_HELP_ENTRIES}
    assert "trello" in entries["t"].lower()
    assert "ctrl+right" not in entries
    print(None)


@pytest.mark.parametrize("width", [160, 240, 320])
def test_f1_pages_survive_overlay_width_formatting(width):
    """Keep every rendered help row intact through the overlay formatter.

    Parameters: width - available overlay width in character cells.
    Returns: None.
    """
    print(f"width={width}")
    from contextlib import redirect_stdout
    from io import StringIO

    from src.overlay.notes_display import format_notes_overlay_text

    for page in range(help_page_count(40)):
        raw = render_help_page(page, row_budget=40)
        with redirect_stdout(StringIO()):
            displayed = format_notes_overlay_text(raw, width)
        shown_lines = set(displayed.splitlines())
        for row in raw.splitlines():
            assert row in shown_lines, f"width={width}, page={page}, row={row!r}"
        assert len(displayed.splitlines()) <= 40, f"width={width}, page={page}"
    print(None)


@pytest.mark.parametrize("budget", [16, 40])
def test_f1_keeps_each_key_with_its_description(budget):
    """Keep wrapped key descriptions in the same column and in order.

    Parameters: budget - available rows including help-page chrome.
    Returns: None.
    """
    print(f"budget={budget}")
    from contextlib import redirect_stdout
    from io import StringIO

    from src.hotkey.notes_help import HelpSection, _section_lines, help_columns

    with redirect_stdout(StringIO()):
        columns = ["\n".join(column) for column in help_columns(budget)]
        for section in HELP_SECTIONS:
            for entry in section.entries:
                lines = _section_lines(HelpSection(section.title, (entry,)))[1:]
                expected = "\n".join(lines)
                assert any(expected in column for column in columns), entry.keys
    print(None)


@pytest.mark.parametrize("width", [160, 240, 320])
def test_terminal_f1_pages_survive_overlay_width_formatting(width):
    """Preserve terminal help rows through the overlay width formatter.

    Parameters: width - available overlay width in character cells.
    Returns: None.
    """
    print(f"width={width}")
    from contextlib import redirect_stdout
    from io import StringIO

    from src.hotkey.notes_help import render_terminal_help_page, terminal_help_page_count
    from src.overlay.notes_display import format_notes_overlay_text

    with redirect_stdout(StringIO()):
        for page in range(terminal_help_page_count(40)):
            raw = render_terminal_help_page(page, 40)
            displayed = format_notes_overlay_text(raw, width)
            shown = set(displayed.splitlines())
            for row in raw.splitlines():
                assert row in shown, f"width={width}, page={page}, row={row!r}"
            assert len(displayed.splitlines()) <= 40
    print(None)


def test_terminal_f1_lists_section_cancellation_and_saved_command_search():
    """Expose global section controls on the terminal help sheet too.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_help import TERMINAL_HELP_SECTIONS

    entries = {entry.keys: entry.action for section in TERMINAL_HELP_SECTIONS for entry in section.entries}
    assert "cancel" in entries["Ctrl+§"]
    assert "search" in entries["§ then E (unbound)"]
    assert "suggestion" in entries["Mouse wheel (phrase suggestions)"]
    assert "suggestion" in entries["↑ / ↓ / → (phrase suggestions)"]
    assert "command" in entries["Mouse wheel (saved commands)"]
    for key in ("↑ / ↓ / → (saved commands)", "Enter / Esc (saved commands)", "Enter / Esc (bind directory)"):
        assert key in entries, key
    for key in ("↑ / ↓ (history)", "PgUp / PgDn (history)", "Home / End (history)", "Esc (history)"):
        assert key in entries, key
    print(None)


@pytest.mark.parametrize("width", [100, 120, 140])
@pytest.mark.parametrize("terminal", [False, True])
def test_compact_f1_pages_fit_narrow_overlays(width, terminal, monkeypatch):
    """Preserve every compact help row on narrower overlay widths.

    Parameters: width - available character cells; terminal - select terminal catalog; monkeypatch - compact layout setting.
    Returns: None.
    """
    print(f"width={width}, terminal={terminal}, monkeypatch={monkeypatch}")
    from contextlib import redirect_stdout
    from io import StringIO

    import src.hotkey.notes_help as help_catalog
    from src.overlay.notes_display import format_notes_overlay_text

    monkeypatch.setattr(help_catalog, "_HELP_CELL_WIDTH", 21, raising=False)
    with redirect_stdout(StringIO()):
        count = help_catalog.terminal_help_page_count(40) if terminal else help_catalog.help_page_count(40)
        for page in range(count):
            raw = help_catalog.render_terminal_help_page(page, 40) if terminal else help_catalog.render_help_page(page, 40)
            displayed = format_notes_overlay_text(raw, width)
            shown = set(displayed.splitlines())
            for row in raw.splitlines():
                assert row in shown, f"width={width}, terminal={terminal}, page={page}, row={row!r}"
            assert len(displayed.splitlines()) <= 40
    print(None)


def test_compact_f1_keeps_keys_and_descriptions_together(monkeypatch):
    """Keep each compact entry together at the minimum Notes row budget.

    Parameters: monkeypatch - compact layout setting.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from contextlib import redirect_stdout
    from io import StringIO

    import src.hotkey.notes_help as help_catalog

    monkeypatch.setattr(help_catalog, "_HELP_CELL_WIDTH", 21)
    with redirect_stdout(StringIO()):
        columns = ["\n".join(column) for column in help_catalog.help_columns(12)]
        for section in help_catalog.HELP_SECTIONS:
            for entry in section.entries:
                lines = help_catalog._section_lines(help_catalog.HelpSection(section.title, (entry,)))
                title_rows = len(help_catalog.wrap(section.title, width=19))
                expected = "\n".join(lines[title_rows:])
                assert any(expected in column for column in columns), entry.keys
    print(None)


@pytest.mark.parametrize("active", [False, True])
def test_compact_filtered_f1_preserves_search_and_rows(active, monkeypatch):
    """Keep filtered compact help readable and paginated at narrow widths.

    Parameters: active - whether the search box is active; monkeypatch - compact layout setting.
    Returns: None.
    """
    print(f"active={active}, monkeypatch={monkeypatch}")
    from contextlib import redirect_stdout
    from io import StringIO

    import src.hotkey.notes_help as help_catalog
    from src.overlay.notes_display import format_notes_overlay_text

    monkeypatch.setattr(help_catalog, "_HELP_CELL_WIDTH", 21)
    with redirect_stdout(StringIO()):
        count = help_catalog.help_page_count(12, query="ctrl shift", search_active=active)
        assert count >= 1
        for page in range(count):
            raw = help_catalog.render_help_page(page, 12, query="ctrl shift", search_active=active)
            displayed = format_notes_overlay_text(raw, 100)
            assert all(row in displayed.splitlines() for row in raw.splitlines())
            assert len(displayed.splitlines()) <= 12
            assert "ctrl shift" in raw.lower()
    print(None)


NAMED_KEYMAP_EXPECTATIONS = [
    ("TRANSFER_CONTINUE_KEYCODE", "KEY_ENTER", "Shift+Enter"),
    ("TRANSFER_COMPACT_TOGGLE_KEYCODE", "KEY_TAB", "Tab (transfer)"),
    ("ACC_COMPLETION_DISMISS_KEYCODE", "KEY_ESC", "Esc (completion alert)"),
    ("REVIEW_PUSH_KEYCODE", "KEY_P", "  P (side menu)"),
    ("REVIEW_AGENT_KEYCODE", "KEY_A", "A (review)"),
    ("REVIEW_DECLINE_KEYCODE", "KEY_D", "D (review)"),
    ("REVIEW_RETURN_KEYCODE", "KEY_J", "Ctrl+Super+J"),
    ("REVIEW_SUBJECT_KEYCODE", "KEY_TAB", "Tab (review)"),
    ("REVIEW_CLOSE_KEYCODE", "KEY_C", "C (final stack review)"),
    ("REVIEW_PUBLISHED_KEYCODE", "KEY_H", "H (F4 review)"),
    ("QUEUED_REVIEW_OPEN_KEYCODE", "KEY_F5", "F5 (queued review hint)"),
    ("BRAIN_DUMP_KEYCODE", "KEY_LEFT", "Alt+←"),
    ("BRAIN_DUMP_GLOBAL_KEYCODE", "KEY_LEFT", "Alt+Shift+← (global)"),
    ("PROJECT_CYCLE_PREV_KEYCODE", "KEY_LEFT", "Ctrl+Alt+←/→"),
    ("PROJECT_CYCLE_NEXT_KEYCODE", "KEY_RIGHT", "Ctrl+Alt+←/→"),
    ("EVENT_EDIT_HELP_KEYCODE", "KEY_F4", "F4"),
    ("INLINE_EDIT_HELP_KEYCODE", "KEY_F4", "F4"),
    ("HELP_KEYCODE", "KEY_F1", "F1"),
    ("HELP_SEARCH_KEYCODE", "KEY_F", "Ctrl+F (in F1)"),
    ("NOTE_EDIT_KEYCODE", "KEY_F2", "F2"),
    ("RECURRING_TAB_KEYCODE", "KEY_F3", "F3"),
    ("DATE_EDITOR_POPUP_KEYCODE", "KEY_F4", "F4"),
    ("DATE_PHRASE_PROMPT_KEYCODE", "KEY_P", "P (date popup)"),
    ("CHRONOTYPE_KEYCODE", "KEY_F5", "F5"),
    ("BENCH_TOGGLE_KEYCODE", "KEY_F6", "F6"),
    ("BENCH_REVEAL_KEYCODE", "KEY_F7", "F7"),
    ("GOAL_REFINEMENT_KEYCODE", "KEY_F8", "F8"),
    ("ORIGINAL_RESTORE_KEYCODE", "KEY_F9", "F9"),
    ("LAST_EDITED_KEYCODE", "KEY_F10", "F10"),
    ("CHRONOTYPE_SORT_KEYCODE", "KEY_F11", "F11"),
    ("TASK_SPLIT_KEYCODE", "KEY_F12", "F12"),
    ("BACKLOG_REVIEW_KEYCODE", "KEY_F12", "Ctrl+F12"),
    ("TASK_SPLIT_REPROMPT_KEYCODE", "KEY_R", "R (split review)"),
    ("TODO_DONE_KEYCODE", "KEY_F", "F"),
    ("PROMPT_COPY_KEYCODE", "KEY_C", "Shift+C"),
    ("TIMELINE_CYCLE_PAST_KEYCODE", "KEY_Q", "Q / W"),
    ("TIMELINE_CYCLE_NEXT_KEYCODE", "KEY_W", "Q / W"),
    ("ACC_SESSION_BIND_KEYCODE", "KEY_B", "Ctrl+Shift+B"),
    ("UNPUSHED_PUSH_KEYCODE", "KEY_P", "Ctrl+Shift+P"),
    ("UNPUSHED_OVERVIEW_KEYCODE", "KEY_U", "Ctrl+Shift+U"),
    ("WORKTREE_MERGE_KEYCODE", "KEY_O", "O"),
    ("CLONE_MENU_KEYCODE", "KEY_G", "P then G"),
    ("MERGE_PROJECT_KEYCODE", "KEY_M", "P then M"),
    ("RENAME_PROJECT_KEYCODE", "KEY_N", "P then N"),
    ("PROJECT_TRELLO_KEYCODE", "KEY_T", "P then T"),
    ("PROJECT_ACTIVITY_LOG_KEYCODE", "KEY_L", "P then L"),
    ("PROJECT_VIBE_KEYCODE", "KEY_V", "P then V"),
    ("MODEL_CYCLE_BACK_KEYCODE", "KEY_K", "Alt+K / Alt+L"),
    ("MODEL_CYCLE_FWD_KEYCODE", "KEY_L", "Alt+K / Alt+L"),
    ("MODEL_PROVIDER_BACK_KEYCODE", "KEY_I", "Alt+I / Alt+O"),
    ("MODEL_PROVIDER_FWD_KEYCODE", "KEY_O", "Alt+I / Alt+O"),
    ("MODEL_CLEAR_KEYCODE", "KEY_BACKSPACE", "Alt+Backspace"),
    ("REASONING_EFFORT_DOWN_KEYCODE", "KEY_COMMA", "Alt+, / Alt+."),
    ("REASONING_EFFORT_UP_KEYCODE", "KEY_DOT", "Alt+, / Alt+."),
    ("CANNOT_ONE_AGENT_KEYCODE", "KEY_X", "Ctrl+X"),
    ("COMPOSE_PIN_KEYCODE", "KEY_J", "Ctrl+J (compose)"),
    ("WORKSPACE_FILTER_KEYCODE", "KEY_W", "Ctrl+W"),
    ("WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE", "KEY_W", "Ctrl+Shift+W"),
    ("FOCUSED_TRANSFER_KEYCODE", "KEY_F6", "F6 (console)"),
    ("FOCUSED_PROMPT_COPY_KEYCODE", "KEY_F5", "F5 (console)"),
    ("FOCUSED_PROMPT_HISTORY_KEYCODE", "KEY_F8", "F8 (console)"),
    ("STOPPED_BATCH_TRANSFER_KEYCODE", "KEY_F7", "F7 (console)"),
    ("CODE_QUESTION_KEYCODE", "KEY_F1", "F1 (console or review)"),
    ("FOCUSED_REVIEW_KEYCODE", "KEY_F4", "F4 (console)"),
    ("FOCUSED_CODEX_INSTANCE_KEYCODE", "KEY_F9", "F9 (console)"),
    ("BIND_DIRECTORY_KEYCODE", "KEY_F10", "F10 (console)"),
    ("CODEX_INSTANCE_KEYCODE", "KEY_RIGHTBRACE", "¨ then 1…9 / 0"),
    ("PROJECT_CODEX_INSTANCE_KEYCODE", "KEY_RIGHTBRACE", "P then ¨"),
    ("PROMPT_HISTORY_MERGE_KEYCODE", "KEY_F3", "F3 (history)"),
]


@pytest.mark.parametrize(("name", "key_name", "display"), NAMED_KEYMAP_EXPECTATIONS)
def test_named_keymap_binding_matches_f1(name, key_name, display):
    """Check a named physical key and its F1 display against independent expectations.

    Parameters: name - keymap constant; key_name - expected evdev key; display - expected F1 label.
    Returns: None.
    """
    print(f"name={name}, key_name={key_name}, display={display}")
    from evdev import ecodes
    from src.hotkey import notes_keymap

    assert getattr(notes_keymap, name) == getattr(ecodes, key_name), name
    assert any(entry.keys == display for section in HELP_SECTIONS for entry in section.entries), name
    print(None)


def test_named_keymap_inventory_is_complete():
    """Require every named keycode to have an independently checked F1 label.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey import notes_keymap

    actual = {name for name in vars(notes_keymap) if name.endswith("_KEYCODE")}
    expected = {name for name, _key_name, _display in NAMED_KEYMAP_EXPECTATIONS}
    assert actual == expected, f"uncovered={actual - expected}, stale={expected - actual}"
    print(None)


@pytest.mark.parametrize(
    ("name", "expected", "display"),
    [
        ("_VIEW_TRIGGERS", {"KEY_DOWN": (True, False), "KEY_UP": (False, False), "KEY_HOME": (True, True)}, ("§ then ↓", "§ then ↑", "§ then Home")),
        ("QUESTION_RESULTS", {"KEY_ENTER": "open", "KEY_ESC": "cancel"}, ("Right Alt+Enter (code result)", "Right Alt+Esc (code search)")),
        ("QUESTION_KEYS", {"KEY_ENTER": "send", "KEY_KPENTER": "send", "KEY_ESC": "cancel", "KEY_BACKSPACE": "erase"}, "Enter / Esc / Backspace (code question)"),
        ("WINDOW_NOTE_ACTION_KEYCODES", {"KEY_F11": "archive", "KEY_F12": "delete", "KEY_HOME": "todo"}, ("F11 (console)", "F12 (console)", "§ then Home")),
        ("PROMPT_HISTORY_ARROW_DIRECTIONS", {"KEY_UP": -1, "KEY_DOWN": 1}, "↑ / ↓ (history)"),
        ("REVIEW_WORKTREE_DIRECTIONS", {"KEY_UP": -1, "KEY_DOWN": 1}, "Ctrl+↑ / Ctrl+↓ (review)"),
        ("PRIORITY_KEYS", {"KEY_H": "high", "KEY_M": "medium", "KEY_L": "low"}, "H / M / L"),
        ("_TILE_MODE_KEYS", {"KEY_R": "right", "KEY_L": "left", "KEY_T": "top", "KEY_B": "bottom"}, "P then Ctrl+Alt+R / L / T / B"),
        ("_PROJECT_DIGIT_SLOTS", {f"KEY_{digit}": index for index, digit in enumerate("1234567890")}, "1…9, 0"),
        ("_ALT_DIGIT_SLOTS", {f"KEY_{digit}": index for index, digit in enumerate("1234567890")}, "Alt+1…0"),
        ("_DAILY_NUMPAD_SLOTS", {f"KEY_KP{digit}": index for index, digit in enumerate("1234567890")}, "Numpad 1…9 / 0 (daily box)"),
        ("_MONITOR_DIGIT_SLOTS", {f"KEY_{digit}": int(digit) for digit in "123456"}, "P then Ctrl+Alt+1…6"),
        ("CODEX_INSTANCE_OVERRIDE_DIGITS", {f"KEY_{digit}": (int(digit) if digit != "0" else None) for digit in "1234567890"}, "¨ then 1…9 / 0"),
        ("CODEX_INSTANCE_QUICK_DIGITS", {f"KEY_{digit}": (int(digit) if digit != "0" else None) for digit in "1234567890"}, "Ctrl+Shift+1…9 / 0"),
    ],
)
def test_table_driven_keymap_matches_f1(name, expected, display):
    """Check table entries and their documented shortcut against independent expectations.

    Parameters: name - keymap table; expected - evdev key names and meanings; display - expected F1 label.
    Returns: None.
    """
    print(f"name={name}, expected={expected}, display={display}")
    from evdev import ecodes
    from src.hotkey import notes_keymap

    physical = {getattr(ecodes, key): value for key, value in expected.items()}
    assert getattr(notes_keymap, name) == physical, name
    labels = (display,) if isinstance(display, str) else display
    documented = {entry.keys for section in HELP_SECTIONS for entry in section.entries}
    assert all(label in documented for label in labels), name
    print(None)


def test_focused_codex_instance_key_matches_f1():
    """Check the bare F9 account-picker key and its F1 label.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from evdev import ecodes
    from src.hotkey import notes_keymap

    assert notes_keymap.FOCUSED_CODEX_INSTANCE_KEYCODE == ecodes.KEY_F9
    assert any(entry.keys == "F9 (console)" for section in HELP_SECTIONS for entry in section.entries)
    print(None)


def test_workspace_filter_descriptions_explain_the_visibility_boundary():
    """Distinguish workspace project filtering from including untagged tasks.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    documented = {entry.keys: entry.action.lower() for section in HELP_SECTIONS for entry in section.entries}
    assert "only" in documented["Ctrl+W"] and "workspace" in documented["Ctrl+W"]
    assert "untagged" in documented["Ctrl+Shift+W"] and "workspace" in documented["Ctrl+Shift+W"]
    print(None)


def test_f2_help_explains_linked_summary_fallback():
    """Describe when F2 edits a session summary and when it edits note text.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entry = next(entry for section in HELP_SECTIONS for entry in section.entries if entry.keys == "F2")
    assert "linked" in entry.action.lower()
    assert "otherwise" in entry.action.lower()
    print(None)


def test_f1_distinguishes_terminal_catalog_and_in_progress_enter():
    """Describe the terminal-only sheet and task-dependent Enter behavior.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    sections = {section.title: {entry.keys: entry.action.lower() for entry in section.entries} for section in HELP_SECTIONS}
    assert "terminal" in sections["§ PREFIX COMBOS"]["§ then F1"]
    assert "reopen" in sections["TASK FLOW"]["Enter (single)"]
    print(None)


def test_console_function_keys_are_distinct_and_modifier_free():
    """The bare console F-keys (F1 and F4–F12) preserve the Shell keys F2 and F3.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from evdev import ecodes
    from src.hotkey import notes_keymap

    keys = [
        notes_keymap.CODE_QUESTION_KEYCODE,
        notes_keymap.FOCUSED_REVIEW_KEYCODE,
        notes_keymap.FOCUSED_PROMPT_COPY_KEYCODE,
        notes_keymap.FOCUSED_TRANSFER_KEYCODE,
        notes_keymap.STOPPED_BATCH_TRANSFER_KEYCODE,
        notes_keymap.FOCUSED_PROMPT_HISTORY_KEYCODE,
        notes_keymap.FOCUSED_CODEX_INSTANCE_KEYCODE,
        notes_keymap.BIND_DIRECTORY_KEYCODE,
        ecodes.KEY_F11,
        ecodes.KEY_F12,
    ]
    assert len(set(keys)) == len(keys)
    assert set(keys) == {ecodes.KEY_F1} | {getattr(ecodes, f"KEY_F{n}") for n in range(4, 13)}
    actions = [notes_keymap.console_function_key_action(code) for code in keys]
    assert all(actions)
    assert len(set(actions)) == len(actions)
    for reserved in (ecodes.KEY_F2, ecodes.KEY_F3):
        assert notes_keymap.console_function_key_action(reserved) is None
    print(None)
