"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode.py (SRP split): aux.

The facade notes_mode.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import calendar
import os
import random
import re
import shutil
import subprocess
import time
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from evdev import ecodes
from ..base_component import BaseComponent
from ..hotkey_binding import HotkeyBinding
from ..keyboard.translator import KeyTranslator
from ..notes.external_editor import edit_note_in_vscode
from ..notes.copy_notifier import (
    NotesCopyNotifier,
)
from ..notes.job_panel import JobCoordinator
from ..notes.chat_handoff import (
    NIGHT_MODE_PROMPT_SUFFIX,
    build_handoff_prompt,
    build_retry_prompt,
    capture_chat_transcript,
    create_handoff_worktree,
    write_handoff_transcript_markdown,
)
from ..notes.dispatch_skills import (
    DispatchSkill,
    read_dispatch_skills,
    skill_invocation,
)
from ..notes.worktree_transfer import (
    build_acc_transfer_argv,
    compact_transcript_text,
    context_fill_bar,
    estimate_transfer_tokens,
    invoke_acc_transfer,
    model_context_window,
    package_transcript_markdown,
    resolve_acc_binary,
    transfer_launch_allowed,
)
from ..notes.card_images import CardImageManager
from ..notes.primary_monitor import refresh_primary_monitor
from ..notes.project_system_prompt import (
    ProjectPromptProgress,
    ProjectPromptResult,
    ProjectSystemPromptService,
)
from ..notes.project_export import (
    ProjectExportCompressProgress,
    ProjectExportCompressResult,
    ProjectExportCompressService,
)
from ..notes.project_rename import (
    ProjectRenameResult,
    ProjectRenameService,
)
from ..notes.date_phrase import (
    DatePhraseService,
)
from ..notes.goal_refinement import (
    GoalRefinementProgress,
    GoalRefinementResult,
    GoalRefinementService,
)
from ..notes.task_split import TaskSplitService
from ..notes.brain_dump import (
    BrainDumpProgress,
    BrainDumpResult,
    BrainDumpService,
)
from ..notes.backup import create_notes_backup
from ..notes import uncategorized_send  # noqa: F401  (re-exported for tests)
from ..notes.calendar_view import (
    month_occurrences as _month_occurrences,
    render_calendar as _render_calendar_screen,
    render_recurring as _render_recurring_screen,
    week_bounds as _week_bounds,
)
from ..output.clipboard_manager import ClipboardManager
from ..agent_monitor.auto_shutdown import AutoShutdownController
# Re-exported so existing ``from src.hotkey.notes_mode import
# sanitize_agent_title`` call sites keep working after the sanitizer moved into
# the shared src/notes/agent_title.py module (the workflow notifier needs it
# too and cannot import this module without a cycle).
from ..notes.agent_title import (
    ACC_MAIN_CHECKOUT_WORKTREE_LABEL,
    sanitize_agent_title,
)
from ..notes.browse_filter import (
    FILTER_CATEGORIES,
)
from .model_catalog import (
    ModelCatalogPreferences,
    ModelOption,
    model_launch_args,
)
from ..notes.dupecheck_settings import (
    INITIAL_DUPECHECK_DELAY_SECONDS,
    read_dupecheck_interval,
)
from ..notes.notes_store import (
    AgentPreset,
    chain_note_after,
    EventOccurrence,
    GroupEntry,
    NoteDuplicate,
    NoteEntry,
    NotesStore,
    ProjectCompletion,
    _AGENT_EFFORT_LEVELS as _REASONING_EFFORT_LEVELS,
    RECURRENCE_WEEKDAY_CODES,
    TagEntry,
)
from ..notes.project_unpushed import (
    ProjectUnpushedCache,
    ProjectVisibilityCache,
    UnpushedPushCandidate,
    build_unpushed_push_plan,
    compute_off_main_count,
    format_public_push_preview,
    format_push_result_body,
    push_unpushed_repos,
)
from ..notes.project_commits import ProjectCommitAgeCache
from ..notes.acc_activity import AccActivityCache as ProjectCommitDaysCache
from ..notes.token_usage import DailyTokenCache
from ..notes.project_github_stats import ProjectGithubStatsCache
from ..notes.repo_clone_menu import (
    DEFAULT_OWNER as CLONE_DEFAULT_OWNER,
    CloneFetchProgress,
    CloneMenuRow,
    ClonePlanItem,
    GitCloneProgress,
    RemoteRepoInfo,
    add_favourite_owner,
    build_clone_menu_rows,
    clone_repo_primary_branch,
    format_clone_fetch_progress_line,
    format_clone_row_label,
    format_git_progress_bar,
    list_owner_repos,
    list_owners_repos,
    normalize_owner,
    overall_clone_percent,
    plan_clones,
    read_favourite_owners,
    read_last_owner,
    read_owner_repo_cache,
    remove_favourite_owner,
    suggest_project_label,
    suggest_project_name,
    write_last_owner,
)
from ..notes.agent_worktree_sessions import AgentWorktreeSessionCache
from ..notes.project_diffstat import ProjectDiffStatCache
from ..notes.worktree_behind import WorktreeBehindCache
from ..notes.agent_continue import continue_note_agent, note_has_registry_link
from ..notes.kitty_outline import resolve_kitty_targets_for_tmux
from ..notes.workspace_runtime import (
    deactivate_session_by_id,
    launch_terminal_window,
)
from ..overlay.notes_display import (
    format_completion_footer,
    format_progress_bar,
    project_row_prefix,
    TAG_NAME_TERMINATOR,
    TAG_ROW_MARKER,
    timeline_payload,
    TimelineItem,
)
from ..overlay.overlay_protocol import OverlayController
from .line_editor import LineEditor
from .multiline_editor import MultiLineEditor
from .notes_session_suspend import (
    SessionSnapshot,
    capture_session,
    restore_session,
)
# Every notes-app key binding lives in one file, :mod:`.notes_keymap`. Import
# (and re-export) them here so this controller — and existing
# ``from src.hotkey.notes_mode import <BINDING>`` importers — keep working.
# When adding a feature with a new key, add the binding there, not here; see
# that module's docstring for the checklist and the Nordic-layout constraint.
from .notes_keymap import (  # noqa: F401  (re-exported for existing importers)
    _ALT_DIGIT_SLOTS,
    _AUTOREPEAT_TIME_EDITOR_MODES,
    _AUTOREPEAT_VERTICAL_LIST_MODES,
    ACC_SESSION_BIND_KEYCODE,
    ACC_COMPLETION_DISMISS_KEYCODE,
    BENCH_REVEAL_KEYCODE,
    CANNOT_ONE_AGENT_KEYCODE,
    COMPOSE_PIN_KEYCODE,
    CHRONOTYPE_SORT_KEYCODE,
    CODEX_INSTANCE_KEYCODE,
    CODEX_INSTANCE_QUICK_DIGITS,
    PROJECT_CODEX_INSTANCE_KEYCODE,
    PROJECT_REORDER_DIRECTIONS,
    PROJECT_ACTIVITY_LOG_KEYCODE,
    CODEX_INSTANCE_OVERRIDE_DIGITS,
    FOCUSED_CODEX_INSTANCE_KEYCODE,
    CODE_QUESTION_KEYCODE,
    QUESTION_KEYS,
    QUESTION_MODIFIER,
    QUESTION_RESULTS,
    FOCUSED_REVIEW_KEYCODE,
    REVIEW_AGENT_KEYCODE,
    REVIEW_DECLINE_KEYCODE,
    REVIEW_SUBJECT_KEYCODE,
    BIND_DIRECTORY_KEYCODE,
    DATE_EDITOR_POPUP_KEYCODE,
    FOCUSED_TRANSFER_KEYCODE,
    STOPPED_BATCH_TRANSFER_KEYCODE,
    FOCUSED_PROMPT_COPY_KEYCODE,
    FOCUSED_PROMPT_HISTORY_KEYCODE,
    PROMPT_HISTORY_MERGE_KEYCODE,
    _clamp_slot_page,
    _DAILY_NUMPAD_SLOTS,
    LAST_EDITED_KEYCODE,
    _line_editor_autorepeat_allowed,
    MODEL_CYCLE_BACK_KEYCODE,
    MODEL_CYCLE_FWD_KEYCODE,
    MODEL_PROVIDER_BACK_KEYCODE,
    MODEL_PROVIDER_FWD_KEYCODE,
    ORIGINAL_RESTORE_KEYCODE,
    PRIORITY_KEYS,
    PROMPT_COPY_KEYCODE,
    _PROJECT_DIGIT_SLOTS,
    project_quick_assign_slot,
    REASONING_EFFORT_DOWN_KEYCODE,
    REASONING_EFFORT_UP_KEYCODE,
    _slot_page_count,
    _slot_page_for_index,
    _SLOT_PAGE_SIZE,
    TIMELINE_CYCLE_NEXT_KEYCODE,
    TIMELINE_CYCLE_PAST_KEYCODE,
    TASK_SPLIT_KEYCODE,
    BACKLOG_REVIEW_KEYCODE,
    TASK_SPLIT_REPROMPT_KEYCODE,
    TODO_DONE_KEYCODE,
    UNPUSHED_PUSH_KEYCODE,
    UNPUSHED_OVERVIEW_KEYCODE,
    WORKTREE_MERGE_KEYCODE,
    WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE,
    WORKSPACE_FILTER_KEYCODE,
    _VIEW_TRIGGERS,
    _WHEEL_NAVIGATION_MODES,
)
# Module-level constants and small helpers now live in notes_mode_constants;
# they are re-exported here so ``notes_mode.<NAME>`` keeps resolving for
# existing call sites and for tests that monkeypatch ``notes_mode.<NAME>``.
from .notes_mode_constants import (  # noqa: F401  (re-exported on purpose)
    _AGENT_CLIS,
    BRAIN_DUMP_OVERLAY_COLOR,
    CLONE_PROGRESS_OVERLAY_COLOR,
    _color_hex,
    _COMMIT_LOG_ROWS,
    _commit_log_window_start,
    CONFIRM_OVERLAY_COLOR,
    _EXTERNAL_EDIT_PENDING,
    EXTERNAL_EDIT_PERSIST_FAILED,
    _FILTER_CATEGORY_LABELS,
    GOAL_REFINEMENT_OVERLAY_COLOR,
    _join_hint_segments,
    MAX_VISIBLE_ROWS,
    _MENU_PROGRESS_BAR_WIDTH,
    _menu_window_start,
    MISSING_ORIGINAL_FLASH_SECONDS,
    NAV_JUMP_SIZE,
    NO_ORIGINAL_TEXT_MESSAGE,
    _normalize,
    NOTES_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    PHRASE_AUTOMATION_NOTES_FILE_ENV,
    PAGE_SIZE,  # noqa: F401 (re-exported for call sites/tests)
    _PROJECT_CONFIG_FIELDS,
    _PROJECT_DEFAULT_COLOR,
    PROJECT_EXPORT_OVERLAY_COLOR,
    PROJECT_PROMPT_OVERLAY_COLOR,
    PUSH_RESULT_OVERLAY_COLOR,
    RECURRENCE_WINDOW_OVERLAY_COLOR,
    RESTORE_ORIGINAL_OVERLAY_COLOR,
    RouteDecision,
    SEARCH_QUERY_MARKER,
    TIMELINE_DEFAULT_DIRECTION,
    TIMELINE_DEFAULT_HOURS,
    TIMELINE_WINDOW_MAX_HOURS,
    TIMELINE_WINDOW_STEP_HOURS,
    TODO_QUICK_OVERLAY_COLOR,
    VIBE_MODE_TAG,
    _VISIBLE_ROWS_CACHE,
    visible_rows_for_primary_monitor,
    _WORKTREE_DIFF_MIN_ROWS,
    _WORKTREE_DIFF_SESSION_LINES,
    _worktree_session_line,
    WorktreeBreakdownRow,
)
from .notes_repo_discovery import (  # noqa: F401  (re-exported for call sites/tests)
    _git_common_dir_for_checkout,
    _git_lines,
    _one_line_preview,
    _REPO_SCAN_MAX_DEPTH,
    _SHARED_WORKTREES_DIRNAME,
    _WORKTREE_GIT_TIMEOUT,
    discover_git_repos,
    is_under_shared_worktrees_store,
    list_repo_worktrees,
    main_checkout_for_path,
    resolve_default_project_checkout,
)
from .notes_agent_launch import (  # noqa: F401  (re-exported for call sites/tests)
    ACC_CODEX_INSTANCE_ENV,
    _agent_launch_env,
    _default_agent_launcher,
    _dispatch_prompt_body,
    _prepend_dispatch_skills,
    _TMUX_NESTED_ENV_KEYS,
    _wip_worktree_prompt,
    _worktree_agent_prompt,
    DISPATCH_PROMPT_TEMPLATE,
    WIP_WORKTREE_PROMPT_TEMPLATE,
    WORKTREE_AGENT_PROMPT_TEMPLATE,
)
from .notes_mode_agent_config import (  # noqa: F401  (re-exported for call sites/tests)
    NotesAgentConfigMixin,
    _AGENT_EFFORT_CLIS,
    _AGENT_EFFORTS,
    _AGENT_EFFORTS_BY_CLI,
    _AGENT_EFFORTS_GPT6_ASTRA,
    _AGENT_FIXED_DEFAULTS,
    _AGENT_MODEL_EFFORTS,
    _AGENT_MODELS,
    _MODEL_CYCLE,
    _compat_model_rows,
)
from .notes_mode_acc_binding import NotesAccBindingMixin
from .notes_mode_agent_launch import NotesAgentLaunchMixin
from .notes_mode_agent_monitor import NotesAgentMonitorMixin
from .notes_mode_browse import NotesBrowseMixin
from .notes_mode_clipboard import NotesClipboardMixin
from .notes_mode_clone import NotesCloneMixin
from .notes_mode_datephrase import NotesDatePhraseMixin
from .notes_mode_duplicates import NotesDuplicatesMixin
from .notes_mode_editing import NotesEditingMixin
from .notes_mode_goals import NotesGoalsMixin
from .notes_mode_hints import NotesHintsMixin
from .notes_mode_input import NotesInputMixin
from .notes_mode_lifecycle import NotesLifecycleMixin
from .notes_mode_projects import NotesProjectsMixin
from .notes_mode_push import NotesPushMixin
from .notes_mode_codex_instance import NotesCodexInstanceMixin
from .notes_mode_merge import NotesMergeMixin
from .notes_mode_screens import NotesScreensMixin
from .notes_mode_rendering import NotesRenderingMixin
from .notes_mode_original_restore import NotesOriginalRestoreMixin
from .notes_mode_overlay_state import NotesOverlayStateMixin
from .notes_mode_scheduling import NotesSchedulingMixin
from .notes_mode_sections import NotesSectionsMixin
from .notes_mode_selection import NotesSelectionMixin
from .notes_mode_attributes import NotesAttributesMixin
from .notes_mode_autorepeat import NotesAutorepeatMixin
from .notes_mode_chain import NotesChainMixin
from .notes_mode_sessions import NotesSessionsMixin
from .notes_mode_shutdown import NotesShutdownMixin
from .notes_mode_state import (
    daemon_thread_runner,
    init_agent_catalog_state,
    init_background_job_state,
    init_clone_transfer_state,
    init_interaction_state,
)
from .notes_mode_tags import NotesTagsMixin
from .notes_mode_transfer import NotesTransferMixin
from .notes_mode_views import NotesViewsMixin
from .notes_mode_timefields import NotesTimeFieldsMixin
from .notes_mode_trello import NotesTrelloMixin
from .notes_mode_worktree import NotesWorktreeMixin
from .notes_mode_summary import NotesSummaryEditingMixin

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode')


