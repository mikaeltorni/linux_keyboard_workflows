"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): handle6.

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
from ..key_routing import route_key
from .notes_project_keys import PROJECT_KEY_HANDLERS, ProjectKeyPress

_facade = facade_loader(__package__, "notes_mode_input")


def _impl_NotesInputMixin__handle_project(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False, shift_down: set[int] | None=None, left_alt_down: bool | None=None, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False, meta_down: bool=False):
    """Route keys inside the project selector submenu.

    ↑/↓ move the selector, Alt+↑/↓ reorder one row, Ctrl+Alt+↑/↓
    reorder to the top/bottom, →/Enter assign, and 1-9/0 assign a slot.
    Left Ctrl+Left Shift+Left Alt+1-9/0 and Right Ctrl+1-9/0 assign a
    workspace, a adds a new project, F2 edits the selected one, Del arms a
    red type-the-project-name confirmation that removes the definition (and
    strips note/group/filter refs) only when the typed name matches exactly,
    N opens the deterministic repository rename editor (Notes tag unchanged),
    M arms a merge of the highlighted project (pick destination then
    confirm popup; Esc cancels with no data change), p generates/updates
    its NOTES-repo system-prompt Markdown and copies the body to the
    clipboard, Ctrl+P updates without clipboard, i compresses the project's
    notes into a comprehensive key-features list (Qwen Flash) on the
    clipboard, Ctrl+I copies the full raw project history without LLM
    compression, Shift+Z runs dispatch skills against the highlighted
    project (skills → context → launch, no project stage), and
    ←/Esc/Backspace go back without changes.

    Parameters: self - Notes controller; event - key event; alt_down - Alt state;
        ctrl_down - Ctrl state; shift_down - held Shift keys; left_alt_down - Left Alt state;
        left_ctrl_down - Left Ctrl state; right_ctrl_down - Right Ctrl state; meta_down - Super state.
    Returns: the routing decision for the pressed key.
    """
    key = ProjectKeyPress(
        event=event,
        code=event.code,
        alt_down=alt_down,
        ctrl_down=ctrl_down,
        shift_down=shift_down,
        left_alt=alt_down if left_alt_down is None else left_alt_down,
        left_ctrl=(
            ctrl_down and not right_ctrl_down
            if left_ctrl_down is None
            else left_ctrl_down
        ),
        right_ctrl_down=right_ctrl_down,
        meta_down=meta_down,
        shifts=shift_down or set(),
        # Destination pick for merge: only navigation + Enter/Esc so assign,
        # delete, and edit cannot run mid-flow.
        pending_merge=self._pending_project_merge,
    )
    return route_key(self, PROJECT_KEY_HANDLERS, key)


