"""Checks for a modular catalog feeding the Notes help renderer."""


def test_hotkey_definitions_supply_existing_notes_help():
    """Expose every categorized Notes help entry from the shared definitions.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_hotkeys import HOTKEYS, Hotkey, build_help_sections
    from src.hotkey.notes_help import HELP_SECTIONS

    assert HOTKEYS
    assert all(isinstance(item, Hotkey) for item in HOTKEYS)
    assert build_help_sections(HOTKEYS) == HELP_SECTIONS
    assert any(item.keys == "Alt+K / Alt+L" and "model" in item.action for item in HOTKEYS)
    print(None)


def test_new_definition_appears_in_rendered_help():
    """Render a newly supplied shortcut without changing the renderer.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_hotkeys import Hotkey, build_help_sections
    from src.hotkey.notes_help import help_pages

    definitions = (Hotkey("EXAMPLE", "Ctrl+Shift+J", "perform an example action"),)
    sections = build_help_sections(definitions)
    pages = help_pages(40, sections=sections)
    rendered = "\n".join("\n".join(page) for page in pages)
    assert "EXAMPLE" in rendered
    assert "Ctrl+Shift+J" in rendered
    assert "perform an example action" in rendered
    print(None)


def test_named_runtime_bindings_are_attached_to_their_f1_entries():
    """Connect each named keymap binding to its displayed shortcut object.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey import notes_keymap
    from src.hotkey.notes_hotkeys import HOTKEYS
    from tests.test_hotkey_catalog_audit import NAMED_KEYMAP_EXPECTATIONS

    for name, _key_name, display in NAMED_KEYMAP_EXPECTATIONS:
        matches = [item for item in HOTKEYS if item.keys == display]
        assert any((name, getattr(notes_keymap, name)) in item.bindings for item in matches), name
    print(None)


def test_rebinding_model_and_effort_keys_updates_f1_labels():
    """Render all affected contexts after changing their runtime keycodes.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
from src.hotkey.notes_help import help_pages
notes_keymap.MODEL_CYCLE_BACK_KEYCODE = ecodes.KEY_A
notes_keymap.MODEL_CYCLE_FWD_KEYCODE = ecodes.KEY_B
notes_keymap.REASONING_EFFORT_DOWN_KEYCODE = ecodes.KEY_C
notes_keymap.REASONING_EFFORT_UP_KEYCODE = ecodes.KEY_D
catalog = importlib.reload(notes_hotkeys)
sections = catalog.build_help_sections(catalog.HOTKEYS)
pages = help_pages(40, sections=sections)
text = "\n".join("\n".join(page) for page in pages)
for label in ("Alt+A / Alt+B", "Alt+A / Alt+B (inline edit)",
              "Alt+A / Alt+B (compose)", "Alt+C / Alt+D",
              "Alt+C / Alt+D (inline edit)", "Alt+C / Alt+D (compose)",
              "Alt+C / Alt+D (transfer)"):
    assert label in text, label
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_provider_and_clear_keys_updates_f1_labels():
    """Render provider and clear-model chords after changing their keycodes.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
from src.hotkey.notes_help import help_pages
notes_keymap.MODEL_PROVIDER_BACK_KEYCODE = ecodes.KEY_A
notes_keymap.MODEL_PROVIDER_FWD_KEYCODE = ecodes.KEY_B
notes_keymap.MODEL_CLEAR_KEYCODE = ecodes.KEY_C
catalog = importlib.reload(notes_hotkeys)
sections = catalog.build_help_sections(catalog.HOTKEYS)
pages = help_pages(40, sections=sections)
text = "\n".join("\n".join(page) for page in pages)
for label in ("Alt+A / Alt+B", "Alt+A / Alt+B (inline edit)",
              "Alt+A / Alt+B (compose)", "Alt+A / Alt+B (transfer)",
              "Alt+C", "Alt+C (compose)", "Alt+C (transfer)"):
    assert label in text, label
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_function_keys_updates_f1_labels():
    """Render function-key shortcuts after their runtime bindings change.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
