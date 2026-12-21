"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): handle5.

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


def _impl_NotesInputMixin__handle_project_repo(self, event: InputEvent):
    """Route keys inside the repository picker.

    ↑/↓ move the selector, →/Enter tag the project with the highlighted
    repository, Del clears the tag, and ←/Esc/Backspace return to the
    project menu without changes.
    """
    code = event.code
    if code == _facade().ecodes.KEY_UP and self._repo_choices:
        last_repo = len(self._repo_choices) - 1
        self._repo_cursor = last_repo if self._repo_cursor <= 0 else self._repo_cursor - 1
        self.overlay.update(self._render_project_repo())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and self._repo_choices:
        last_repo = len(self._repo_choices) - 1
        self._repo_cursor = 0 if self._repo_cursor >= last_repo else self._repo_cursor + 1
        self.overlay.update(self._render_project_repo())
        return False, None, None
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._repo_choices
        and self._repo_project_id is not None
    ):
        chosen = _facade().os.path.join(
            self.projects_root, self._repo_choices[self._repo_cursor]
        )
        self.store.set_project_path(self._repo_project_id, chosen)
        return self._leave_project_repo()
    if code == _facade().ecodes.KEY_DELETE and self._repo_project_id is not None:
        self.store.set_project_path(self._repo_project_id, None)
        return self._leave_project_repo()
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_project_repo()
    return False, None, None


def _impl_NotesInputMixin__handle_commit_log(self, event: InputEvent):
    """Route keys inside the commit log.

    ↑/↓ scroll the rows, r re-reads the checkout, and ←/Esc/Backspace
    return to the project menu. The view is read-only: no key here can
    touch the repository.
    """
    code = event.code
    rows = self._commit_log.commits if self._commit_log else ()
    if code == _facade().ecodes.KEY_UP and rows:
        last = len(rows) - 1
        self._commit_log_cursor = (
            last if self._commit_log_cursor <= 0 else self._commit_log_cursor - 1
        )
        self.overlay.update(self._render_commit_log())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and rows:
        last = len(rows) - 1
        self._commit_log_cursor = (
            0 if self._commit_log_cursor >= last else self._commit_log_cursor + 1
        )
        self.overlay.update(self._render_commit_log())
        return False, None, None
    if code == _facade().ecodes.KEY_R and not self._commit_log_pending:
        self._commit_log_message = ""
        self._start_commit_log_read()
        self.overlay.update(self._render_commit_log())
        return False, None, None
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_commit_log()
    return False, None, None