def _impl_NotesModeController_open_for_trigger(self, keycode: int):
    """Open notes mode for a §-prefixed trigger key, if one matches.

    Args:
        keycode: The evdev key code pressed immediately after the § prefix.

    Returns:
        A route decision swallowing the key when notes mode opened, or
        ``None`` when the key is not a notes trigger (so the router can fall
        back to its normal sequence handling).
    """
    if keycode == _facade().ecodes.KEY_LEFT:
        return self.enter_compose()
    view = _facade()._VIEW_TRIGGERS.get(keycode)
    if view is not None:
        # Opening the notes UI is also when the monitor layout is
        # re-checked: one tiny ``xrandr --current --query`` fingerprint
        # that only pays for a full probe when a screen was actually added,
        # removed, moved, or re-primaried since the last open. Everything
        # downstream (the red default ``M#`` on project rows and the launch
        # placement) then reads the refreshed cache for free.
        _facade().refresh_primary_monitor(logger=self.logger)
        previous_rows = self._max_visible_rows
        self._max_visible_rows = _facade().visible_rows_for_primary_monitor(self.logger)
        if self._max_visible_rows != previous_rows:
            self.logger.info(
                "notes_mode.py_visible_rows_refreshed",
                previous_rows=previous_rows,
                max_visible_rows=self._max_visible_rows,
            )
        from_top, paginated = view
        return self.enter_view(from_top=from_top, paginated=paginated)
    return None


