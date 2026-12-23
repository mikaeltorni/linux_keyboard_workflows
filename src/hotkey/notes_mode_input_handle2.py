"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): handle2.

The facade notes_mode_input.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import random
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import cast
from evdev import InputEvent, ecodes
from ..notes.project_unpushed import UnpushedPushCandidate
from .notes_keymap import (
    _ALT_DIGIT_SLOTS,
    _DAILY_NUMPAD_SLOTS,
    _MONITOR_DIGIT_SLOTS,
    _PROJECT_DIGIT_SLOTS,
    _SLOT_PAGE_SIZE,
    _TILE_MODE_KEYS,
    _slot_page_count,
    _slot_page_for_index,
    BENCH_REVEAL_KEYCODE,
    BENCH_TOGGLE_KEYCODE,
    BRAIN_DUMP_KEYCODE,
    CANNOT_ONE_AGENT_KEYCODE,
    COMPOSE_PIN_KEYCODE,
    CHRONOTYPE_KEYCODE,
    CHRONOTYPE_SORT_KEYCODE,
    CLONE_MENU_KEYCODE,
    CODEX_INSTANCE_KEYCODE,
    CODEX_INSTANCE_QUICK_DIGITS,
    PROJECT_CODEX_INSTANCE_KEYCODE,
    PROJECT_REORDER_DIRECTIONS,
    PROJECT_ACTIVITY_LOG_KEYCODE,
    DATE_EDITOR_POPUP_KEYCODE,
    GOAL_REFINEMENT_KEYCODE,
    TASK_SPLIT_KEYCODE,
    BACKLOG_REVIEW_KEYCODE,
    TASK_SPLIT_REPROMPT_KEYCODE,
    TRANSFER_COMPACT_TOGGLE_KEYCODE,
    TRANSFER_CONTINUE_KEYCODE,
    HELP_KEYCODE,
    HELP_SEARCH_KEYCODE,
    INLINE_EDIT_HELP_KEYCODE,
    LAST_EDITED_KEYCODE,
    MERGE_PROJECT_KEYCODE,
    MODEL_CLEAR_KEYCODE,
    MODEL_CYCLE_BACK_KEYCODE,
    MODEL_CYCLE_FWD_KEYCODE,
    MODEL_PROVIDER_BACK_KEYCODE,
    MODEL_PROVIDER_FWD_KEYCODE,
    NOTE_EDIT_KEYCODE,
    ORIGINAL_RESTORE_KEYCODE,
    PRIORITY_KEYS,
    PROMPT_COPY_KEYCODE,
    PROJECT_CYCLE_NEXT_KEYCODE,
    PROJECT_CYCLE_PREV_KEYCODE,
    PROJECT_TRELLO_KEYCODE,
    PROJECT_VIBE_KEYCODE,
    project_quick_assign_slot,
    REASONING_EFFORT_DOWN_KEYCODE,
    REASONING_EFFORT_UP_KEYCODE,
    RENAME_PROJECT_KEYCODE,
    RECURRING_TAB_KEYCODE,
    TIMELINE_CYCLE_NEXT_KEYCODE,
    TIMELINE_CYCLE_PAST_KEYCODE,
    TODO_DONE_KEYCODE,
    UNPUSHED_PUSH_KEYCODE,
    UNPUSHED_OVERVIEW_KEYCODE,
    WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE,
    WORKTREE_MERGE_KEYCODE,
    WORKSPACE_FILTER_KEYCODE,
)
from .notes_mode_datephrase import (
    DATE_PHRASE_KEYCODE,
)
from .notes_mode_constants import (
    _color_hex,
    _EVENT_WEEKDAY_KEYCODES,
    _FILTER_CATEGORY_LABELS,
    _PROJECT_CONFIG_FIELDS,
    _PROJECT_CONFIG_FIELDS_WITH_LABEL,
    CONFIRM_OVERLAY_COLOR,
    NOTES_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    RouteDecision,
)

from ..lazy_facade import facade_loader
from .notes_key_routing import route_key
from .notes_view_keys import VIEW_KEY_HANDLERS, view_key_press

_facade = facade_loader(__package__, "notes_mode_input")


def _impl_NotesInputMixin__handle_view(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool=False, meta_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Handle a key while browsing the list.

    Parameters: self - controller; event - evdev event; shift_down - held Shift keys; ctrl_down - Ctrl state; alt_down - Alt state; meta_down - Super state; left_ctrl_down - left Ctrl state; right_ctrl_down - right Ctrl state.
    Returns: the input routing decision.
    """
    key = view_key_press(
        self, event, shift_down, ctrl_down, alt_down, meta_down,
        left_ctrl_down, right_ctrl_down,
    )
    return route_key(self, VIEW_KEY_HANDLERS, key)


def _impl_NotesInputMixin__handle_search(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
    """Route keys while the temporary Ctrl+F search box is open.

    Plain characters and Space append to the query; readline-style
    Left/Right/Home/End/Backspace/Delete move and edit the caret. Esc or
    Enter leaves the box: with an empty query it is dismissed entirely, with a
    non-empty query the search stays applied and the filtered list is shown
    behind it. A second Ctrl+F toggles the box too.
    """
    code = event.code
    # A second Ctrl+F closes the box without disturbing an applied query.
    if ctrl_down and code == _facade().ecodes.KEY_F:
        return self._toggle_search()
    # Esc leaves the box. An empty query dismisses the search entirely; a
    # non-empty one is kept applied and the filtered list is shown behind it.
    # Backspace is handled below as a character deletion (not a close).
    if code == _facade().ecodes.KEY_ESC:
        if not self._search_query:
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    # Enter applies the current query (if any) and returns to the list.
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    # Readline-style caret motion; the list never moves while typing.
    if code == _facade().ecodes.KEY_LEFT:
        self._search_caret = max(0, self._search_caret - 1)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_RIGHT:
        self._search_caret = min(len(self._search_query), self._search_caret + 1)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_HOME:
        self._search_caret = 0
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_END:
        self._search_caret = len(self._search_query)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_BACKSPACE:
        if self._search_caret > 0:
            self._search_query = (
                self._search_query[: self._search_caret - 1]
                + self._search_query[self._search_caret :]
            )
            self._search_caret -= 1
        self._reload_active_lists()
        self.cursor = 0
        self.revealed = len(self.notes)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_DELETE:
        if self._search_caret < len(self._search_query):
            self._search_query = (
                self._search_query[: self._search_caret]
                + self._search_query[self._search_caret + 1 :]
            )
        self._reload_active_lists()
        self.cursor = 0
        self.revealed = len(self.notes)
        self.overlay.update(self._render_view())
        return False, None, None
    # Space and any resolved character append at the caret, then refilter.
    char = " " if code == _facade().ecodes.KEY_SPACE else self._resolve_char(
        code, shift_down, caps_lock
    )
    if char:
        self._search_query = (
            self._search_query[: self._search_caret]
            + char
            + self._search_query[self._search_caret :]
        )
        self._search_caret += len(char)
        self._reload_active_lists()
        self.cursor = 0
        self.revealed = len(self.notes)
        self.overlay.update(self._render_view())
    return False, None, None


