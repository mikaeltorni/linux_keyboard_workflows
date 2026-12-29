"""Authoritative categorized Notes hotkey descriptions for the F1 sheet.

Add a Hotkey to HOTKEYS; its category, pressed keys, and description become
a help entry automatically. Preserve category order when adding entries.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple

from evdev import ecodes

from . import notes_keymap


class HelpEntry(NamedTuple):
    """One documented hotkey.

    Attributes:
        keys: The key or chord as the user presses it, e.g. ``"Ctrl+Shift+E"``.
        action: Short description of what the key does.
    """

    keys: str
    action: str


class HelpSection(NamedTuple):
    """A named category of hotkeys.

    Attributes:
        title: Upper-case category name, e.g. ``"NOTE EDITING"``.
        entries: The hotkeys documented under that category.
    """

    title: str
    entries: tuple[HelpEntry, ...]


class Hotkey(NamedTuple):
    """One user-facing shortcut and its category.

    Attributes:
        category: F1 section title.
        keys: Key or chord as the user presses it.
        action: Concise behavior description.
        bindings: Named keymap constants and their evdev codes, where applicable.
        terminal: Whether the shortcut also appears in terminal help.
        terminal_action: Optional wording specific to terminal help.
        project_entries: Ordered compact project-menu labels and descriptions.
        inline_entries: Ordered mode, keys and descriptions for inline editor panels.
    """

    category: str
    keys: str
    action: str
    bindings: tuple[tuple[str, int], ...] = ()
    terminal: bool = False
    terminal_action: str | None = None
    project_entries: tuple[tuple[int, str, str], ...] = ()
    inline_entries: tuple[tuple[str, int, str, str | None], ...] = ()


def key_label(code: int) -> str:
    """Describe a keycode using the Nordic keyboard's unshifted key label.

    Parameters: code - evdev keycode used by the runtime binding.
    Returns: the printable key label or its evdev name when no label is known.
    """
    print(f"code={code}")
    name = ecodes.KEY.get(code, f"KEY_{code}")
    if isinstance(name, list):
        name = name[0]
    suffix = name.removeprefix("KEY_")
    result = {"BACKSPACE": "Backspace", "COMMA": ",", "DOT": ".", "LEFTBRACE": "å", "RIGHTBRACE": "¨", "APOSTROPHE": "Ä", "ESC": "Esc", "LEFT": "←", "RIGHT": "→", "UP": "↑", "DOWN": "↓", "ENTER": "Enter", "TAB": "Tab"}.get(suffix, suffix)
    print(result)
    return result


def cx_slot_labels(slots: Mapping[int, int | None], compact: bool = False) -> str:
    """Describe the available CX slot keys in their configured order.

    Parameters: slots - keycodes mapped to account IDs or clear; compact - use the menu's shorter range notation.
    Returns: a key range or the configured keys separated by slashes.
    """
    print(f"slots={slots}, compact={compact}")
    labels = tuple(key_label(code) for code in slots)
    if labels == tuple("1234567890"):
        result = "1-9 / 0" if compact else "1…9 / 0"
    else:
        result = " / ".join(labels)
    print(result)
    return result


def cx_slot_meanings(slots: Mapping[int, int | None]) -> str:
    """Describe nonstandard CX slot assignments alongside their key labels.

    Parameters: slots - keycodes mapped to account IDs or clear.
    Returns: an explanatory suffix, or an empty string for the standard mapping.
    """
    print(f"slots={slots}")
    standard = {getattr(ecodes, f"KEY_{number}"): number or None for number in (*range(1, 10), 0)}
    if slots == standard:
        result = ""
    else:
        meanings = [f"{key_label(code)}: {'clear' if account is None else f'CX{account}'}" for code, account in slots.items()]
        result = "; " + "; ".join(meanings) if meanings else "; no slots configured"
    print(result)
    return result


_WINDOW_TODO_CODES = tuple(code for code, action in notes_keymap.WINDOW_NOTE_ACTION_KEYCODES.items() if action == "todo")
_VIEW_ENTRY_ITEMS = tuple(notes_keymap._VIEW_TRIGGERS.items())
_VIEW_COMBINE_ARROWS = (
    notes_keymap._VIEW_TRIGGERS.get(ecodes.KEY_UP) == (False, False)
    and notes_keymap._VIEW_TRIGGERS.get(ecodes.KEY_DOWN) == (True, False)
    and ecodes.KEY_UP not in _WINDOW_TODO_CODES
    and ecodes.KEY_DOWN not in _WINDOW_TODO_CODES
)
_WINDOW_ARCHIVE_KEYS = " / ".join(key_label(code) for code, action in notes_keymap.WINDOW_NOTE_ACTION_KEYCODES.items() if action == "archive") or "unbound"
_WINDOW_DELETE_KEYS = " / ".join(key_label(code).replace("DELETE", "Delete") for code, action in notes_keymap.WINDOW_NOTE_ACTION_KEYCODES.items() if action == "delete") or "unbound"


def _window_action_key_label(code: int) -> str:
    """Label a window-note action key, prefixing '§ then ' only for §-scoped keys.

    Parameters: code - evdev keycode of the window-note action.
    Returns: the '§ then X' label for §-scoped keys, otherwise the bare label.
    """
    print(f"code={code}")
    label = "Home" if code == ecodes.KEY_HOME else key_label(code)
    result = f"§ then {label}" if code in notes_keymap.SECTION_WINDOW_NOTE_ACTION_KEYCODES else label
    print(result)
    return result
_STANDARD_PROJECT_SLOT_KEYS = {getattr(ecodes, f"KEY_{digit}"): index for index, digit in enumerate("1234567890")}
_PROJECT_SLOT_STANDARD = notes_keymap._PROJECT_DIGIT_SLOTS == _STANDARD_PROJECT_SLOT_KEYS
_PROJECT_SLOT_KEYS = "1…9 / 0" if _PROJECT_SLOT_STANDARD else " / ".join(key_label(code) for code in notes_keymap._PROJECT_DIGIT_SLOTS)
_PROJECT_SLOT_BROWSE_KEYS = "1…9, 0" if _PROJECT_SLOT_STANDARD else _PROJECT_SLOT_KEYS
_PROJECT_SLOT_SHORT_KEYS = "1…0" if _PROJECT_SLOT_STANDARD else _PROJECT_SLOT_KEYS
_PROJECT_SLOT_GRID_KEYS = "1-9,0" if _PROJECT_SLOT_STANDARD else "/".join(key_label(code).lower() for code in notes_keymap._PROJECT_DIGIT_SLOTS)
_PROJECT_SLOT_MEANINGS = "" if _PROJECT_SLOT_STANDARD else "; base slots " + "; ".join(
    f"{key_label(code)}: {slot + 1}" for code, slot in notes_keymap._PROJECT_DIGIT_SLOTS.items()
)
_TAG_SLOT_STANDARD = notes_keymap._ALT_DIGIT_SLOTS == _STANDARD_PROJECT_SLOT_KEYS
_TAG_SLOT_KEYS = "1…9 / 0" if _TAG_SLOT_STANDARD else " / ".join(key_label(code) for code in notes_keymap._ALT_DIGIT_SLOTS)
_TAG_SLOT_SHORT_KEYS = "1…0" if _TAG_SLOT_STANDARD else _TAG_SLOT_KEYS
_TAG_SLOT_MEANINGS = "" if _TAG_SLOT_STANDARD else "; base slots " + "; ".join(
    f"{key_label(code)}: {slot + 1}" for code, slot in notes_keymap._ALT_DIGIT_SLOTS.items()
)
_STANDARD_DAILY_KEYS = {getattr(ecodes, f"KEY_KP{digit}"): index for index, digit in enumerate("1234567890")}
_DAILY_KEYS_STANDARD = notes_keymap._DAILY_NUMPAD_SLOTS == _STANDARD_DAILY_KEYS
_DAILY_KEY_LABELS = "Numpad 1…9 / 0" if _DAILY_KEYS_STANDARD else " / ".join(key_label(code) for code in notes_keymap._DAILY_NUMPAD_SLOTS)
_DAILY_KEY_MEANINGS = "" if _DAILY_KEYS_STANDARD else "; " + "; ".join(
    f"{key_label(code)}: {slot + 1}" for code, slot in notes_keymap._DAILY_NUMPAD_SLOTS.items()
)
_STANDARD_MONITOR_KEYS = {getattr(ecodes, f"KEY_{number}"): number for number in range(1, 7)}
_MONITOR_KEYS_STANDARD = notes_keymap._MONITOR_DIGIT_SLOTS == _STANDARD_MONITOR_KEYS
_MONITOR_LABELS = "1…6" if _MONITOR_KEYS_STANDARD else " / ".join(key_label(code) for code in notes_keymap._MONITOR_DIGIT_SLOTS)
_MONITOR_GRID_LABELS = "1-6" if _MONITOR_KEYS_STANDARD else "/".join(key_label(code).lower() for code in notes_keymap._MONITOR_DIGIT_SLOTS)
_MONITOR_MEANINGS = "" if _MONITOR_KEYS_STANDARD else "; " + "; ".join(
    f"{key_label(code)}: {monitor}" for code, monitor in notes_keymap._MONITOR_DIGIT_SLOTS.items()
)
_TILE_LABELS = " / ".join(key_label(code) for code in notes_keymap._TILE_MODE_KEYS)
_TILE_GRID_LABELS = "/".join(key_label(code).lower() for code in notes_keymap._TILE_MODE_KEYS)
_STANDARD_TILE_KEYS = {ecodes.KEY_R: "right", ecodes.KEY_L: "left", ecodes.KEY_T: "top", ecodes.KEY_B: "bottom"}
_TILE_MEANINGS = "" if notes_keymap._TILE_MODE_KEYS == _STANDARD_TILE_KEYS else "; " + "; ".join(
    f"{key_label(code)}: {edge}" for code, edge in notes_keymap._TILE_MODE_KEYS.items()
)
_PRIORITY_LABELS = " / ".join(key_label(code) for code in notes_keymap.PRIORITY_KEYS)
_PRIORITY_MEANINGS = " / ".join(notes_keymap.PRIORITY_KEYS.values())
_MODEL_BACK = key_label(notes_keymap.MODEL_CYCLE_BACK_KEYCODE)
_MODEL_FORWARD = key_label(notes_keymap.MODEL_CYCLE_FWD_KEYCODE)
_EFFORT_DOWN = key_label(notes_keymap.REASONING_EFFORT_DOWN_KEYCODE)
_EFFORT_UP = key_label(notes_keymap.REASONING_EFFORT_UP_KEYCODE)
_PROVIDER_BACK = key_label(notes_keymap.MODEL_PROVIDER_BACK_KEYCODE)
_PROVIDER_FORWARD = key_label(notes_keymap.MODEL_PROVIDER_FWD_KEYCODE)
_MODEL_CLEAR = key_label(notes_keymap.MODEL_CLEAR_KEYCODE)
HELP_KEY_LABEL = key_label(notes_keymap.HELP_KEYCODE)
HELP_SEARCH_KEY_LABEL = key_label(notes_keymap.HELP_SEARCH_KEYCODE)
TRANSFER_COMPACT_KEY_LABEL = key_label(notes_keymap.TRANSFER_COMPACT_TOGGLE_KEYCODE)
TRANSFER_CONTINUE_KEY_LABEL = key_label(notes_keymap.TRANSFER_CONTINUE_KEYCODE)
DATE_POPUP_KEY_LABEL = key_label(notes_keymap.DATE_EDITOR_POPUP_KEYCODE)
INLINE_HELP_KEY_LABEL = key_label(notes_keymap.INLINE_EDIT_HELP_KEYCODE)
_MODEL_KEYS = f"Alt+{_MODEL_BACK} / Alt+{_MODEL_FORWARD}"
_EFFORT_KEYS = f"Alt+{_EFFORT_DOWN} / Alt+{_EFFORT_UP}"
_PROVIDER_KEYS = f"Alt+{_PROVIDER_BACK} / Alt+{_PROVIDER_FORWARD}"
_CLEAR_KEY = f"Alt+{_MODEL_CLEAR}"
CX_SECTION_KEY_LABELS = key_label(notes_keymap.FOCUSED_CODEX_INSTANCE_KEYCODE)
CX_OVERRIDE_KEY_LABELS = cx_slot_labels(notes_keymap.CODEX_INSTANCE_OVERRIDE_DIGITS)
CX_QUICK_KEY_LABELS = cx_slot_labels(notes_keymap.CODEX_INSTANCE_QUICK_DIGITS)
CX_QUICK_GRID_LABELS = cx_slot_labels(notes_keymap.CODEX_INSTANCE_QUICK_DIGITS, compact=True)
CX_OVERRIDE_MEANINGS = cx_slot_meanings(notes_keymap.CODEX_INSTANCE_OVERRIDE_DIGITS)
CX_QUICK_MEANINGS = cx_slot_meanings(notes_keymap.CODEX_INSTANCE_QUICK_DIGITS)


HOTKEYS: tuple[Hotkey, ...] = (
    # OPENING & CLOSING
    Hotkey('OPENING & CLOSING', 'Super', 'hold for desktop shortcuts such as Shift+Super+S'),
    Hotkey('OPENING & CLOSING', 'Super+§', 'desktop unread agent cycle; bypass § capture'),
    *(Hotkey('OPENING & CLOSING', f"§ then {'Home' if code == ecodes.KEY_HOME else key_label(code)}", ('open the list paginated, 10 at a time' + (' (oldest first)' if not newest else '') if paginated else f"open the notes list from the {'newest' if newest else 'oldest'} note") + (' (agent window: to todo)' if code in _WINDOW_TODO_CODES else '')) for code, (newest, paginated) in _VIEW_ENTRY_ITEMS),
    Hotkey('OPENING & CLOSING', '§ then ←', 'quick-add: type a note straight into the list'),
    Hotkey('OPENING & CLOSING', HELP_KEY_LABEL, 'show / hide this hotkey help', bindings=(('HELP_KEYCODE', notes_keymap.HELP_KEYCODE),)),
    Hotkey('OPENING & CLOSING', f'Ctrl+{HELP_SEARCH_KEY_LABEL} (in {HELP_KEY_LABEL})', 'search this hotkey sheet by key or word', bindings=(('HELP_SEARCH_KEYCODE', notes_keymap.HELP_SEARCH_KEYCODE),)),
    Hotkey('OPENING & CLOSING', f'← / → ({HELP_KEY_LABEL})', 'page through the help sheet'),
    Hotkey('OPENING & CLOSING', f'Enter / Esc ({HELP_KEY_LABEL} search)', 'keep / clear the help filter'),
    Hotkey('OPENING & CLOSING', f'Q / Backspace ({HELP_KEY_LABEL})', 'outside search: clear the filter or close help'),
    Hotkey('OPENING & CLOSING', 'Esc', 'close the notes list'),
    Hotkey('OPENING & CLOSING', 'Ctrl+Esc', 'park session; date popup / phrase / ACC picker close locally'),
    Hotkey('OPENING & CLOSING', 'Ctrl+← (list)', 'quick-add a note straight to In Progress'),
    Hotkey('OPENING & CLOSING', f'Alt+{key_label(notes_keymap.BRAIN_DUMP_KEYCODE)}', 'open the multiline brain-dump capture', bindings=(('BRAIN_DUMP_KEYCODE', notes_keymap.BRAIN_DUMP_KEYCODE),)),
    Hotkey('OPENING & CLOSING', f'Alt+Shift+{key_label(notes_keymap.BRAIN_DUMP_GLOBAL_KEYCODE)} (global)', 'open brain dump from the desktop', bindings=(('BRAIN_DUMP_GLOBAL_KEYCODE', notes_keymap.BRAIN_DUMP_GLOBAL_KEYCODE),)),
    # § PREFIX COMBOS
    Hotkey('§ PREFIX COMBOS', '§ then F1', 'open the terminal shortcut catalog', terminal=True, terminal_action='show / hide these terminal hotkeys'),
    Hotkey('§ PREFIX COMBOS', '← / → (terminal F1)', 'page through terminal help', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Backspace (terminal F1)', 'close terminal help', terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{key_label(notes_keymap.CODE_QUESTION_KEYCODE)} (console or review)', 'ask where code lives', bindings=(('CODE_QUESTION_KEYCODE', notes_keymap.CODE_QUESTION_KEYCODE),), terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Right Alt+Enter (code result)', 'open the matched line in Grok Build or Cursor', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Right Alt+Esc (code search)', 'cancel search or dismiss result anywhere', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Enter / Esc / Backspace (code question)', 'ask OpenRouter, cancel or erase', terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{key_label(notes_keymap.FOCUSED_REVIEW_KEYCODE)} (console)', 'review or end the focused agent session', bindings=(('FOCUSED_REVIEW_KEYCODE', notes_keymap.FOCUSED_REVIEW_KEYCODE),), terminal=True),
    Hotkey('§ PREFIX COMBOS', '§ then →', 'review all active agent sessions', terminal=True),
    Hotkey('§ PREFIX COMBOS', '§ then Ctrl+→', 'force review, including vibe sessions', terminal=True),
    Hotkey('§ PREFIX COMBOS', '§ then ←', 'compose a new note'),
    Hotkey('§ PREFIX COMBOS', '§ then Ctrl+←', 'quick-add straight to In Progress'),
    *((Hotkey('§ PREFIX COMBOS', '§ then ↑ / ↓', 'open notes from oldest / newest'),) if _VIEW_COMBINE_ARROWS else ()),
    *(Hotkey('§ PREFIX COMBOS', f"§ then {'Home' if code == ecodes.KEY_HOME else key_label(code)}", (('open paginated notes' + (' from oldest' if not newest else '')) if paginated else f"open notes from {'newest' if newest else 'oldest'}") + (' (focused task: send back to todo)' if code in _WINDOW_TODO_CODES else ''), terminal=code in _WINDOW_TODO_CODES, terminal_action="send the focused terminal's linked task back to todo") for code, (newest, paginated) in _VIEW_ENTRY_ITEMS if not (_VIEW_COMBINE_ARROWS and code in (ecodes.KEY_UP, ecodes.KEY_DOWN))),
    *(Hotkey('§ PREFIX COMBOS', _window_action_key_label(code), 'send the focused task back to todo', terminal=True) for code in _WINDOW_TODO_CODES if code not in notes_keymap._VIEW_TRIGGERS),
    Hotkey('§ PREFIX COMBOS', f'{key_label(notes_keymap.BIND_DIRECTORY_KEYCODE)} (console)', 'bind the focused terminal directory to a phrase', bindings=(('BIND_DIRECTORY_KEYCODE', notes_keymap.BIND_DIRECTORY_KEYCODE),), terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{key_label(notes_keymap.FOCUSED_PROMPT_COPY_KEYCODE)} (console)', f"copy the {key_label(notes_keymap.FOCUSED_TRANSFER_KEYCODE)} handoff prompt; Enter confirms", bindings=(('FOCUSED_PROMPT_COPY_KEYCODE', notes_keymap.FOCUSED_PROMPT_COPY_KEYCODE),), terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Enter / Esc (focused prompt copy)', 'confirm / cancel copying the focused prompt', terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{key_label(notes_keymap.FOCUSED_TRANSFER_KEYCODE)} (console)', 'transfer the focused agent window', bindings=(('FOCUSED_TRANSFER_KEYCODE', notes_keymap.FOCUSED_TRANSFER_KEYCODE),), terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{key_label(notes_keymap.STOPPED_BATCH_TRANSFER_KEYCODE)} (console)', 'transfer STOPPED secondary Codex windows', bindings=(('STOPPED_BATCH_TRANSFER_KEYCODE', notes_keymap.STOPPED_BATCH_TRANSFER_KEYCODE),), terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{key_label(notes_keymap.FOCUSED_PROMPT_HISTORY_KEYCODE)} (console)', "show the focused agent's conversation history", bindings=(('FOCUSED_PROMPT_HISTORY_KEYCODE', notes_keymap.FOCUSED_PROMPT_HISTORY_KEYCODE),), terminal=True),
    Hotkey('§ PREFIX COMBOS', '↑ / ↓ (history)', 'scroll one row', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'PgUp / PgDn (history)', 'scroll a page', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Home / End (history)', 'go to start / end', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Esc (history)', 'close conversation history', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+↑/↓ (history)', 'jump message blocks (finish + reply together)', terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{key_label(notes_keymap.PROMPT_HISTORY_MERGE_KEYCODE)} (history)', 'merge or separate adjacent code blocks', bindings=(('PROMPT_HISTORY_MERGE_KEYCODE', notes_keymap.PROMPT_HISTORY_MERGE_KEYCODE),), terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Mouse wheel (history)', 'scroll the focused conversation', terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{CX_SECTION_KEY_LABELS} (console)', 'open the Codex account picker', bindings=(('FOCUSED_CODEX_INSTANCE_KEYCODE', notes_keymap.FOCUSED_CODEX_INSTANCE_KEYCODE),), terminal=True, terminal_action='open the focused Codex account picker'),
    Hotkey('§ PREFIX COMBOS', f'{_WINDOW_ARCHIVE_KEYS} (console)', 'archive the focused agent task', terminal=True),
    Hotkey('§ PREFIX COMBOS', f'{_WINDOW_DELETE_KEYS} (console)', 'delete the focused agent task', terminal=True),
    Hotkey('§ PREFIX COMBOS', '§ then Esc', 'cancel the § sequence', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+§', 'cancel section capture or close its overlay', terminal=True),
    Hotkey('§ PREFIX COMBOS', '§ then E (unbound)', 'search saved terminal commands', terminal=True),
    Hotkey('§ PREFIX COMBOS', '↑ / ↓ / → (saved commands)', 'select / run a saved command', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Enter / Esc (saved commands)', 'run command / cancel', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Mouse wheel (saved commands)', 'select a saved command', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Enter / Esc (bind directory)', 'save binding / cancel', terminal=True),
    Hotkey('§ PREFIX COMBOS', '← / Home / End (bind / saved search)', 'move the text cursor', terminal=True),
    Hotkey('§ PREFIX COMBOS', '→ (bind directory)', 'move the text cursor right', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Backspace / Del (bind / saved search)', 'delete a character', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+← / → / Backspace / Del (bind / saved search)', 'move or delete by word', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+A / E / B / F (bind / saved search)', 'move cursor to start / end / left / right', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+U / K / W (bind / saved search)', 'delete to start / end or previous word', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+D / H (bind / saved search)', 'delete next / previous character', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Enter / Esc (command entry)', 'submit command / cancel', terminal=True),
    Hotkey('§ PREFIX COMBOS', '← / → / Home / End (command entry)', 'move the cursor', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Backspace / Del (command entry)', 'delete a character', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+← / → / Backspace / Del (command entry)', 'move or delete by word', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+A / E / B / F (command entry)', 'move cursor to start / end / left / right', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+U / K / W (command entry)', 'delete to start / end or previous word', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Ctrl+D / H (command entry)', 'delete next / previous character', terminal=True),
    Hotkey('§ PREFIX COMBOS', 'Mouse wheel (phrase suggestions)', 'move the suggestion selection', terminal=True),
    Hotkey('§ PREFIX COMBOS', '↑ / ↓ / → (phrase suggestions)', 'move / run a suggestion', terminal=True),
    Hotkey('§ PREFIX COMBOS', '← (phrase suggestions)', 'open a new note while typing a phrase'),
    Hotkey('§ PREFIX COMBOS', '§gcl', 'clone the clipboard Git URL into ~/projects', terminal=True),
    Hotkey('§ PREFIX COMBOS', '§ then letters', 'run a configured phrase binding; matching choices appear as you type', terminal=True, terminal_action='run a configured terminal phrase; matching choices appear as you type'),
    Hotkey('§ PREFIX COMBOS', '§ then wheel', 'open notes; wheel direction chooses newest / oldest'),
    # MOVING & SELECTING
    Hotkey('MOVING & SELECTING', '↑ / ↓', 'move the selection'),
    Hotkey('MOVING & SELECTING', 'Mouse wheel (notes lists)', 'move list selection like ↑ / ↓'),
    Hotkey('MOVING & SELECTING', 'Ctrl+↑ / Ctrl+↓', 'jump by a fixed number of rows'),
    Hotkey('MOVING & SELECTING', 'Ctrl+Shift+↑ / Ctrl+Shift+↓', 'jump to a section edge'),
    Hotkey('MOVING & SELECTING', 'Space', 'mark / unmark the selected note'),
    Hotkey('MOVING & SELECTING', 'Shift+↑ / Shift+↓', 'extend the marked range'),
    Hotkey('MOVING & SELECTING', 'Enter (marked)', 'send every marked note (Esc unselects)'),
    Hotkey('MOVING & SELECTING', 'X', 'expand / collapse the full note text'),
    Hotkey('MOVING & SELECTING', '←', 'start a new note (or resume the pending draft)'),
    # NOTE EDITING
    Hotkey('NOTE EDITING', f'{key_label(notes_keymap.NOTE_EDIT_KEYCODE)}', 'edit linked In Progress summary; otherwise note text', bindings=(('NOTE_EDIT_KEYCODE', notes_keymap.NOTE_EDIT_KEYCODE),)),
    Hotkey('NOTE EDITING', 'Enter / Esc (inline edit)', 'save the edited note'),
    Hotkey('NOTE EDITING', 'Enter / Esc (summary edit)', 'save / discard the summary draft'),
    Hotkey('NOTE EDITING', 'Shift+Enter (inline edit)', 'insert a new line'),
    Hotkey('NOTE EDITING', '↑ / ↓ (inline edit)', 'move the cursor between lines'),
    Hotkey('NOTE EDITING', '← / → (note text)', 'move the text cursor'),
    Hotkey('NOTE EDITING', 'Ctrl+← / Ctrl+→ (note text)', 'move the cursor by word'),
    Hotkey('NOTE EDITING', 'Ctrl+A / Ctrl+E (note text)', 'move to start / end of line'),
    Hotkey('NOTE EDITING', 'Ctrl+W (note text)', 'delete the previous word'),
    Hotkey('NOTE EDITING', 'Home / End (note text)', 'move to start / end of line'),
    Hotkey('NOTE EDITING', 'Ctrl+Home / Ctrl+End (note text)', 'move to start / end of note'),
    Hotkey('NOTE EDITING', 'Ctrl+Backspace / Ctrl+Del (note text)', 'delete previous / next word'),
    Hotkey('NOTE EDITING', 'Ctrl+U / Ctrl+K (inline edit)', 'delete to start / end of line'),
    Hotkey('NOTE EDITING', 'Ctrl+U / Ctrl+K (summary edit)', 'delete to start / end of line'),
    Hotkey('NOTE EDITING', 'Ctrl+B (note text)', 'move cursor one character left'),
    Hotkey('NOTE EDITING', 'Ctrl+D (inline edit)', 'delete the next character'),
    Hotkey('NOTE EDITING', 'Ctrl+D (summary edit)', 'delete the next character'),
    Hotkey('NOTE EDITING', 'Ctrl+H (summary edit)', 'delete the previous character'),
    Hotkey('NOTE EDITING', f'Ctrl+{_PRIORITY_LABELS} (inline edit)', 'set or clear note priority'),
    Hotkey('NOTE EDITING', f'Ctrl+{_PROJECT_SLOT_KEYS} (inline edit)', f'assign project slots 1–10{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('NOTE EDITING', f'Right Ctrl+{_PROJECT_SLOT_KEYS} (inline edit)', f'assign project slots 11–20{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('NOTE EDITING', f'Ctrl+Super+{_PROJECT_SLOT_KEYS} (inline edit)', f'apply an agent preset{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('NOTE EDITING', f'Alt+{_TAG_SLOT_KEYS} (inline edit)', f'assign a tag slot{_TAG_SLOT_MEANINGS}'),
    Hotkey('NOTE EDITING', f"{_MODEL_KEYS} (inline edit)", 'previous / next model'),
    Hotkey('NOTE EDITING', f"{_PROVIDER_KEYS} (inline edit)", 'previous / next provider'),
    Hotkey('NOTE EDITING', f"{_EFFORT_KEYS} (inline edit)", 'lower / raise reasoning effort'),
    Hotkey('NOTE EDITING', 'A (images)', 'choose an image to attach'),
    Hotkey('NOTE EDITING', '↑ / ↓ (images)', 'select an image'),
    Hotkey('NOTE EDITING', 'Esc / ← (images)', 'close image manager / cancel removal'),
    Hotkey('NOTE EDITING', 'Enter / Esc (image removal)', 'confirm / cancel removal'),
    Hotkey('NOTE EDITING', 'Enter / Esc (confirmation)', 'confirm / cancel paste, delete, copy, or agent send'),
    Hotkey('NOTE EDITING', 'Backspace (confirmation)', 'cancel paste, delete, copy, or agent send'),
    Hotkey('NOTE EDITING', 'Ctrl+Shift+V (images)', 'attach an image from the clipboard'),
    Hotkey('NOTE EDITING', 'Del (images)', 'remove the selected image after confirmation'),
    Hotkey('NOTE EDITING', 'Ctrl+Shift+D (compose)', 'toggle recurring daily task'),
    Hotkey('NOTE EDITING', 'Ctrl+K (compose)', 'toggle night mode (do not ask questions; finish overnight)'),
    Hotkey('NOTE EDITING', f'Ctrl+{key_label(notes_keymap.COMPOSE_PIN_KEYCODE)} (compose)', 'toggle pin on the note being written', bindings=(('COMPOSE_PIN_KEYCODE', notes_keymap.COMPOSE_PIN_KEYCODE),)),
    Hotkey('NOTE EDITING', 'Ctrl+Shift+E', 'open the note in VS Code'),
    Hotkey('NOTE EDITING', 'Ctrl+C', 'copy the note text to the clipboard'),
    Hotkey('NOTE EDITING', f'Shift+{key_label(notes_keymap.PROMPT_COPY_KEYCODE)}', 'copy handoff (linked) or /goal prompt; Enter confirms', bindings=(('PROMPT_COPY_KEYCODE', notes_keymap.PROMPT_COPY_KEYCODE),)),
    Hotkey('NOTE EDITING', 'Ctrl+Alt+C', 'copy + queue in todo as 🤖🛑 (for Cursor & co, never launched)'),
    Hotkey('NOTE EDITING', 'Ctrl+D', 'duplicate the note as a fresh clone'),
    Hotkey('NOTE EDITING', 'Ctrl+V', 'add a new note from clipboard text after confirmation'),
    Hotkey('NOTE EDITING', 'Ctrl+Shift+V', 'paste an image onto the note'),
    Hotkey('NOTE EDITING', 'Shift+I', "manage the note's card images"),
    Hotkey('NOTE EDITING', 'Del', 'archive the note'),
    Hotkey('NOTE EDITING', 'Shift+Del', 'delete the note permanently after confirmation'),
    Hotkey('NOTE EDITING', key_label(notes_keymap.GOAL_REFINEMENT_KEYCODE), "rewrite / improve the note's goal with AI", bindings=(('GOAL_REFINEMENT_KEYCODE', notes_keymap.GOAL_REFINEMENT_KEYCODE),)),
    Hotkey('NOTE EDITING', key_label(notes_keymap.ORIGINAL_RESTORE_KEYCODE), 'show and restore the pre-AI original text', bindings=(('ORIGINAL_RESTORE_KEYCODE', notes_keymap.ORIGINAL_RESTORE_KEYCODE),)),
    Hotkey('NOTE EDITING', 'Enter / Esc (restore original)', 'restore original / cancel'),
    Hotkey('NOTE EDITING', 'Backspace (restore original)', 'cancel restoring the original'),
    # COMPOSING A NOTE
    Hotkey('COMPOSING A NOTE', 'Enter / Esc (compose)', 'save the draft'),
    Hotkey('COMPOSING A NOTE', 'Shift+Enter (compose)', 'insert a new line'),
    Hotkey('COMPOSING A NOTE', 'Alt+Enter (compose)', 'save and send to an agent'),
    Hotkey('COMPOSING A NOTE', f'Ctrl+{_PRIORITY_LABELS} (compose)', f'toggle {_PRIORITY_MEANINGS} priority'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+T (compose)', 'toggle deadline or notify-before'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+Y (compose)', 'toggle schedule'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+V (compose)', 'toggle event; adding clears deadline, removing clears notify-before'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+I (compose)', 'manage draft images'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+P (compose)', 'choose the draft project'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+U (compose)', 'choose a saved agent preset'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+Shift+G (compose)', 'choose draft tags'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+N (compose)', 'toggle notification when deadline or notify-before exists'),
    Hotkey('COMPOSING A NOTE', 'Ctrl+X (compose)', 'mark draft not doable with one agent'),
    Hotkey('COMPOSING A NOTE', f"{_MODEL_KEYS} (compose)", 'previous / next model'),
    Hotkey('COMPOSING A NOTE', f"{_PROVIDER_KEYS} (compose)", 'previous / next provider'),
    Hotkey('COMPOSING A NOTE', f"{_CLEAR_KEY} (compose)", 'clear draft model and provider'),
    Hotkey('COMPOSING A NOTE', f"{_EFFORT_KEYS} (compose)", 'lower / raise reasoning effort'),
    Hotkey('COMPOSING A NOTE', f'Ctrl+Super+{_PROJECT_SLOT_KEYS} (compose)', f'apply an agent preset slot{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('COMPOSING A NOTE', f'Alt+{_TAG_SLOT_KEYS} (compose)', f'assign a tag slot{_TAG_SLOT_MEANINGS}'),
    Hotkey('COMPOSING A NOTE', '↑ / ↓ (compose)', 'move between lines; at edge browse saved notes'),
    Hotkey('COMPOSING A NOTE', f'Ctrl+{_PROJECT_SLOT_KEYS} (compose)', f'Left Ctrl: assign project slots 1–10{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('COMPOSING A NOTE', f'Right Ctrl+{_PROJECT_SLOT_KEYS} (compose)', f'assign project slots 11–20{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('COMPOSING A NOTE', 'Alt+← / → (compose time)', 'select a date or time field'),
    Hotkey('COMPOSING A NOTE', 'Alt+↑ / ↓ (compose time)', 'adjust the selected time field'),
    # TASK FLOW
    Hotkey('TASK FLOW', f"Ctrl+{key_label(notes_keymap.BACKLOG_REVIEW_KEYCODE)}", 'review every todo task, one at a time', bindings=(('BACKLOG_REVIEW_KEYCODE', notes_keymap.BACKLOG_REVIEW_KEYCODE),)),
    Hotkey('TASK FLOW', key_label(notes_keymap.TASK_SPLIT_KEYCODE), 'split the selected todo task with AI', bindings=(('TASK_SPLIT_KEYCODE', notes_keymap.TASK_SPLIT_KEYCODE),)),
    Hotkey('TASK FLOW', f"{key_label(notes_keymap.GOAL_REFINEMENT_KEYCODE)}/{key_label(notes_keymap.TASK_SPLIT_KEYCODE)} (backlog)", 'improve or split the current task with AI'),
    Hotkey('TASK FLOW', '← / → / Enter (backlog)', 'move between tasks'),
    Hotkey('TASK FLOW', 'Enter / Esc (AI review)', 'accept a ready result / cancel'),
    Hotkey('TASK FLOW', '← (AI review)', 'cancel a running or ready review'),
    Hotkey('TASK FLOW', 'Esc (backlog)', 'close backlog review'),
    Hotkey('TASK FLOW', 'Enter (goal questions)', 'submit typed answers'),
    Hotkey('TASK FLOW', 'Enter / Esc (split prompt)', 'submit revision / cancel'),
    Hotkey('TASK FLOW', f'{key_label(notes_keymap.TASK_SPLIT_REPROMPT_KEYCODE)} (split review)', 'type instructions and regenerate the split', bindings=(('TASK_SPLIT_REPROMPT_KEYCODE', notes_keymap.TASK_SPLIT_REPROMPT_KEYCODE),)),
    Hotkey('TASK FLOW', '→', 'todo → in progress; non-vibe in progress → review then done'),
    Hotkey('TASK FLOW', f'{key_label(notes_keymap.TODO_DONE_KEYCODE)}', 'mark the selected todo done', bindings=(('TODO_DONE_KEYCODE', notes_keymap.TODO_DONE_KEYCODE),)),
    Hotkey('TASK FLOW', 'F (blocked)', 'mark the selected blocked task done'),
    Hotkey('TASK FLOW', '→ (blocked)', 'return the task to todo'),
    Hotkey('TASK FLOW', 'Enter (in progress)', 'reopen the linked active agent session'),
    Hotkey('TASK FLOW', 'Shift+←', 'in progress / blocked → back to todo'),
    Hotkey('TASK FLOW', 'B', 'move the note to (or out of) blocked'),
    Hotkey('TASK FLOW', 'A', 'chain the note after another one'),
    Hotkey('TASK FLOW', 'Esc / Backspace (chain pick)', 'cancel; unblock a previously chained task'),
    Hotkey('TASK FLOW', '↑ / ↓ / Enter (chain pick)', 'choose parent and chain task'),
    Hotkey('TASK FLOW', 'Enter (single)', 'send todo / blocked, or reopen a live in-progress session'),
    Hotkey('TASK FLOW', 'Enter (untagged prompt)', 'choose a project before sending'),
    Hotkey('TASK FLOW', 'Esc / Backspace (untagged prompt)', 'cancel sending'),
    Hotkey('TASK FLOW', 'Alt+Enter (untagged prompt)', 'send to the uncategorized folder'),
    Hotkey('TASK FLOW', 'Alt+R (untagged prompt)', 'choose the uncategorized folder'),
    Hotkey('TASK FLOW', 'R (agent project picker)', "choose the highlighted project's repo"),
    Hotkey('TASK FLOW', 'Ctrl+Enter', 'paste the note and keep it in the list'),
    Hotkey('TASK FLOW', 'Alt+Enter (todo / blocked)', 'promote and send to an agent'),
    Hotkey('TASK FLOW', '↑ / ↓ / Enter (transfer)', 'choose and confirm a worktree'),
    Hotkey('TASK FLOW', 'Esc / ← (transfer)', 'cancel transfer'),
    Hotkey('TASK FLOW', f'{TRANSFER_COMPACT_KEY_LABEL} (transfer)', 'toggle compact for in-progress transfers', bindings=(('TRANSFER_COMPACT_TOGGLE_KEYCODE', notes_keymap.TRANSFER_COMPACT_TOGGLE_KEYCODE),)),
    Hotkey('TASK FLOW', '→ / Home / End (handoff / transfer)', 'move the text cursor'),
    Hotkey('TASK FLOW', 'Backspace / Del (handoff / transfer)', 'delete a character before / after the cursor'),
    Hotkey('TASK FLOW', 'Ctrl+→ / Backspace / Del (handoff / transfer)', 'move or delete by word'),
    Hotkey('TASK FLOW', 'Ctrl+A / E / B (handoff / transfer)', 'move the cursor to start / end / left'),
    Hotkey('TASK FLOW', 'Ctrl+U / K / W (handoff / transfer)', 'delete to start / end or previous word'),
    Hotkey('TASK FLOW', 'Ctrl+D / H (handoff / transfer)', 'delete next / previous character'),
    Hotkey('TASK FLOW', f"{_PROVIDER_KEYS} (transfer)", 'previous / next provider'),
    Hotkey('TASK FLOW', f"{_EFFORT_KEYS} (transfer)", 'lower / raise reasoning effort'),
    Hotkey('TASK FLOW', f"{_CLEAR_KEY} (transfer)", 'clear model and provider'),
    Hotkey('TASK FLOW', 'Ctrl+Alt+Enter', 'hand off; ↑↓ pick agent, type extra context, ←→ edit text'),
    Hotkey('TASK FLOW', f'Shift+{TRANSFER_CONTINUE_KEY_LABEL}', f"transfer continue: worktree + prompt ({TRANSFER_COMPACT_KEY_LABEL} compact for in-progress, Alt+{_MODEL_BACK}/{_MODEL_FORWARD} model)", bindings=(('TRANSFER_CONTINUE_KEYCODE', notes_keymap.TRANSFER_CONTINUE_KEYCODE),)),
    Hotkey('TASK FLOW', 'Ctrl+R', 'retry an in-progress note'),
    Hotkey('TASK FLOW', 'Enter / Esc (retry prompt)', 'retry with optional context / cancel'),
    Hotkey('TASK FLOW', '← / → / Home / End (prompt text)', 'move the cursor (retry / dispatch / goal / split / rename)'),
    Hotkey('TASK FLOW', 'Backspace / Del (prompt text)', 'delete a character (retry / dispatch / goal / split / rename)'),
    Hotkey('TASK FLOW', 'Ctrl+→ / Backspace / Del (prompt text)', 'move or delete by word (retry / dispatch / goal / split / rename)'),
    Hotkey('TASK FLOW', 'Ctrl+← (goal / split prompt)', 'move the cursor back by word'),
    Hotkey('TASK FLOW', 'Ctrl+A / E / B (prompt text)', 'move the cursor to start / end / left (retry / dispatch / goal / split / rename)'),
    Hotkey('TASK FLOW', 'Ctrl+U / K / W (prompt text)', 'delete to start / end or previous word (retry / dispatch / goal / split / rename)'),
    Hotkey('TASK FLOW', 'Ctrl+D / H (prompt text)', 'delete next / previous character (retry / dispatch / goal / split / rename)'),
    Hotkey('TASK FLOW', 'Ctrl+Shift+R', 'open all in-progress sessions on saved monitors in background'),
    # AGENTS & MODELS
    Hotkey('AGENTS & MODELS', f'Ctrl+Shift+{key_label(notes_keymap.ACC_SESSION_BIND_KEYCODE)}', 'bind this note to an ACC session', bindings=(('ACC_SESSION_BIND_KEYCODE', notes_keymap.ACC_SESSION_BIND_KEYCODE),)),
    Hotkey('AGENTS & MODELS', '↑ / ↓ / Enter (ACC picker)', 'choose a session to bind'),
    Hotkey('AGENTS & MODELS', 'Esc / ← / Backspace (ACC picker)', 'cancel session binding'),
    Hotkey('AGENTS & MODELS', 'Ctrl+Esc (ACC picker)', 'cancel session binding without parking'),
    Hotkey('AGENTS & MODELS', 'Backspace (ACC / merge picker)', 'cancel the picker'),
    Hotkey('AGENTS & MODELS', '↑ / ↓ / Enter (CX picker)', 'choose an account'),
    Hotkey('AGENTS & MODELS', 'Esc / Backspace (CX picker)', 'close the account picker'),
    Hotkey('AGENTS & MODELS', 'Alt+S', 'toggle idle-agent auto-shutdown'),
    Hotkey('AGENTS & MODELS', 'Z', 'choose dispatch skills for the selected note'),
    Hotkey('AGENTS & MODELS', 'Shift+Z', 'run skills across selected projects'),
    Hotkey('AGENTS & MODELS', 'Space / → (skill picker)', 'toggle the selected skill'),
    Hotkey('AGENTS & MODELS', '↑ / ↓ (skill picker)', 'select a skill'),
    Hotkey('AGENTS & MODELS', '← / Esc / Backspace (skill picker)', 'discard skill choices'),
    Hotkey('AGENTS & MODELS', 'Enter / Esc (skill picker)', 'save / discard skill choices'),
    Hotkey('AGENTS & MODELS', 'Tab (dispatch picker)', 'toggle the selected skill or project'),
    Hotkey('AGENTS & MODELS', 'Space (dispatch picker)', 'toggle the selected row'),
    Hotkey('AGENTS & MODELS', '↑ / ↓ (dispatch picker)', 'select a skill or project'),
    Hotkey('AGENTS & MODELS', 'Shift+↑ / ↓ (dispatch picker)', 'toggle current row and move'),
    Hotkey('AGENTS & MODELS', 'Shift+Space (dispatch picker)', 'type a space in the context'),
    Hotkey('AGENTS & MODELS', 'Enter / Esc (dispatch picker)', 'advance / go back a stage'),
    Hotkey('AGENTS & MODELS', f'{_PROJECT_SLOT_KEYS} (agent picker)', f'choose an option during an ordinary send{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('AGENTS & MODELS', '↑ / ↓ / → / Enter (agent picker)', 'select / choose an option during an ordinary send'),
    Hotkey('AGENTS & MODELS', 'Esc / ← / Backspace (agent picker)', 'go back during an ordinary send'),
    Hotkey('AGENTS & MODELS', f'{_PROJECT_SLOT_KEYS} (preset picker)', f'apply the corresponding draft preset{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('AGENTS & MODELS', '↑ / ↓ / → / Enter (preset picker)', 'select / apply a draft preset'),
    Hotkey('AGENTS & MODELS', 'Esc / ← (preset picker)', 'cancel preset selection'),
    Hotkey('AGENTS & MODELS', f'{key_label(notes_keymap.ACC_COMPLETION_DISMISS_KEYCODE)} (completion alert)', 'dismiss the selected session alert', bindings=(('ACC_COMPLETION_DISMISS_KEYCODE', notes_keymap.ACC_COMPLETION_DISMISS_KEYCODE),)),
    Hotkey('AGENTS & MODELS', 'U', 'agent configuration for the note'),
    Hotkey('AGENTS & MODELS', 'Ctrl+U', 'manage reusable agent presets'),
    Hotkey('AGENTS & MODELS', '↑ / ↓ (preset manager)', 'select a saved preset'),
    Hotkey('AGENTS & MODELS', 'Esc / ← (preset manager)', 'close the preset manager'),
    Hotkey('AGENTS & MODELS', 'Ctrl+U then A / E', 'add / edit a preset'),
    Hotkey('AGENTS & MODELS', 'Ctrl+U then Del', 'delete the selected preset'),
    Hotkey('AGENTS & MODELS', 'Ctrl+U then Alt+↑ / Alt+↓', 'reorder preset slots'),
    Hotkey('AGENTS & MODELS', f'Ctrl+Super+{_PROJECT_SLOT_SHORT_KEYS}', f'apply agent preset slot 1-10{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('AGENTS & MODELS', f'{key_label(notes_keymap.FOCUSED_CODEX_INSTANCE_KEYCODE)} (console)', 'switch the focused Codex terminal account', bindings=(('FOCUSED_CODEX_INSTANCE_KEYCODE', notes_keymap.FOCUSED_CODEX_INSTANCE_KEYCODE),)),
    Hotkey('AGENTS & MODELS', f'{key_label(notes_keymap.FOCUSED_TRANSFER_KEYCODE)} (console)', 'transfer the focused agent window through the ACC agent picker', bindings=(('FOCUSED_TRANSFER_KEYCODE', notes_keymap.FOCUSED_TRANSFER_KEYCODE),)),
    Hotkey('AGENTS & MODELS', f'{key_label(notes_keymap.STOPPED_BATCH_TRANSFER_KEYCODE)} (console)', 'transfer STOPPED secondary Codex windows to a chosen CX account', bindings=(('STOPPED_BATCH_TRANSFER_KEYCODE', notes_keymap.STOPPED_BATCH_TRANSFER_KEYCODE),)),
    Hotkey('AGENTS & MODELS', f'{key_label(notes_keymap.FOCUSED_PROMPT_COPY_KEYCODE)} (console)', f"copy the {key_label(notes_keymap.FOCUSED_TRANSFER_KEYCODE)} handoff prompt (Enter confirms; source stays open)", bindings=(('FOCUSED_PROMPT_COPY_KEYCODE', notes_keymap.FOCUSED_PROMPT_COPY_KEYCODE),)),
    Hotkey('AGENTS & MODELS', f'{key_label(notes_keymap.FOCUSED_PROMPT_HISTORY_KEYCODE)} (console)', "show the focused agent's conversation history", bindings=(('FOCUSED_PROMPT_HISTORY_KEYCODE', notes_keymap.FOCUSED_PROMPT_HISTORY_KEYCODE),)),
    Hotkey('AGENTS & MODELS', '↑ / ↓ (history)', 'scroll one row'),
    Hotkey('AGENTS & MODELS', 'PgUp / PgDn (history)', 'scroll a page'),
    Hotkey('AGENTS & MODELS', 'Home / End (history)', 'go to start / end'),
    Hotkey('AGENTS & MODELS', 'Esc (history)', 'close conversation history'),
    Hotkey('AGENTS & MODELS', 'Ctrl+↑/↓ (history)', 'jump message blocks (finish + reply together)'),
    Hotkey('AGENTS & MODELS', f'{key_label(notes_keymap.PROMPT_HISTORY_MERGE_KEYCODE)} (history)', 'merge or separate adjacent code blocks', bindings=(('PROMPT_HISTORY_MERGE_KEYCODE', notes_keymap.PROMPT_HISTORY_MERGE_KEYCODE),)),
    Hotkey('AGENTS & MODELS', 'Mouse wheel (history)', 'scroll the focused conversation'),
    Hotkey('AGENTS & MODELS', f'{_WINDOW_ARCHIVE_KEYS} (console)', "archive the focused agent window's task (confirm; closes it)"),
    Hotkey('AGENTS & MODELS', f'{_WINDOW_DELETE_KEYS} (console)', "delete the focused agent window's task for good (warns first)"),
    *(Hotkey('AGENTS & MODELS', f"{_window_action_key_label(code)} (agent window)", "send the focused window's task back to todo (confirm)") for code in _WINDOW_TODO_CODES),
    Hotkey('AGENTS & MODELS', f'{key_label(notes_keymap.CODEX_INSTANCE_KEYCODE)} then {CX_OVERRIDE_KEY_LABELS}', f"set / clear the selected note's Codex account override{CX_OVERRIDE_MEANINGS}", bindings=(('CODEX_INSTANCE_KEYCODE', notes_keymap.CODEX_INSTANCE_KEYCODE),)),
    Hotkey('AGENTS & MODELS', f'Ctrl+Shift+{CX_QUICK_KEY_LABELS}', f'set / clear project default or untagged task CX; selects first GPT if needed{CX_QUICK_MEANINGS}', project_entries=((9, f"ctrl+shift+{CX_QUICK_GRID_LABELS}", f"set / clear CX default{CX_QUICK_MEANINGS}"),)),
    Hotkey('AGENTS & MODELS', f'P then {key_label(notes_keymap.PROJECT_CODEX_INSTANCE_KEYCODE)}', 'set / clear the project Codex account default', bindings=(('PROJECT_CODEX_INSTANCE_KEYCODE', notes_keymap.PROJECT_CODEX_INSTANCE_KEYCODE),), project_entries=((8, key_label(notes_keymap.PROJECT_CODEX_INSTANCE_KEYCODE).lower(), 'Codex account default'),)),
    Hotkey('AGENTS & MODELS', 'Ctrl+Shift+M', 'browse the model catalog'),
    Hotkey('AGENTS & MODELS', '↑ / ↓ / → / Enter (model catalog)', 'select / choose a harness or return to harnesses'),
    Hotkey('AGENTS & MODELS', 'Esc / ← (model catalog)', 'go back or close the catalog'),
    Hotkey('AGENTS & MODELS', 'Ctrl+Shift+M then Space', 'enable / disable a model'),
    Hotkey('AGENTS & MODELS', 'Ctrl+Shift+M then A / N', 'enable / disable all models'),
    Hotkey('AGENTS & MODELS', 'Ctrl+Shift+M then R', 'refresh model catalog'),
    Hotkey('AGENTS & MODELS', _MODEL_KEYS, 'previous / next model', bindings=(('MODEL_CYCLE_BACK_KEYCODE', notes_keymap.MODEL_CYCLE_BACK_KEYCODE), ('MODEL_CYCLE_FWD_KEYCODE', notes_keymap.MODEL_CYCLE_FWD_KEYCODE),)),
    Hotkey('AGENTS & MODELS', _PROVIDER_KEYS, 'previous / next provider', bindings=(('MODEL_PROVIDER_BACK_KEYCODE', notes_keymap.MODEL_PROVIDER_BACK_KEYCODE), ('MODEL_PROVIDER_FWD_KEYCODE', notes_keymap.MODEL_PROVIDER_FWD_KEYCODE),)),
    Hotkey('AGENTS & MODELS', _CLEAR_KEY, 'clear the model and provider', bindings=(('MODEL_CLEAR_KEYCODE', notes_keymap.MODEL_CLEAR_KEYCODE),)),
    Hotkey('AGENTS & MODELS', _EFFORT_KEYS, 'lower / raise reasoning effort', bindings=(('REASONING_EFFORT_DOWN_KEYCODE', notes_keymap.REASONING_EFFORT_DOWN_KEYCODE), ('REASONING_EFFORT_UP_KEYCODE', notes_keymap.REASONING_EFFORT_UP_KEYCODE),)),
    Hotkey('AGENTS & MODELS', f'Ctrl+{key_label(notes_keymap.CANNOT_ONE_AGENT_KEYCODE)}', 'mark note not doable with one agent (robot+stop; send confirms)', bindings=(('CANNOT_ONE_AGENT_KEYCODE', notes_keymap.CANNOT_ONE_AGENT_KEYCODE),)),
    Hotkey('AGENTS & MODELS', f'Ctrl+{key_label(notes_keymap.CANNOT_ONE_AGENT_KEYCODE)} (in P)', 'project default: every tagged note inherits the mark', project_entries=((22, f"ctrl+{key_label(notes_keymap.CANNOT_ONE_AGENT_KEYCODE).lower()}", 'cannot-one-agent default (robot+stop on all notes)'),)),
    # TIME & SCHEDULING
    Hotkey('TIME & SCHEDULING', 'T', 'open the deadline / notify-before popup (Ctrl+T clears)'),
    Hotkey('TIME & SCHEDULING', 'Y', 'open the schedule popup (Ctrl+Y toggles)'),
    Hotkey('TIME & SCHEDULING', 'E', "open the note's calendar-event popup"),
    Hotkey('TIME & SCHEDULING', DATE_POPUP_KEY_LABEL, 'open the date editor popup for the current date', bindings=(('EVENT_EDIT_HELP_KEYCODE', notes_keymap.EVENT_EDIT_HELP_KEYCODE), ('INLINE_EDIT_HELP_KEYCODE', notes_keymap.INLINE_EDIT_HELP_KEYCODE), ('DATE_EDITOR_POPUP_KEYCODE', notes_keymap.DATE_EDITOR_POPUP_KEYCODE),)),
    Hotkey('TIME & SCHEDULING', f'{key_label(notes_keymap.DATE_PHRASE_PROMPT_KEYCODE)} (date popup)', 'type a date or duration in words', bindings=(('DATE_PHRASE_PROMPT_KEYCODE', notes_keymap.DATE_PHRASE_PROMPT_KEYCODE),)),
    Hotkey('TIME & SCHEDULING', 'Enter / Esc (date phrase)', 'apply phrase / return to fields'),
    Hotkey('TIME & SCHEDULING', '← / → / Home / End (phrase / owner)', 'move the cursor'),
    Hotkey('TIME & SCHEDULING', 'Backspace / Del (phrase / owner)', 'delete a character before / after the cursor'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+→ / Backspace / Del (phrase / owner)', 'move or delete by word'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+← (date phrase)', 'move the cursor back by word'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+F (date phrase)', 'move the cursor right'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+A / E / B (phrase / owner)', 'move the cursor to start / end / left'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+U / K / W (phrase / owner)', 'delete to start / end or previous word'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+D / H (phrase / owner)', 'delete next / previous character'),
    Hotkey('TIME & SCHEDULING', 'Alt+← / → (inline time)', 'select a date or time field', inline_entries=(('event', 0, 'Alt+← / Alt+→', 'select the date/time field to edit'), ('deadline', 0, 'Alt+← / Alt+→', 'select hour / minute / day / month / year'), ('notify_before', 0, 'Alt+← / Alt+→', 'select hour / minute / second'), ('schedule', 0, 'Alt+← / Alt+→', 'select hour / minute / second'),)),
    Hotkey('TIME & SCHEDULING', 'Alt+↑ / ↓ (inline time)', 'adjust the selected field', inline_entries=(('event', 1, 'Alt+↑ / Alt+↓', 'adjust the selected field'), ('deadline', 1, 'Alt+↑ / Alt+↓', 'adjust the selected field'), ('notify_before', 1, 'Alt+↑ / Alt+↓', 'adjust the selected field (minutes step by 5)'), ('schedule', 1, 'Alt+↑ / Alt+↓', 'adjust the selected field'),)),
    Hotkey('TIME & SCHEDULING', '↑ / ↓ (legacy time)', 'leave editor and move selection', inline_entries=(('event', 10, '↑ / ↓', 'leave edit and move the selection'), ('deadline', 3, '↑ / ↓', 'leave edit and move the selection'), ('notify_before', 3, '↑ / ↓', 'leave edit and move the selection'), ('schedule', 4, '↑ / ↓', 'leave edit and move the selection'),)),
    Hotkey('TIME & SCHEDULING', f'{INLINE_HELP_KEY_LABEL} (legacy time)', 'toggle inline help', inline_entries=(('event', 12, INLINE_HELP_KEY_LABEL, 'hide inline help'), ('deadline', 5, INLINE_HELP_KEY_LABEL, 'hide inline help'), ('notify_before', 5, INLINE_HELP_KEY_LABEL, 'hide inline help'), ('schedule', 6, INLINE_HELP_KEY_LABEL, 'hide inline help'),)),
    Hotkey('TIME & SCHEDULING', 'Backspace / KP Enter (legacy time)', 'finish editing', inline_entries=(("event", 99, "Backspace / KP Enter", None), ("deadline", 99, "Backspace / KP Enter", None), ("notify_before", 99, "Backspace / KP Enter", None), ("schedule", 99, "Backspace / KP Enter", None))),
    Hotkey('TIME & SCHEDULING', 'E (legacy event)', 'toggle editing start vs end time', inline_entries=(('event', 2, 'E', None),)),
    Hotkey('TIME & SCHEDULING', '1-7 (legacy event)', 'repeat weekly on Mon-Sun', inline_entries=(('event', 3, '1-7', None),)),
    Hotkey('TIME & SCHEDULING', 'M (legacy event)', 'repeat monthly on this day', inline_entries=(('event', 4, 'M', None),)),
    Hotkey('TIME & SCHEDULING', 'Y (legacy event)', 'repeat yearly on this date', inline_entries=(('event', 5, 'Y', None),)),
    Hotkey('TIME & SCHEDULING', '0 (legacy event)', 'clear the repeat rule', inline_entries=(('event', 6, '0', None),)),
    Hotkey('TIME & SCHEDULING', 'W (legacy event)', 'set optional recurrence from/until bounds', inline_entries=(('event', 7, 'W', None),)),
    Hotkey('TIME & SCHEDULING', 'Del (legacy event)', 'clear end (or the whole event on start)', inline_entries=(('event', 8, 'Del', None),)),
    Hotkey('TIME & SCHEDULING', 'Ctrl+E (legacy event)', 'remove the event and leave the editor', inline_entries=(('event', 9, 'Ctrl+E', None),)),
    Hotkey('TIME & SCHEDULING', 'Enter / Esc (legacy event)', 'finish event editing', inline_entries=(('event', 11, 'Enter / Esc', None),)),
    Hotkey('TIME & SCHEDULING', 'Del (legacy deadline)', 'clear the deadline and leave the editor', inline_entries=(('deadline', 2, 'Del', None),)),
    Hotkey('TIME & SCHEDULING', 'T / Enter / Esc (legacy deadline)', 'finish time editing', inline_entries=(('deadline', 4, 'T / Enter / Esc', None),)),
    Hotkey('TIME & SCHEDULING', 'Del (legacy notify)', 'clear notify-before and leave the editor', inline_entries=(('notify_before', 2, 'Del', None),)),
    Hotkey('TIME & SCHEDULING', 'T / Enter / Esc (legacy notify)', 'finish notify-before editing', inline_entries=(('notify_before', 4, 'T / Enter / Esc', None),)),
    Hotkey('TIME & SCHEDULING', 'Del (legacy schedule)', 'clear the schedule and leave the editor', inline_entries=(('schedule', 2, 'Del', None),)),
    Hotkey('TIME & SCHEDULING', 'Ctrl+Y (legacy schedule)', 'clear the schedule and leave the editor', inline_entries=(('schedule', 3, 'Ctrl+Y', None),)),
    Hotkey('TIME & SCHEDULING', 'Y / Enter / Esc (legacy schedule)', 'finish schedule editing', inline_entries=(('schedule', 5, 'Y / Enter / Esc', None),)),
    Hotkey('TIME & SCHEDULING', '0…9 (time popup)', 'type digits into deadline / notification / schedule fields'),
    Hotkey('TIME & SCHEDULING', 'Del (date popup)', 'clear the current value; event end clears separately'),
    Hotkey('TIME & SCHEDULING', f'Enter / Esc / {DATE_POPUP_KEY_LABEL} (date popup)', 'close the popup'),
    Hotkey('TIME & SCHEDULING', 'Backspace (date popup)', 'close the popup'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+T (time popup)', 'clear the deadline or notify-before value'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+Y (schedule popup)', 'clear the schedule'),
    Hotkey('TIME & SCHEDULING', 'Tab / E (event popup)', 'switch between start and end time'),
    Hotkey('TIME & SCHEDULING', 'M / Y (event popup)', 'toggle monthly / yearly recurrence'),
    Hotkey('TIME & SCHEDULING', 'W (event popup)', 'set recurrence from / until bounds'),
    Hotkey('TIME & SCHEDULING', 'Ctrl+E', "remove the note's calendar event"),
    Hotkey('TIME & SCHEDULING', '1-7 (in E)', 'repeat weekly on Mon-Sun (0 clears)'),
    Hotkey('TIME & SCHEDULING', '← / →, ↑ / ↓ (in popup)', 'select and adjust fields — no Alt needed'),
    Hotkey('TIME & SCHEDULING', 'N', 'toggle notification; open deadline if none is set'),
    Hotkey('TIME & SCHEDULING', 'C', 'open the month calendar of dated notes'),
    Hotkey('TIME & SCHEDULING', f'{key_label(notes_keymap.RECURRING_TAB_KEYCODE)}', 'open the recurring tab (←/→ browse weeks)', bindings=(('RECURRING_TAB_KEYCODE', notes_keymap.RECURRING_TAB_KEYCODE),)),
    Hotkey('TIME & SCHEDULING', 'Home (recurring tab)', 'return to the current week'),
    Hotkey('TIME & SCHEDULING', 'Esc / F3 (recurring tab)', 'close recurring tab'),
    Hotkey('TIME & SCHEDULING', 'Backspace (recurring tab)', 'close recurring tab'),
    Hotkey('TIME & SCHEDULING', 'Esc / C (calendar)', 'close the calendar'),
    Hotkey('TIME & SCHEDULING', 'Backspace (calendar)', 'close the calendar'),
    Hotkey('TIME & SCHEDULING', '← / → (calendar)', 'previous / next month'),
    Hotkey('TIME & SCHEDULING', '↑ / ↓ (calendar)', 'previous / next year'),
    Hotkey('TIME & SCHEDULING', 'Tab (recurrence bounds)', 'switch start / end bound'),
    Hotkey('TIME & SCHEDULING', '← / → (recurrence bounds)', 'select a field'),
    Hotkey('TIME & SCHEDULING', '↑ / ↓ (recurrence bounds)', 'adjust the selected field'),
    Hotkey('TIME & SCHEDULING', 'Enter / Esc (recurrence bounds)', 'save / cancel the bounds'),
    Hotkey('TIME & SCHEDULING', 'Backspace (recurrence bounds)', 'cancel the bounds'),
    Hotkey('TIME & SCHEDULING', 'Del (recurrence bounds)', 'clear the selected bound'),
    Hotkey('TIME & SCHEDULING', 'R', 'schedule for this CX, else the fullest CX (CX1 if reset)'),
    Hotkey('TIME & SCHEDULING', f'{key_label(notes_keymap.TIMELINE_CYCLE_PAST_KEYCODE)} / {key_label(notes_keymap.TIMELINE_CYCLE_NEXT_KEYCODE)}', "cycle the pinned timeline's past / next window", bindings=(('TIMELINE_CYCLE_PAST_KEYCODE', notes_keymap.TIMELINE_CYCLE_PAST_KEYCODE), ('TIMELINE_CYCLE_NEXT_KEYCODE', notes_keymap.TIMELINE_CYCLE_NEXT_KEYCODE),)),
    # ORGANIZING
    Hotkey('ORGANIZING', _PRIORITY_LABELS, f'{_PRIORITY_MEANINGS} priority'),
    Hotkey('ORGANIZING', f'Ctrl+{_PRIORITY_LABELS} (list)', f'{_PRIORITY_MEANINGS} priority'),
    Hotkey('ORGANIZING', 'J', 'pin / unpin the selected note'),
    Hotkey('ORGANIZING', 'K', 'toggle night mode on the note (do not ask questions; finish overnight)'),
    Hotkey('ORGANIZING', 'P', 'projects menu'),
    Hotkey('ORGANIZING', f'P then {key_label(notes_keymap.MERGE_PROJECT_KEYCODE)}', 'merge highlighted project into another (pick dest, confirm)', bindings=(('MERGE_PROJECT_KEYCODE', notes_keymap.MERGE_PROJECT_KEYCODE),), project_entries=((10, key_label(notes_keymap.MERGE_PROJECT_KEYCODE).lower(), 'merge into…'),)),
    Hotkey('ORGANIZING', f'P then {key_label(notes_keymap.RENAME_PROJECT_KEYCODE)}', 'rename linked repo folder + refs; keep Notes tag', bindings=(('RENAME_PROJECT_KEYCODE', notes_keymap.RENAME_PROJECT_KEYCODE),), project_entries=((7, key_label(notes_keymap.RENAME_PROJECT_KEYCODE).lower(), 'rename repo folder + refs'),)),
    Hotkey('ORGANIZING', f'{_PROJECT_SLOT_BROWSE_KEYS}', f'assign the note to project slot 1-10{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('ORGANIZING', f'Ctrl+{_PROJECT_SLOT_KEYS} (list)', f'Left Ctrl: assign project slots 1–10{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('ORGANIZING', f'Right Ctrl+{_PROJECT_SLOT_KEYS}', f'assign project slots 11-20{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('ORGANIZING', 'Shift+G', 'tags menu'),
    Hotkey('ORGANIZING', f'Alt+{_TAG_SLOT_SHORT_KEYS}', f'assign tag slot 1-10{_TAG_SLOT_MEANINGS}'),
    Hotkey('ORGANIZING', 'Ctrl+G', 'groups menu'),
    Hotkey('ORGANIZING', 'Shift+W', 'assign a worktree to the note'),
    Hotkey('ORGANIZING', 'Del (worktree picker)', 'clear the worktree assignment'),
    Hotkey('ORGANIZING', '↑ / ↓ / → / Enter (repo / worktree)', 'select / choose a repository or worktree'),
    Hotkey('ORGANIZING', '← / Esc / Backspace (repo / tree)', 'cancel the selection'),
    Hotkey('ORGANIZING', f'Shift+{TRANSFER_CONTINUE_KEY_LABEL}', f'transfer/continue in a chosen worktree ({TRANSFER_COMPACT_KEY_LABEL} toggles compact for in-progress)', bindings=(('TRANSFER_CONTINUE_KEYCODE', notes_keymap.TRANSFER_CONTINUE_KEYCODE),)),
    Hotkey('ORGANIZING', 'Alt+W', 'all projects: worktree diff breakdown by line count'),
    Hotkey('ORGANIZING', 'Alt+W then Ctrl+R', 'refresh the worktree breakdown'),
    Hotkey('ORGANIZING', '↑ / ↓ (commit log / worktree diff)', 'select a row'),
    Hotkey('ORGANIZING', '← / Esc / Backspace (log / diff)', 'go back'),
    Hotkey('ORGANIZING', f'Right Ctrl+{_PROJECT_SLOT_KEYS} (Alt+W)', f'filter by next ten project slots{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('ORGANIZING', 'Alt+W then Ctrl+← / Ctrl+→', 'page project slots'),
    Hotkey('ORGANIZING', f'  {_PROJECT_SLOT_BROWSE_KEYS} / r', f'in Alt+W: filter the breakdown per project / reset{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('ORGANIZING', '  a', 'in Alt+W: launch a new agent in the highlighted checkout'),
    Hotkey('ORGANIZING', key_label(notes_keymap.CHRONOTYPE_KEYCODE), "cycle the task's chronotype: 🌕 morning / 🌗 midday / 🌑 night / clear", bindings=(('CHRONOTYPE_KEYCODE', notes_keymap.CHRONOTYPE_KEYCODE),)),
    Hotkey('ORGANIZING', key_label(notes_keymap.BENCH_TOGGLE_KEYCODE), 'bench / un-bench the selected task (bench closes its window; tmux stays alive)', bindings=(('BENCH_TOGGLE_KEYCODE', notes_keymap.BENCH_TOGGLE_KEYCODE),)),
    Hotkey('ORGANIZING', key_label(notes_keymap.BENCH_REVEAL_KEYCODE), 'reveal or hide the bench', bindings=(('BENCH_REVEAL_KEYCODE', notes_keymap.BENCH_REVEAL_KEYCODE),)),
    # PROJECT MENU
    Hotkey('PROJECT MENU', '↑ / ↓ (project menu)', 'select a project', project_entries=((0, '↑↓', 'move'),)),
    Hotkey('PROJECT MENU', '← / Esc / Backspace (projects)', 'go back', project_entries=((30, '←/esc', 'back'),)),
    Hotkey('PROJECT MENU', 'P then A / F2', 'add / edit the selected project', project_entries=((4, 'a', 'add'), (5, 'F2', 'edit'),)),
    Hotkey('PROJECT MENU', f'P then {_PROJECT_SLOT_KEYS}', f'assign a project by slot{_PROJECT_SLOT_MEANINGS}', project_entries=((3, _PROJECT_SLOT_GRID_KEYS, f'assign slot{_PROJECT_SLOT_MEANINGS}'),)),
    Hotkey('PROJECT MENU', 'P then → / Enter', 'assign the highlighted project', project_entries=((2, '→/enter', 'select'),)),
    Hotkey('PROJECT MENU', '↑ / ↓ / → / Enter (project merge)', 'choose a destination'),
    Hotkey('PROJECT MENU', '← / Esc / Backspace (project merge)', 'cancel destination selection'),
    Hotkey('PROJECT MENU', 'Enter / Esc (project merge)', 'confirm merge / cancel'),
    Hotkey('PROJECT MENU', 'Enter / Esc (project delete)', 'confirm matching name / cancel'),
    Hotkey('PROJECT MENU', '← / → / Home / End (setup / delete name)', 'move the cursor in clone setup or project delete name'),
    Hotkey('PROJECT MENU', 'Backspace / Del (setup / delete name)', 'delete a character in clone setup or project delete name'),
    Hotkey('PROJECT MENU', 'Ctrl+→ / Backspace / Del (setup / delete name)', 'move or delete by word in clone setup or project delete name'),
    Hotkey('PROJECT MENU', 'Ctrl+← (delete name)', 'move the cursor back by word'),
    Hotkey('PROJECT MENU', 'Ctrl+A / E / B (setup / delete name)', 'move the cursor to start / end / left'),
    Hotkey('PROJECT MENU', 'Ctrl+U / K / W (setup / delete name)', 'delete to start / end or previous word'),
    Hotkey('PROJECT MENU', 'Ctrl+D / H (setup / delete name)', 'delete next / previous character'),
    Hotkey('PROJECT MENU', 'P then R', "choose the project's linked repo", project_entries=((6, 'r', 'repo'),)),
    Hotkey('PROJECT MENU', 'Del (project repo picker)', 'unlink the project repo'),
    Hotkey('PROJECT MENU', 'R (project / tag colour)', 'randomize the colour'),
    Hotkey('PROJECT MENU', '← / → (project / tag colour)', 'adjust a colour channel'),
    Hotkey('PROJECT MENU', '↑ / ↓ (project / tag editor)', 'select a field'),
    Hotkey('PROJECT MENU', '0…9 / Backspace (colour)', 'enter / erase channel digits'),
    Hotkey('PROJECT MENU', 'Enter / Esc (project rename)', 'submit rename / cancel'),
    Hotkey('PROJECT MENU', 'Enter / Esc (project / tag editor)', 'save and leave the editor'),
    Hotkey('PROJECT MENU', '→ / Home / End (names)', 'move the cursor in group / project / tag names'),
    Hotkey('PROJECT MENU', '← (project / tag name)', 'move the cursor left'),
    Hotkey('PROJECT MENU', 'Backspace / Del (names)', 'delete a character before / after the cursor'),
    Hotkey('PROJECT MENU', 'Ctrl+← / → / Backspace / Del (names)', 'move or delete by word'),
    Hotkey('PROJECT MENU', 'Ctrl+A / E / B (names)', 'move the cursor to start / end / left'),
    Hotkey('PROJECT MENU', 'Ctrl+U / K / W (names)', 'delete to start / end or previous word'),
    Hotkey('PROJECT MENU', 'Ctrl+D / H (names)', 'delete next / previous character'),
    Hotkey('PROJECT MENU', 'P then H', 'toggle hidden status in the browse footer', project_entries=((20, 'h', 'hide footer'),)),
    Hotkey('PROJECT MENU', f'P then {key_label(notes_keymap.PROJECT_VIBE_KEYCODE)}', 'toggle project vibe mode', bindings=(('PROJECT_VIBE_KEYCODE', notes_keymap.PROJECT_VIBE_KEYCODE),), project_entries=((21, key_label(notes_keymap.PROJECT_VIBE_KEYCODE).lower(), 'vibe mode (skip review)'),)),
    Hotkey('PROJECT MENU', 'P then Shift+V', 'explicit override: allow vibe mode on a public repo'),
    Hotkey('PROJECT MENU', f'P then {key_label(notes_keymap.PROJECT_TRELLO_KEYCODE)}', 'bind a Trello board to a workspace', bindings=(('PROJECT_TRELLO_KEYCODE', notes_keymap.PROJECT_TRELLO_KEYCODE),), project_entries=((19, key_label(notes_keymap.PROJECT_TRELLO_KEYCODE).lower(), 'bind Trello board'),)),
    Hotkey('PROJECT MENU', '↑ / ↓ / Enter (Trello)', 'select workspace, organization, or board'),
    Hotkey('PROJECT MENU', '→ (Trello)', 'select workspace, organization, or board'),
    Hotkey('PROJECT MENU', '← / Backspace / Esc (Trello)', 'go back a step; Esc exits'),
    Hotkey('PROJECT MENU', '1…9 / 0 (Trello workspace)', 'select a workspace'),
    Hotkey('PROJECT MENU', 'Del (Trello workspace)', 'unbind the selected workspace'),
    Hotkey('PROJECT MENU', 'P then C', 'show recent project commits', project_entries=((16, 'c', 'commit log'),)),
    Hotkey('PROJECT MENU', 'P then C then R', "refresh the project's commit log"),
    Hotkey('PROJECT MENU', 'P then P / Ctrl+P', 'update project prompt with / without copying', project_entries=((11, 'p', 'system prompt + clipboard'), (12, 'ctrl+p', 'system prompt (no clipboard)'),)),
    Hotkey('PROJECT MENU', 'Esc / ← (project progress)', 'return to project menu'),
    Hotkey('PROJECT MENU', 'Backspace (project progress)', 'return to project menu'),
    Hotkey('PROJECT MENU', 'Enter (project result)', 'return to projects when finished'),
    Hotkey('PROJECT MENU', 'P then I / Ctrl+I', 'copy compressed features / full history', project_entries=((14, 'i', 'compress features list'), (15, 'ctrl+i', 'copy full history'),)),
    Hotkey('PROJECT MENU', 'P then Shift+Z', 'run dispatch skills for this project', project_entries=((13, 'shift+z', 'run dispatch skills here'),)),
    Hotkey('PROJECT MENU', 'P then Alt+↑ / Alt+↓', 'reorder projects and their slots', project_entries=((1, 'alt+↑↓', 'reorder'),)),
    Hotkey('PROJECT MENU', 'P then Ctrl+Alt+↑ / Ctrl+Alt+↓', 'move project to top/bottom', project_entries=((30, 'ctrl+alt+↑↓', 'move to top/bottom'),)),
    Hotkey('PROJECT MENU', f'P then Ctrl+Shift+Alt+{_PROJECT_SLOT_KEYS}', f'set project workspace 1–10{_PROJECT_SLOT_MEANINGS}', project_entries=((23, f'ctrl+shift+alt+{_PROJECT_SLOT_GRID_KEYS}', f'set W{_PROJECT_SLOT_MEANINGS}'),)),
    Hotkey('PROJECT MENU', f'P then Right Ctrl+{_PROJECT_SLOT_KEYS}', f'set project workspace 1–10{_PROJECT_SLOT_MEANINGS}', project_entries=((24, f'rctrl+{_PROJECT_SLOT_GRID_KEYS}', f'set W1–W10{_PROJECT_SLOT_MEANINGS}'),)),
    Hotkey('PROJECT MENU', f'P then Ctrl+Alt+{_MONITOR_LABELS}', f'set the workspace monitor{_MONITOR_MEANINGS}', project_entries=((25, f'ctrl+alt+{_MONITOR_GRID_LABELS}', f'set W# monitor{_MONITOR_MEANINGS}'),)),
    Hotkey('PROJECT MENU', f'P then Ctrl+Alt+{_TILE_LABELS}', f'set the workspace tile edge{_TILE_MEANINGS}', project_entries=((26, f'ctrl+alt+{_TILE_GRID_LABELS}', f'set W# tile{_TILE_MEANINGS}'),)),
    Hotkey('PROJECT MENU', 'P then Ctrl+Shift+Alt+Del', 'clear project workspace', project_entries=((27, 'ctrl+shift+alt+del', 'clear W'),)),
    Hotkey('PROJECT MENU', 'P then Ctrl+Alt+Del', 'clear workspace placement', project_entries=((28, 'ctrl+alt+del', 'clear W# placement'),)),
    Hotkey('PROJECT MENU', 'P then Del', 'delete project after name confirmation', project_entries=((29, 'del', 'delete project'),)),
    # TAGS, GROUPS & FILTERS
    Hotkey('TAGS, GROUPS & FILTERS', 'Shift+G then A / E', 'add / edit a tag'),
    Hotkey('TAGS, GROUPS & FILTERS', '↑ / ↓ (group / tag menus)', 'select a group or tag'),
    Hotkey('TAGS, GROUPS & FILTERS', '← / Esc / Backspace (group / tag)', 'go back'),
    Hotkey('TAGS, GROUPS & FILTERS', '→ / Enter (tag menu)', 'toggle the selected tag'),
    Hotkey('TAGS, GROUPS & FILTERS', f'{_TAG_SLOT_KEYS} (tag menu)', f'toggle tag by slot{_TAG_SLOT_MEANINGS}'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Shift+G then Alt+↑ / Alt+↓', 'reorder tags and their slots'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Shift+G then Alt+← / Alt+→', 'page tag slots'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Shift+G then Del', 'delete the selected tag'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Ctrl+G then A / E', 'add / edit a group'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Enter / Esc (group editor)', 'save group name'),
    Hotkey('TAGS, GROUPS & FILTERS', '← (group editor)', 'discard group name draft'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Space / → / Enter (group members)', 'toggle the highlighted project'),
    Hotkey('TAGS, GROUPS & FILTERS', '↑ / ↓ (group members)', 'select a project'),
    Hotkey('TAGS, GROUPS & FILTERS', '← / Esc / Backspace (group members)', 'go back to groups'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Ctrl+G then → / Enter', 'edit group members'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Space (group members)', 'toggle a project in the group'),
    Hotkey('TAGS, GROUPS & FILTERS', 'Ctrl+G then Del', 'delete the selected group'),
    Hotkey('TAGS, GROUPS & FILTERS', 'S then Tab / Shift+Tab', 'next / previous filter category'),
    Hotkey('TAGS, GROUPS & FILTERS', 'S then Space', 'toggle the selected filter'),
    Hotkey('TAGS, GROUPS & FILTERS', 'S then Del', 'clear all filters'),
    # VIEWS, FILTERS & SEARCH
    Hotkey('VIEWS, FILTERS & SEARCH', 'S', 'open the filter picker (or clear active filters)'),
    Hotkey('VIEWS, FILTERS & SEARCH', 'Ctrl+F', 'toggle search; active notes bypass S filter'),
    Hotkey('VIEWS, FILTERS & SEARCH', '← / → / Home / End (search)', 'move the search cursor'),
    Hotkey('VIEWS, FILTERS & SEARCH', 'Backspace / Del (search)', 'delete a character before / after the cursor'),
    Hotkey('VIEWS, FILTERS & SEARCH', 'Enter / Esc (search)', 'leave search and keep the filter'),
    Hotkey('VIEWS, FILTERS & SEARCH', f'{_PROJECT_SLOT_KEYS} (filter)', f'select a project, group, or tag slot and apply{_PROJECT_SLOT_MEANINGS}'),
    Hotkey('VIEWS, FILTERS & SEARCH', '↑ / ↓ / → (filter)', 'select a row / select and apply it'),
    Hotkey('VIEWS, FILTERS & SEARCH', 'Enter / Esc (filter)', 'apply filter choices'),
    Hotkey('VIEWS, FILTERS & SEARCH', '← / Backspace (filter)', 'cancel filter changes'),
    Hotkey('VIEWS, FILTERS & SEARCH', f'Ctrl+{key_label(notes_keymap.WORKSPACE_FILTER_KEYCODE)}', 'hide tasks with no project here; only this workspace’s projects', bindings=(('WORKSPACE_FILTER_KEYCODE', notes_keymap.WORKSPACE_FILTER_KEYCODE),)),
    Hotkey('VIEWS, FILTERS & SEARCH', f'Ctrl+Shift+{key_label(notes_keymap.WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE)}', 'including tasks with no project tag; workspace projects and untagged', bindings=(('WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE', notes_keymap.WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE),)),
    Hotkey('VIEWS, FILTERS & SEARCH', f'Ctrl+Alt+{key_label(notes_keymap.PROJECT_CYCLE_PREV_KEYCODE)}/{key_label(notes_keymap.PROJECT_CYCLE_NEXT_KEYCODE)}', f'cycle project; Ctrl+{key_label(notes_keymap.WORKSPACE_FILTER_KEYCODE)} limits to workspace; new notes use first workspace project', bindings=(('PROJECT_CYCLE_PREV_KEYCODE', notes_keymap.PROJECT_CYCLE_PREV_KEYCODE), ('PROJECT_CYCLE_NEXT_KEYCODE', notes_keymap.PROJECT_CYCLE_NEXT_KEYCODE),)),
    Hotkey('VIEWS, FILTERS & SEARCH', 'D', 'daily-tasks view'),
    Hotkey('VIEWS, FILTERS & SEARCH', f'{_DAILY_KEY_LABELS} (daily box)', f'mark that daily task done{_DAILY_KEY_MEANINGS}'),
    Hotkey('VIEWS, FILTERS & SEARCH', key_label(notes_keymap.LAST_EDITED_KEYCODE), 'last-edited view across every note', bindings=(('LAST_EDITED_KEYCODE', notes_keymap.LAST_EDITED_KEYCODE),)),
    Hotkey('VIEWS, FILTERS & SEARCH', key_label(notes_keymap.CHRONOTYPE_SORT_KEYCODE), 'chronotype sort: re-order the list around the current energy band', bindings=(('CHRONOTYPE_SORT_KEYCODE', notes_keymap.CHRONOTYPE_SORT_KEYCODE),)),
    Hotkey('VIEWS, FILTERS & SEARCH', 'I', 'project key-features list, or images if no project (Ctrl+I: full history)'),
    Hotkey('VIEWS, FILTERS & SEARCH', 'PgDn', 'archive list'),
    Hotkey('VIEWS, FILTERS & SEARCH', 'Home', 'done / archive list'),
    # GIT
    Hotkey('GIT', f'Ctrl+Shift+{key_label(notes_keymap.UNPUSHED_OVERVIEW_KEYCODE)}', 'show unpushed repos, privacy, branches and last commits', bindings=(('UNPUSHED_OVERVIEW_KEYCODE', notes_keymap.UNPUSHED_OVERVIEW_KEYCODE),)),
    Hotkey('GIT', '← / → (unpushed overview)', 'page through repositories'),
    Hotkey('GIT', 'Esc / Backspace (unpushed overview)', 'close the overview'),
    Hotkey('GIT', f'Ctrl+Shift+{key_label(notes_keymap.UNPUSHED_PUSH_KEYCODE)}', 'instantly push each visible project’s current branch (excludes worktrees)', bindings=(('UNPUSHED_PUSH_KEYCODE', notes_keymap.UNPUSHED_PUSH_KEYCODE),)),
    Hotkey("GIT", f"{key_label(notes_keymap.REVIEW_SUBJECT_KEYCODE)} (review)", "cycle commit subjects", bindings=(("REVIEW_SUBJECT_KEYCODE", notes_keymap.REVIEW_SUBJECT_KEYCODE),)),
    Hotkey('GIT', '  PgUp/PgDn', 'in review: previous / next full diff page (Shift: hunk)'),
    Hotkey('GIT', '  Alt+←/→', 'in review: switch files without checking the current file'),
    Hotkey('GIT', '  ↑/↓', 'in review: move line selection; hold for smooth repeat'),
    Hotkey('GIT', '← (review)', 'previous file / cancel confirmation; close push review'),
    Hotkey('GIT', 'Esc / Backspace (review)', 'close the review'),
    Hotkey('GIT', '  →', 'check file after all pages, advance to next worktree or continue past history'),
    Hotkey('GIT', '  Enter', 'in review: finish / confirm Done / push after all files are checked'),
    Hotkey('GIT', 'Alt+↑ / Alt+↓ (review)', 'switch review session'),
    Hotkey('GIT', 'Ctrl+Alt+↑ / Ctrl+Alt+↓ (review)', 'switch review worktree'),
    Hotkey('GIT', 'Ctrl+↑ / Ctrl+↓ (review)', 'switch CLI worktrees, otherwise scroll faster'),
    Hotkey('GIT', f'Ctrl+{key_label(notes_keymap.REVIEW_SKIP_WORKTREE_KEYCODE)} (review)',
           'next worktree without checking or submitting the current one',
           bindings=(('REVIEW_SKIP_WORKTREE_KEYCODE', notes_keymap.REVIEW_SKIP_WORKTREE_KEYCODE),)),
    Hotkey('GIT', 'Ctrl+wheel (review)', 'scroll the worktree list, otherwise scroll faster'),
    Hotkey('GIT', 'Ctrl+Shift+↑ / Ctrl+Shift+↓ (review)', 'jump to file start / end'),
    Hotkey('GIT', 'Ctrl+Shift+E (review)', 'open repository and file in Grok Build or Cursor'),
    Hotkey("GIT", f"{key_label(notes_keymap.REVIEW_AGENT_KEYCODE)} (review)", "focus the agent terminal", bindings=(("REVIEW_AGENT_KEYCODE", notes_keymap.REVIEW_AGENT_KEYCODE),)),
    Hotkey("GIT", f"{key_label(notes_keymap.REVIEW_DECLINE_KEYCODE)} (review)", "decline file · Enter commits revert · Esc cancels", bindings=(("REVIEW_DECLINE_KEYCODE", notes_keymap.REVIEW_DECLINE_KEYCODE),)),
    Hotkey('GIT', f'Ctrl+Super+{key_label(notes_keymap.REVIEW_RETURN_KEYCODE)}', 'return to review from the editor or agent', bindings=(('REVIEW_RETURN_KEYCODE', notes_keymap.REVIEW_RETURN_KEYCODE),)),
    Hotkey('GIT', f'  {key_label(notes_keymap.REVIEW_PUSH_KEYCODE)} (side menu)', "push this checkout's commits without moving the task to Done", bindings=(('REVIEW_PUSH_KEYCODE', notes_keymap.REVIEW_PUSH_KEYCODE),)),
    Hotkey('GIT', '  Enter (no Git history)', 'confirm Done without Git review; Esc cancels'),
    Hotkey('GIT', '← / Backspace / Esc (Done)', 'keep task in progress; Esc closes review'),
    Hotkey('GIT', '  Left Alt+Enter (review)', 'skip walkthrough, then confirm push (F4 also closes)'),
    Hotkey('GIT', '  Ctrl+Enter (F3 / queue)', 'skip this CLI session, request its pushes, advance or close'),
        Hotkey('GIT', ' Ctrl+Left Alt+Enter (taskbar queue)', 'skip all queued reviews, confirm twice, then push'),
    Hotkey('GIT', '  Ctrl+Enter (F4 review)', 'skip review, then confirm Done; leaves Git changes in place'),
    Hotkey('GIT', f'{key_label(notes_keymap.REVIEW_PUBLISHED_KEYCODE)} (F4 review)', 'view the published task diff in read-only mode', bindings=(('REVIEW_PUBLISHED_KEYCODE', notes_keymap.REVIEW_PUBLISHED_KEYCODE),)),
    Hotkey('GIT', f'{key_label(notes_keymap.REVIEW_CLOSE_KEYCODE)} (final stack review)', 'close the session separately when Enter defaults to push', bindings=(('REVIEW_CLOSE_KEYCODE', notes_keymap.REVIEW_CLOSE_KEYCODE),)),
    Hotkey('GIT', f'{key_label(notes_keymap.QUEUED_REVIEW_OPEN_KEYCODE)} (queued review hint)', 'focus the next review terminal and open its diff', bindings=(('QUEUED_REVIEW_OPEN_KEYCODE', notes_keymap.QUEUED_REVIEW_OPEN_KEYCODE),)),
    Hotkey('GIT', 'Esc (queued review hint)', 'dismiss the hint without changing the queue'),
    Hotkey('GIT', 'P / Enter (stack push review)', 'push the reviewed default-branch history or queue it until earlier reviews are ready'),
    Hotkey('GIT', 'Ctrl+Alt+P', 'instantly push each verified-private project’s current branch'),
    Hotkey('GIT', f'{key_label(notes_keymap.WORKTREE_MERGE_KEYCODE)}', 'merge primary/master into the highlighted in-progress worktree', bindings=(('WORKTREE_MERGE_KEYCODE', notes_keymap.WORKTREE_MERGE_KEYCODE),)),
    Hotkey('GIT', 'Shift+O', 'merge primary/master into every in-progress worktree'),
    Hotkey('GIT', f'P then {key_label(notes_keymap.CLONE_MENU_KEYCODE)}', 'GitHub clone browser (default owner mikaeltorni; Space multi-select)', bindings=(('CLONE_MENU_KEYCODE', notes_keymap.CLONE_MENU_KEYCODE),), project_entries=((18, key_label(notes_keymap.CLONE_MENU_KEYCODE).lower(), 'clone GitHub repos'),)),
    Hotkey('GIT', f'P then {key_label(notes_keymap.PROJECT_ACTIVITY_LOG_KEYCODE)}', 'GitHub star and fork activity log', bindings=(('PROJECT_ACTIVITY_LOG_KEYCODE', notes_keymap.PROJECT_ACTIVITY_LOG_KEYCODE),), project_entries=((17, key_label(notes_keymap.PROJECT_ACTIVITY_LOG_KEYCODE).lower(), 'GitHub activity log'),)),
    Hotkey('GIT', 'Enter / Esc / ← / Backspace (activity)', 'return to projects from GitHub activity'),
    Hotkey('GIT', 'R (clone browser)', 'refresh GitHub repository list'),
    Hotkey('GIT', '↑ / ↓ (clone lists)', 'select a repository or favourite owner'),
    Hotkey('GIT', 'Space / → (clone browser)', 'select repositories / clone selection'),
    Hotkey('GIT', 'Enter / Esc (clone owner)', 'load owner / cancel editing'),
    Hotkey('GIT', '↑ / ↓ / Enter (merge picker)', 'choose an agent to fix conflicts'),
    Hotkey('GIT', 'Esc / ← (merge picker)', 'cancel agent selection; leave merge as is'),
    Hotkey('GIT', 'R (clone setup)', 'randomize project colour'),
    Hotkey('GIT', '↑ / ↓ / Tab (clone setup)', 'switch project name / label field'),
    Hotkey('GIT', 'Enter / Esc (clone setup)', 'save project / skip this repository'),
    Hotkey('GIT', 'Enter / → (clone favourites)', 'load selected owners'),
    Hotkey('GIT', 'Esc / ← / Backspace (clone lists)', 'go back to the previous clone screen'),
    Hotkey('GIT', 'Esc (clone progress)', 'return while cloning continues in background'),
    Hotkey('GIT', '← / Backspace (clone progress)', 'return while cloning continues in background'),
    Hotkey('GIT', '← / → / Home / End (clone owner)', 'move the cursor'),
    Hotkey('GIT', 'Backspace / Del (clone owner)', 'delete a character before / after the cursor'),
    Hotkey('GIT', 'Ctrl+→ / Backspace / Del (clone owner)', 'move or delete by word'),
    Hotkey('GIT', 'Ctrl+A / E / B (clone owner)', 'move the cursor to start / end / left'),
    Hotkey('GIT', 'Ctrl+U / K / W (clone owner)', 'delete to start / end or previous word'),
    Hotkey('GIT', 'Ctrl+D / H (clone owner)', 'delete next / previous character'),
    Hotkey('GIT', 'Ctrl+V (clone owner)', 'paste an owner into the editor'),
    Hotkey('GIT', 'L (clone browser)', 'link the local checkout to the project'),
    Hotkey('GIT', 'A / Del (clone favourites)', 'add current / remove selected favourite'),
    Hotkey('GIT', 'Space (clone favourites)', 'select owners to load'),
    Hotkey('GIT', '  O / Ctrl+V / F', 'in clone menu: edit owner / paste owner / favourite owners'),
    Hotkey('GIT', '  D', 'in clone menu: show/hide repos already on disk'),
    Hotkey('GIT', '  Enter (clone)', 'progress window + assign project id (ACC/PA-style label)'),
    # ARCHIVE & DONE LISTS
    Hotkey('ARCHIVE & DONE LISTS', '→', 'paste the old note text back'),
    Hotkey('ARCHIVE & DONE LISTS', 'R', 'recover the note into the active list'),
    Hotkey('ARCHIVE & DONE LISTS', 'Shift+R (done)', 'continue its session at the next reset'),
    Hotkey('ARCHIVE & DONE LISTS', 'Del', 'delete archive after confirmation / remove done immediately'),
    Hotkey('ARCHIVE & DONE LISTS', 'PgDn', 'back from the archive list'),
    Hotkey('ARCHIVE & DONE LISTS', 'Home / ← / Esc', 'back to the active list'),
    Hotkey('ARCHIVE & DONE LISTS', '← / Esc / Backspace (secondary lists)', 'return from daily, done, or archive to active notes'),
)


def build_help_sections(hotkeys: Sequence[Hotkey], terminal: bool = False) -> tuple[HelpSection, ...]:
    """Group shortcut definitions for the F1 renderer.

    Parameters: hotkeys - ordered shortcut definitions; terminal - select terminal help.
    Returns: categorized help sections in first-seen order.
    """
    print(f"hotkeys={hotkeys}, terminal={terminal}")
    groups: dict[str, list[HelpEntry]] = {}
    for hotkey in hotkeys:
        if terminal and not hotkey.terminal:
            continue
        category = "TERMINAL INTERACTION" if terminal else hotkey.category
        action = hotkey.terminal_action if terminal and hotkey.terminal_action else hotkey.action
        groups.setdefault(category, []).append(HelpEntry(hotkey.keys, action))
    result = tuple(HelpSection(title, tuple(entries)) for title, entries in groups.items())
    print(result)
    return result


def build_project_help(hotkeys: Sequence[Hotkey]) -> tuple[HelpEntry, ...]:
    """Build the compact project-menu grid from shared shortcut definitions.

    Parameters: hotkeys - shortcut definitions with optional project grid entries.
    Returns: project-menu entries ordered for the compact grid.
    """
    print(f"hotkeys={hotkeys}")
    items = sorted((item for hotkey in hotkeys for item in hotkey.project_entries), key=lambda item: item[0])
    result = tuple(HelpEntry(keys, action) for _, keys, action in items)
    print(result)
    return result
