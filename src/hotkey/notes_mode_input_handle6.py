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

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_input (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_input module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_input')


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
    code, left_alt, left_ctrl, pending_merge, shifts = _handle_project_0(self, event, alt_down, ctrl_down, shift_down, left_alt_down, left_ctrl_down, right_ctrl_down, meta_down)
    if pending_merge is not None and pending_merge.get("stage") == "pick_dest":
        if code == _facade().ecodes.KEY_UP and self._projects:
            last_proj = len(self._projects) - 1
            self._project_cursor = (
                last_proj if self._project_cursor <= 0 else self._project_cursor - 1
            )
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if code == _facade().ecodes.KEY_DOWN and self._projects:
            last_proj = len(self._projects) - 1
            self._project_cursor = (
                0 if self._project_cursor >= last_proj else self._project_cursor + 1
            )
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            return self._pick_project_merge_destination()
        if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            return self._cancel_project_merge()
        # Swallow other keys while picking a merge destination.
        return False, None, None
    if (code in _facade().CODEX_INSTANCE_QUICK_DIGITS and ctrl_down and shifts
            and not alt_down and not meta_down):
        return self._quick_assign_codex_instance(_facade().CODEX_INSTANCE_QUICK_DIGITS[code])
    if (code == _facade().PROJECT_CODEX_INSTANCE_KEYCODE and self._projects
            and not ctrl_down and not alt_down and not shifts and not meta_down):
        return self.open_project_codex_instance_menu()
    if code in _facade()._PROJECT_DIGIT_SLOTS and self._projects:
        workspace = _facade()._PROJECT_DIGIT_SLOTS[code] + 1
        left_chord = (
            left_ctrl
            and not right_ctrl_down
            and _facade().ecodes.KEY_LEFTSHIFT in shifts
            and left_alt
        )
        right_workspace_chord = (
            right_ctrl_down
            and not left_ctrl
            and not shifts
            and not alt_down
        )
        if left_chord or right_workspace_chord:
            project = self._projects[self._project_cursor]
            updated = self.store.set_project_workspace(project.id, workspace)
            if updated is not None:
                self._projects = self.store.read_projects()
                self._project_cursor = next(
                    (i for i, item in enumerate(self._projects) if item.id == project.id),
                    self._project_cursor,
                )
                self.log_entry(
                    "notes_mode.py__assign_project_workspace",
                    project_id=project.id,
                    workspace=workspace,
                )
                self.overlay.update(self._render_project_menu())
            return False, None, None
    if code in _facade()._MONITOR_DIGIT_SLOTS and self._projects:
        monitor = _facade()._MONITOR_DIGIT_SLOTS[code]
        left_monitor_chord = (
            left_ctrl
            and not right_ctrl_down
            and _facade().ecodes.KEY_LEFTSHIFT not in shifts
            and not shifts
            and left_alt
        )
        if left_monitor_chord:
            project = self._projects[self._project_cursor]
            workspace = project.workspace
            if workspace is not None:
                self.store.set_workspace_monitor(workspace, monitor)
                self.log_entry(
                    "notes_mode.py__assign_workspace_monitor",
                    workspace=workspace,
                    monitor=monitor,
                )
                self.overlay.update(self._render_project_menu())
            return False, None, None
    if code in _facade()._TILE_MODE_KEYS and self._projects:
        tile_mode = _facade()._TILE_MODE_KEYS[code]
        left_tile_chord = (
            left_ctrl
            and not right_ctrl_down
            and _facade().ecodes.KEY_LEFTSHIFT not in shifts
            and not shifts
            and left_alt
        )
        if left_tile_chord:
            project = self._projects[self._project_cursor]
            workspace = project.workspace
            if workspace is not None:
                self.store.set_workspace_tile(workspace, tile_mode)
                self.log_entry(
                    "notes_mode.py__assign_workspace_tile",
                    workspace=workspace,
                    tile=tile_mode,
                )
                self.overlay.update(self._render_project_menu())
            return False, None, None
    if (
        code == _facade().ecodes.KEY_DELETE
        and self._projects
        and left_ctrl
        and _facade().ecodes.KEY_LEFTSHIFT in shifts
        and left_alt
    ):
        project = self._projects[self._project_cursor]
        self.store.set_project_workspace(project.id, None)
        self._projects = self.store.read_projects()
        self.log_entry(
            "notes_mode.py:clear_project_workspace",
            project_id=project.id,
        )
        self.overlay.update(self._render_project_menu())
        return False, None, None
    if (
        code == _facade().ecodes.KEY_DELETE
        and self._projects
        and left_ctrl
        and _facade().ecodes.KEY_LEFTSHIFT not in shifts
        and not shifts
        and left_alt
    ):
        project = self._projects[self._project_cursor]
        if project.workspace is not None:
            self.store.clear_workspace_placement(project.workspace)
            self.log_entry(
                "notes_mode.py:clear_workspace_placement",
                workspace=project.workspace,
            )
            self.overlay.update(self._render_project_menu())
        return False, None, None
    direction = _handle_project_1(self, event, alt_down, ctrl_down, shift_down, left_alt_down, left_ctrl_down, right_ctrl_down, meta_down, code)
    if alt_down and direction is not None and self._projects:
        return self._reorder_selected_project(direction, to_edge=ctrl_down)
    if code == _facade().ecodes.KEY_UP and self._projects:
        last_proj = len(self._projects) - 1
        self._project_cursor = last_proj if self._project_cursor <= 0 else self._project_cursor - 1
        self.overlay.update(self._render_project_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and self._projects:
        last_proj = len(self._projects) - 1
        self._project_cursor = 0 if self._project_cursor >= last_proj else self._project_cursor + 1
        self.overlay.update(self._render_project_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_A:
        return self._enter_project_config(None)
    if code == _facade().ecodes.KEY_F2 and self._projects:
        return self._enter_project_config(
            self._projects[self._project_cursor].id
        )
    if (
        code == _facade().RENAME_PROJECT_KEYCODE
        and self._projects
        and not alt_down
        and not ctrl_down
        and not shifts
        and not meta_down
    ):
        return self._enter_project_rename(
            self._projects[self._project_cursor].id
        )
    if code == _facade().ecodes.KEY_R and self._projects:
        return self._enter_project_repo(
            self._projects[self._project_cursor].id
        )
    if code == _facade().ecodes.KEY_H and self._projects:
        return self._toggle_project_hidden(
            self._projects[self._project_cursor].id
        )
    if code == _facade().PROJECT_VIBE_KEYCODE and self._projects:
        project_id = self._projects[self._project_cursor].id
        # Shift+V is the explicit public-repo override; bare V calls the
        # toggle without the kwarg so the plain path is unchanged.
        if shifts and not ctrl_down and not alt_down:
            return self._toggle_project_vibe(project_id, override_public=True)
        return self._toggle_project_vibe(project_id)
    # Ctrl+X marks the project default "cannot be done with one agent"
    # (same robot+stop mark notes inherit). Mirrors browse Ctrl+X.
    if (
        ctrl_down
        and not alt_down
        and not shifts
        and code == _facade().CANNOT_ONE_AGENT_KEYCODE
        and self._projects
    ):
        return self._toggle_project_cannot_one_agent(
            self._projects[self._project_cursor].id
        )
    # C opens the read-only recent-commit log for the selected project so
    # "what was pushed lately" is answerable without leaving the menu.
    if code == _facade().ecodes.KEY_C and self._projects and not alt_down and not ctrl_down:
        return self._enter_commit_log(
            self._projects[self._project_cursor].id
        )
    if (
        code == _facade().PROJECT_ACTIVITY_LOG_KEYCODE
        and not alt_down
        and not ctrl_down
        and not shifts
    ):
        return self._enter_github_activity()
    # G opens the GitHub clone browser (owner remotes + local/link status).
    # Free unshifted letter; C stays the commit log (see CLONE_MENU_KEYCODE).
    if (
        code == _facade().CLONE_MENU_KEYCODE
        and not alt_down
        and not ctrl_down
        and not shifts
    ):
        return self._enter_clone_menu()
    # T opens the Trello board-binding wizard for the highlighted project:
    # workspace -> organization -> board. Unshifted and unmodified so it
    # cannot collide with the _TILE_MODE_KEYS chords (those need a modifier).
    if (
        code == _facade().PROJECT_TRELLO_KEYCODE
        and not alt_down
        and not ctrl_down
        and not shifts
    ):
        return self._enter_trello_menu(
            self._projects[self._project_cursor].id if self._projects else None
        )
    # Plain P copies the saved prompt to the clipboard after success;
    # Ctrl+P runs the same generate/update path without clipboard I/O.
    # Scoped to project mode only so browse/compose entry chords stay
    # intact (plain P opens this menu from view; Ctrl+P from compose).
    if code == _facade().ecodes.KEY_P and self._projects and not alt_down:
        return self._start_project_prompt(
            self._projects[self._project_cursor],
            copy_to_clipboard=not ctrl_down,
        )
    # Shift+Z runs dispatch skills against the highlighted project only,
    # mirroring the browse-list Shift+Z but with the repo already settled
    # so the project-picking stage drops out of the flow.
    if code == _facade().ecodes.KEY_Z and shifts and self._projects and not alt_down:
        return self._enter_dispatch_prompt_for_project(
            self._projects[self._project_cursor]
        )
    # Plain I = LLM-compressed key-features list; Ctrl+I = raw full history.
    # Scoped to project mode so browse-list I (images) and compose Ctrl+I
    # (draft images) stay intact.
    if code == _facade().ecodes.KEY_I and self._projects and not alt_down:
        return self._export_project_notes(
            self._projects[self._project_cursor],
            compress=not ctrl_down,
            full_history=bool(ctrl_down),
        )
    if code in _facade()._PROJECT_DIGIT_SLOTS:
        # The list is never paged, so the number row addresses the first
        # ten rows directly (slot 10 = the 0 key).
        index = _facade()._PROJECT_DIGIT_SLOTS[code]
        if index < len(self._projects):
            return self._assign_project(self._projects[index].id)
        return False, None, None
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._projects
    ):
        return self._assign_project(self._projects[self._project_cursor].id)
    if code == _facade().ecodes.KEY_DELETE and self._projects:
        return self._arm_project_delete()
    # M arms project merge (source = highlighted); free on this submenu.
    if (
        code == _facade().MERGE_PROJECT_KEYCODE
        and self._projects
        and not alt_down
        and not ctrl_down
        and not shifts
    ):
        return self._arm_project_merge()
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_project_menu()
    return False, None, None


def _handle_project_0(self, event, alt_down, ctrl_down, shift_down, left_alt_down, left_ctrl_down, right_ctrl_down, meta_down):
    """Chunk 0 of _impl_NotesInputMixin__handle_project (extracted per SRP).

    Parameters: self, event, alt_down, ctrl_down, shift_down, left_alt_down, left_ctrl_down, right_ctrl_down, meta_down.
    Returns: code, left_alt, left_ctrl, pending_merge, shifts.
    """
    code = event.code
    shifts = shift_down or set()
    left_alt = alt_down if left_alt_down is None else left_alt_down
    left_ctrl = (
        ctrl_down and not right_ctrl_down
        if left_ctrl_down is None
        else left_ctrl_down
    )
    # Destination pick for merge: only navigation + Enter/Esc so assign,
    # delete, and edit cannot run mid-flow.
    pending_merge = self._pending_project_merge
    return code, left_alt, left_ctrl, pending_merge, shifts



def _handle_project_1(self, event, alt_down, ctrl_down, shift_down, left_alt_down, left_ctrl_down, right_ctrl_down, meta_down, code):
    """Chunk 1 of _impl_NotesInputMixin__handle_project (extracted per SRP).

    Parameters: self, event, alt_down, ctrl_down, shift_down, left_alt_down, left_ctrl_down, right_ctrl_down, meta_down, code.
    Returns: direction.
    """
    direction = _facade().PROJECT_REORDER_DIRECTIONS.get(code)
    return direction



def _impl_NotesInputMixin__handle_github_activity(self, event: InputEvent):
    """Close the read-only GitHub activity log back to projects."""
    if event.code in (
        _facade().ecodes.KEY_LEFT,
        _facade().ecodes.KEY_ESC,
        _facade().ecodes.KEY_BACKSPACE,
        _facade().ecodes.KEY_ENTER,
        _facade().ecodes.KEY_KPENTER,
    ):
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesInputMixin__handle_project_merge_confirmation(self, event: InputEvent):
    """Resolve or cancel the project-merge confirmation popup.

    Args:
        event: Key event while the merge confirmation popup is open.

    Returns:
        A swallow decision. Enter runs the store merge; Esc aborts with no
        data change.
    """
    code = event.code
    pending = self._pending_project_merge
    if pending is None or pending.get("stage") != "confirm":
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._execute_project_merge()
    if code == _facade().ecodes.KEY_ESC:
        return self._cancel_project_merge()
    return False, None, None


def _impl_NotesInputMixin__handle_project_delete_confirmation(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Resolve, cancel, or edit the type-name project delete confirmation.

    Args:
        event: Key event while the red project-delete popup is open.
        shift_down: Shift keycodes currently held (for typed characters).
        ctrl_down: Whether Ctrl is held (LineEditor word/line shortcuts).
        caps_lock: Whether Caps Lock is on (letter case for typed name).

    Returns:
        A swallow decision. Enter deletes only on exact name match; wrong or
        empty name is a silent failed confirm (prompt stays open). Esc
        cancels without removing the project.
    """
    code = event.code
    pending = self._pending_project_delete
    if pending is None:
        return False, None, None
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
            return False, None, None
        return self._execute_project_delete()
    if code == _facade().ecodes.KEY_ESC:
        self.log_entry(
            "notes_mode.py__cancel_project_delete",
            project_id=pending["id"],
        )
        self._pending_project_delete = None
        self._project_delete_name_editor.reset("")
        self._hide_confirm_popup()
        self.overlay.update(self._render_project_menu())
        return False, None, None
    if self._project_delete_name_editor.apply_editing_key(code, ctrl_down):
        self._show_project_delete_confirm_popup()
        return False, None, None
    char = self._resolve_char(code, shift_down, caps_lock)
    if char is not None:
        self._project_delete_name_editor.insert(char)
        self._show_project_delete_confirm_popup()
    return False, None, None


def _impl_NotesInputMixin__handle_project_export(self, event: InputEvent):
    """Handle the project-export compress progress/result screen.

    Args:
        event: Key event while the export progress overlay is shown.

    Returns:
        A swallow decision; leave with ←/Esc/Backspace (or Enter when done).
    """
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
    return False, None, None


def _impl_NotesInputMixin__handle_project_prompt(self, event: InputEvent):
    """Handle the project-prompt progress/result screen."""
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
    return False, None, None


def _impl_NotesInputMixin__handle_original_restore_confirmation(self, event):
    """Resolve or cancel a pending F9 restore-original confirmation.

    Args:
        event: The pressed key while the restore prompt is shown.

    Returns:
        A swallow decision; Enter puts the saved text back, Esc/Backspace
        leaves the note as it is.
    """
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
        return False, None, None
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.log_entry("notes_mode.py__cancel_original_restore")
        self._pending_original_restore = None
        self._hide_confirm_popup()
        self.overlay.update(self._render_view())
        return False, None, None
    return False, None, None


def _impl_NotesInputMixin__handle_goal_refinement(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool):
    """Route clarification entry and text-only acceptance keys."""
    code = event.code
    if self._goal_refinement_running:
        if self._goal_refinement_applying:
            return False, None, None
        if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
            self._cancel_goal_generation()
            self._return_from_backlog_action()
        return False, None, None
    result = self._goal_refinement_result
    if result is None:
        return False, None, None
    if result.status == "questions":
        if code in (_facade().ecodes.KEY_ESC,):
            self._return_from_backlog_action()
            return False, None, None
        if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            answers = self._goal_answer_editor.buffer.strip()
            if answers:
                self._queue_goal_generation(answers)
            return False, None, None
        if self._goal_answer_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_goal_refinement())
            return False, None, None
        if not ctrl_down and not alt_down:
            char = self._resolve_char(code, shift_down, caps_lock)
            if char:
                self._goal_answer_editor.insert(char)
                self.overlay.update(self._render_goal_refinement())
        return False, None, None
    if result.status == "ready":
        if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            self._goal_accept_enter_held = True
            self._queue_goal_apply()
            return False, None, None
        elif code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
            self._return_from_backlog_action()
            return False, None, None
        self.overlay.update(self._render_goal_refinement())
        return False, None, None
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ENTER):
        self._return_from_backlog_action()
    return False, None, None


def _impl_NotesInputMixin__handle_task_split(self, event: InputEvent):
    """Accept a ready split with Enter or close it without changing notes."""
    if self._task_split_running:
        if self._task_split_applying:
            return False, None, None
        if event.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
            self._task_split_request_id += 1
            self._task_split_running = False
            self._task_split_result = None
            self._return_from_backlog_action()
        return False, None, None
    if (
        self._task_split_result is not None
        and self._task_split_result.status == "ready"
        and event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
    ):
        self._goal_accept_enter_held = True
        self._queue_task_split_apply()
        return False, None, None
    if (
        self._task_split_result is not None
        and self._task_split_result.status == "ready"
        and event.code == _facade().TASK_SPLIT_REPROMPT_KEYCODE
    ):
        return self._open_task_split_prompt()
    if event.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
        self._task_split_request_id += 1
        self._task_split_running = False
        self._task_split_result = None
        self._return_from_backlog_action()
    return False, None, None


def _impl_NotesInputMixin__handle_backlog_review(self, event: InputEvent, ctrl_down: bool, alt_down: bool, shift_down: set[int]):
    """Navigate the captured todo queue or start one AI review action."""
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
                return self._start_goal_refinement(target)
            if code == _facade().TASK_SPLIT_KEYCODE:
                return self._start_task_split(target)
    return False, None, None


def _impl_NotesInputMixin__handle_task_split_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool):
    """Edit, submit, or cancel the centered task-split revision prompt."""
    code = event.code
    if code == _facade().ecodes.KEY_ESC:
        self._hide_confirm_popup()
        self.mode = "task_split"
        self.overlay.update(self._render_task_split())
        self.logger.info("notes_mode.py:task_split_reprompt_cancelled")
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        instructions = self._task_split_prompt_editor.buffer.strip()
        if instructions and self._task_split_target is not None:
            self._hide_confirm_popup()
            self.mode = "task_split"
            self._queue_task_split_generation(
                self._task_split_target, instructions=instructions
            )
        return False, None, None
    if self._task_split_prompt_editor.apply_editing_key(code, ctrl_down):
        self._refresh_task_split_prompt()
        return False, None, None
    if not ctrl_down and not alt_down:
        char = self._resolve_char(code, shift_down, caps_lock)
        if char:
            self._task_split_prompt_editor.insert(char)
            self._refresh_task_split_prompt()
    return False, None, None


def _impl_NotesInputMixin__handle_project_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the project config submenu.

    ↑/↓ cycle the highlighted field (name, R, G, B); the name field takes
    normal typing, color fields take ←/→ ±1, typed digits (0-255), and r
    rerolls all three channels at random; Enter saves, Esc goes back to
    the selector without saving. r only works on the color fields because
    typing on the name field must be able to insert the letter r.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._save_project_config()
    if code == _facade().ecodes.KEY_ESC:
        # Esc commits the edit like Enter, then leaves. Unlike Enter, an
        # unsavable (blank-name) draft does not trap the editor: Esc still
        # exits to the selector, discarding the empty draft.
        self._save_project_config()
        if self.mode == "project_config":
            self.mode = "project"
            self.overlay.update(self._render_project_menu())
        return False, None, None
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        step = -1 if code == _facade().ecodes.KEY_UP else 1
        self._project_field = (self._project_field + step) % len(
            _facade()._PROJECT_CONFIG_FIELDS_WITH_LABEL
        )
        self.overlay.update(self._render_project_config())
        return False, None, None
    if self._project_field in (0, 1):
        editor = (
            self._project_name_editor
            if self._project_field == 0
            else self._project_label_editor
        )
        if editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_project_config())
            return False, None, None
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None:
            editor.insert(char)
            self.overlay.update(self._render_project_config())
        return False, None, None
    if code == _facade().ecodes.KEY_R:
        # Reroll the whole color at once; the preview square updates live.
        self._project_color = [_facade().random.randint(0, 255) for _ in range(3)]
        self.log_entry(
            "notes_mode.py__randomize_project_color",
            color=_facade()._color_hex(tuple(self._project_color)),
        )
        self.overlay.update(self._render_project_config())
        return False, None, None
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
    return False, None, None


def _impl_NotesInputMixin__handle_project_rename(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Edit, submit, or cancel the dedicated project rename screen."""
    code = event.code
    if self._project_rename_running:
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._save_project_rename()
    if code == _facade().ecodes.KEY_ESC:
        self.log_entry(
            "notes_mode.py__cancel_project_rename",
            project_id=self._project_rename_id,
        )
        self._project_rename_id = None
        self._project_rename_editor.reset("")
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
        return False, None, None
    if self._project_rename_editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_project_rename())
        return False, None, None
    char = self._resolve_char(code, shift_down, caps_lock)
    if char is not None:
        self._project_rename_editor.insert(char)
        self.overlay.update(self._render_project_rename())
    return False, None, None


