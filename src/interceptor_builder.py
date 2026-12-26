"""Factory for assembling the hotkey interceptor and its dependencies."""

import atexit
import os
import threading
from collections.abc import Callable
from pathlib import Path
from .base_component import BaseComponent
from .feature_flags import (
    API_COMMANDS,
    DEADLINE_NOTIFICATIONS,
    DEVBUILD_STATUS,
    KITTY_OVERLAYS,
    NOTES_OVERLAY,
    SEQUENCE_OVERLAY,
    SOUND_EFFECTS,
    FeatureFlags,
)
from .notes.deadline_notifier import DeadlineNotificationConfig, DeadlineNotifier
from .notes.agent_task_audit import repair_agent_task_conflicts
from .notes.copy_notifier import NotesCopyNotifier
from .notes.github_activity_notifier import GithubActivityNotifier
from .notes.github_activity_monitor import GithubActivityMonitor
from .notes.job_panel import JobCoordinator, JobPanel
from .notes.job_queue import JobQueue
from .notes.workflow_notifier import WorkflowNotifier, _css_color
from functools import partial
from .hotkey.notes_mode_acc_binding import read_taskbar_payload
from .notes.acc_completion import AccCompletionPoller, read_note_bindings, read_done_session_snapshot
from .agent_monitor.auto_shutdown import AutoShutdownConfig, AutoShutdownController
from .agent_monitor.focused_note import FocusedNoteTracker
from .agent_monitor.handoff_notes import handoff_notes_from_stores
from .agent_monitor.runner import AgentMonitorRunner
from .agent_monitor.tracker_state import all_tracker_agents, read_session_registry, read_tracker_state
from .notes.schedule_runner import ScheduleRunner
from .notes.reset_schedule import ResetScheduleProvider
from .notes.git_sync import NotesGitConfig, NotesGitSync
from .notes.session_working_copy import (
    flush_session_working_copy,
    resolve_session_working_copy_path,
    seed_session_working_copy,
)
from .command_usage_store import CommandUsageStore
from .code_review.commit_message import OpenRouterCommitMessageGenerator
from .code_review.controller import CodeReviewController
from .code_review.cursor import launch_cursor
from .code_review.notes_completion import NotesCompletionService
from .code_review.repository import GitReviewRepository
from .code_review.resume import ReviewStateStore
from .saved_command_store import SavedCommandStore
from .notes.notes_store import NoteEntry, NotesStore
from .notes.workspace_runtime import (
    claim_startup_open_for_boot,
    deactivate_session_by_note_id,
    deactivate_session_by_id,
)
from .notes.session_startup import open_in_progress_sessions_on_startup
from .output.clipboard_manager import ClipboardManager
from .clipboard_name_transformer import ClipboardNameTransformer
from .keyboard.scorer import DeviceScorer
from .hotkey.action_executor import HotkeyActionExecutor
from .hotkey.api_command_executor import ApiCommandExecutor
from .hotkey.handler import HotkeyHandler
from .hotkey.sequence_tracker import HotkeySequenceTracker
from .hotkey.settings import HotkeySettings
from .interceptor import HotkeyInterceptor
from .keyboard.translator import KeyTranslator
from .keystroke_emitter import KeystrokeEmitter
from .keyboard.finder import KeyboardFinder
from .keyboard.pointer_finder import PointerFinder
from .keyboard.section_keycode_resolver import SectionKeycodeResolver
from .keyboard.keymap_resolver import ResolvedKeymap, SystemKeymapResolver
from .overlay.overlay_controller import build_overlay_controller
from .overlay.overlay_protocol import NullOverlayController, OverlayController
from .sound_player import SoundPlayer
from .devbuild_status import DevbuildStatusNotifier
from .notes.review_prepare import ReviewPreparer
from .notes.vibe_auto_push import VibeAutoPush