def _impl_NotesModeController_open_for_wheel(self, direction: WheelDirection):
    """Open notes mode for a §+wheel trigger, matching §+arrow placement.

    Wheel-down opens the browse list with the newest note selected at the
    top; wheel-up opens with the oldest note at the bottom. Paginated §+Home
    has no wheel equivalent.

    Args:
        direction: Parsed scroll direction from a ``REL_WHEEL`` event.

    Returns:
        A route decision swallowing the wheel step when notes mode opened,
        or ``None`` when the direction is not a browse opener.
    """
    if direction == "down":
        return self.enter_view(from_top=True, paginated=False)
    if direction == "up":
        return self.enter_view(from_top=False, paginated=False)
    return None


def _impl_NotesModeController_suspend_session(self):
    """Park the current screen (Ctrl+Esc) and close the overlay.

    Unlike Esc, this does not throw the screen away: the mode, cursor,
    submenu selection, and any half-typed note are captured first, so the
    next ``§ + ↑/↓/Home`` or ``§ + wheel`` reopens on exactly this screen.
    It works from every menu, editor, and picker — the snapshot is taken
    from the controller's own state rather than a per-mode list.

    Draft images are kept on disk (the normal close discards them) because
    the compose draft they belong to is coming back.

    Returns:
        The standard route decision (event swallowed, nothing typed).
    """
    self.log_entry("notes_mode.py_suspend_session", mode=self.mode)
    if not self.active:
        return False, None, None
    if self._external_edit_in_progress:
        # A VS Code round-trip owns the session; parking it would strand the
        # editor hand-off with no screen to return to.
        self.logger.info("notes_mode.py:suspend_session_skipped_external_edit")
        return False, None, None
    snapshot = _facade().capture_session(self)
    self._suspending = True
    try:
        self.reset()
    finally:
        self._suspending = False
    self._suspended_session = snapshot
    self.logger.info(
        "notes_mode.py:session_suspended",
        mode=snapshot.mode,
        attributes=len(snapshot.attributes),
        editors=len(snapshot.editors),
    )
    print("§ session parked (Ctrl+Esc). Reopen with § + ↑/↓/Home or § + wheel.")
    return False, None, None