from src.hotkey.notes_help import help_pages
names = ("CHRONOTYPE_KEYCODE", "BENCH_TOGGLE_KEYCODE", "BENCH_REVEAL_KEYCODE",
         "GOAL_REFINEMENT_KEYCODE", "ORIGINAL_RESTORE_KEYCODE", "LAST_EDITED_KEYCODE",
         "CHRONOTYPE_SORT_KEYCODE", "TASK_SPLIT_KEYCODE", "BACKLOG_REVIEW_KEYCODE")
for number, name in enumerate(names, 13):
    setattr(notes_keymap, name, getattr(ecodes, f"KEY_F{number}"))
catalog = importlib.reload(notes_hotkeys)
sections = catalog.build_help_sections(catalog.HOTKEYS)
entries = [entry for section in sections for entry in section.entries]
for label in ("F13", "F14", "F15", "F16", "F17", "F18", "F19", "F20", "Ctrl+F21", "F16/F20 (backlog)"):
    assert any(entry.keys == label for entry in entries), label
text = "\n".join("\n".join(page) for page in help_pages(40, sections=sections))
assert "Ctrl+F21" in text
assert "F16/F20 (backlog)" in text
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_named_shortcuts_updates_f1_labels():
    """Render contextual labels from the corresponding named keymap values.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
expected = {
    "TASK_SPLIT_REPROMPT_KEYCODE": "Z (split review)",
    "TODO_DONE_KEYCODE": "Z",
    "ACC_SESSION_BIND_KEYCODE": "Ctrl+Shift+Z",
    "CANNOT_ONE_AGENT_KEYCODE": "Ctrl+Z",
    "COMPOSE_PIN_KEYCODE": "Ctrl+Z (compose)",
    "PROMPT_COPY_KEYCODE": "Shift+Z",
    "DATE_PHRASE_PROMPT_KEYCODE": "Z (date popup)",
    "MERGE_PROJECT_KEYCODE": "P then Z",
    "RENAME_PROJECT_KEYCODE": "P then Z",
    "PROJECT_TRELLO_KEYCODE": "P then Z",
    "WORKSPACE_FILTER_KEYCODE": "Ctrl+Z",
    "WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE": "Ctrl+Shift+Z",
    "UNPUSHED_OVERVIEW_KEYCODE": "Ctrl+Shift+Z",
    "UNPUSHED_PUSH_KEYCODE": "Ctrl+Shift+Z",
    "WORKTREE_MERGE_KEYCODE": "Z",
    "CLONE_MENU_KEYCODE": "P then Z",
    "PROJECT_ACTIVITY_LOG_KEYCODE": "P then Z",
    "REVIEW_PUSH_KEYCODE": "  Z (side menu)",
    "FOCUSED_TRANSFER_KEYCODE": "Z (console)",
    "FOCUSED_PROMPT_COPY_KEYCODE": "Z (console)",
    "FOCUSED_PROMPT_HISTORY_KEYCODE": "Z (console)",
    "STOPPED_BATCH_TRANSFER_KEYCODE": "Z (console)",
    "PROMPT_HISTORY_MERGE_KEYCODE": "Z (history)",
}
for name in expected:
    setattr(notes_keymap, name, ecodes.KEY_Z)
catalog = importlib.reload(notes_hotkeys)
for name, label in expected.items():
    assert any(entry.keys == label and (name, ecodes.KEY_Z) in entry.bindings
               for entry in catalog.HOTKEYS), (name, label)
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_navigation_and_picker_keys_updates_f1_labels():
    """Generate the displayed keys for navigation, editors and CX pickers.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
expected = {
    "HELP_SEARCH_KEYCODE": "Ctrl+Z (in F1)",
    "BRAIN_DUMP_KEYCODE": "Alt+Z",
    "BRAIN_DUMP_GLOBAL_KEYCODE": "Alt+Shift+Z (global)",
    "NOTE_EDIT_KEYCODE": "Z",
    "ACC_COMPLETION_DISMISS_KEYCODE": "Z (completion alert)",
    "CODEX_INSTANCE_KEYCODE": "Z then 1…9 / 0",
    "PROJECT_CODEX_INSTANCE_KEYCODE": "P then Z",
    "RECURRING_TAB_KEYCODE": "Z",
    "TIMELINE_CYCLE_PAST_KEYCODE": "Z / Z",
    "TIMELINE_CYCLE_NEXT_KEYCODE": "Z / Z",
    "PROJECT_CYCLE_PREV_KEYCODE": "Ctrl+Alt+Z/Z",
    "PROJECT_CYCLE_NEXT_KEYCODE": "Ctrl+Alt+Z/Z",
}
for name in expected:
    setattr(notes_keymap, name, ecodes.KEY_Z)
