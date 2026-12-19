"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): handle.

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

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_input (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_input module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_input')


def _impl_NotesInputMixin__handle_date_editor_popup(self, event: InputEvent, *, ctrl_down: bool, shift_down: set[int], caps_lock: bool=False):
    """Route plain-arrow and action keys while the date popup is visible.

    The popup intentionally has no Alt-dependent controls: arrow keys move
    between fields and change the focused value directly. Browse changes
    are persisted through the shared time-field helpers; compose changes
    remain in the draft until the note is saved.
    """
    popup = self._date_editor_popup
    if popup is None:
        return False, None, None
    code = event.code
    kind = str(popup["kind"])
    if popup.get("prompt_active"):
        # The typed date prompt owns every key (including Esc/Enter and the
        # letters the field editor uses) until it is applied or cancelled.
        return self._handle_date_phrase_prompt(
            event,
            shift_down=shift_down,
            ctrl_down=ctrl_down,
            caps_lock=caps_lock,
        )
    if not ctrl_down and not shift_down and code == _facade().DATE_PHRASE_KEYCODE:
        return self._open_date_phrase_prompt()
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._close_date_editor_popup()
    if code == _facade().DATE_EDITOR_POPUP_KEYCODE:
        return self._close_date_editor_popup()
    if ctrl_down and code == _facade().ecodes.KEY_T and kind in {
        "deadline",
        "notify_before",
    }:
        if kind == "deadline":
            self._deadline_value = None
            if popup.get("origin") == "view":
                entry = self._entry_at_unified_index(self.cursor)
                if entry is not None:
                    self._active_store_for_cursor().update_deadline_at(
                        self._store_index(self.cursor), None
                    )
                    self._reload_active_selection(entry.id)
        else:
            self._notify_before_value = None
            if popup.get("origin") == "view":
                entry = self._entry_at_unified_index(self.cursor)
                if entry is not None:
                    self._active_store_for_cursor().update_notify_before_at(
                        self._store_index(self.cursor), None
                    )
                    self._reload_active_selection(entry.id)
        self._recompute_compose_time_focus()
        return self._close_date_editor_popup()
    if kind == "event" and ctrl_down and code == _facade().ecodes.KEY_E:
        if popup.get("origin") == "compose":
            self._event_value = None
            self._event_end_value = None
            self._notify_before_value = None
            self._recompute_compose_time_focus()
        else:
            self._remove_event()
        return self._close_date_editor_popup()
    if kind == "event" and not ctrl_down and not shift_down and code in (
        _facade().ecodes.KEY_TAB,
        _facade().ecodes.KEY_E,
    ):
        if popup.get("origin") == "view":
            # Reuse the browse implementation so a new end is seeded at
            # start + 1h and written to the selected note immediately.
            self._toggle_event_end_editing()
        elif self._event_editing_end:
            self._event_editing_end = False
            self._event_field = 0
        elif self._event_value is not None:
            self._event_end_value = (
                self._event_value + _facade().timedelta(hours=1)
            ).replace(second=0, microsecond=0)
            self._event_editing_end = True
            self._event_field = 0
        popup["editing_end"] = self._event_editing_end
        popup["field"] = self._event_field
        self._refresh_date_editor_popup()
        return False, None, None
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        fields = {
            "event": self._event_fields,
            "deadline": self._deadline_fields,
            "notify_before": self._notify_before_fields,
            "schedule": self._schedule_fields,
        }[kind]
        direction = -1 if code == _facade().ecodes.KEY_LEFT else 1
        popup["field"] = (int(popup["field"]) + direction) % len(fields)
        if kind == "event":
            self._event_field = int(popup["field"])
        elif kind == "deadline":
            self._deadline_field = int(popup["field"])
        elif kind == "notify_before":
            self._notify_before_field = int(popup["field"])
        else:
            self._schedule_field = int(popup["field"])
        self._refresh_date_editor_popup()
        return False, None, None
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self._date_editor_adjust(1 if code == _facade().ecodes.KEY_UP else -1)
        self._refresh_date_editor_popup()
        return False, None, None
    if kind != "event" and not ctrl_down and not shift_down:
        digit = {
            _facade().ecodes.KEY_0: 0,
            _facade().ecodes.KEY_1: 1,
            _facade().ecodes.KEY_2: 2,
            _facade().ecodes.KEY_3: 3,
            _facade().ecodes.KEY_4: 4,
            _facade().ecodes.KEY_5: 5,
            _facade().ecodes.KEY_6: 6,
            _facade().ecodes.KEY_7: 7,
            _facade().ecodes.KEY_8: 8,
            _facade().ecodes.KEY_9: 9,
        }.get(code)
        if digit is not None:
            self._date_editor_type_digit(digit)
            return False, None, None
    if code == _facade().ecodes.KEY_DELETE:
        if kind == "event":
            if popup.get("editing_end"):
                if popup.get("origin") == "view":
                    self._active_store_for_cursor().update_event_end_at(
                        self._store_index(self.cursor), None
                    )
                self._event_end_value = None
                popup["editing_end"] = False
                popup["field"] = 0
                self._event_editing_end = False
                self._event_field = 0
                self._refresh_date_editor_popup()
                return False, None, None
            self._remove_event()
        elif kind == "deadline":
            self._deadline_value = None
            if popup.get("origin") == "view":
                entry = self._entry_at_unified_index(self.cursor)
                if entry is not None:
                    self._active_store_for_cursor().update_deadline_at(
                        self._store_index(self.cursor), None
                    )
                    self._reload_active_selection(entry.id)
        elif kind == "notify_before":
            self._notify_before_value = None
            if popup.get("origin") == "view":
                entry = self._entry_at_unified_index(self.cursor)
                if entry is not None:
                    self._active_store_for_cursor().update_notify_before_at(
                        self._store_index(self.cursor), None
                    )
                    self._reload_active_selection(entry.id)
        else:
            self._schedule_value = None
            if popup.get("origin") == "view":
                entry = self._entry_at_unified_index(self.cursor)
                if entry is not None:
                    self._active_store_for_cursor().update_schedule_at(
                        self._store_index(self.cursor), None
                    )
                    self._sync_schedule_collection(entry.id)
                    self._reload_active_selection(entry.id)
        return self._close_date_editor_popup()
    if kind == "event" and not ctrl_down and not shift_down:
        if code in _facade()._EVENT_WEEKDAY_KEYCODES:
            self._toggle_event_weekday(_facade()._EVENT_WEEKDAY_KEYCODES[code])
            self._refresh_date_editor_popup()
            return False, None, None
        if code == _facade().ecodes.KEY_0:
            self._clear_event_recurrence()
            self._refresh_date_editor_popup()
            return False, None, None
        if code in (_facade().ecodes.KEY_M, _facade().ecodes.KEY_Y):
            self._toggle_event_frequency(
                "monthly" if code == _facade().ecodes.KEY_M else "yearly"
            )
            self._refresh_date_editor_popup()
            return False, None, None
        if code == _facade().ecodes.KEY_W:
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None and entry.is_recurring():
                # Hand ownership to the recurrence popup before showing
                # it; otherwise the modal date gate would consume its
                # next key instead of the recurrence-window handler.
                self._date_editor_popup = None
                self.mode = "view"
                self._reset_event_editor_state()
                if self.confirm_overlay is not None:
                    self._hide_confirm_popup()
                return self._open_recurrence_window_prompt(entry)
    if kind == "schedule" and ctrl_down and code == _facade().ecodes.KEY_Y:
        self._schedule_value = None
        if popup.get("origin") == "view":
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None:
                self._active_store_for_cursor().update_schedule_at(
                    self._store_index(self.cursor), None
                )
                self._sync_schedule_collection(entry.id)
                self._reload_active_selection(entry.id)
        self._recompute_compose_time_focus()
        return self._close_date_editor_popup()
    self._refresh_date_editor_popup()
    return False, None, None