def _impl_NotesModeController__resume_suspended_session(self):
    """Reopen the screen parked by :meth:`suspend_session`.

    The parked lists are restored as they were rather than re-read from
    disk, so the user lands on the identical screen they left; normal
    navigation refreshes them from that point on.

    Returns:
        The standard route decision (event swallowed, nothing typed).
    """
    snapshot = self._suspended_session
    self._suspended_session = None
    if snapshot is None:  # pragma: no cover - defensive guard
        return self.enter_view(from_top=True, paginated=False)
    self.log_entry("notes_mode.py_resume_suspended_session", mode=snapshot.mode)
    if not self.active:
        self.store.begin_sync_batch()
    self.active = True
    _facade().restore_session(self, snapshot)
    # The park may be resumed on a different desktop than it was taken on,
    # so the workspace filter is re-resolved against the workspace we are
    # actually reopening on instead of restoring the parked view verbatim.
    # Browse lists are rebuilt only when that actually changes the wall, to
    # keep the promise that a parked screen comes back exactly as it was.
    previous_filter = self._workspace_filter
    previous_active = self._workspace_filter_active
    self._refresh_workspace_filter()
    if (
        self._workspace_filter_active != previous_active
        or self._workspace_filter != previous_filter
    ):
        self._reload_active_lists()
        total = len(self.notes)
        self.revealed = min(_facade().PAGE_SIZE, total) if self.paginated else total
        self.cursor = min(self.cursor, max(total - 1, 0))
    # Hold latches never span a close/reopen, and the monitor geometry may
    # have changed while the session was parked.
    self._clear_browse_move_hold_state()
    self._max_visible_rows = _facade().visible_rows_for_primary_monitor(self.logger)
    self._resume_browse_overlay()
    self.overlay.set_color(self._resumed_overlay_color())
    self.overlay.show("", centered=True)
    self._restore_overlay_for_mode()
    self._refresh_daily_box()
    print(f"§ parked session restored ({self.mode}). Esc closes it normally.")
    return False, None, None