def _impl_NotesInputMixin__handle_worktree_diff(self, event: InputEvent, ctrl_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Route keys inside the Alt+W worktree-diff breakdown.

    ↑/↓ scroll the checkout rows, ``a`` opens the shared agent selector to
    start a new instance inside the highlighted checkout, the number row
    toggles the project the breakdown is filtered to, r clears the filter
    back to every project,
    Ctrl+R re-reads the cached summaries, and ←/Esc/Backspace return to the
    browse list. Digit banks match the main notes menu: a plain digit (or
    Left Ctrl+digit) picks projects 1–10 on the current slot page and Right
    Ctrl+digit picks the following ten, so the second page is reachable
    without paging; Ctrl+←/→ still pages when more than ten projects exist.
    The view is read-only.

    Args:
        event: The key-down event to route.
        ctrl_down: Whether either Ctrl is held; it selects refresh and
            paging instead of the plain filter keys.
        left_ctrl_down: Whether Left Ctrl is held (project bank 1–10);
            ``None`` derives it from ``ctrl_down``/``right_ctrl_down``.
        right_ctrl_down: Whether Right Ctrl is held (project bank 11–20).

    Returns:
        A route decision; every handled key is swallowed.
    """
    code = event.code
    rows = self._worktree_diff_rows
    projects = self._worktree_diff_projects
    if ctrl_down and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        page_count = _facade()._slot_page_count(len(projects))
        if page_count > 1:
            step = -1 if code == _facade().ecodes.KEY_LEFT else 1
            self._worktree_diff_page = (self._worktree_diff_page + step) % page_count
            self.overlay.update(self._render_worktree_diff())
        return False, None, None
    if code in _facade()._PROJECT_DIGIT_SLOTS:
        # Plain digit and Left Ctrl+digit → the ten slots on the current
        # page; Right Ctrl alone → the following ten, mirroring the browse
        # list's project banks.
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
        index = self._worktree_diff_page * _facade()._SLOT_PAGE_SIZE + slot
        self.logger.info(
            "notes_mode.py:worktree_diff_slot_bank",
            digit_slot=_facade()._PROJECT_DIGIT_SLOTS[code],
            absolute_index=index,
            left_ctrl=left_ctrl,
            right_ctrl=right_ctrl_down,
        )
        return self._toggle_worktree_diff_filter(index)
    if code == _facade().ecodes.KEY_UP and rows:
        last = len(rows) - 1
        self._worktree_diff_cursor = (
            last
            if self._worktree_diff_cursor <= 0
            else self._worktree_diff_cursor - 1
        )
        self.overlay.update(self._render_worktree_diff())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and rows:
        last = len(rows) - 1
        self._worktree_diff_cursor = (
            0
            if self._worktree_diff_cursor >= last
            else self._worktree_diff_cursor + 1
        )
        self.overlay.update(self._render_worktree_diff())
        return False, None, None
    if code == _facade().ecodes.KEY_A and not ctrl_down:
        # a → launch a new agent instance inside the highlighted checkout.
        return self._enter_worktree_diff_agent_menu()
    if code == _facade().ecodes.KEY_R:
        # Plain r widens back to every project; Ctrl+R re-reads the cache.
        if not ctrl_down:
            self._worktree_diff_filter = set()
            self._worktree_diff_cursor = 0
        self._collect_worktree_diff_rows()
        self.overlay.update(self._render_worktree_diff())
        return False, None, None
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_worktree_diff_menu()
    return False, None, None


def _impl_NotesInputMixin__handle_note_worktree(self, event: InputEvent):
    """Route keys inside the worktree picker.

    ↑/↓ move the selector, →/Enter assign the highlighted worktree to the
    note, Del clears the assignment, and ←/Esc/Backspace return to the
    browse list without changes.
    """
    code = event.code
    if code == _facade().ecodes.KEY_UP and self._worktree_choices:
        last = len(self._worktree_choices) - 1
        self._worktree_cursor = (
            last if self._worktree_cursor <= 0 else self._worktree_cursor - 1
        )
        self.overlay.update(self._render_note_worktree())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and self._worktree_choices:
        last = len(self._worktree_choices) - 1
        self._worktree_cursor = (
            0 if self._worktree_cursor >= last else self._worktree_cursor + 1
        )
        self.overlay.update(self._render_note_worktree())
        return False, None, None
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._worktree_choices
    ):
        chosen = self._worktree_choices[self._worktree_cursor][0]
        return self._assign_note_worktree(chosen)
    if code == _facade().ecodes.KEY_DELETE:
        return self._assign_note_worktree(None)
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_note_worktree()
    return False, None, None


def _impl_NotesInputMixin__handle_transfer(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool, *, alt_down: bool=False):
    """Route keys inside the transfer overlay.

    Parameters: self - controller; event - evdev event; shift_down - held Shift keys; ctrl_down - Ctrl state; caps_lock - Caps Lock state; alt_down - Alt state.
    Returns: the input routing decision.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
        return self._leave_transfer_mode()
    # Model / provider / effort chords — same bindings as the browse list
    # so users retune the receiving agent without leaving transfer mode.
    if alt_down and code in (_facade().MODEL_CYCLE_BACK_KEYCODE, _facade().MODEL_CYCLE_FWD_KEYCODE):
        direction = (
            "back" if code == _facade().MODEL_CYCLE_BACK_KEYCODE else "forward"
        )
        self._cycle_selected_model(direction)
        return self._stay_in_transfer_after_model_edit()
    if alt_down and code == _facade().MODEL_CLEAR_KEYCODE:
        self._clear_selected_model()
        return self._stay_in_transfer_after_model_edit()
    if alt_down and code in (
        _facade().MODEL_PROVIDER_BACK_KEYCODE,
        _facade().MODEL_PROVIDER_FWD_KEYCODE,
    ):
        direction = (
            "back"
            if code == _facade().MODEL_PROVIDER_BACK_KEYCODE
            else "forward"
        )
        self._skip_selected_provider(direction)
        return self._stay_in_transfer_after_model_edit()
    if alt_down and code in (
        _facade().REASONING_EFFORT_DOWN_KEYCODE,
        _facade().REASONING_EFFORT_UP_KEYCODE,
    ):
        direction = (
            "down"
            if code == _facade().REASONING_EFFORT_DOWN_KEYCODE
            else "up"
        )
        self._nudge_selected_reasoning_effort(direction)
        return self._stay_in_transfer_after_model_edit()
    if code == _facade().ecodes.KEY_UP and self._worktree_choices:
        last = len(self._worktree_choices) - 1
        self._worktree_cursor = (
            last if self._worktree_cursor <= 0 else self._worktree_cursor - 1
        )
        self.overlay.update(self._render_transfer())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and self._worktree_choices:
        last = len(self._worktree_choices) - 1
        self._worktree_cursor = (
            0 if self._worktree_cursor >= last else self._worktree_cursor + 1
        )
        self.overlay.update(self._render_transfer())
        return False, None, None
    # The configured compact key applies only to in-progress transfers.
    if code == _facade().TRANSFER_COMPACT_TOGGLE_KEYCODE and self._transfer_section == "in_progress":
        self._transfer_compact = not self._transfer_compact
        self.log_entry(
            "notes_mode.py__transfer_compact_toggle",
            compact=self._transfer_compact,
        )
        self.overlay.update(self._render_transfer())
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._confirm_transfer()
    if self._transfer_editor.apply_editing_key(code, ctrl_down):
        self._refresh_transfer_token_estimate_from_prompt()
        self.overlay.update(self._render_transfer())
        return False, None, None
    char = " " if code == _facade().ecodes.KEY_SPACE else self._resolve_char(
        code, shift_down, caps_lock
    )
    if char:
        self._transfer_editor.insert(char)
        self._refresh_transfer_token_estimate_from_prompt()
        self.overlay.update(self._render_transfer())
    return False, None, None


def _impl_NotesInputMixin__handle_agent_untagged_confirmation(self, event, alt_down: bool=False):
    """Resolve or cancel a pending send-untagged-note-to-agent confirmation.

    Args:
        event: The pressed key while the confirmation prompt is shown.
        alt_down: Whether Alt is held — Alt+Enter sends the note straight
            into the uncategorized folder shown in the prompt (no project
            picker), and Alt+R opens a folder chooser to change it.

    Returns:
        A swallow decision; Enter opens the agent project picker for the
        armed note, Alt+Enter sends to the uncategorized folder, Alt+R
        re-picks that folder, Esc/Backspace restores the browse list
        untouched.
    """
    code = event.code
    pending = self._pending_agent_untagged
    if alt_down and code == _facade().ecodes.KEY_R:
        return self._change_agent_untagged_folder()
    if alt_down and code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._send_agent_untagged_to_folder()
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        self._pending_agent_untagged = None
        self._hide_confirm_popup()
        note_id = pending["id"] if pending is not None else None
        self.log_entry(
            "notes_mode.py__confirm_agent_untagged_send", note_id=note_id
        )
        return self._enter_agent_project_picker(note_id)
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.log_entry("notes_mode.py__cancel_agent_untagged_send")
        self._pending_agent_untagged = None
        self._hide_confirm_popup()
        self.overlay.update(self._render_view())
        return False, None, None
    return False, None, None


def _impl_NotesInputMixin__handle_model_catalog(self, event: InputEvent):
    """Handle provider/model enablement keys in the Ctrl+Shift+M editor."""
    code = event.code
    if self._model_catalog_stage == "harness":
        rows = self._model_catalog_harness_rows()
        if code == _facade().ecodes.KEY_UP and rows:
            self._model_catalog_harness_cursor = (
                self._model_catalog_harness_cursor - 1
            ) % len(rows)
        elif code == _facade().ecodes.KEY_DOWN and rows:
            self._model_catalog_harness_cursor = (
                self._model_catalog_harness_cursor + 1
            ) % len(rows)
        elif code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_RIGHT) and rows:
            self._model_catalog_harness = rows[
                self._model_catalog_harness_cursor
            ][1]
            self._model_catalog_stage = "models"
            self._model_catalog_model_cursor = 0
            self.log_entry(
                "notes_mode.py__model_catalog_select_harness",
                harness=self._model_catalog_harness,
            )
        elif code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        self.overlay.update(self._render_model_catalog())
        return False, None, None

    rows = self._model_catalog_model_rows()
    if code == _facade().ecodes.KEY_UP and rows:
        self._model_catalog_model_cursor = (
            self._model_catalog_model_cursor - 1
        ) % len(rows)
    elif code == _facade().ecodes.KEY_DOWN and rows:
        self._model_catalog_model_cursor = (
            self._model_catalog_model_cursor + 1
        ) % len(rows)
    elif code == _facade().ecodes.KEY_SPACE and rows:
        option = rows[self._model_catalog_model_cursor]
        enabled = not self.model_catalog_preferences.is_enabled(
            self._model_catalog_harness or "", option.model_id
        )
        self.model_catalog_preferences.set_enabled(
            self._model_catalog_harness or "", option.model_id, enabled, rows
        )
        self.log_entry(
            "notes_mode.py__model_catalog_toggle",
            harness=self._model_catalog_harness,
            model=option.model_id,
            enabled=enabled,
        )
        self._queue_model_catalog_save()
    elif code == _facade().ecodes.KEY_A:
        self.model_catalog_preferences.set_all(
            self._model_catalog_harness or "", True, rows
        )
        self.log_entry(
            "notes_mode.py__model_catalog_enable_all",
            harness=self._model_catalog_harness,
        )
        self._queue_model_catalog_save()
    elif code == _facade().ecodes.KEY_N:
        self.model_catalog_preferences.set_all(
            self._model_catalog_harness or "", False, rows
        )
        self.log_entry(
            "notes_mode.py__model_catalog_disable_all",
            harness=self._model_catalog_harness,
        )
        self._queue_model_catalog_save()
    elif code == _facade().ecodes.KEY_R:
        self._start_model_catalog_refresh()
    elif code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_RIGHT):
        self._model_catalog_stage = "harness"
        self._model_catalog_harness = None
        self._model_catalog_harness_cursor = 0
    elif code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
        self._model_catalog_stage = "harness"
        self._model_catalog_harness = None
        self._model_catalog_harness_cursor = 0
    self.overlay.update(self._render_model_catalog())
    return False, None, None


