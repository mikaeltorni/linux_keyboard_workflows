"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): handle4.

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


def _impl_NotesInputMixin__handle_compose(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool, meta_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Handle a key while composing a new note.

    Args:
        event: The pressed/autorepeated key event.
        shift_down: Shift keycodes currently held.
        ctrl_down: Whether Ctrl is held (word/line editing shortcuts).
        alt_down: Whether Alt is held for unrelated compose chords.
        caps_lock: Whether Caps Lock is toggled on.
        meta_down: Whether Super/Meta is held (Super+1-0 applies the agent
            preset in that slot to the draft, mirroring the browse list and
            inline text editor).
        left_ctrl_down: Whether Left Ctrl is held (project bank 1–10);
            omitted callers infer it from Ctrl/Right Ctrl.
        right_ctrl_down: Whether Right Ctrl is held (project bank 11–20).

    Returns:
        A route decision for the key.
    """
    code = _handle_compose_0(self, event, shift_down, ctrl_down, alt_down, caps_lock, meta_down, left_ctrl_down, right_ctrl_down)
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        # Shift+Enter inserts a real line break so multi-line notes are
        # composed and edited inline; plain Enter still saves, so the two
        # never collide.
        if shift_down:
            self._editor.insert("\n")
            self.logger.info("notes_mode.py:compose_newline")
            self.overlay.update(self._render_compose())
            return False, None, None
        # Alt+Enter saves exactly like Enter and then immediately runs the
        # browse list's Alt+Enter send on the note that was just written, so
        # a draft reaches an agent without a save/reopen/press-again detour.
        return self._save_compose(send_to_agent=alt_down)
    # Esc behaves like Enter: persist the draft (or edit) instead of
    # discarding it, so the user never loses the note being written.
    if code == _facade().ecodes.KEY_ESC:
        return self._save_compose()
    if ctrl_down and code in _facade().PRIORITY_KEYS:
        priority = _facade().PRIORITY_KEYS[code]
        self._compose_priority = (
            None if self._compose_priority == priority else priority
        )
        self.logger.info(
            "notes_mode.py:compose_priority",
            priority=self._compose_priority,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    if (
        ctrl_down
        and not alt_down
        and not shift_down
        and not meta_down
        and code == _facade().COMPOSE_PIN_KEYCODE
    ):
        self._compose_pinned = not self._compose_pinned
        self.logger.info(
            "notes_mode.py:compose_pin", pinned=self._compose_pinned
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    if ctrl_down and code == _facade().ecodes.KEY_T:
        popup_kind = None
        if self._event_value is not None:
            if self._notify_before_value is None:
                self._notify_before_value = _facade().timedelta(hours=1)
                self._notify_before_field = 0
                self._compose_notify = True
                self._compose_time_focus = "notify_before"
                popup_kind = "notify_before"
                self.logger.info("notes_mode.py:compose_notify_before_added")
            else:
                self._notify_before_value = None
                self._notify_before_field = 0
                self._compose_notify = True
                self._recompute_compose_time_focus()
                self.logger.info("notes_mode.py:compose_notify_before_removed")
        elif self._deadline_value is None:
            self._deadline_value = (
                _facade().datetime.now().astimezone() + _facade().timedelta(hours=1)
            ).replace(second=0, microsecond=0)
            self._deadline_field = 0
            self._compose_notify = True
            self._compose_time_focus = "deadline"
            popup_kind = "deadline"
            self.logger.info(
                "notes_mode.py:compose_deadline_added",
                deadline=self._deadline_value.isoformat(),
            )
        else:
            self._deadline_value = None
            self._deadline_field = 0
            self._compose_notify = True
            self._recompute_compose_time_focus()
            self.logger.info("notes_mode.py:compose_deadline_removed")
        if popup_kind is not None:
            return self._open_date_editor_popup(popup_kind, origin="compose")
        self.overlay.update(self._render_compose())
        return False, None, None
    if ctrl_down and code == _facade().ecodes.KEY_Y:
        popup_kind = None
        if self._schedule_value is None:
            self._schedule_value = _facade().timedelta(hours=1)
            self._schedule_field = 0
            self._compose_time_focus = "schedule"
            popup_kind = "schedule"
            self.logger.info("notes_mode.py:compose_schedule_added")
        else:
            self._schedule_value = None
            self._schedule_field = 0
            self._recompute_compose_time_focus()
            self.logger.info("notes_mode.py:compose_schedule_removed")
        if popup_kind is not None:
            return self._open_date_editor_popup(popup_kind, origin="compose")
        self.overlay.update(self._render_compose())
        return False, None, None
    # Plain I remains ordinary note text. Ctrl+I opens the draft image
    # manager, avoiding a collision with typing "i" in the editor.
    if ctrl_down and code == _facade().ecodes.KEY_I:
        return self._open_images_for_compose()
    if ctrl_down and code == _facade().ecodes.KEY_V:
        if self._event_value is None:
            self._event_value = (
                _facade().datetime.now().astimezone() + _facade().timedelta(hours=1)
            ).replace(second=0, microsecond=0)
            self._event_field = 0
            self._deadline_value = None
            self._deadline_field = 0
            self._compose_time_focus = "event"
            self.logger.info(
                "notes_mode.py:compose_event_added",
                event_date=self._event_value.isoformat(),
            )
            return self._open_date_editor_popup("event", origin="compose")
        else:
            self._event_value = None
            self._event_field = 0
            self._notify_before_value = None
            self._notify_before_field = 0
            self._recompute_compose_time_focus()
            self.logger.info("notes_mode.py:compose_event_removed")
        self.overlay.update(self._render_compose())
        return False, None, None
    # Ctrl+Shift+D flags the note being written as a recurring daily task
    # (moved off bare Ctrl+D, which now duplicates a selected note in the
    # browse list). The [DAILY] badge appears at the start of the compose
    # line; pressing it again clears the flag.
    if ctrl_down and shift_down and code == _facade().ecodes.KEY_D:
        self._compose_daily = not self._compose_daily
        self.logger.info(
            "notes_mode.py:compose_daily", daily=self._compose_daily
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    # Bare Ctrl+D is a no-op swallow in compose mode: it must not type "d"
    # into the editor (the line editor would delete the char after the
    # caret), so it is consumed without doing anything.
    if ctrl_down and code == _facade().ecodes.KEY_D:
        return False, None, None
    if ctrl_down and code == _facade().ecodes.KEY_K:
        # Toggle autonomous night mode: when on, the launched/handed-off
        # agent is told to finish the work without asking the user any
        # architecture or approach questions.
        self._compose_night_mode = not self._compose_night_mode
        self.logger.info(
            "notes_mode.py:compose_night_mode",
            night_mode=self._compose_night_mode,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    if (
        ctrl_down
        and not alt_down
        and not shift_down
        and code == _facade().CANNOT_ONE_AGENT_KEYCODE
    ):
        # Toggle "cannot be done with one agent" on the draft: robot+stop
        # badge in the compose line; send-to-agent after save will confirm.
        # Blocked when the draft's project default already forces the mark.
        if self._project_cannot_one_agent(self._compose_project):
            return self._show_cannot_one_override_popup()
        self._compose_cannot_one_agent = not self._compose_cannot_one_agent
        self.logger.info(
            "notes_mode.py:compose_cannot_one_agent",
            cannot_one_agent=self._compose_cannot_one_agent,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    if ctrl_down and code == _facade().ecodes.KEY_P:
        return self._enter_project_menu("compose")
    if ctrl_down and code == _facade().ecodes.KEY_U:
        return self._enter_agent_preset_pick()
    # Alt+K / Alt+L fast-cycle the draft's agent model across every
    # provider, mirroring the browse-list shortcut, so the note being
    # written can change model/provider without opening the Ctrl+U preset
    # picker. The Alt requirement is explicit: plain k/l must keep typing
    # into the note text.
    if alt_down and code in (_facade().MODEL_CYCLE_BACK_KEYCODE, _facade().MODEL_CYCLE_FWD_KEYCODE):
        direction = "back" if code == _facade().MODEL_CYCLE_BACK_KEYCODE else "forward"
        return self._cycle_compose_model(direction)
    # Alt+Backspace clears the draft's agent model+provider in one press,
    # mirroring :meth:`_clear_selected_model` for the browse list. Plain
    # Backspace must keep deleting a character in the note text, so the Alt
    # requirement is explicit.
    if alt_down and code == _facade().MODEL_CLEAR_KEYCODE:
        return self._clear_compose_model()
    # Alt+I / Alt+O skip the draft's provider back/forward, mirroring the
    # browse-list shortcut and sharing its keycode constants so a future
    # remap changes both menus at once. Same explicit Alt requirement:
    # plain i/o must keep typing into the note text.
    if alt_down and code in (
        _facade().MODEL_PROVIDER_BACK_KEYCODE,
        _facade().MODEL_PROVIDER_FWD_KEYCODE,
    ):
        direction = (
            "back" if code == _facade().MODEL_PROVIDER_BACK_KEYCODE else "forward"
        )
        return self._skip_compose_provider(direction)
    # Alt+, / Alt+. nudge the draft's reasoning effort down/up one rung,
    # mirroring the browse-list shortcut. Same explicit Alt requirement:
    # plain comma/dot must keep typing into the note text.
    if alt_down and code in (
        _facade().REASONING_EFFORT_DOWN_KEYCODE,
        _facade().REASONING_EFFORT_UP_KEYCODE,
    ):
        direction = "down" if code == _facade().REASONING_EFFORT_DOWN_KEYCODE else "up"
        return self._nudge_compose_reasoning_effort(direction)
    if ctrl_down and shift_down and code == _facade().ecodes.KEY_G:
        return self._enter_tag_menu("compose")
    # Super+digit applies the agent preset in that slot to the draft,
    # mirroring the browse list and inline text editor so the model slot is
    # reachable the same way in every note-text context. Kept off Shift+digit
    # (which types "!" "@" …) and checked before the Ctrl/Alt digit slots so
    # a lone Super never falls through to project/tag assignment or typing.
    if (
        meta_down
        and not ctrl_down
        and not alt_down
        and code in _facade()._PROJECT_DIGIT_SLOTS
    ):
        return self._apply_compose_agent_preset_by_slot(_facade()._PROJECT_DIGIT_SLOTS[code])
    # Alt+digit quick-tags before the Ctrl+digit project assignment: both
    # share the number row, and a held Alt must not be swallowed into a
    # project slot (Ctrl+Alt+1 would also type "!" if editing). Mirrors the
    # browse-list Alt+digit quick-tag so the editor works the same way.
    if code in _facade()._ALT_DIGIT_SLOTS and alt_down:
        return self._assign_compose_tag_by_slot(_facade()._ALT_DIGIT_SLOTS[code])
    if ctrl_down and code in _facade()._PROJECT_DIGIT_SLOTS:
        # Left Ctrl → projects 1–10; Right Ctrl alone → 11–20; both → Left.
        left_ctrl = (
            ctrl_down and not right_ctrl_down
            if left_ctrl_down is None
            else left_ctrl_down
        )
        slot = _facade().project_quick_assign_slot(
            _facade()._PROJECT_DIGIT_SLOTS[code],
            left_ctrl_down=left_ctrl,
            right_ctrl_down=right_ctrl_down,
        )
        self.logger.info(
            "notes_mode.py:compose_project_slot_bank",
            digit_slot=_facade()._PROJECT_DIGIT_SLOTS[code],
            absolute_slot=slot,
            left_ctrl=left_ctrl,
            right_ctrl=right_ctrl_down,
        )
        return self._assign_compose_project_by_slot(slot)
    if ctrl_down and code == _facade().ecodes.KEY_N and (
        self._deadline_value is not None or self._notify_before_value is not None
    ):
        self._compose_notify = not self._compose_notify
        self.logger.info(
            "notes_mode.py:compose_notification",
            enabled=self._compose_notify,
        )
        self.overlay.update(self._render_compose())
        return False, None, None
    if alt_down and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        direction = -1 if code == _facade().ecodes.KEY_LEFT else 1
        focus = self._compose_time_focus
        if focus == "notify_before" and self._notify_before_value is not None:
            self._notify_before_field = (
                self._notify_before_field + direction
            ) % len(self._notify_before_fields)
        elif focus == "event" and self._event_value is not None:
            self._event_field = (
                self._event_field + direction
            ) % len(self._event_fields)
        elif focus == "deadline" and self._deadline_value is not None:
            self._deadline_field = (
                self._deadline_field + direction
            ) % len(self._deadline_fields)
        elif focus == "schedule" and self._schedule_value is not None:
            self._schedule_field = (
                self._schedule_field + direction
            ) % len(self._schedule_fields)
        self.overlay.update(self._render_compose())
        return False, None, None
    if alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        amount = 1 if code == _facade().ecodes.KEY_UP else -1
        focus = self._compose_time_focus
        if focus == "notify_before" and self._notify_before_value is not None:
            field = self._notify_before_fields[self._notify_before_field]
            self._notify_before_value = self._adjust_notify_before_duration(
                self._notify_before_value, field, amount
            )
            self.logger.info(
                "notes_mode.py:compose_notify_before_adjusted",
                field=field,
                minute_step=_facade().NOTIFY_BEFORE_MINUTE_STEP,
                notify_before=str(self._notify_before_value),
            )
        elif focus == "event" and self._event_value is not None:
            field = self._event_fields[self._event_field]
            self._event_value = self._adjust_datetime(
                self._event_value, field, amount
            )
            self.logger.info(
                "notes_mode.py:compose_event_adjusted",
                field=field,
                event_date=self._event_value.isoformat(),
            )
        elif focus == "deadline" and self._deadline_value is not None:
            field = self._deadline_fields[self._deadline_field]
            self._deadline_value = self._adjust_datetime(
                self._deadline_value, field, amount
            )
            self.logger.info(
                "notes_mode.py:compose_deadline_adjusted",
                field=field,
                deadline=self._deadline_value.isoformat(),
            )
        elif focus == "schedule" and self._schedule_value is not None:
            field = self._schedule_fields[self._schedule_field]
            self._schedule_value = self._adjust_duration(
                self._schedule_value, field, amount
            )
            self.logger.info(
                "notes_mode.py:compose_schedule_adjusted",
                field=field,
                schedule=str(self._schedule_value),
            )
        self.overlay.update(self._render_compose())
        return False, None, None
    # Up/Down move the caret between lines of a multi-line note. At the
    # first line (Up) or last line (Down) the editor reports the move as
    # unhandled, so the arrow falls through to peeking the saved notes list
    # while the current draft is held for return — preserving the peek
    # gesture for single-line notes.
    if code in (_facade().ecodes.KEY_DOWN, _facade().ecodes.KEY_UP) and not ctrl_down:
        if self._editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_compose())
            return False, None, None
        return self._browse_from_compose(from_top=code == _facade().ecodes.KEY_DOWN)
    if self._editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_compose())
        return False, None, None
    _handle_compose_1(self, event, shift_down, ctrl_down, alt_down, caps_lock, meta_down, left_ctrl_down, right_ctrl_down, code)
    return False, None, None


def _handle_compose_0(self, event, shift_down, ctrl_down, alt_down, caps_lock, meta_down, left_ctrl_down, right_ctrl_down):
    """Chunk 0 of _impl_NotesInputMixin__handle_compose (extracted per SRP).

    Parameters: self, event, shift_down, ctrl_down, alt_down, caps_lock, meta_down, left_ctrl_down, right_ctrl_down.
    Returns: code.
    """
    code = event.code
    return code



def _handle_compose_1(self, event, shift_down, ctrl_down, alt_down, caps_lock, meta_down, left_ctrl_down, right_ctrl_down, code):
    """Chunk 1 of _impl_NotesInputMixin__handle_compose (extracted per SRP).

    Parameters: self, event, shift_down, ctrl_down, alt_down, caps_lock, meta_down, left_ctrl_down, right_ctrl_down, code.
    Returns: None.
    """
    if not ctrl_down:
        char = self._resolve_char(code, shift_down, caps_lock)
        if char:
            self._editor.insert(char)
            self.overlay.update(self._render_compose())



def _impl_NotesInputMixin__handle_filter(self, event: InputEvent, shift_down: set[int]):
    """Route keys inside the unified filter menu."""
    code = event.code
    category, _label = _facade()._FILTER_CATEGORY_LABELS[self._filter_category]
    rows = self._filter_rows_for_category(category)
    last = max(len(rows) - 1, 0)
    if code == _facade().ecodes.KEY_TAB:
        if shift_down:
            self._filter_category = (
                len(_facade()._FILTER_CATEGORY_LABELS) - 1
                if self._filter_category <= 0
                else self._filter_category - 1
            )
        else:
            self._filter_category = (
                0
                if self._filter_category >= len(_facade()._FILTER_CATEGORY_LABELS) - 1
                else self._filter_category + 1
            )
        self._filter_cursor = 0
        self.overlay.update(self._render_filter())
        return False, None, None
    if code == _facade().ecodes.KEY_UP:
        self._filter_cursor = last if self._filter_cursor <= 0 else self._filter_cursor - 1
        self.overlay.update(self._render_filter())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN:
        self._filter_cursor = 0 if self._filter_cursor >= last else self._filter_cursor + 1
        self.overlay.update(self._render_filter())
        return False, None, None
    if code == _facade().ecodes.KEY_SPACE:
        if self._filter_cursor < len(rows):
            row_id, _name, kind = rows[self._filter_cursor]
            self._toggle_filter_row(category, row_id, kind)
        self.overlay.update(self._render_filter())
        return False, None, None
    if code in _facade()._PROJECT_DIGIT_SLOTS and category in ("projects", "groups", "tags"):
        slot = _facade()._PROJECT_DIGIT_SLOTS[code]
        # rows[0] = clear, rows[1] = none (untagged); items follow.
        items = rows[2:]
        if slot < len(items):
            row_id, _name, kind = items[slot]
            self._toggle_filter_row(category, row_id, kind, ensure_present=True)
            return self._apply_filters()
        return False, None, None
    if code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        if self._filter_cursor < len(rows):
            row_id, _name, kind = rows[self._filter_cursor]
            if kind == "clear":
                self._set_filter_for_category(category, set(), draft=True)
            else:
                self._toggle_filter_row(category, row_id, kind, ensure_present=True)
        return self._apply_filters()
    if code == _facade().ecodes.KEY_DELETE:
        return self._clear_all_filters()
    if code == _facade().ecodes.KEY_ESC:
        return self._apply_filters()
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_BACKSPACE):
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    return False, None, None


def _impl_NotesInputMixin__handle_group(self, event: InputEvent):
    """Route keys inside the group management submenu."""
    code = event.code
    if code == _facade().ecodes.KEY_UP and self._groups:
        last_group = len(self._groups) - 1
        self._group_cursor = (
            last_group if self._group_cursor <= 0 else self._group_cursor - 1
        )
        self.overlay.update(self._render_group_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and self._groups:
        last_group = len(self._groups) - 1
        self._group_cursor = (
            0 if self._group_cursor >= last_group else self._group_cursor + 1
        )
        self.overlay.update(self._render_group_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_A:
        return self._enter_group_config(None)
    if code == _facade().ecodes.KEY_E and self._groups:
        return self._enter_group_config(self._groups[self._group_cursor].id)
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._groups
    ):
        return self._enter_group_members(self._groups[self._group_cursor].id)
    if code == _facade().ecodes.KEY_DELETE and self._groups:
        return self._delete_selected_group()
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_group_menu()
    return False, None, None


def _impl_NotesInputMixin__handle_group_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the group name editor."""
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._save_group_config()
    if code == _facade().ecodes.KEY_ESC:
        # Esc commits the edit like Enter, then leaves; an unsavable
        # (blank-name) draft still exits cleanly instead of trapping.
        self._save_group_config()
        if self.mode == "group_config":
            self.mode = "group"
            self.overlay.update(self._render_group_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_LEFT and not ctrl_down:
        # Plain Left still backs out to the group submenu without saving;
        # Ctrl+Left falls through to the LineEditor for word-left motion.
        self.mode = "group"
        self.overlay.update(self._render_group_menu())
        return False, None, None
    if self._group_name_editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_group_config())
        return False, None, None
    char = self._resolve_char(code, shift_down, caps_lock)
    if char is not None:
        self._group_name_editor.insert(char)
        self.overlay.update(self._render_group_config())
    return False, None, None


def _impl_NotesInputMixin__handle_dispatch_skills(self, event: InputEvent):
    """Route keys inside the dispatchable-skill picker.

    ↑↓ move, space/→ toggle the highlighted skill (pick order is preserved
    so the prompt lists skills in the order the user chose them), Enter
    saves the selection onto the note, and Esc/←/Backspace discard it. Both
    exits return to the browse view.

    Args:
        event: Key-down event to route.

    Returns:
        A no-consume route decision.
    """
    code = event.code
    rows = len(self._dispatch_skill_catalog)
    if code == _facade().ecodes.KEY_UP and rows:
        last = rows - 1
        self._dispatch_skill_cursor = (
            last
            if self._dispatch_skill_cursor <= 0
            else self._dispatch_skill_cursor - 1
        )
        self.overlay.update(self._render_dispatch_skills())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and rows:
        last = rows - 1
        self._dispatch_skill_cursor = (
            0
            if self._dispatch_skill_cursor >= last
            else self._dispatch_skill_cursor + 1
        )
        self.overlay.update(self._render_dispatch_skills())
        return False, None, None
    if code in (_facade().ecodes.KEY_SPACE, _facade().ecodes.KEY_RIGHT) and rows:
        name = self._dispatch_skill_catalog[self._dispatch_skill_cursor].name
        if name in self._dispatch_skill_picked:
            self._dispatch_skill_picked.remove(name)
        else:
            self._dispatch_skill_picked.append(name)
        self.overlay.update(self._render_dispatch_skills())
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._save_dispatch_skills()
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_BACKSPACE):
        return self._cancel_dispatch_skills()
    return False, None, None