def _impl_NotesModeController__aux_store(self):
    """Return the store behind the currently shown drill-in view."""
    return self.done_store if self.list_kind == "done" else self.history_store


def _impl_NotesModeController_wheel_navigation_active(self):
    """Return whether wheel steps should move list selection.

    Compose and inline config editors keep wheel events for the focused app;
    browse menus and picker sub-views that already navigate with ↑/↓ consume
    wheel steps the same way. While VS Code owns a Ctrl+Shift+E edit the browse
    UI is suspended so wheel steps reach the focused editor instead.
    """
    if self._external_edit_in_progress:
        return False
    return self.active and self.mode in _facade()._WHEEL_NAVIGATION_MODES


def _impl_NotesModeController__entry_by_id(self, note_id: str | None):
    """Find a note in the currently loaded active blocks by stable id."""
    wanted = (note_id or "").strip()
    if not wanted:
        return None
    for entry in (
        *self.in_progress_entries,
        *self.scheduled_entries,
        *self.entries,
        *self.blocked_entries,
    ):
        if entry.id == wanted:
            return entry
    return None


def _impl_NotesModeController_reset(self, *, force: bool=False):
    """Close notes mode and restore the overlay's default appearance.

    Parameters: self - notes controller; force - also reset an inactive controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}, force={force}")
    self.log_entry("notes_mode.py_reset", active=self.active, force=force)
    if not self.active and not force:
        print(None)
        return
    view = getattr(self, "_async_help_view", None)
    if view is not None:
        view.close()
    self.active = False
    self._cancel_browse_git_repaint()
    self.mode = "view"
    self.list_kind = "active"
    self.notes = []
    self.entries = []
    self.in_progress_entries = []
    self.scheduled_entries = []
    self.blocked_entries = []
    # Lists were zeroed without going through _reload_active_lists, so
    # drop the cached navigation order to avoid a stale index set.
    self._navigation_indices_cache = None
    self._project_completion_cache = None
    self._project_completion_file_token = None
    self._chain_pick = None
    self.cursor = 0
    self.revealed = 0
    self.expanded = False
    self.multiline_expanded = False
    self._external_edit_in_progress = False
    self._external_edit_suspended_browse = False
    self._return_paginated = False
    self._draft_pending = False
    self._editing_store = None
    self._editing_index = None
    self._editing_note_id = None
    self._editor.reset("")
    self._compose_priority = None
    self._compose_pinned = False
    self._deadline_value = None
    self._deadline_field = 0
    self._notify_before_value = None
    self._notify_before_field = 0
    self._event_value = None
    self._event_field = 0
    self._date_editor_popup = None
    self._compose_time_focus = None
    self._schedule_value = None
    self._schedule_field = 0
    self._compose_notify = True
    # A Ctrl+Esc park is not a discard: the compose draft (and therefore its
    # attached images) is coming back on the next open.
    if self._compose_images and not self._suspending:
        self.image_manager.discard_draft_images(self._compose_images)
    self._compose_images = []
    self._compose_project = None
    self._compose_agent_harness = None
    self._compose_agent_model = None
    self._compose_agent_effort = None
    self._projects = []
    self._project_cursor = 0
    self._project_return = "view"
    self._project_config_id = None
    self._project_name_editor.reset("")
    self._project_label_editor.reset("")
    self._project_color = list(_facade()._PROJECT_DEFAULT_COLOR)
    self._project_field = 0
    self._project_rename_id = None
    self._project_rename_editor.reset("")
    self._project_rename_status = ""
    self._filter_cursor = 0
    self._filter_draft = {category: set() for category in _facade().FILTER_CATEGORIES}
    # Tag submenu state mirrors the project submenu so reset clears both.
    self._tags = []
    self._tag_cursor = 0
    self._tag_return = "view"
    self._tag_target_note_id = None
    self._tag_config_id = None
    self._tag_name_editor.reset("")
    self._tag_color = list(_facade()._PROJECT_DEFAULT_COLOR)
    self._tag_field = 0
    self._filter_category = 0
    self._groups = []
    self._group_cursor = 0
    self._group_members_id = None
    self._group_member_cursor = 0
    self._group_config_id = None
    self._group_name_editor.reset("")
    self._compose_tags = []
    self._marked_ids = set()
    self._shift_select_anchor = None
    self._shift_range_ids = set()
    self._agent_multi_ids = []
    self._clear_handoff_state()
    self._clear_browse_move_hold_state()
    self._compose_daily = False
    self._compose_night_mode = False
    self._compose_cannot_one_agent = False
    # Closing the menu also drops the quick-add banner/color mode so the
    # next plain §+Left compose opens blue again.
    self._todo_quick = False
    self._daily_entries = []
    self._pending_delete = None
    self._pending_project_delete = None
    self._project_delete_name_editor.reset("")
    self._pending_project_merge = None
    self._pending_paste = None
    self._pending_prompt_copy = None
    self._pending_agent_untagged = None
    self._pending_cannot_one_agent = None
    self._cannot_one_agent_bypass = False
    self._pending_unpushed_push = None
    self._unpushed_push_candidates = ()
    self._unpushed_push_cursor = 0
    self._unpushed_private_only_push_menu = False
    with self._unpushed_overview_lock:
        self._unpushed_overview_rows = ()
        self._unpushed_overview_page = 0
        self._unpushed_overview_generation += 1
        self._unpushed_overview_loading = False
        self._unpushed_overview_ready = False
    self._unpushed_push_reviewed_path = None
    self._unpushed_push_reviewed_paths.clear()
    self._merge_conflict_results = []
    self._merge_instance_picker = None
    self._codex_instance_picker = None
    self._pending_push_result = None
    self._pending_reset_warning = None
    self._hide_confirm_popup()
    # Per-note agent-config editor state is cleared on close so a later
    # browse session never inherits a stale note id or stored config.
    self._agent_config_store = None
    self._agent_config_index = None
    self._agent_config_id = None
    self._agent_config_note = None
    self._agent_config_path = None
    self._agent_config_extra_env = {}
    self._agent_presets = []
    self._agent_preset_cursor = 0
    self._agent_preset_mode = False
    self._agent_preset_edit_id = None
    self._goal_refinement_targets = ()
    self._task_split_target = None
    self._task_split_result = None
    self._task_split_request_id += 1
    self._goal_refinement_request_id += 1
    self._goal_refinement_running = False
    self._goal_refinement_applying = False
    self._task_split_applying = False
    self._task_split_prompt_editor.reset("")
    self._backlog_review_active = False
    self._backlog_review_entries = ()
    self._backlog_review_ids = ()
    self._backlog_review_index = 0
    self._backlog_review_unavailable_ids.clear()
    self._goal_refinement_stores = {}
    self._goal_questions = ()
    self._goal_answer_editor.reset("")
    self._goal_accept_enter_held = False
    # Closing the whole session also drops any temporary Ctrl+F query so
    # the next browse session starts from the bare S browse filter.
    self._search_query = ""
    self._search_caret = 0
    self._clear_sweep()
    # The daily box is a sibling of the notes overlay: it closes with it.
    self._hide_daily_box()
    # Drop the cached top timeline so a stale block never leads the next open,
    # and restore the default next-24h window for the following session.
    self._event_timeline_text = ""
    self._event_timeline_items = 0
    self._timeline_direction = _facade().TIMELINE_DEFAULT_DIRECTION
    self._timeline_hours = _facade().TIMELINE_DEFAULT_HOURS
    self._timeline_user_cycled = False
    # Hide the overlay first so the interface disappears instantly, then
    # close the session-wide git batch opened when the UI was first shown:
    # every mutation made while the interface was open lands in one
    # commit+push here, after the user is already back to work.
    self._suppress_browse_overlay()
    self.overlay.set_color(None)
    self.overlay.hide()
    # Flush the session batch off the hotkey thread: overlay.hide() only
    # queues the redraw, so a synchronous commit+push here would block the
    # event loop and keep the interface on screen until git finished. The
    # store is RLock-guarded per path, so a background flush is safe even
    # if notes mode reopens while the push is still running.
    _facade().threading.Thread(
        target=self.store.end_sync_batch,
        name="notes-session-flush",
        daemon=True,
    ).start()
    print(None)


