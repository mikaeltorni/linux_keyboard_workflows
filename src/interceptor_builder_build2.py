"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor_builder.py (SRP split): build2.

The facade interceptor_builder.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

import atexit
import sys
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
from .code_review.state import ReviewStateStore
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
from .notes.vibe_auto_push import VibeAutoPush

import importlib as _importlib


def _facade():
    """Return the facade module src.interceptor_builder (lazy import avoids a cycle).

    Parameters: none.
    Returns: the src.interceptor_builder module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'interceptor_builder')


def _impl_HotkeyInterceptorBuilder__open_live_in_progress_workspace_sessions(self, notes_store: NotesStore | None, notes_in_progress_store: NotesStore | None):
    """Schedule once-per-boot restoration without blocking the input startup.

    Parameters: self - interceptor builder; notes_store - shared project store;
        notes_in_progress_store - saved In Progress collection.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} notes_store={object.__repr__(notes_store)} notes_in_progress_store={object.__repr__(notes_in_progress_store)}")
    if notes_store is None or notes_in_progress_store is None:
        print(None)
        return

    def recover() -> None:
        """Read saved identities and reopen only the current In Progress sessions.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        try:
            opened = _facade().open_in_progress_sessions_on_startup(
                notes_in_progress_store.read_entries_sorted(),
                notes_store.read_projects(),
                tracker_agents=_facade().all_tracker_agents(_facade().read_tracker_state()),
                notes_file=str(notes_in_progress_store.path),
                claim=lambda: _facade().claim_startup_open_for_boot(),
            )
            print(f"startup_workspace_sessions opened={opened}")
        except Exception as error:
            print(f"startup_workspace_sessions_failed error={error}")
        print(None)

    _facade().threading.Thread(target=recover, name="in-progress-boot-restore", daemon=True).start()
    print(None)


def _impl_HotkeyInterceptorBuilder__resolve_notes_storage(self):
    """Resolve the shared JSON path, legacy sources, and optional Git sync.

    The historical ``PHRASE_AUTOMATION_NOTES_FILE`` override remains
    compatible with ``.txt`` values: such a path becomes the migration
    source and the JSON document is created beside it.

    The result is memoized so the current/used/done stores share one
    :class:`NotesGitSync` instance. The session-wide commit batch opened
    when the notes overlay appears is per-``NotesGitSync``; a shared
    instance is what lets mutations against the used/done collections
    (recovering a done task, deleting a used note) defer into that batch
    and flush in the background on close, instead of running a synchronous
    commit+push on the hotkey thread while the overlay is still on screen.
    Parameters: self - interceptor builder.
    Returns: active notes path, legacy paths and optional shared Git sync.
    """
    print(f"self={object.__repr__(self)}", file=sys.stderr)
    if getattr(self, "_notes_storage_cache", None) is not None:
        print(self._notes_storage_cache, file=sys.stderr)
        return self._notes_storage_cache
    project_root = _facade().Path(__file__).resolve().parent.parent
    override = _facade().os.environ.get("PHRASE_AUTOMATION_NOTES_FILE")
    config = _facade().NotesGitConfig.load()
    persisted_path = (
        _facade().Path(override) if override else config.notes_path(project_root / "notes.json")
    )
    legacy_current_path = (
        persisted_path
        if persisted_path.suffix == ".txt"
        else persisted_path.with_name("notes.txt")
    )
    if persisted_path.suffix == ".txt":
        persisted_path = persisted_path.with_suffix(".json")
    legacy_used_path = _facade().Path(
        _facade().os.environ.get(
            "PHRASE_AUTOMATION_NOTES_HISTORY_FILE", project_root / "used_notes.txt"
        )
    )
    notes_path = persisted_path
    pre_commit_flush = None
    session_path = persisted_path
    if not override:
        session_path = _facade().resolve_session_working_copy_path(project_root)
        notes_path = session_path

        def _flush_notes_session() -> None:
            """Copy the shared session to its configured destination.
            Parameters: none
            Returns: None
            """
            print("parameters=none", file=sys.stderr)
            _facade().flush_session_working_copy(
                session_path, persisted_path, logger=self.logger
            )
            print(None, file=sys.stderr)

        pre_commit_flush = _flush_notes_session
        _facade().atexit.register(_flush_notes_session)
    sync = (
        _facade().NotesGitSync(
            config,
            logger=self.logger,
            pre_commit_flush=pre_commit_flush,
        )
        if not override and config.mode == "git"
        else None
    )
    # Pull before copying the persisted document into the session working
    # copy. This runs during interceptor construction, before the evdev
    # loop starts, so network and Git I/O cannot stall desktop input.
    if sync is not None:
        sync.pull()
    if not override:
        _facade().seed_session_working_copy(
            persisted_path, session_path, logger=self.logger
        )
    self._notes_storage_cache = (
        notes_path,
        legacy_current_path,
        legacy_used_path,
        sync,
    )
    print(self._notes_storage_cache, file=sys.stderr)
    return self._notes_storage_cache


def _impl_HotkeyInterceptorBuilder__build_sequence_tracker(self, settings: HotkeySettings, translator: KeyTranslator, overlay: OverlayController | None=None, sound_player: SoundPlayer | None=None, notes_store: NotesStore | None=None, notes_in_progress_store: NotesStore | None=None, notes_blocked_store: NotesStore | None=None, notes_scheduled_store: NotesStore | None=None, notes_history_store: NotesStore | None=None, notes_done_store: NotesStore | None=None, daily_overlay: OverlayController | None=None, confirm_overlay: OverlayController | None=None, workflow_notifier: WorkflowNotifier | None=None, copy_notifier=None, clipboard_manager=None, job_coordinator=None, saved_command_store: SavedCommandStore | None=None, on_capture_started=None, review_controller: CodeReviewController | None=None):
    """Create the sequence tracker configured with settings and translator.

    Args:
        settings: Loaded hotkey settings supplying section codes/chars and bindings.
        translator: The key translator used to interpret captured key codes.
        overlay: Optional overlay controller for the on-screen sequence display.
        sound_player: Optional player for command-overlay entry sounds.
        notes_store: Backing store for the § notes overlay.
        notes_in_progress_store: Store of in-progress tasks for the browse
            overlay's upper list block.
        notes_blocked_store: Store of blocked tasks (cannot be started yet)
            for the browse overlay's Blocked tab; when omitted the Blocked
            tab stays empty and its hotkeys demote back into the todo list.
        notes_scheduled_store: Store of counting-down tasks for the browse
            overlay's Scheduled block; when omitted scheduled notes remain
            in the todo list until their timer expires.
        notes_history_store: Capped store of used/deleted notes for the §
            notes Home view.
        notes_done_store: Capped store of done tasks for the § notes D view.
        daily_overlay: Independent overlay controller for the right-side
            daily-task box, or None to disable it.
        confirm_overlay: Independent overlay controller for centered
            delete and clipboard-import confirmation popups, or None to keep
            the inline prompts.
        workflow_notifier: Workflow-status corner notifier for yellow/green
            in-progress and done toasts, or None when notes are disabled.
        copy_notifier: Optional corner notifier confirming a ``Ctrl+C``
            clipboard copy of the selected note.
        clipboard_manager: Optional clipboard helper used by ``Ctrl+C`` to
            copy the selected note's full text.
        job_coordinator: Optional multi-job background progress coordinator for
            the taskbar jobs indicator (export compress, system prompts).
        saved_command_store: Shared runtime state for project-aware saved
            command search.
        review_controller: Optional ``§+Right`` worktree review UI.

    Returns:
        A configured :class:`HotkeySequenceTracker`.
    """
    section_keycodes = settings.get_section_keycodes()
    section_chars = settings.get_section_chars()
    bindings = settings.get_bindings()
    show_sequence_overlay = self.feature_flags.is_enabled(_facade().SEQUENCE_OVERLAY)
    self.log_entry(
        "interceptor_builder.py__build_sequence_tracker",
        bindings_count=len(bindings),
        show_sequence_overlay=show_sequence_overlay,
    )
    return _facade().HotkeySequenceTracker(
        usage_store=self._build_command_usage_store(),
        saved_command_store=saved_command_store,
        section_keycodes=section_keycodes,
        section_chars=section_chars,
        bindings=bindings,
        translator=translator,
        overlay=overlay,
        show_sequence_overlay=show_sequence_overlay,
        sound_player=sound_player,
        notes_store=notes_store,
        notes_in_progress_store=notes_in_progress_store,
        notes_blocked_store=notes_blocked_store,
        notes_scheduled_store=notes_scheduled_store,
        notes_history_store=notes_history_store,
        notes_done_store=notes_done_store,
        daily_overlay=daily_overlay,
        confirm_overlay=confirm_overlay,
        workflow_notifier=workflow_notifier,
        copy_notifier=copy_notifier,
        clipboard_manager=clipboard_manager,
        job_coordinator=job_coordinator,
        on_capture_started=on_capture_started,
        review_controller=review_controller,
        config_path=settings.get_config_path(),
        logger=self.logger,
    )


def _impl_HotkeyInterceptorBuilder__build_interceptor(self, keyboard_finder: KeyboardFinder, pointer_finder: PointerFinder, hotkey_handler: HotkeyHandler, settings: HotkeySettings, keystroke_emitter: KeystrokeEmitter, sequence_tracker: HotkeySequenceTracker, section_keycode_resolver: SectionKeycodeResolver, translator: KeyTranslator):
    """Construct the final interceptor from all collaborators.

    Args:
        keyboard_finder: Locator for grabbable keyboard devices.
        pointer_finder: Locator for grabbable wheel-capable pointer devices.
        hotkey_handler: Handler that executes matched bindings.
        settings: Loaded hotkey settings.
        keystroke_emitter: Emitter used to replay synthetic key events.
        sequence_tracker: Tracker that routes events into sequence captures.
        section_keycode_resolver: Resolver for device-specific section codes.
        translator: The key translator shared across the pipeline.

    Returns:
        A fully wired :class:`HotkeyInterceptor`.
    """
    self.log_entry(
        "interceptor_builder.py__build_interceptor",
        keyboard_finder=keyboard_finder,
        hotkey_handler=hotkey_handler,
        settings=settings,
        keystroke_emitter=keystroke_emitter,
        sequence_tracker=sequence_tracker,
        section_keycode_resolver=section_keycode_resolver,
        translator=translator,
    )
    return _facade().HotkeyInterceptor(
        keyboard_finder=keyboard_finder,
        pointer_finder=pointer_finder,
        hotkey_handler=hotkey_handler,
        settings=settings,
        keystroke_emitter=keystroke_emitter,
        sequence_tracker=sequence_tracker,
        section_keycode_resolver=section_keycode_resolver,
        translator=translator,
        logger=self.logger,
    )