def _impl_NotesInputMixin__handle_dispatch_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
    """Route keys inside the note-less dispatch-run picker.

    ↑↓ move the row cursor and Space toggles the highlighted row, so the
    two stages (skills, then projects) are multi-select. Shift+↑/↓ toggles
    the current row *and* steps, which is how contiguous ranges are picked
    without leaving the home row. Because the same overlay also hosts a
    free-text context line, plain characters type into it and ←/→ (plus
    Home/End, Ctrl+←/→ for word motion) drive the text caret — stage
    navigation is Enter (forward) and Esc (back) only. Shift+Space types a
    literal space so the toggle key stays available.

    Args:
        event: Key-down event to route.
        shift_down: Shift keycodes currently held.
        ctrl_down: Whether Ctrl is held (word-wise caret motion).
        caps_lock: Whether Caps Lock is active (character resolution).

    Returns:
        A no-consume route decision.
    """
    code = event.code
    shift = bool(shift_down)
    rows = self._dispatch_prompt_row_count()
    if code == _facade().ecodes.KEY_ESC:
        if self._dispatch_prompt_stage == "projects":
            # Step back to the skill stage with the picks intact.
            self._dispatch_prompt_stage = "skills"
            self._dispatch_prompt_cursor = 0
            self.overlay.update(self._render_dispatch_prompt())
            return False, None, None
        scoped = self._dispatch_prompt_scoped
        self.log_entry(
            "notes_mode.py__cancel_dispatch_prompt",
            skills=list(self._dispatch_prompt_skills),
            projects=len(self._dispatch_prompt_projects),
            scoped=scoped,
        )
        self._clear_dispatch_prompt()
        if scoped and self._projects:
            # Scoped runs are entered from the project submenu, so Esc
            # hands the user back there instead of the browse list.
            self.mode = "project"
            self.overlay.update(self._render_project_menu())
            return False, None, None
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._advance_dispatch_prompt()
    if code == _facade().ecodes.KEY_UP and rows:
        if shift:
            self._toggle_dispatch_prompt_row()
        self._dispatch_prompt_cursor = (
            rows - 1
            if self._dispatch_prompt_cursor <= 0
            else self._dispatch_prompt_cursor - 1
        )
        self.overlay.update(self._render_dispatch_prompt())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and rows:
        if shift:
            self._toggle_dispatch_prompt_row()
        self._dispatch_prompt_cursor = (
            0
            if self._dispatch_prompt_cursor >= rows - 1
            else self._dispatch_prompt_cursor + 1
        )
        self.overlay.update(self._render_dispatch_prompt())
        return False, None, None
    if code == _facade().ecodes.KEY_TAB and rows:
        # Tab also toggles: a familiar "check this one" key that never
        # collides with the free-text line.
        self._toggle_dispatch_prompt_row()
        self.overlay.update(self._render_dispatch_prompt())
        return False, None, None
    if code == _facade().ecodes.KEY_SPACE and not shift and rows:
        self._toggle_dispatch_prompt_row()
        self.overlay.update(self._render_dispatch_prompt())
        return False, None, None
    # -- free-text context line ---------------------------------------
    # The same LineEditor the command and compose overlays use, so caret
    # motion and the readline deletions behave identically here.
    if self._dispatch_prompt_editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_dispatch_prompt())
        return False, None, None
    char = (
        " "
        if code == _facade().ecodes.KEY_SPACE
        else self._resolve_char(code, shift_down, caps_lock)
    )
    if char:
        self._dispatch_prompt_editor.insert(char)
        self.overlay.update(self._render_dispatch_prompt())
    return False, None, None