catalog = importlib.reload(notes_hotkeys)
for name, label in expected.items():
    assert any(entry.keys == label and (name, ecodes.KEY_Z) in entry.bindings
               for entry in catalog.HOTKEYS), (name, label)
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_shared_shortcut_can_populate_notes_and_terminal_help():
    """Include one shared definition in both generated help catalogs.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_hotkeys import Hotkey, build_help_sections

    definitions = (Hotkey("EXAMPLE", "§ then Z", "run the shared action", terminal=True),)
    notes = build_help_sections(definitions)
    terminal = build_help_sections(definitions, terminal=True)
    assert notes[0].entries[0].keys == "§ then Z"
    assert terminal[0].entries[0].keys == "§ then Z"
    assert terminal[0].entries[0].action == "run the shared action"
    print(None)


def test_project_grid_is_built_from_shared_shortcut_definitions():
    """Generate both F1 and the compact project grid from one definition.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_hotkeys import Hotkey, build_help_sections, build_project_help
    from src.hotkey.notes_help import PROJECT_MENU_HELP_ENTRIES
    from src.hotkey.notes_hotkeys import HOTKEYS

    definitions = (Hotkey("PROJECT MENU", "P then Q", "perform example", project_entries=((0, "q", "example"),)),)
    assert build_help_sections(definitions)[0].entries[0].keys == "P then Q"
    assert build_project_help(definitions)[0].keys == "q"
    assert build_project_help(definitions)[0].action == "example"
    assert build_project_help(HOTKEYS) == PROJECT_MENU_HELP_ENTRIES
    print(None)


def test_rebinding_project_action_updates_both_help_surfaces():
    """Reflect the project clone key in F1 and the compact menu grid.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap.CLONE_MENU_KEYCODE = ecodes.KEY_Z
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
assert any(entry.keys == "P then Z" and "clone" in entry.action.lower()
           for section in help_module.HELP_SECTIONS for entry in section.entries)
assert any(entry.keys == "z" and "clone" in entry.action.lower()
           for entry in help_module.PROJECT_MENU_HELP_ENTRIES)
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_terminal_shortcuts_updates_both_catalogs():
    """Regenerate both F1 surfaces after the shared bindings are changed.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap.FOCUSED_TRANSFER_KEYCODE = ecodes.KEY_A
notes_keymap.FOCUSED_PROMPT_COPY_KEYCODE = ecodes.KEY_B
notes_keymap.FOCUSED_PROMPT_HISTORY_KEYCODE = ecodes.KEY_C
notes_keymap.STOPPED_BATCH_TRANSFER_KEYCODE = ecodes.KEY_D
notes_keymap.PROMPT_HISTORY_MERGE_KEYCODE = ecodes.KEY_E
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
for sections in (help_module.HELP_SECTIONS, help_module.TERMINAL_HELP_SECTIONS):
    keys = {entry.keys for section in sections for entry in section.entries}
    assert {"A (console)", "B (console)", "C (console)", "D (console)", "E (history)"} <= keys
    copy_entry = next(entry for section in sections for entry in section.entries if entry.keys == "B (console)")
    assert "A handoff" in copy_entry.action
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_date_editor_key_updates_all_help_surfaces():
    """Use the date keymap binding in F1 and every inline help panel.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap.DATE_EDITOR_POPUP_KEYCODE = ecodes.KEY_F13
notes_keymap.INLINE_EDIT_HELP_KEYCODE = ecodes.KEY_F13
notes_keymap.EVENT_EDIT_HELP_KEYCODE = ecodes.KEY_F13
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
entries = [entry for section in help_module.HELP_SECTIONS for entry in section.entries]
assert any(entry.keys == "F13" and "date editor" in entry.action for entry in entries)
assert any(entry.keys == "Enter / Esc / F13 (date popup)" for entry in entries)
for mode in ("event", "deadline", "notify_before", "schedule"):
    lines = help_module.render_inline_edit_help_lines(mode)
    assert any("F13 hide" in line for line in lines), mode
    assert any("F13" in line and "hide inline help" in line for line in lines), mode
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_cx_slot_table_updates_help_and_project_grid():
    """Show the actual CX picker and quick-assign keys in both help surfaces.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
