"""Shared imports and constants for tests/test_notes_mode_*.py (split from tests/test_notes_mode.py)."""


from src.hotkey.notes_agent_launch import AGENT_STARTUP_INSTRUCTIONS


STARTUP_SUFFIX = "\n\n" + AGENT_STARTUP_INSTRUCTIONS



import time


"""Tests for NotesModeController: browse, paginate, compose, select."""



import calendar


import json


import os


import random


import subprocess


from datetime import datetime, timedelta, timezone


from pathlib import Path


from types import SimpleNamespace


from unittest.mock import ANY, MagicMock, patch



import pytest


from evdev import ecodes



from src.hotkey.notes_mode import (
    ACC_MAIN_CHECKOUT_WORKTREE_LABEL,
    BRAIN_DUMP_OVERLAY_COLOR,
    CHRONOTYPE_SORT_KEYCODE,
    LAST_EDITED_KEYCODE,
    NOTES_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    NotesModeController,
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    PHRASE_AUTOMATION_NOTES_FILE_ENV,
    TODO_DONE_KEYCODE,
    TODO_QUICK_OVERLAY_COLOR,
    _REASONING_EFFORT_LEVELS,
    _agent_launch_env,
    _default_agent_launcher,
    discover_git_repos,
    is_under_shared_worktrees_store,
    main_checkout_for_path,
    resolve_default_project_checkout,
    sanitize_agent_title,
    visible_rows_for_primary_monitor,
)


from src.hotkey.notes_mode_codex_instance import ACC_CODEX_INSTANCE_ENV


from src.notes.browse_filter import BrowseFilterState


from src.notes.date_phrase import (
    STATUS_OK,
    STATUS_UNPARSED,
    DatePhraseResult,
)


from src.notes.notes_store import TRANSFER_NOTE_SYSTEM_TAG, NotesStore


from src.notes.backup import create_notes_backup


from src.notes.goal_refinement import (
    GoalRefinedNote,
    GoalRefinementProgress,
    GoalRefinementResult,
)


from src.notes.workflow_notifier import CORNER, IN_PROGRESS_RGB, DONE_RGB, WorkflowNotifier


from src.notes.copy_notifier import NotesCopyNotifier


from src.notes.chat_handoff import (
    GOAL_READ_INSTRUCTION,
    NIGHT_MODE_PROMPT_SUFFIX,
    RETRY_CONTEXT_HEADER,
)


from src.notes.card_images import CardImageManager


from src.notes.dispatch_skills import skill_invocation


from src.overlay.notes_display import (
    AGE_COLUMN_GAP,
    AGE_FIELD_WIDTH,
    AI_REWRITTEN_BACKGROUND_HEX,
    BENCHED_BACKGROUND_HEX,
    DEADLINE_BG_ROW_MARKER,
    deadline_background_hex,
    HIDDEN_PROJECT_ROW_MARKER,
    HIDDEN_PROJECT_TEXT_COLOR,
    NOTIFYING_BACKGROUND_HEX,
    PRIORITY_ROW_MARKERS,
    PRIORITY_TEXT_COLORS,
    PROJECT_ROW_MARKER,
    RED_FG_END,
    RED_FG_MARKER,
    TAG_ROW_MARKER,
    TAG_NAME_TERMINATOR,
    build_agent_config_badge,
    build_night_mode_badge,
    build_pin_badge,
    NIGHT_MODE_MARKER,
    PIN_MARKER,
    format_notes_overlay_text,
    format_progress_bar,
    notes_overlay_window_width_px,
    notes_overlay_markup,
    required_content_width_px,
    selected_line_visible_in_viewport,
)


from src.hotkey.notes_help import HELP_SECTIONS


from src.hotkey.notes_keymap import (
    DATE_PHRASE_PROMPT_KEYCODE,
    HELP_KEYCODE,
    HELP_SEARCH_KEYCODE,
)


from tests.test_overlay_helper_placement import _make_reusable_overlay




_TYPING_KEYS = {
    ecodes.KEY_A: "a",
    ecodes.KEY_B: "b",
    ecodes.KEY_C: "c",
    ecodes.KEY_D: "d",
    ecodes.KEY_E: "e",
    ecodes.KEY_F: "f",
    ecodes.KEY_G: "g",
    ecodes.KEY_H: "h",
    ecodes.KEY_I: "i",
    ecodes.KEY_J: "j",
    ecodes.KEY_K: "k",
    ecodes.KEY_L: "l",
    ecodes.KEY_M: "m",
    ecodes.KEY_N: "n",
    ecodes.KEY_O: "o",
    ecodes.KEY_P: "p",
    ecodes.KEY_Q: "q",
    ecodes.KEY_R: "r",
    ecodes.KEY_S: "s",
    ecodes.KEY_T: "t",
    ecodes.KEY_U: "u",
    ecodes.KEY_V: "v",
    ecodes.KEY_W: "w",
    ecodes.KEY_X: "x",
    ecodes.KEY_Y: "y",
    ecodes.KEY_Z: "z",
    ecodes.KEY_SPACE: " ",
}




_SHIFT = {ecodes.KEY_LEFTSHIFT}




_SHIPPED_BASE_WIDTH = 640


_SHIPPED_WRAP = 12


_SHIPPED_MONITOR = 1920


_PIXELS_PER_CHAR = 8.0




_MAIN_BROWSE_HINT_TOKENS = (
    "↑↓-move",
    "space/shift+↑↓-select",
    "←new",
    "s-filter",
    "x-expand",
    "home-done",
    "esc-close",
    "F1-hotkeys",
)




_ARCHIVE_HINT_TOKENS = (
    "↑↓-move",
    "→paste",
    "del-delete(confirm)",
    "x-expand",
    "PgDn-back",
    "home/←-back",
    "esc-back",
    "F1-hotkeys",
)



_DONE_HINT_TOKENS = (
    "↑↓-move",
    "→paste",
    "del-drop",
    "x-expand",
    "home/←-back",
    "esc-back",
    "F1-hotkeys",
)



_FILTER_PICKER_HINT_TOKENS = (
    "tab-category",
    "↑↓-move",
    "space-toggle",
    "→/enter-apply",
    "1-9,0-show slot",
    "del-clear all",
    "←/esc-back",
)



_COMPOSE_HINT_TOKENS = (
    "↑/↓ move lines",
    "Ctrl+H/M/L priority",
    "Ctrl+J pin",
    "Ctrl+P project",
    "LCtrl+1-0 / RCtrl+11-20",
    "Ctrl+Shift+D daily",
    "Ctrl+Shift+G tag",
    "Alt+1-0 tag slot",
    "Ctrl+T add time",
    "Ctrl+V add event",
    "Shift+Enter newline",
    "Enter/Esc save",
)




# -- Unified browse filter (S) ---------------------------------------------

_FILTER_CATEGORY_INDEX = {
    "projects": 0,
    "groups": 1,
    "tags": 2,
    "harness": 3,
    "model": 4,
    "effort": 5,
}




_FAKE_WORKTREES = [
    ("/repo/.claude/worktrees/wt-new", "wt-new-idea", 2_000_000_000),
    ("/repo", "master", 1_900_000_000),
    ("/repo/.claude/worktrees/wt-old", "", 0),
]