def _impl_NotesInputMixin__handle_group_members(self, event: InputEvent):
    """Route keys inside the group project membership picker."""
    code = event.code
    rows = len(self._projects)
    if code == _facade().ecodes.KEY_UP and self._projects:
        last = rows - 1
        self._group_member_cursor = (
            last if self._group_member_cursor <= 0 else self._group_member_cursor - 1
        )
        self.overlay.update(self._render_group_members())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and self._projects:
        last = rows - 1
        self._group_member_cursor = (
            0 if self._group_member_cursor >= last else self._group_member_cursor + 1
        )
        self.overlay.update(self._render_group_members())
        return False, None, None
    if code == _facade().ecodes.KEY_SPACE and self._projects and self._group_members_id:
        project = self._projects[self._group_member_cursor]
        self.store.toggle_group_project(self._group_members_id, project.id)
        self._groups = self.store.read_groups()
        self.overlay.update(self._render_group_members())
        return False, None, None
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._projects
        and self._group_members_id
    ):
        project = self._projects[self._group_member_cursor]
        self.store.toggle_group_project(self._group_members_id, project.id)
        self._groups = self.store.read_groups()
        self.overlay.update(self._render_group_members())
        return False, None, None
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.mode = "group"
        self.overlay.update(self._render_group_menu())
        return False, None, None
    return False, None, None