slots = {ecodes.KEY_A: 1, ecodes.KEY_B: None}
notes_keymap.CODEX_INSTANCE_OVERRIDE_DIGITS = slots
notes_keymap.CODEX_INSTANCE_QUICK_DIGITS = slots
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
entries = [entry for section in help_module.HELP_SECTIONS for entry in section.entries]
assert any(entry.keys == "¨ then A / B" for entry in entries)
assert any(entry.keys == "Ctrl+Shift+A / B" for entry in entries)
assert any(entry.keys == "ctrl+shift+A / B" for entry in help_module.PROJECT_MENU_HELP_ENTRIES)
for entry in entries:
    if entry.keys in ("¨ then A / B", "Ctrl+Shift+A / B"):
        assert "A: CX1" in entry.action and "B: clear" in entry.action
grid = next(entry for entry in help_module.PROJECT_MENU_HELP_ENTRIES if entry.keys == "ctrl+shift+A / B")
assert "A: CX1" in grid.action and "B: clear" in grid.action
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_cx_slot_meanings_distinguish_reassigned_digits():
    """Describe changed account assignments even when the key labels match.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from evdev import ecodes
    from src.hotkey.notes_hotkeys import cx_slot_meanings
    from src.hotkey.notes_keymap import CODEX_INSTANCE_OVERRIDE_DIGITS

    assert cx_slot_meanings(CODEX_INSTANCE_OVERRIDE_DIGITS) == ""
    assert cx_slot_meanings({ecodes.KEY_1: 2, ecodes.KEY_0: None}) == "; 1: CX2; 0: clear"
    assert cx_slot_meanings({}) == "; no slots configured"
    print(None)


def test_inline_edit_panels_are_generated_from_catalog_definitions():
    """Render a newly defined shortcut in F1 and its inline panel.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from src.hotkey import notes_hotkeys
notes_hotkeys.HOTKEYS += (notes_hotkeys.Hotkey("TIME & SCHEDULING", "Q (inline example)", "example action", inline_entries=(("deadline", 99, "Q", None),)),)
from src.hotkey import notes_help
importlib.reload(notes_help)
assert any(entry.keys == "Q (inline example)" for section in notes_hotkeys.build_help_sections(notes_hotkeys.HOTKEYS) for entry in section.entries)
assert any("Q" in line and "example action" in line for line in notes_help.render_inline_edit_help_lines("deadline"))
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_priority_table_updates_all_f1_contexts():
    """Render the keymap's priority keys and meanings in every affected context.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap.PRIORITY_KEYS = {ecodes.KEY_A: "low", ecodes.KEY_B: "high", ecodes.KEY_C: "medium"}
catalog = importlib.reload(notes_hotkeys)
entries = {entry.keys: entry.action for section in catalog.build_help_sections(catalog.HOTKEYS) for entry in section.entries}
assert entries["A / B / C"] == "low / high / medium priority"
assert entries["Ctrl+A / B / C (list)"] == "low / high / medium priority"
assert "priority" in entries["Ctrl+A / B / C (inline edit)"]
assert entries["Ctrl+A / B / C (compose)"] == "toggle low / high / medium priority"
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_project_tile_table_updates_both_help_surfaces():
    """Show tile keys and their mapped edges in F1 and the project grid.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap._TILE_MODE_KEYS = {ecodes.KEY_A: "left", ecodes.KEY_B: "right", ecodes.KEY_C: "top", ecodes.KEY_D: "bottom"}
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
entry = next(entry for section in help_module.HELP_SECTIONS for entry in section.entries if entry.keys == "P then Ctrl+Alt+A / B / C / D")
assert "A: left" in entry.action and "B: right" in entry.action
assert "C: top" in entry.action and "D: bottom" in entry.action
grid = next(entry for entry in help_module.PROJECT_MENU_HELP_ENTRIES if entry.keys == "ctrl+alt+a/b/c/d")
assert "A: left" in grid.action and "B: right" in grid.action
assert "C: top" in grid.action and "D: bottom" in grid.action
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_notes_help_key_updates_its_catalog_and_footer():
    """Render the configured Notes help key in its entry and close controls.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap.HELP_KEYCODE = ecodes.KEY_F13
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
assert any(entry.keys == "F13" and "hotkey help" in entry.action for section in help_module.HELP_SECTIONS for entry in section.entries)
assert "F13/Esc close" in help_module.render_help_page(0, 40)
assert "F13 close" in help_module.render_help_page(0, 40, search_active=True)
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_daily_keypad_updates_f1_slot_meanings():
    """Show the actual keypad bindings and their daily-task slots in F1.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap._DAILY_NUMPAD_SLOTS = {ecodes.KEY_KP8: 0, ecodes.KEY_KP9: 1}