def _impl_NotesInputMixin__handle_agent_preset_pick(self, event: InputEvent):
    """Apply a selected preset to the draft without writing notes yet."""
    code = event.code
    if code == _facade().ecodes.KEY_UP and self._agent_presets:
        self._agent_preset_cursor = (self._agent_preset_cursor - 1) % len(self._agent_presets)
    elif code == _facade().ecodes.KEY_DOWN and self._agent_presets:
        self._agent_preset_cursor = (self._agent_preset_cursor + 1) % len(self._agent_presets)
    elif code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_RIGHT) and self._agent_presets:
        self._apply_compose_agent_preset(self._agent_presets[self._agent_preset_cursor])
        self.mode = "compose"
        self.overlay.update(self._render_compose())
        return False, None, None
    elif code in _facade()._PROJECT_DIGIT_SLOTS and _facade()._PROJECT_DIGIT_SLOTS[code] < len(self._agent_presets):
        self._apply_compose_agent_preset(self._agent_presets[_facade()._PROJECT_DIGIT_SLOTS[code]])
        self.mode = "compose"
        self.overlay.update(self._render_compose())
        return False, None, None
    elif code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
        self.mode = "compose"
        self.overlay.update(self._render_compose())
        return False, None, None
    self.overlay.update(self._render_agent_presets(picking=True))
    return False, None, None