def _impl_NotesInputMixin__handle_github_activity(self, event: InputEvent):
    """Close the read-only GitHub activity log back to projects.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    if event.code in (
        _facade().ecodes.KEY_LEFT,
        _facade().ecodes.KEY_ESC,
        _facade().ecodes.KEY_BACKSPACE,
        _facade().ecodes.KEY_ENTER,
        _facade().ecodes.KEY_KPENTER,
    ):
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_merge_confirmation(self, event: InputEvent):
    """Resolve or cancel the project-merge confirmation popup.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    code = event.code
    pending = self._pending_project_merge
    if pending is None or pending.get("stage") != "confirm":
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        decision = self._execute_project_merge()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_ESC:
        decision = self._cancel_project_merge()
        print("decision=<route>")
        return decision
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_delete_confirmation(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Resolve, cancel, or edit the type-name project delete confirmation.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    code = event.code
    pending = self._pending_project_delete
    if pending is None:
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        typed = self._project_delete_name_editor.buffer
        expected = pending["name"]
        if typed != expected:
            self.log_entry(
                "notes_mode.py__project_delete_name_mismatch",
                project_id=pending["id"],
                typed_len=len(typed),
                expected_len=len(expected),
            )
            # Stay open: silent failure of the delete attempt.
            self._show_project_delete_confirm_popup()
            decision = False, None, None
            print("decision=<route>")
            return decision
        decision = self._execute_project_delete()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_ESC:
        self.log_entry(
            "notes_mode.py__cancel_project_delete",
            project_id=pending["id"],
        )
        self._pending_project_delete = None
        self._project_delete_name_editor.reset("")
        self._hide_confirm_popup()
        self.overlay.update(self._render_project_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if self._project_delete_name_editor.apply_editing_key(code, ctrl_down):
        self._show_project_delete_confirm_popup()
        decision = False, None, None
        print("decision=<route>")
        return decision
    char = self._resolve_char(code, shift_down, caps_lock)
    if char is not None:
        self._project_delete_name_editor.insert(char)
        self._show_project_delete_confirm_popup()
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_export(self, event: InputEvent):
    """Handle the project-export compress progress/result screen.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    if event.code in (
        _facade().ecodes.KEY_LEFT,
        _facade().ecodes.KEY_ESC,
        _facade().ecodes.KEY_BACKSPACE,
    ) or (
        not self._project_export_running
        and event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
    ):
        self.mode = "project"
        self.overlay.set_color(_facade().NOTES_OVERLAY_COLOR)
        self.overlay.update(self._render_project_menu())
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_prompt(self, event: InputEvent):
    """Handle the project-prompt progress/result screen.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    if event.code in (
        _facade().ecodes.KEY_LEFT,
        _facade().ecodes.KEY_ESC,
        _facade().ecodes.KEY_BACKSPACE,
    ) or (
        not self._project_prompt_running
        and event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
    ):
        self.mode = "project"
        self.overlay.set_color(_facade().NOTES_OVERLAY_COLOR)
        self.overlay.update(self._render_project_menu())
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_original_restore_confirmation(self, event):
    """Resolve or cancel a pending F9 restore-original confirmation.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    code = event.code
    pending = self._pending_original_restore
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        self._pending_original_restore = None
        self._hide_confirm_popup()
        if pending is not None:
            store = _facade().cast("NotesStore", pending["store"])
            note_id = _facade().cast(str, pending["id"])
            restored = store.restore_original_by_id(note_id)
            self.log_entry(
                "notes_mode.py__confirm_original_restore",
                note_id=note_id,
                restored=restored is not None,
            )
        self._refresh_after_mutation(self.list_kind not in ("active", "daily"))
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.log_entry("notes_mode.py__cancel_original_restore")
        self._pending_original_restore = None
        self._hide_confirm_popup()
        self.overlay.update(self._render_view())
        decision = False, None, None
        print("decision=<route>")
        return decision
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_goal_refinement(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool):
    """Route clarification entry and text-only acceptance keys.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; alt_down - alt down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down} caps_lock={caps_lock}")
    code = event.code
    if self._goal_refinement_running:
        if self._goal_refinement_applying:
            decision = False, None, None
            print("decision=<route>")
            return decision
        if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
            self._cancel_goal_generation()
            self._return_from_backlog_action()
        decision = False, None, None
        print("decision=<route>")
        return decision
    result = self._goal_refinement_result
    if result is None:
        decision = False, None, None
        print("decision=<route>")
        return decision
    if result.status == "questions":
        if code in (_facade().ecodes.KEY_ESC,):
            self._return_from_backlog_action()
            decision = False, None, None
            print("decision=<route>")
            return decision
        if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            answers = self._goal_answer_editor.buffer.strip()
            if answers:
                self._queue_goal_generation(answers)
            decision = False, None, None
            print("decision=<route>")
            return decision
        if self._goal_answer_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_goal_refinement())
            decision = False, None, None
            print("decision=<route>")
            return decision
        if not ctrl_down and not alt_down:
            char = self._resolve_char(code, shift_down, caps_lock)
            if char:
                self._goal_answer_editor.insert(char)
                self.overlay.update(self._render_goal_refinement())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if result.status == "ready":
        if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            self._goal_accept_enter_held = True
            self._queue_goal_apply()
            decision = False, None, None
            print("decision=<route>")
            return decision
        elif code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
            self._return_from_backlog_action()
            decision = False, None, None
            print("decision=<route>")
            return decision
        self.overlay.update(self._render_goal_refinement())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ENTER):
        self._return_from_backlog_action()
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_task_split(self, event: InputEvent):
    """Accept a ready split with Enter or close it without changing notes.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    if self._task_split_running:
        if self._task_split_applying:
            decision = False, None, None
            print("decision=<route>")
            return decision
        if event.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
            self._task_split_request_id += 1
            self._task_split_running = False
            self._task_split_result = None
            self._return_from_backlog_action()
        decision = False, None, None
        print("decision=<route>")
        return decision
    if (
        self._task_split_result is not None
        and self._task_split_result.status == "ready"
        and event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
    ):
        self._goal_accept_enter_held = True
        self._queue_task_split_apply()
        decision = False, None, None
        print("decision=<route>")
        return decision
    if (
        self._task_split_result is not None
        and self._task_split_result.status == "ready"
        and event.code == _facade().TASK_SPLIT_REPROMPT_KEYCODE
    ):
        decision = self._open_task_split_prompt()
        print("decision=<route>")
        return decision
    if event.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
        self._task_split_request_id += 1
        self._task_split_running = False
        self._task_split_result = None
        self._return_from_backlog_action()
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_backlog_review(self, event: InputEvent, ctrl_down: bool, alt_down: bool, shift_down: set[int]):
    """Navigate the captured todo queue or start one AI review action.

    Parameters: self - notes controller; event - private press; ctrl_down - ctrl down state; alt_down - alt down state; shift_down - shift down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> ctrl_down={ctrl_down} alt_down={alt_down} shift_down={shift_down}")
    code = event.code
    if code == _facade().ecodes.KEY_ESC:
        self._backlog_review_active = False
        self._return_from_backlog_action()
        self.logger.info("notes_mode.py:backlog_review_closed")
    elif not ctrl_down and not alt_down and not shift_down:
        if code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            self._backlog_review_index = min(
                self._backlog_review_index + 1, len(self._backlog_review_entries)
            )
            self.logger.info(
                "notes_mode.py:backlog_review_moved",
                position=self._backlog_review_index,
            )
            self.overlay.update(self._render_backlog_review())
        elif code == _facade().ecodes.KEY_LEFT:
            self._backlog_review_index = max(0, self._backlog_review_index - 1)
            self.logger.info(
                "notes_mode.py:backlog_review_moved",
                position=self._backlog_review_index,
            )
            self.overlay.update(self._render_backlog_review())
        elif (target := self._backlog_review_target()) is not None:
            if code == _facade().GOAL_REFINEMENT_KEYCODE:
                decision = self._start_goal_refinement(target)
                print("decision=<route>")
                return decision
            if code == _facade().TASK_SPLIT_KEYCODE:
                decision = self._start_task_split(target)
                print("decision=<route>")
                return decision
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_task_split_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool):
    """Edit, submit, or cancel the centered task-split revision prompt.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; alt_down - alt down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down} caps_lock={caps_lock}")
    code = event.code
    if code == _facade().ecodes.KEY_ESC:
        self._hide_confirm_popup()
        self.mode = "task_split"
        self.overlay.update(self._render_task_split())
        self.logger.info("notes_mode.py:task_split_reprompt_cancelled")
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        instructions = self._task_split_prompt_editor.buffer.strip()
        if instructions and self._task_split_target is not None:
            self._hide_confirm_popup()
            self.mode = "task_split"
            self._queue_task_split_generation(
                self._task_split_target, instructions=instructions
            )
        decision = False, None, None
        print("decision=<route>")
        return decision
    if self._task_split_prompt_editor.apply_editing_key(code, ctrl_down):
        self._refresh_task_split_prompt()
        decision = False, None, None
        print("decision=<route>")
        return decision
    if not ctrl_down and not alt_down:
        char = self._resolve_char(code, shift_down, caps_lock)
        if char:
            self._task_split_prompt_editor.insert(char)
            self._refresh_task_split_prompt()
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the project config submenu.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        decision = self._save_project_config()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_ESC:
        # Esc commits the edit like Enter, then leaves. Unlike Enter, an
        # unsavable (blank-name) draft does not trap the editor: Esc still
        # exits to the selector, discarding the empty draft.
        self._save_project_config()
        if self.mode == "project_config":
            self.mode = "project"
            self.overlay.update(self._render_project_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        step = -1 if code == _facade().ecodes.KEY_UP else 1
        self._project_field = (self._project_field + step) % len(
            _facade()._PROJECT_CONFIG_FIELDS_WITH_LABEL
        )
        self.overlay.update(self._render_project_config())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if self._project_field in (0, 1):
        editor = (
            self._project_name_editor
            if self._project_field == 0
            else self._project_label_editor
        )
        if editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_project_config())
            decision = False, None, None
            print("decision=<route>")
            return decision
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None:
            editor.insert(char)
            self.overlay.update(self._render_project_config())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_R:
        # Reroll the whole color at once; the preview square updates live.
        self._project_color = [_facade().random.randint(0, 255) for _ in range(3)]
        self.log_entry(
            "notes_mode.py__randomize_project_color",
            color=_facade()._color_hex(tuple(self._project_color)),
        )
        self.overlay.update(self._render_project_config())
        decision = False, None, None
        print("decision=<route>")
        return decision
    channel = self._project_field - 2
    value = self._project_color[channel]
    if code == _facade().ecodes.KEY_LEFT:
        self._project_color[channel] = (value - 1) % 256
    elif code == _facade().ecodes.KEY_RIGHT:
        self._project_color[channel] = (value + 1) % 256
    elif code == _facade().ecodes.KEY_BACKSPACE:
        self._project_color[channel] = value // 10
    else:
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None and char.isdigit():
            appended = value * 10 + int(char)
            # Typing past 255 starts the channel over from the new digit.
            self._project_color[channel] = (
                appended if appended <= 255 else int(char)
            )
    self.overlay.update(self._render_project_config())
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_project_rename(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Edit, submit, or cancel the dedicated project rename screen.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    code = event.code
    if self._project_rename_running:
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        decision = self._save_project_rename()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_ESC:
        self.log_entry(
            "notes_mode.py__cancel_project_rename",
            project_id=self._project_rename_id,
        )
        self._project_rename_id = None
        self._project_rename_editor.reset("")
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if self._project_rename_editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_project_rename())
        decision = False, None, None
        print("decision=<route>")
        return decision
    char = self._resolve_char(code, shift_down, caps_lock)
    if char is not None:
        self._project_rename_editor.insert(char)
        self.overlay.update(self._render_project_rename())
    decision = False, None, None
    print("decision=<route>")
    return decision