catalog = importlib.reload(notes_hotkeys)
entry = next(entry for section in catalog.build_help_sections(catalog.HOTKEYS) for entry in section.entries if entry.keys == "KP8 / KP9 (daily box)")
assert "KP8: 1" in entry.action and "KP9: 2" in entry.action
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_catalog_has_one_entry_per_category_and_key_description():
    """Keep one canonical entry for each displayed shortcut in a category.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_hotkeys import HOTKEYS

    seen = set()
    for hotkey in HOTKEYS:
        identity = (hotkey.category, hotkey.keys)
        assert identity not in seen, identity
        seen.add(identity)
    print(None)


def test_rebinding_project_monitor_table_updates_both_help_surfaces():
    """Show configured monitor keys and numbers in F1 and the project grid.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap._MONITOR_DIGIT_SLOTS = {ecodes.KEY_7: 1, ecodes.KEY_8: 2}
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
entry = next(entry for section in help_module.HELP_SECTIONS for entry in section.entries if entry.keys == "P then Ctrl+Alt+7 / 8")
assert "7: 1" in entry.action and "8: 2" in entry.action
grid = next(entry for entry in help_module.PROJECT_MENU_HELP_ENTRIES if entry.keys == "ctrl+alt+7/8")
assert "7: 1" in grid.action and "8: 2" in grid.action
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_help_and_search_updates_context_and_footer():
    """Keep Notes help context labels and search hint aligned with keymap.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap.HELP_KEYCODE = ecodes.KEY_F13
notes_keymap.HELP_SEARCH_KEYCODE = ecodes.KEY_G
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
entries = {entry.keys for section in help_module.HELP_SECTIONS for entry in section.entries}
assert "Ctrl+G (in F13)" in entries
assert "← / → (F13)" in entries
assert "Enter / Esc (F13 search)" in entries
assert "Q / Backspace (F13)" in entries
assert "Ctrl+G search" in help_module.render_help_page(0, 40)
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_project_slot_table_updates_notes_and_project_help():
    """Render project slot keys and assignments across all affected menus.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap._PROJECT_DIGIT_SLOTS = {ecodes.KEY_7: 1, ecodes.KEY_8: 0}
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
entries = {entry.keys: entry.action for section in help_module.HELP_SECTIONS for entry in section.entries}
for label in ("Ctrl+7 / 8 (inline edit)", "Right Ctrl+7 / 8 (inline edit)",
              "Ctrl+Super+7 / 8 (inline edit)", "Ctrl+Super+7 / 8 (compose)",
              "Ctrl+7 / 8 (compose)", "Right Ctrl+7 / 8 (compose)",
              "7 / 8 (agent picker)", "7 / 8 (preset picker)", "Ctrl+Super+7 / 8",
              "7 / 8", "Ctrl+7 / 8 (list)", "Right Ctrl+7 / 8",
              "Right Ctrl+7 / 8 (Alt+W)", "  7 / 8 / r", "P then 7 / 8",
              "P then Ctrl+Shift+Alt+7 / 8", "7 / 8 (filter)"):
    assert "7: 2" in entries[label] and "8: 1" in entries[label], label
