"""Key-event handlers for the notes overlay.

This module owns input handling: the top-level :meth:`NotesInputMixin.handle`
dispatcher that routes a key press to the screen currently in ``self.mode``,
the wheel handler, and the per-screen ``_handle_*`` handlers for the list view,
compose/text editing, search and filters, tags and groups, deadlines and
events, agents and dispatch prompts, the projects menu, and every confirmation
dialog.

The methods live on :class:`NotesInputMixin`, which
:class:`~src.hotkey.notes_mode.NotesModeController` inherits. They are written
against the controller's own attributes (``self.store``, ``self.overlay``,
``self.mode``, the cursor and buffer fields) rather than standing alone, so the
mixin is not usable on its own -- it is a seam for readability and testing, not
an independent component.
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
    preset_chord,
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

from .notes_mode_input_drain import _impl_NotesInputMixin__drain_optional_integration_results, _impl_NotesInputMixin_handle, _impl_NotesInputMixin_handle_wheel
from .notes_mode_input_handle import _impl_NotesInputMixin__handle_date_editor_popup
from .notes_mode_input_handle2 import _impl_NotesInputMixin__handle_search, _impl_NotesInputMixin__handle_view
from .notes_mode_input_handle3 import _impl_NotesInputMixin__handle_calendar, _impl_NotesInputMixin__handle_cannot_one_agent_confirmation, _impl_NotesInputMixin__handle_chain_pick, _impl_NotesInputMixin__handle_deadline, _impl_NotesInputMixin__handle_delete_confirmation, _impl_NotesInputMixin__handle_event_editor, _impl_NotesInputMixin__handle_help, _impl_NotesInputMixin__handle_help_search, _impl_NotesInputMixin__handle_image_confirmation, _impl_NotesInputMixin__handle_images, _impl_NotesInputMixin__handle_notify_before, _impl_NotesInputMixin__handle_paste_confirmation, _impl_NotesInputMixin__handle_recurrence_window, _impl_NotesInputMixin__handle_recurring, _impl_NotesInputMixin__handle_retry_prompt, _impl_NotesInputMixin__handle_schedule_editor, _impl_NotesInputMixin__handle_text_edit, _impl_NotesInputMixin__handle_unpushed_push_confirmation
from .notes_mode_input_handle4 import _impl_NotesInputMixin__handle_compose, _impl_NotesInputMixin__handle_dispatch_prompt, _impl_NotesInputMixin__handle_dispatch_skills, _impl_NotesInputMixin__handle_filter, _impl_NotesInputMixin__handle_group, _impl_NotesInputMixin__handle_group_config, _impl_NotesInputMixin__handle_group_members, _impl_NotesInputMixin__handle_tag, _impl_NotesInputMixin__handle_tag_config
from .notes_mode_input_handle5 import _impl_NotesInputMixin__handle_agent, _impl_NotesInputMixin__handle_agent_preset_pick, _impl_NotesInputMixin__handle_agent_presets, _impl_NotesInputMixin__handle_agent_untagged_confirmation, _impl_NotesInputMixin__handle_commit_log, _impl_NotesInputMixin__handle_model_catalog, _impl_NotesInputMixin__handle_note_worktree, _impl_NotesInputMixin__handle_project_repo, _impl_NotesInputMixin__handle_transfer, _impl_NotesInputMixin__handle_unpushed_push_menu, _impl_NotesInputMixin__handle_worktree_diff
from .notes_mode_input_handle6 import _impl_NotesInputMixin__handle_backlog_review, _impl_NotesInputMixin__handle_github_activity, _impl_NotesInputMixin__handle_goal_refinement, _impl_NotesInputMixin__handle_original_restore_confirmation, _impl_NotesInputMixin__handle_project, _impl_NotesInputMixin__handle_project_config, _impl_NotesInputMixin__handle_project_delete_confirmation, _impl_NotesInputMixin__handle_project_export, _impl_NotesInputMixin__handle_project_merge_confirmation, _impl_NotesInputMixin__handle_project_prompt, _impl_NotesInputMixin__handle_project_rename, _impl_NotesInputMixin__handle_task_split, _impl_NotesInputMixin__handle_task_split_prompt
from .notes_mode_input_help import _impl_NotesInputMixin__help_pages_now, _impl_NotesInputMixin__toggle_help_search



class NotesInputMixin:
    """Key handling mixed into :class:`NotesModeController`."""
    def handle_wheel(self, direction: WheelDirection, shift_down: set[int], ctrl_down: bool=False, alt_down: bool=False, left_alt_down: bool | None=None, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False, caps_lock: bool=False, forwarded_down: set[int] | None=None, forward: Callable[[InputEvent], RouteDecision] | None=None):
        return _impl_NotesInputMixin_handle_wheel(self, direction, shift_down, ctrl_down, alt_down, left_alt_down, left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward)
    def _drain_optional_integration_results(self):
        return _impl_NotesInputMixin__drain_optional_integration_results(self)
    def handle(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, alt_down: bool=False, meta_down: bool=False, left_alt_down: bool | None=None, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False, caps_lock: bool=False, forwarded_down: set[int] | None=None, forward: Callable[[InputEvent], RouteDecision] | None=None):
        """Route one Notes input event to the current screen.
        Parameters: self - controller; event - private keystroke; shift_down - shift keys;
        ctrl_down, alt_down, meta_down - modifier flags; left_alt_down, left_ctrl_down,
        right_ctrl_down - sided modifiers; caps_lock - caps state; forwarded_down -
        forwarded keys; forward - passthrough callback.
        Returns: routing decision with optional private payload.
        """
        # Help and picker transitions require silent input dispatch. Never
        # print here or wait for disk synchronization.
        # Only an exact preset chord may enter a Notes handler with Super.
        if meta_down and event.value and not (
            preset_chord(event.code, ctrl_down, meta_down, shift_down, alt_down)
            and self._date_editor_popup is None
            and (self.mode == "compose" or (
                self.mode in ("view", "text_edit") and self.list_kind in ("active", "daily")
            ))
        ):
            return forward(event) if forward else (True, None, None)
        drafts = getattr(self.store, "drafts", None)
        previous_mode = self.mode
        previous_id = self._summary_session_id if previous_mode == "summary_edit" else self._editing_note_id
        result = _impl_NotesInputMixin_handle(self, event, shift_down, ctrl_down, alt_down, meta_down, left_alt_down, left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward)
        if (
            drafts is not None and event.value
            and "help" not in (previous_mode, self.mode)
            and (previous_mode in ("compose", "text_edit", "summary_edit") or self.mode == "compose")
        ):
            drafts.capture(self, previous_mode, previous_id)
        return result
    def _handle_date_editor_popup(self, event: InputEvent, *, ctrl_down: bool, shift_down: set[int], caps_lock: bool=False):
        return _impl_NotesInputMixin__handle_date_editor_popup(self, event, ctrl_down=ctrl_down, shift_down=shift_down, caps_lock=caps_lock)
    def _handle_view(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool=False, meta_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
        return _impl_NotesInputMixin__handle_view(self, event, shift_down, ctrl_down, alt_down, meta_down, left_ctrl_down, right_ctrl_down)
    def _handle_search(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
        return _impl_NotesInputMixin__handle_search(self, event, shift_down, ctrl_down, caps_lock)
    def _handle_text_edit(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, meta_down: bool, caps_lock: bool, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
        return _impl_NotesInputMixin__handle_text_edit(self, event, shift_down, ctrl_down, alt_down, meta_down, caps_lock, left_ctrl_down, right_ctrl_down)
    def _handle_images(self, event: InputEvent, ctrl_down: bool, shift_down: set[int]):
        return _impl_NotesInputMixin__handle_images(self, event, ctrl_down, shift_down)
    def _handle_image_confirmation(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_image_confirmation(self, event)
    def _handle_paste_confirmation(self, event):
        return _impl_NotesInputMixin__handle_paste_confirmation(self, event)
    def _handle_delete_confirmation(self, event):
        return _impl_NotesInputMixin__handle_delete_confirmation(self, event)
    def _handle_cannot_one_agent_confirmation(self, event):
        return _impl_NotesInputMixin__handle_cannot_one_agent_confirmation(self, event)
    def _handle_unpushed_push_confirmation(self, event):
        return _impl_NotesInputMixin__handle_unpushed_push_confirmation(self, event)
    def _handle_deadline(self, event: InputEvent, alt_down: bool):
        return _impl_NotesInputMixin__handle_deadline(self, event, alt_down)
    def _handle_notify_before(self, event: InputEvent, alt_down: bool):
        return _impl_NotesInputMixin__handle_notify_before(self, event, alt_down)
    def _handle_recurrence_window(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_recurrence_window(self, event)
    def _handle_event_editor(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False, shift_down: set[int] | None=None):
        return _impl_NotesInputMixin__handle_event_editor(self, event, alt_down, ctrl_down, shift_down)
    def _handle_schedule_editor(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False):
        return _impl_NotesInputMixin__handle_schedule_editor(self, event, alt_down, ctrl_down)
    def _handle_help(self, event: InputEvent, shift_down: set[int] | None=None, ctrl_down: bool=False, caps_lock: bool=False):
        return _impl_NotesInputMixin__handle_help(self, event, shift_down, ctrl_down, caps_lock)
    def _help_pages_now(self):
        return _impl_NotesInputMixin__help_pages_now(self)
    def _toggle_help_search(self):
        return _impl_NotesInputMixin__toggle_help_search(self)
    def _handle_help_search(self, event: InputEvent, shift_down: set[int], caps_lock: bool):
        return _impl_NotesInputMixin__handle_help_search(self, event, shift_down, caps_lock)
    def _handle_calendar(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_calendar(self, event)
    def _handle_recurring(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_recurring(self, event)
    def _handle_chain_pick(self, code: int):
        return _impl_NotesInputMixin__handle_chain_pick(self, code)
    def _handle_retry_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesInputMixin__handle_retry_prompt(self, event, shift_down, ctrl_down, caps_lock)
    def _handle_compose(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool, meta_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
        return _impl_NotesInputMixin__handle_compose(self, event, shift_down, ctrl_down, alt_down, caps_lock, meta_down, left_ctrl_down, right_ctrl_down)
    def _handle_filter(self, event: InputEvent, shift_down: set[int]):
        return _impl_NotesInputMixin__handle_filter(self, event, shift_down)
    def _handle_group(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_group(self, event)
    def _handle_group_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesInputMixin__handle_group_config(self, event, shift_down, ctrl_down, caps_lock)
    def _handle_dispatch_skills(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_dispatch_skills(self, event)
    def _handle_dispatch_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
        return _impl_NotesInputMixin__handle_dispatch_prompt(self, event, shift_down, ctrl_down, caps_lock)
    def _handle_group_members(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_group_members(self, event)
    def _handle_tag(self, event: InputEvent, alt_down: bool):
        return _impl_NotesInputMixin__handle_tag(self, event, alt_down)
    def _handle_tag_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesInputMixin__handle_tag_config(self, event, shift_down, ctrl_down, caps_lock)
    def _handle_project_repo(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_project_repo(self, event)
    def _handle_commit_log(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_commit_log(self, event)
    def _handle_worktree_diff(self, event: InputEvent, ctrl_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
        return _impl_NotesInputMixin__handle_worktree_diff(self, event, ctrl_down, left_ctrl_down, right_ctrl_down)
    def _handle_note_worktree(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_note_worktree(self, event)
    def _handle_transfer(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool, *, alt_down: bool=False):
        return _impl_NotesInputMixin__handle_transfer(self, event, shift_down, ctrl_down, caps_lock, alt_down=alt_down)
    def _handle_agent_untagged_confirmation(self, event, alt_down: bool=False):
        return _impl_NotesInputMixin__handle_agent_untagged_confirmation(self, event, alt_down)
    def _handle_model_catalog(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_model_catalog(self, event)
    def _handle_agent_preset_pick(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_agent_preset_pick(self, event)
    def _handle_agent_presets(self, event: InputEvent, alt_down: bool):
        return _impl_NotesInputMixin__handle_agent_presets(self, event, alt_down)
    def _handle_agent(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
        return _impl_NotesInputMixin__handle_agent(self, event, shift_down, ctrl_down, caps_lock)
    def _handle_unpushed_push_menu(self, event: InputEvent, alt_down: bool=False):
        return _impl_NotesInputMixin__handle_unpushed_push_menu(self, event, alt_down)
    def _handle_project(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False, shift_down: set[int] | None=None, left_alt_down: bool | None=None, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False, meta_down: bool=False):
        return _impl_NotesInputMixin__handle_project(self, event, alt_down, ctrl_down, shift_down, left_alt_down, left_ctrl_down, right_ctrl_down, meta_down)
    def _handle_github_activity(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_github_activity(self, event)
    def _handle_project_merge_confirmation(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_project_merge_confirmation(self, event)
    def _handle_project_delete_confirmation(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesInputMixin__handle_project_delete_confirmation(self, event, shift_down, ctrl_down, caps_lock)
    def _handle_project_export(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_project_export(self, event)
    def _handle_project_prompt(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_project_prompt(self, event)
    def _handle_original_restore_confirmation(self, event):
        return _impl_NotesInputMixin__handle_original_restore_confirmation(self, event)
    def _handle_goal_refinement(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool):
        return _impl_NotesInputMixin__handle_goal_refinement(self, event, shift_down, ctrl_down, alt_down, caps_lock)
    def _handle_task_split(self, event: InputEvent):
        return _impl_NotesInputMixin__handle_task_split(self, event)
    def _handle_backlog_review(self, event: InputEvent, ctrl_down: bool, alt_down: bool, shift_down: set[int]):
        return _impl_NotesInputMixin__handle_backlog_review(self, event, ctrl_down, alt_down, shift_down)
    def _handle_task_split_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool):
        return _impl_NotesInputMixin__handle_task_split_prompt(self, event, shift_down, ctrl_down, alt_down, caps_lock)
    def _handle_project_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesInputMixin__handle_project_config(self, event, shift_down, ctrl_down, caps_lock)
    def _handle_project_rename(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesInputMixin__handle_project_rename(self, event, shift_down, ctrl_down, caps_lock)