def _impl_NotesInputMixin__handle_agent_presets(self, event: InputEvent, alt_down: bool):
    """Manage reusable presets without touching selected-note data.

    Alt+Up/Down persists the selected row one slot earlier/later so the
    order shown here remains the source of truth for Ctrl+Super+digit quick
    application.
    Parameters: self - Notes controller, event - private key event, alt_down - Alt state.
    Returns: routing decision.
    """
    code = event.code
    if (
        alt_down
        and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN)
        and self._agent_presets
    ):
        moved = self._agent_presets[self._agent_preset_cursor]
        previous_slot = self._agent_preset_cursor
        offset = -1 if code == _facade().ecodes.KEY_UP else 1
        self._agent_presets = self.store.move_agent_preset(moved.id, offset)
        self._agent_preset_cursor = next(
            (
                index
                for index, preset in enumerate(self._agent_presets)
                if preset.id == moved.id
            ),
            previous_slot,
        )
        if self._agent_preset_cursor != previous_slot:
            self.log_entry(
                "notes_mode.py__reorder_agent_preset",
                preset_id=moved.id,
                from_slot=previous_slot + 1,
                to_slot=self._agent_preset_cursor + 1,
            )
    elif code == _facade().ecodes.KEY_UP and self._agent_presets:
        self._agent_preset_cursor = (self._agent_preset_cursor - 1) % len(self._agent_presets)
    elif code == _facade().ecodes.KEY_DOWN and self._agent_presets:
        self._agent_preset_cursor = (self._agent_preset_cursor + 1) % len(self._agent_presets)
    elif code == _facade().ecodes.KEY_A:
        self._begin_agent_preset_editor(None)
        return False, None, None
    elif code == _facade().ecodes.KEY_E and self._agent_presets:
        self._begin_agent_preset_editor(self._agent_presets[self._agent_preset_cursor])
        return False, None, None
    elif code == _facade().ecodes.KEY_DELETE and self._agent_presets:
        self.store.remove_agent_preset(self._agent_presets[self._agent_preset_cursor].id)
        return self._enter_agent_presets()
    elif code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    self.overlay.update(self._render_agent_presets())
    return False, None, None