grid = next(entry for entry in help_module.PROJECT_MENU_HELP_ENTRIES if entry.keys == "7/8")
assert "7: 2" in grid.action and "8: 1" in grid.action
grid = next(entry for entry in help_module.PROJECT_MENU_HELP_ENTRIES if entry.keys == "ctrl+shift+alt+7/8")
assert "7: 2" in grid.action and "8: 1" in grid.action
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_tag_slot_table_updates_all_tag_help_contexts():
    """Render tag slot keys and assignments in each affected F1 context.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap._ALT_DIGIT_SLOTS = {ecodes.KEY_7: 1, ecodes.KEY_8: 0}
catalog = importlib.reload(notes_hotkeys)
entries = {entry.keys: entry.action for section in catalog.build_help_sections(catalog.HOTKEYS) for entry in section.entries}
for label in ("Alt+7 / 8 (inline edit)", "Alt+7 / 8 (compose)", "Alt+7 / 8", "7 / 8 (tag menu)"):
    assert "7: 2" in entries[label] and "8: 1" in entries[label], label
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_focused_window_actions_updates_both_help_catalogs():
    """Reflect focused-window archive and delete bindings in both catalogs.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap.WINDOW_NOTE_ACTION_KEYCODES = {ecodes.KEY_A: "archive", ecodes.KEY_B: "delete", ecodes.KEY_HOME: "todo"}
catalog = importlib.reload(notes_hotkeys)
notes = {section.title: {entry.keys: entry.action for entry in section.entries} for section in catalog.build_help_sections(catalog.HOTKEYS)}
terminal = {entry.keys: entry.action for section in catalog.build_help_sections(catalog.HOTKEYS, terminal=True) for entry in section.entries}
assert "archive" in notes["§ PREFIX COMBOS"]["A (console)"]
assert "delete" in notes["§ PREFIX COMBOS"]["B (console)"]
assert "archive" in notes["AGENTS & MODELS"]["A (console)"]
assert "delete" in notes["AGENTS & MODELS"]["B (console)"]
assert "archive" in terminal["A (console)"]
assert "delete" in terminal["B (console)"]
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_focused_todo_preserves_home_browse_help():
    """Separate focused-task and Notes entry keys when their bindings differ.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap.WINDOW_NOTE_ACTION_KEYCODES = {ecodes.KEY_BACKSPACE: "archive", ecodes.KEY_DELETE: "delete", ecodes.KEY_F13: "todo"}
notes_keymap.SECTION_WINDOW_NOTE_ACTION_KEYCODES = frozenset({ecodes.KEY_F13})
catalog = importlib.reload(notes_hotkeys)
notes = {section.title: {entry.keys: entry.action for entry in section.entries} for section in catalog.build_help_sections(catalog.HOTKEYS)}
terminal = {entry.keys: entry.action for section in catalog.build_help_sections(catalog.HOTKEYS, terminal=True) for entry in section.entries}
assert "todo" not in notes["OPENING & CLOSING"]["§ then Home"]
assert "todo" not in notes["§ PREFIX COMBOS"]["§ then Home"]
assert "todo" in notes["§ PREFIX COMBOS"]["§ then F13"]
assert "todo" in notes["AGENTS & MODELS"]["§ then F13 (agent window)"]
assert "todo" in terminal["§ then F13"]
assert "§ then Home" not in terminal
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebinding_notes_entry_table_updates_f1_and_focused_overlap():
    """Show actual Notes entry keys and their focused-task overlap in help.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap._VIEW_TRIGGERS = {ecodes.KEY_F14: (True, False), ecodes.KEY_F15: (False, False), ecodes.KEY_F16: (True, True)}
