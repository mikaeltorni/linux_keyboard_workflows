"""Sibling module of src/hotkey/notes_mode.py (SRP split): constructor wiring.

The facade notes_mode.py re-exports these names so existing imports keep working.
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
from .notes_mode_aux import _impl_NotesModeController__aux_store, _impl_NotesModeController__entry_by_id, _impl_NotesModeController__resume_suspended_session, _impl_NotesModeController_open_for_trigger, _impl_NotesModeController_open_for_wheel, _impl_NotesModeController_reset, _impl_NotesModeController_suspend_session, _impl_NotesModeController_wheel_navigation_active


import importlib as _importlib


def _facade():
    """Return the facade module src.hotkey.notes_mode (lazy import avoids a cycle).

    Parameters: none.
    Returns: the src.hotkey.notes_mode module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode')


def _init_wiring(self, bench_window_close_thread_runner, brain_dump_service, brain_dump_thread_runner, chat_capturer, clipboard_manager, confirm_overlay, copy_notifier, daily_overlay, date_phrase_service, date_phrase_thread_runner, goal_refinement_service, goal_refinement_thread_runner, handoff_thread_runner, handoff_transcript_writer, handoff_worktree_factory, image_manager, job_coordinator, logger, model_catalog_path, model_catalog_save_runner, project_export_compress_service, project_export_thread_runner, project_prompt_service, project_prompt_thread_runner, project_rename_service, project_rename_thread_runner, review_controller, session_cleanup, session_cleanup_thread_runner, session_open_thread_runner, store, workflow_notifier):
        self.daily_overlay = daily_overlay
        # Independent overlay window (its own GTK helper process) that renders
        # destructive and clipboard-import confirmations as centred popups,
        # separate from the notes list so they are never footer lines at the
        # bottom of that window. ``None`` keeps the inline bottom-footer prompt.
        self.confirm_overlay = confirm_overlay
        self.workflow_notifier = workflow_notifier
        self.clipboard_manager = clipboard_manager
        self.copy_notifier = copy_notifier
        # Ctrl+Alt+Enter chat-handoff collaborators: the transcript capturer
        # reads the linked ACC tmux session's full scrollback, the transcript
        # writer persists it under the launch cwd's tmp/, the worktree factory
        # creates the isolated git worktree the new agent launches in, and the
        # thread runner moves that synchronous subprocess work off the grabbed
        # evdev loop. All four are injectable for tests.
        self._chat_capturer = chat_capturer or _facade().capture_chat_transcript
        self._handoff_worktree_factory = (
            handoff_worktree_factory or _facade().create_handoff_worktree
        )
        self._handoff_transcript_writer = (
            handoff_transcript_writer or _facade().write_handoff_transcript_markdown
        )
        self._handoff_thread_runner = handoff_thread_runner or _facade().daemon_thread_runner(
            "notes-chat-handoff"
        )
        self._session_cleanup = session_cleanup or (
            lambda session_id: _facade().deactivate_session_by_id(session_id, logger=logger)
        )
        self._session_cleanup_thread_runner = (
            session_cleanup_thread_runner
            or _facade().daemon_thread_runner("notes-session-cleanup")
        )
        self._bench_window_close_thread_runner = (
            bench_window_close_thread_runner
            or _facade().daemon_thread_runner("notes-bench-window-close")
        )
        # Opening/focusing an ACC session probes tmux, Kitty remote control, and
        # xdotool — all blocking I/O that must never run on the grabbed § hotkey
        # thread (see AGENTS.md "Input / evdev safety"). Enter dispatches the
        # decision here so the loop returns immediately.
        self._session_open_thread_runner = (
            session_open_thread_runner
            or _facade().daemon_thread_runner("notes-session-open")
        )
        self.image_manager = image_manager or _facade().CardImageManager(
            notes_path=store.path, logger=logger
        )
        self.model_catalog_preferences = _facade().ModelCatalogPreferences(model_catalog_path)
        self._model_catalog_save_runner = (
            model_catalog_save_runner
            or _facade().daemon_thread_runner("notes-model-catalog-save")
        )
        self.project_prompt_service = (
            project_prompt_service
            or _facade().ProjectSystemPromptService.from_store(store, logger=logger)
        )
        self._project_prompt_thread_runner = (
            project_prompt_thread_runner
            or _facade().daemon_thread_runner("notes-project-system-prompt")
        )
        self.project_export_compress_service = (
            project_export_compress_service
            or _facade().ProjectExportCompressService(logger=logger)
        )
        self._project_export_thread_runner = (
            project_export_thread_runner
            or _facade().daemon_thread_runner("phrase-automation-project-export")
        )
        self.project_rename_service = (
            project_rename_service or _facade().ProjectRenameService(logger=logger)
        )
        self._project_rename_thread_runner = (
            project_rename_thread_runner
            or _facade().daemon_thread_runner("notes-project-rename")
        )
        self._project_rename_lock = _facade().threading.Lock()
        self._project_rename_pending: _facade().ProjectRenameResult | None = None
        self._project_rename_running = False
        self._project_rename_status = ""
        self.job_coordinator = job_coordinator
        self.review_controller = review_controller
        self._project_export_lock = _facade().threading.Lock()
        self._project_export_pending: tuple[
            _facade().ProjectExportCompressProgress,
            _facade().ProjectExportCompressResult | None,
            bool | None,
        ] | None = None
        self._project_export_progress = _facade().ProjectExportCompressProgress(0, "Queued…")
        self._project_export_result: _facade().ProjectExportCompressResult | None = None
        self._project_export_clipboard_success: bool | None = None
        self._project_export_project_id: str | None = None
        self._project_export_project_name = ""
        self._project_export_running = False
        self._project_prompt_lock = _facade().threading.Lock()
        self._project_prompt_pending: tuple[
            _facade().ProjectPromptProgress, _facade().ProjectPromptResult | None
        ] | None = None
        self._project_prompt_progress = _facade().ProjectPromptProgress(0, "Queued…")
        self._project_prompt_result: _facade().ProjectPromptResult | None = None
        self._project_prompt_project_id: str | None = None
        self._project_prompt_project_name = ""
        self._project_prompt_running = False
        self.goal_refinement_service = (
            goal_refinement_service
            or _facade().GoalRefinementService(
                logger=logger,
                project_prompt_service=self.project_prompt_service,
            )
        )
        self.task_split_service = _facade().TaskSplitService(logger=logger)
        self._task_split_thread_runner = _facade().daemon_thread_runner("notes-task-split")
        self._goal_refinement_thread_runner = (
            goal_refinement_thread_runner
            or _facade().daemon_thread_runner("notes-goal-refinement")
        )
        self.brain_dump_service = brain_dump_service or _facade().BrainDumpService(
            logger=logger,
            project_prompt_service=self.project_prompt_service,
        )
        self._brain_dump_thread_runner = (
            brain_dump_thread_runner
            or _facade().daemon_thread_runner("notes-brain-dump")
        )
        self.date_phrase_service = date_phrase_service or _facade().DatePhraseService(
            logger=logger
        )
        self._date_phrase_thread_runner = (
            date_phrase_thread_runner
            or _facade().daemon_thread_runner("notes-date-phrase")
        )
        # Live duplicate preview under the compose editor. The scan is
        # throttled to ``_dupecheck_interval`` seconds (``pa
        # dupecheck_interval <seconds>``) so continuous typing cannot spin the
        # similarity scan on every keystroke; the last result stays pinned
        # under the editor between refreshes.
        self._live_dupe_matches: list[_facade().NoteDuplicate] = []
        self._live_dupe_text: str | None = None
        self._live_dupe_at: float = 0.0
        self._dupecheck_interval = _facade().read_dupecheck_interval(logger=logger)
        # Grace period before the first scan of a draft. The clock starts when
        # the user begins writing the sentence (``_live_dupe_typing_started_at``
        # below), not when compose opens, so the ranked list appears once there
        # is enough text to rank instead of after the first letter.
        self._dupecheck_initial_delay = _facade().INITIAL_DUPECHECK_DELAY_SECONDS
        self._live_dupe_typing_started_at: float | None = None
        # The scan itself runs off the evdev thread (a store read plus the
        # similarity pass must never stall typing), so the preview carries an
        # explicit state the status line renders: what it is doing right now
        # and how long until the next refresh.
        self._live_dupe_lock = _facade().threading.Lock()
        self._live_dupe_pending: tuple[str, list[_facade().NoteDuplicate] | None, str | None] | None = None
        self._live_dupe_scan_text: str | None = None
        self._live_dupe_error: str | None = None
        self._live_dupe_ticker: _facade().threading.Thread | None = None
        self._live_dupe_ticker_stop = _facade().threading.Event()
        # Identity of the thread currently inside ``_live_dupe_thread_runner``.
        # A synchronous test runner finishes the scan before the launcher
        # returns; repainting from there would recurse into the render that is
        # still being built, so the result is only pinned and the repaint is
        # left to the caller.
        self._live_dupe_launch_thread: int | None = None