def _impl_NotesInputMixin__handle_agent(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
    """Route keys inside the CLI/model/effort menus of the agent flow.

    Ordinary sends retain arrow/digit shortcuts. During chat handoff, only
    ↑/↓ move the selector: printable keys edit optional receiver guidance,
    ←/→ move its caret, Enter confirms, and Esc steps back.

    Args:
        event: Press event to route.
        shift_down: Held Shift keycodes for typed-character resolution.
        ctrl_down: Whether Ctrl is held for readline editing shortcuts.
        caps_lock: Whether Caps Lock is active.
    """
    code = event.code
    options = self._agent_options()
    if code == _facade().ecodes.KEY_UP and options:
        last_opt = len(options) - 1
        self._agent_cursor = last_opt if self._agent_cursor <= 0 else self._agent_cursor - 1
        self.overlay.update(self._render_agent_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and options:
        last_opt = len(options) - 1
        self._agent_cursor = 0 if self._agent_cursor >= last_opt else self._agent_cursor + 1
        self.overlay.update(self._render_agent_menu())
        return False, None, None
    if self._handoff_session_id is not None:
        if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER) and options:
            return self._advance_agent_stage(options)
        if code == _facade().ecodes.KEY_ESC:
            return self._retreat_agent_stage()
        if self._handoff_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_agent_menu())
            return False, None, None
        if not ctrl_down:
            char = (
                " "
                if code == _facade().ecodes.KEY_SPACE
                else self._resolve_char(code, shift_down, caps_lock)
            )
            if char:
                self._handoff_editor.insert(char)
                self.overlay.update(self._render_agent_menu())
        return False, None, None
    if (
        self._agent_stage == "project"
        and code == _facade().ecodes.KEY_R
        and options
    ):
        project_id = options[min(self._agent_cursor, len(options) - 1)][1]
        return self._enter_project_repo(project_id, return_to="agent")
    if code in _facade()._PROJECT_DIGIT_SLOTS and _facade()._PROJECT_DIGIT_SLOTS[code] < len(options):
        self._agent_cursor = _facade()._PROJECT_DIGIT_SLOTS[code]
        return self._advance_agent_stage(options)
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and options
    ):
        return self._advance_agent_stage(options)
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._retreat_agent_stage()
    return False, None, None


def _impl_NotesInputMixin__handle_unpushed_push_menu(self, event: InputEvent, alt_down: bool=False):
    """Navigate branch push targets and open/queue their actions.

    Enter is intentionally inert until the selected non-vibe candidate has
    reached the end of the shared reviewer. Each Enter action can queue
    only the highlighted branch. Vibe-mode candidates and the
    verified-private picker retain their explicit review bypasses.
    """
    code = event.code
    candidates = self._unpushed_push_candidates
    if code == _facade().ecodes.KEY_UP and candidates:
        self._unpushed_push_cursor = (
            self._unpushed_push_cursor - 1
        ) % len(candidates)
        self.overlay.update(self._render_unpushed_push_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and candidates:
        self._unpushed_push_cursor = (
            self._unpushed_push_cursor + 1
        ) % len(candidates)
        self.overlay.update(self._render_unpushed_push_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_RIGHT and not alt_down and candidates:
        return self._open_unpushed_push_review()
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER) and not alt_down:
        candidate = self._current_unpushed_push_candidate()
        if candidate is not None:
            if (
                self._unpushed_private_only_push_menu
                and candidate.visibility == "private"
            ):
                self._queue_approved_unpushed_push(candidate)
            else:
                self._push_reviewed_candidate(candidate)
        else:
            self.log_entry(
                "notes_mode.py:unpushed_push_enter_ignored",
                reviewed_path=self._unpushed_push_reviewed_path or "",
            )
        return False, None, None
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_unpushed_push_menu()
    return False, None, None