notes_keymap.WINDOW_NOTE_ACTION_KEYCODES = {ecodes.KEY_BACKSPACE: "archive", ecodes.KEY_DELETE: "delete", ecodes.KEY_F16: "todo"}
notes_keymap.SECTION_WINDOW_NOTE_ACTION_KEYCODES = frozenset({ecodes.KEY_F16})
catalog = importlib.reload(notes_hotkeys)
notes = {section.title: {entry.keys: entry.action for entry in section.entries} for section in catalog.build_help_sections(catalog.HOTKEYS)}
terminal = {entry.keys: entry.action for section in catalog.build_help_sections(catalog.HOTKEYS, terminal=True) for entry in section.entries}
assert "newest" in notes["OPENING & CLOSING"]["§ then F14"]
assert "oldest" in notes["OPENING & CLOSING"]["§ then F15"]
assert "paginated" in notes["OPENING & CLOSING"]["§ then F16"]
assert "todo" in notes["§ PREFIX COMBOS"]["§ then F16"]
assert "todo" in terminal["§ then F16"]
assert "§ then Home" not in notes["OPENING & CLOSING"]
assert "§ then Home" not in notes["§ PREFIX COMBOS"]
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_transfer_compact_has_its_own_searchable_hotkey():
    """Expose the transfer compact toggle as an individual searchable shortcut.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey import notes_keymap
    from src.hotkey.notes_help import filter_help_sections
    from src.hotkey.notes_hotkeys import HOTKEYS

    matches = [item for item in HOTKEYS if item.keys == "Tab (transfer)"]
    assert len(matches) == 1
    assert ("TRANSFER_COMPACT_TOGGLE_KEYCODE", notes_keymap.TRANSFER_COMPACT_TOGGLE_KEYCODE) in matches[0].bindings
    assert "in-progress" in matches[0].action
    assert any(entry.keys == "Tab (transfer)" for section in filter_help_sections("tab transfer compact") for entry in section.entries)
    print(None)


def test_rebound_transfer_compact_updates_all_catalog_labels():
    """Regenerate transfer compact labels when its keymap binding changes.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap.TRANSFER_COMPACT_TOGGLE_KEYCODE = ecodes.KEY_F13
catalog = importlib.reload(notes_hotkeys)
items = [item for item in catalog.HOTKEYS if ("TRANSFER_COMPACT_TOGGLE_KEYCODE", ecodes.KEY_F13) in item.bindings]
assert len(items) == 1
assert items[0].keys == "F13 (transfer)"
transfer_descriptions = [item.action for item in catalog.HOTKEYS if item.keys == "Shift+Enter" and "compact" in item.action]
assert len(transfer_descriptions) == 2
assert all("F13" in description and "Tab" not in description for description in transfer_descriptions)
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebound_transfer_opener_updates_catalog_labels():
    """Regenerate both transfer opener entries from the configured key.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap.TRANSFER_CONTINUE_KEYCODE = ecodes.KEY_F13
catalog = importlib.reload(notes_hotkeys)
entries = [item for item in catalog.HOTKEYS if ("TRANSFER_CONTINUE_KEYCODE", ecodes.KEY_F13) in item.bindings]
assert len(entries) == 2
assert all(item.keys == "Shift+F13" for item in entries)
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebound_cx_section_keys_update_both_catalogs():
    """List the configured CX section keys in Notes and terminal help.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys, notes_help
notes_keymap.FOCUSED_CODEX_INSTANCE_KEYCODE = ecodes.KEY_F13
importlib.reload(notes_hotkeys)
help_module = importlib.reload(notes_help)
for sections in (help_module.HELP_SECTIONS, help_module.TERMINAL_HELP_SECTIONS):
    entries = [entry for section in sections for entry in section.entries if "Codex account picker" in entry.action]
    assert any(entry.keys == "F13 (console)" for entry in entries)
    assert all(entry.keys != "F9 (console)" for entry in entries)
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_rebound_one_agent_key_updates_project_help():
    """Describe the configured project one-agent key in F1 and its menu.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap.CANNOT_ONE_AGENT_KEYCODE = ecodes.KEY_F13
catalog = importlib.reload(notes_hotkeys)
item = next(item for item in catalog.HOTKEYS if "project default: every tagged note" in item.action)
assert item.keys == "Ctrl+F13 (in P)"
assert item.project_entries[0][1] == "ctrl+f13"
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)


def test_project_cycle_help_uses_configured_workspace_filter_key():
    """Describe the configured workspace filter in project-cycle help.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    import subprocess
    import sys

    program = r'''
import importlib
from evdev import ecodes
from src.hotkey import notes_keymap, notes_hotkeys
notes_keymap.WORKSPACE_FILTER_KEYCODE = ecodes.KEY_F13
catalog = importlib.reload(notes_hotkeys)
entry = next(item for item in catalog.HOTKEYS if "cycle project;" in item.action)
assert "Ctrl+F13 limits to workspace" in entry.action
assert "Ctrl+W" not in entry.action
'''
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    print(None)