def _impl_NotesInputMixin__handle_tag(self, event: InputEvent, alt_down: bool):
    """Route keys inside the tag selector submenu.

    ↑/↓ move the selector, Alt+↑/↓ reorder the list (renumbering the
    quick-assign slots), →/Enter toggle the tag on the note, 1-9/0 toggle by
    slot number, a adds a new tag, e edits the selected one, Del/Backspace
    delete the highlighted tag (and untag every note), and ←/Esc go back
    without changes. Tags reuse the project submenu's colour component, so
    there is no separate repo option.
    """
    code = event.code
    page_count = _facade()._slot_page_count(len(self._tags))
    # Alt+←/→ pages the quick-assign slots when the tag list overflows one
    # page; it runs before the plain ←/Esc back handler so a held Alt never
    # leaves the submenu. Cycling wraps and parks the selector on the first
    # row of the new page. (Alt+↑/↓ stays reserved for reordering below.)
    if (
        alt_down
        and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT)
        and page_count > 1
    ):
        step = -1 if code == _facade().ecodes.KEY_LEFT else 1
        self._tag_page = (self._tag_page + step) % page_count
        self._tag_cursor = min(
            self._tag_page * _facade()._SLOT_PAGE_SIZE, len(self._tags) - 1
        )
        self.overlay.update(self._render_tag_menu())
        return False, None, None
    if alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN) and self._tags:
        moved = self._tags[self._tag_cursor]
        offset = -1 if code == _facade().ecodes.KEY_UP else 1
        self._tags = self.store.move_tag(moved.id, offset)
        self._tag_cursor = next(
            (i for i, t in enumerate(self._tags) if t.id == moved.id), 0
        )
        self._tag_page = _facade()._slot_page_for_index(self._tag_cursor)
        self.overlay.update(self._render_tag_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_UP and self._tags:
        last_tag = len(self._tags) - 1
        self._tag_cursor = last_tag if self._tag_cursor <= 0 else self._tag_cursor - 1
        self._tag_page = _facade()._slot_page_for_index(self._tag_cursor)
        self.overlay.update(self._render_tag_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and self._tags:
        last_tag = len(self._tags) - 1
        self._tag_cursor = 0 if self._tag_cursor >= last_tag else self._tag_cursor + 1
        self._tag_page = _facade()._slot_page_for_index(self._tag_cursor)
        self.overlay.update(self._render_tag_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_A:
        return self._enter_tag_config(None)
    if code == _facade().ecodes.KEY_E and self._tags:
        return self._enter_tag_config(self._tags[self._tag_cursor].id)
    if code in _facade()._ALT_DIGIT_SLOTS:
        index = self._tag_page * _facade()._SLOT_PAGE_SIZE + _facade()._ALT_DIGIT_SLOTS[code]
        if index < len(self._tags):
            return self._toggle_tag(self._tags[index].id)
        return False, None, None
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._tags
    ):
        return self._toggle_tag(self._tags[self._tag_cursor].id)
    # Delete alone removes the highlighted tag definition; Backspace backs
    # out of the submenu like Left/Esc. This matches every sibling submenu
    # (project, group, repo, worktree, agent presets) where Backspace is a
    # non-destructive "back" — the tag menu previously deleted on Backspace,
    # so a user backing out as usual would silently drop a tag.
    if code == _facade().ecodes.KEY_DELETE:
        return self._delete_selected_tag()
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_tag_menu()
    return False, None, None


def _impl_NotesInputMixin__handle_tag_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the tag config submenu.

    Reuses the project config component verbatim (name field + R/G/B color
    fields, r rerolls all three channels) so tags and projects share one
    colour picker. The only difference is the persisted store call
    (``add_tag``/``update_tag`` instead of ``add_project``/``update_project``),
    and that tags have no git-repository binding, so there is no repo key.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._save_tag_config()
    if code == _facade().ecodes.KEY_ESC:
        # Esc commits the edit like Enter, then leaves; an unsavable
        # (blank-name) draft still exits cleanly instead of trapping.
        self._save_tag_config()
        if self.mode == "tag_config":
            self.mode = "tag"
            self.overlay.update(self._render_tag_menu())
        return False, None, None
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        step = -1 if code == _facade().ecodes.KEY_UP else 1
        self._tag_field = (self._tag_field + step) % len(_facade()._PROJECT_CONFIG_FIELDS)
        self.overlay.update(self._render_tag_config())
        return False, None, None
    if self._tag_field == 0:
        if self._tag_name_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_tag_config())
            return False, None, None
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None:
            self._tag_name_editor.insert(char)
            self.overlay.update(self._render_tag_config())
        return False, None, None
    if code == _facade().ecodes.KEY_R:
        self._tag_color = [_facade().random.randint(0, 255) for _ in range(3)]
        self.log_entry(
            "notes_mode.py__randomize_tag_color",
            color=_facade()._color_hex(tuple(self._tag_color)),
        )
        self.overlay.update(self._render_tag_config())
        return False, None, None
    channel = self._tag_field - 1
    value = self._tag_color[channel]
    if code == _facade().ecodes.KEY_LEFT:
        self._tag_color[channel] = (value - 1) % 256
    elif code == _facade().ecodes.KEY_RIGHT:
        self._tag_color[channel] = (value + 1) % 256
    elif code == _facade().ecodes.KEY_BACKSPACE:
        self._tag_color[channel] = value // 10
    else:
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None and char.isdigit():
            appended = value * 10 + int(char)
            self._tag_color[channel] = (
                appended if appended <= 255 else int(char)
            )
    self.overlay.update(self._render_tag_config())
    return False, None, None