from .interceptor_builder_apply import _impl_HotkeyInterceptorBuilder__apply_review_note_action, _impl_HotkeyInterceptorBuilder__build_action_executor, _impl_HotkeyInterceptorBuilder__build_api_command_executor, _impl_HotkeyInterceptorBuilder__build_clipboard_manager, _impl_HotkeyInterceptorBuilder__build_daily_overlay, _impl_HotkeyInterceptorBuilder__build_devbuild_status_notifier, _impl_HotkeyInterceptorBuilder__build_device_scorer, _impl_HotkeyInterceptorBuilder__build_hotkey_handler, _impl_HotkeyInterceptorBuilder__build_keyboard_finder, _impl_HotkeyInterceptorBuilder__build_keystroke_emitter, _impl_HotkeyInterceptorBuilder__build_name_transformer, _impl_HotkeyInterceptorBuilder__build_overlay, _impl_HotkeyInterceptorBuilder__build_pointer_finder, _impl_HotkeyInterceptorBuilder__build_section_keycode_resolver, _impl_HotkeyInterceptorBuilder__build_settings, _impl_HotkeyInterceptorBuilder__build_sound_player, _impl_HotkeyInterceptorBuilder__build_system_keymap, _impl_HotkeyInterceptorBuilder__build_translator, _impl_HotkeyInterceptorBuilder_build
from .interceptor_builder_build import _impl_HotkeyInterceptorBuilder__build_agent_monitor_runner, _impl_HotkeyInterceptorBuilder__build_auto_shutdown_controller, _impl_HotkeyInterceptorBuilder__build_code_review_controller, _impl_HotkeyInterceptorBuilder__build_command_usage_store, _impl_HotkeyInterceptorBuilder__build_confirm_overlay, _impl_HotkeyInterceptorBuilder__build_copy_notifier, _impl_HotkeyInterceptorBuilder__build_deadline_notifier, _impl_HotkeyInterceptorBuilder__build_focused_note_tracker, _impl_HotkeyInterceptorBuilder__build_github_activity_monitor, _impl_HotkeyInterceptorBuilder__build_github_activity_notifier, _impl_HotkeyInterceptorBuilder__build_job_coordinator, _impl_HotkeyInterceptorBuilder__build_notes_blocked_store, _impl_HotkeyInterceptorBuilder__build_notes_done_store, _impl_HotkeyInterceptorBuilder__build_notes_history_store, _impl_HotkeyInterceptorBuilder__build_notes_in_progress_store, _impl_HotkeyInterceptorBuilder__build_notes_scheduled_store, _impl_HotkeyInterceptorBuilder__build_notes_store, _impl_HotkeyInterceptorBuilder__build_reset_schedule_provider, _impl_HotkeyInterceptorBuilder__build_saved_command_store, _impl_HotkeyInterceptorBuilder__build_workflow_notifier
from .interceptor_builder_build2 import _impl_HotkeyInterceptorBuilder__build_interceptor, _impl_HotkeyInterceptorBuilder__build_sequence_tracker, _impl_HotkeyInterceptorBuilder__open_live_in_progress_workspace_sessions, _impl_HotkeyInterceptorBuilder__resolve_notes_storage
from .interceptor_builder_constants import NOTES_HISTORY_LIMIT, SHUTDOWN_WARNING_RGB



class HotkeyInterceptorBuilder(BaseComponent):
    """Constructs a fully wired HotkeyInterceptor instance."""
    def __init__(self, feature_flags: FeatureFlags | None = None, logger=None):
        """
        Initialize the builder with a shared debug logger.

        Args:
            feature_flags: Selected optional features; loaded from the installer
                state file when omitted (all features when no file exists).
            logger: Debug logger instance used for entry logs.
        """
        super().__init__(logger)
        self.feature_flags = feature_flags or FeatureFlags.load(logger=logger)
        # Memoized (path, legacy_current, legacy_used, sync) so the current/
        # used/done notes stores share one NotesGitSync (see
        # _resolve_notes_storage for why the sharing matters).
        self._notes_storage_cache: (
            tuple[Path, Path, Path, NotesGitSync | None] | None
        ) = None
        self.log_entry("interceptor_builder.py_HotkeyInterceptorBuilder.__init__")

    def build(self):
        return _impl_HotkeyInterceptorBuilder_build(self)
    def _open_live_in_progress_workspace_sessions(self, notes_store: NotesStore | None, notes_in_progress_store: NotesStore | None):
        return _impl_HotkeyInterceptorBuilder__open_live_in_progress_workspace_sessions(self, notes_store, notes_in_progress_store)
    def _wire_sequence_tracker(self, *, sequence_tracker, api_command_executor, workflow_notifier, github_activity_notifier, github_activity_monitor, notes_store, notes_in_progress_store, notes_blocked_store, notes_scheduled_store, notes_done_store, job_coordinator, review_controller):
        """Wire sequence-tracker hooks after the tracker and collaborators exist.

        Parameters: self - builder; sequence_tracker - tracker; api_command_executor, workflow_notifier, github_activity_notifier, github_activity_monitor, notes_store, notes_in_progress_store, notes_blocked_store, notes_scheduled_store, notes_done_store, job_coordinator, review_controller - built collaborators.
        Returns: None.
        """
        if sequence_tracker is not None and api_command_executor is not None:
            sequence_tracker.set_api_command_executor(api_command_executor)
            api_command_executor.set_overlay_hooks(
                overlay_set_status=sequence_tracker.set_api_command_status,
                overlay_finish=sequence_tracker.finish_api_command_overlay,
            )
        if workflow_notifier is not None:
            atexit.register(workflow_notifier.stop)
        if github_activity_notifier is not None:
            atexit.register(github_activity_notifier.stop)
        if github_activity_monitor is not None:
            if sequence_tracker is not None:
                sequence_tracker.set_github_activity_refresh(
                    github_activity_monitor.request_refresh
                )
                sequence_tracker.queue_github_activity_poll_complete(
                    github_activity_monitor.latest_activity()
                )
                github_activity_monitor.set_poll_complete(
                    lambda: sequence_tracker.queue_github_activity_poll_complete(
                        github_activity_monitor.latest_activity()
                    )
                )
            github_activity_monitor.start()
            atexit.register(github_activity_monitor.stop)
        if notes_store is not None and job_coordinator is not None:
            vibe_auto_push = VibeAutoPush(notes_store, job_coordinator)
            vibe_auto_push.start()
            atexit.register(vibe_auto_push.stop)
            review_preparer = ReviewPreparer(job_coordinator, review_controller)
            review_preparer.start()
            atexit.register(review_preparer.stop)
        if notes_store is not None:
            schedule_runner = ScheduleRunner(sequence_tracker.run_due_schedules, logger=self.logger)
            schedule_runner.start()
            atexit.register(schedule_runner.stop)
            agent_monitor = self._build_agent_monitor_runner(
                sequence_tracker=sequence_tracker,
                notes_store=notes_store,
                notes_in_progress_store=notes_in_progress_store,
                workflow_notifier=workflow_notifier,
            )
            if agent_monitor is not None:
                agent_monitor.terminal_store = notes_in_progress_store
                if review_controller is not None:
                    ready = threading.Event()
                    agent_monitor.review_sessions_ready = ready
                    review_controller.review_sessions_ready = ready
                agent_monitor.start()
                atexit.register(agent_monitor.stop)
            completion_poller = AccCompletionPoller(
                partial(read_note_bindings, (notes_store, notes_in_progress_store,
                                            notes_scheduled_store, notes_blocked_store)),
                read_taskbar_payload,
                sequence_tracker.update_acc_completion_alerts,
                on_tick=sequence_tracker.update_acc_completion_alerts,
                read_done_sessions=partial(read_done_session_snapshot, notes_done_store, read_session_registry),
            )
            sequence_tracker.set_acc_completion_poller(completion_poller)
            completion_poller.start()
            atexit.register(completion_poller.stop)
            focused_note_tracker = self._build_focused_note_tracker(sequence_tracker)
            focused_note_tracker.start()
            atexit.register(focused_note_tracker.stop)
            reset_schedule_provider = self._build_reset_schedule_provider()
            if reset_schedule_provider is not None:
                sequence_tracker.set_reset_schedule_provider(reset_schedule_provider)

    def _build_settings(self):
        return _impl_HotkeyInterceptorBuilder__build_settings(self)
    def _build_device_scorer(self):
        return _impl_HotkeyInterceptorBuilder__build_device_scorer(self)
    def _build_pointer_finder(self):
        return _impl_HotkeyInterceptorBuilder__build_pointer_finder(self)
    def _build_keyboard_finder(self, scorer: DeviceScorer):
        return _impl_HotkeyInterceptorBuilder__build_keyboard_finder(self, scorer)
    def _build_system_keymap(self):
        return _impl_HotkeyInterceptorBuilder__build_system_keymap(self)
    def _build_translator(self, resolved_keymap: ResolvedKeymap | None):
        return _impl_HotkeyInterceptorBuilder__build_translator(self, resolved_keymap)
    def _build_keystroke_emitter(self, translator: KeyTranslator):
        return _impl_HotkeyInterceptorBuilder__build_keystroke_emitter(self, translator)
    def _build_clipboard_manager(self):
        return _impl_HotkeyInterceptorBuilder__build_clipboard_manager(self)
    def _build_name_transformer(self):
        return _impl_HotkeyInterceptorBuilder__build_name_transformer(self)
    def _build_action_executor(self, keystroke_emitter: KeystrokeEmitter, clipboard_manager: ClipboardManager, name_transformer: ClipboardNameTransformer, bindings: list | None=None, sound_player: SoundPlayer | None=None, default_sound: str | None=None, command_variable_prefix: str='§', saved_command_store: SavedCommandStore | None=None, devbuild_status_notifier: DevbuildStatusNotifier | None=None):
        return _impl_HotkeyInterceptorBuilder__build_action_executor(self, keystroke_emitter, clipboard_manager, name_transformer, bindings, sound_player, default_sound, command_variable_prefix, saved_command_store, devbuild_status_notifier)
    def _build_sound_player(self):
        return _impl_HotkeyInterceptorBuilder__build_sound_player(self)
    def _build_api_command_executor(self, emitter, overlay):
        return _impl_HotkeyInterceptorBuilder__build_api_command_executor(self, emitter, overlay)
    def _build_hotkey_handler(self, action_executor: HotkeyActionExecutor):
        return _impl_HotkeyInterceptorBuilder__build_hotkey_handler(self, action_executor)
    def _build_section_keycode_resolver(self, settings: HotkeySettings | None=None):
        return _impl_HotkeyInterceptorBuilder__build_section_keycode_resolver(self, settings)
    def _build_overlay(self):
        return _impl_HotkeyInterceptorBuilder__build_overlay(self)
    def _build_devbuild_status_notifier(self, overlay: OverlayController):
        return _impl_HotkeyInterceptorBuilder__build_devbuild_status_notifier(self, overlay)
    def _build_daily_overlay(self, notes_store: NotesStore | None):
        return _impl_HotkeyInterceptorBuilder__build_daily_overlay(self, notes_store)
    def _build_confirm_overlay(self, notes_store: NotesStore | None):
        return _impl_HotkeyInterceptorBuilder__build_confirm_overlay(self, notes_store)
    def _build_notes_store(self):
        return _impl_HotkeyInterceptorBuilder__build_notes_store(self)
    def _build_notes_history_store(self):
        return _impl_HotkeyInterceptorBuilder__build_notes_history_store(self)
    def _build_notes_in_progress_store(self):
        return _impl_HotkeyInterceptorBuilder__build_notes_in_progress_store(self)
    def _build_notes_blocked_store(self):
        return _impl_HotkeyInterceptorBuilder__build_notes_blocked_store(self)
    def _build_notes_scheduled_store(self):
        return _impl_HotkeyInterceptorBuilder__build_notes_scheduled_store(self)
    def _build_notes_done_store(self):
        return _impl_HotkeyInterceptorBuilder__build_notes_done_store(self)
    def _build_deadline_notifier(self, notes_store: NotesStore | None):
        return _impl_HotkeyInterceptorBuilder__build_deadline_notifier(self, notes_store)
    def _build_workflow_notifier(self, notes_store: NotesStore | None):
        return _impl_HotkeyInterceptorBuilder__build_workflow_notifier(self, notes_store)
    def _build_github_activity_notifier(self, notes_store: NotesStore | None, sound_player: SoundPlayer):
        return _impl_HotkeyInterceptorBuilder__build_github_activity_notifier(self, notes_store, sound_player)
    def _build_github_activity_monitor(self, notes_store: NotesStore | None, notifier: GithubActivityNotifier | None):
        return _impl_HotkeyInterceptorBuilder__build_github_activity_monitor(self, notes_store, notifier)
    def _build_reset_schedule_provider(self):
        return _impl_HotkeyInterceptorBuilder__build_reset_schedule_provider(self)
    def _build_focused_note_tracker(self, sequence_tracker: HotkeySequenceTracker):
        return _impl_HotkeyInterceptorBuilder__build_focused_note_tracker(self, sequence_tracker)
    def _build_agent_monitor_runner(self, *, sequence_tracker: HotkeySequenceTracker, notes_store: NotesStore, notes_in_progress_store: NotesStore, workflow_notifier: WorkflowNotifier | None=None):
        return _impl_HotkeyInterceptorBuilder__build_agent_monitor_runner(self, sequence_tracker=sequence_tracker, notes_store=notes_store, notes_in_progress_store=notes_in_progress_store, workflow_notifier=workflow_notifier)
    def _build_auto_shutdown_controller(self, workflow_notifier: WorkflowNotifier | None=None):
        return _impl_HotkeyInterceptorBuilder__build_auto_shutdown_controller(self, workflow_notifier)
    def _apply_review_note_action(self, note_id: str, operation: Callable[[str], NoteEntry | None], *, session_id: str=''):
        return _impl_HotkeyInterceptorBuilder__apply_review_note_action(self, note_id, operation, session_id=session_id)
    def _build_code_review_controller(self, *, overlay: OverlayController, notes_store: NotesStore | None, notes_in_progress_store: NotesStore | None, notes_done_store: NotesStore | None, workflow_notifier: WorkflowNotifier | None, notes_history_store: NotesStore | None=None, job_coordinator: JobCoordinator | None=None):
        return _impl_HotkeyInterceptorBuilder__build_code_review_controller(self, overlay=overlay, notes_store=notes_store, notes_in_progress_store=notes_in_progress_store, notes_done_store=notes_done_store, workflow_notifier=workflow_notifier, notes_history_store=notes_history_store, job_coordinator=job_coordinator)
    def _build_copy_notifier(self):
        return _impl_HotkeyInterceptorBuilder__build_copy_notifier(self)
    def _build_job_coordinator(self):
        return _impl_HotkeyInterceptorBuilder__build_job_coordinator(self)
    def _resolve_notes_storage(self):
        return _impl_HotkeyInterceptorBuilder__resolve_notes_storage(self)
    def _build_command_usage_store(self):
        return _impl_HotkeyInterceptorBuilder__build_command_usage_store(self)
    def _build_saved_command_store(self):
        return _impl_HotkeyInterceptorBuilder__build_saved_command_store(self)
    def _build_sequence_tracker(self, settings: HotkeySettings, translator: KeyTranslator, overlay: OverlayController | None=None, sound_player: SoundPlayer | None=None, notes_store: NotesStore | None=None, notes_in_progress_store: NotesStore | None=None, notes_blocked_store: NotesStore | None=None, notes_scheduled_store: NotesStore | None=None, notes_history_store: NotesStore | None=None, notes_done_store: NotesStore | None=None, daily_overlay: OverlayController | None=None, confirm_overlay: OverlayController | None=None, workflow_notifier: WorkflowNotifier | None=None, copy_notifier=None, clipboard_manager=None, job_coordinator=None, saved_command_store: SavedCommandStore | None=None, on_capture_started=None, review_controller: CodeReviewController | None=None):
        return _impl_HotkeyInterceptorBuilder__build_sequence_tracker(self, settings, translator, overlay, sound_player, notes_store, notes_in_progress_store, notes_blocked_store, notes_scheduled_store, notes_history_store, notes_done_store, daily_overlay, confirm_overlay, workflow_notifier, copy_notifier, clipboard_manager, job_coordinator, saved_command_store, on_capture_started, review_controller)
    def _build_interceptor(self, keyboard_finder: KeyboardFinder, pointer_finder: PointerFinder, hotkey_handler: HotkeyHandler, settings: HotkeySettings, keystroke_emitter: KeystrokeEmitter, sequence_tracker: HotkeySequenceTracker, section_keycode_resolver: SectionKeycodeResolver, translator: KeyTranslator):
        return _impl_HotkeyInterceptorBuilder__build_interceptor(self, keyboard_finder, pointer_finder, hotkey_handler, settings, keystroke_emitter, sequence_tracker, section_keycode_resolver, translator)
