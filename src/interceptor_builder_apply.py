"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor_builder.py (SRP split): apply.

The facade interceptor_builder.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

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


def _impl_HotkeyInterceptorBuilder_build(self):
    """Create a fully configured interceptor with all collaborators.

    Parameters: self - interceptor builder.
    Returns: the configured interceptor.
    """
    print(f"self={object.__repr__(self)}")
    self.log_entry("interceptor_builder.py_build")
    settings = self._build_settings()
    scorer = self._build_device_scorer()
    keyboard_finder = self._build_keyboard_finder(scorer)
    pointer_finder = self._build_pointer_finder()
    resolved_keymap = self._build_system_keymap()
    translator = self._build_translator(resolved_keymap)
    keystroke_emitter = self._build_keystroke_emitter(translator)
    clipboard_manager = self._build_clipboard_manager()
    name_transformer = self._build_name_transformer()
    sound_player = self._build_sound_player()
    saved_command_store = self._build_saved_command_store()
    overlay = self._build_overlay()
    devbuild_status_notifier = self._build_devbuild_status_notifier(overlay)
    action_executor = self._build_action_executor(
        keystroke_emitter,
        clipboard_manager,
        name_transformer,
        settings.get_bindings(),
        sound_player=sound_player,
        default_sound=settings.get_default_sound(),
        command_variable_prefix=settings.get_command_variable_prefix(),
        saved_command_store=saved_command_store,
        devbuild_status_notifier=devbuild_status_notifier,
    )
    hotkey_handler = self._build_hotkey_handler(action_executor)
    section_keycode_resolver = self._build_section_keycode_resolver(settings=settings)
    api_command_executor = self._build_api_command_executor(
        emitter=keystroke_emitter, overlay=overlay
    )
    if api_command_executor is not None:
        action_executor.api_command_executor = api_command_executor
    notes_store = self._build_notes_store()
    notes_in_progress_store = self._build_notes_in_progress_store()
    notes_blocked_store = self._build_notes_blocked_store()
    notes_scheduled_store = self._build_notes_scheduled_store()
    notes_history_store = self._build_notes_history_store()
    notes_done_store = self._build_notes_done_store()
    self._open_live_in_progress_workspace_sessions(
        notes_store,
        notes_in_progress_store,
    )
    daily_overlay = self._build_daily_overlay(notes_store)
    if daily_overlay is not None:
        shutdown = getattr(daily_overlay, "shutdown", None)
        if shutdown is not None:
            _facade().atexit.register(shutdown)
    confirm_overlay = self._build_confirm_overlay(notes_store)
    if confirm_overlay is not None:
        shutdown = getattr(confirm_overlay, "shutdown", None)
        if shutdown is not None:
            _facade().atexit.register(shutdown)
    workflow_notifier = self._build_workflow_notifier(notes_store)
    github_activity_notifier = self._build_github_activity_notifier(
        notes_store,
        sound_player,
    )
    github_activity_monitor = self._build_github_activity_monitor(
        notes_store,
        github_activity_notifier,
    )
    job_coordinator = self._build_job_coordinator()
    review_controller = self._build_code_review_controller(
        overlay=overlay,
        notes_store=notes_store,
        notes_in_progress_store=notes_in_progress_store,
        notes_done_store=notes_done_store,
        notes_history_store=notes_history_store,
        workflow_notifier=workflow_notifier,
        job_coordinator=job_coordinator,
    )
    clipboard_manager = self._build_clipboard_manager()
    copy_notifier = self._build_copy_notifier()
    sequence_tracker = self._build_sequence_tracker(
        settings,
        translator,
        overlay,
        sound_player,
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
        saved_command_store=saved_command_store,
        on_capture_started=(
            devbuild_status_notifier.dismiss if devbuild_status_notifier is not None else None
        ),
        review_controller=review_controller,
    )
    if sequence_tracker is not None and api_command_executor is not None:
        sequence_tracker.set_api_command_executor(api_command_executor)
        api_command_executor.set_overlay_hooks(
            overlay_set_status=sequence_tracker.set_api_command_status,
            overlay_finish=sequence_tracker.finish_api_command_overlay,
        )
    if workflow_notifier is not None:
        _facade().atexit.register(workflow_notifier.stop)
    if github_activity_notifier is not None:
        _facade().atexit.register(github_activity_notifier.stop)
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
        _facade().atexit.register(github_activity_monitor.stop)
    if notes_store is not None and job_coordinator is not None:
        vibe_auto_push = _facade().VibeAutoPush(notes_store, job_coordinator)
        vibe_auto_push.start()
        _facade().atexit.register(vibe_auto_push.stop)
    if notes_store is not None:
        schedule_runner = _facade().ScheduleRunner(sequence_tracker.run_due_schedules, logger=self.logger)
        schedule_runner.start()
        _facade().atexit.register(schedule_runner.stop)
        agent_monitor = self._build_agent_monitor_runner(
            sequence_tracker=sequence_tracker,
            notes_store=notes_store,
            notes_in_progress_store=notes_in_progress_store,
            workflow_notifier=workflow_notifier,
        )
        if agent_monitor is not None:
            agent_monitor.terminal_store = notes_in_progress_store
            if review_controller is not None:
                ready = _facade().threading.Event()
                agent_monitor.review_sessions_ready = ready
                review_controller.review_sessions_ready = ready
            agent_monitor.start()
            _facade().atexit.register(agent_monitor.stop)
        completion_poller = _facade().AccCompletionPoller(
            _facade().partial(_facade().read_note_bindings, (notes_store, notes_in_progress_store,
                                        notes_scheduled_store, notes_blocked_store)),
            _facade().read_taskbar_payload,
            sequence_tracker.update_acc_completion_alerts,
            on_tick=sequence_tracker.update_acc_completion_alerts,
            read_done_sessions=_facade().partial(_facade().read_done_session_snapshot, notes_done_store, _facade().read_session_registry),
        )
        sequence_tracker.set_acc_completion_poller(completion_poller)
        completion_poller.start()
        _facade().atexit.register(completion_poller.stop)
        focused_note_tracker = self._build_focused_note_tracker(sequence_tracker)
        focused_note_tracker.start()
        _facade().atexit.register(focused_note_tracker.stop)
        reset_schedule_provider = self._build_reset_schedule_provider()
        if reset_schedule_provider is not None:
            sequence_tracker.set_reset_schedule_provider(reset_schedule_provider)
    interceptor = self._build_interceptor(
        keyboard_finder=keyboard_finder,
        pointer_finder=pointer_finder,
        hotkey_handler=hotkey_handler,
        settings=settings,
        keystroke_emitter=keystroke_emitter,
        sequence_tracker=sequence_tracker,
        section_keycode_resolver=section_keycode_resolver,
        translator=translator,
    )
    notifier = self._build_deadline_notifier(notes_store)
    if notifier is not None:
        notifier.start()
        _facade().atexit.register(notifier.stop)
        interceptor.deadline_notifier = notifier
    if api_command_executor is not None:
        interceptor.api_command_executor = api_command_executor
    print(interceptor)
    return interceptor


def _impl_HotkeyInterceptorBuilder__build_settings(self):
    """Create the settings loader."""
    self.log_entry("interceptor_builder.py__build_settings")
    return _facade().HotkeySettings(feature_flags=self.feature_flags, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_device_scorer(self):
    """Create the device scoring helper."""
    self.log_entry("interceptor_builder.py__build_device_scorer")
    return _facade().DeviceScorer(logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_pointer_finder(self):
    """Create the pointer finder for wheel-capable input devices."""
    self.log_entry("interceptor_builder.py__build_pointer_finder")
    return _facade().PointerFinder(logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_keyboard_finder(self, scorer: DeviceScorer):
    """Create the keyboard finder using the provided scorer.

    Args:
        scorer: The device scorer used to rank keyboard candidates.

    Returns:
        A configured :class:`KeyboardFinder`.
    """
    self.log_entry(
        "interceptor_builder.py__build_keyboard_finder",
        scorer=scorer,
    )
    return _facade().KeyboardFinder(scorer=scorer, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_system_keymap(self):
    """Resolve the system keymap for layout-aware translations."""
    self.log_entry("interceptor_builder.py__build_system_keymap")
    resolver = _facade().SystemKeymapResolver(logger=self.logger)
    return resolver.resolve()


def _impl_HotkeyInterceptorBuilder__build_translator(self, resolved_keymap: ResolvedKeymap | None):
    """Create the key translator using an optional system keymap.

    Args:
        resolved_keymap: Detected system keymap to prefer, or ``None`` to use
            the built-in defaults.

    Returns:
        A configured :class:`KeyTranslator`.
    """
    self.log_entry(
        "interceptor_builder.py__build_translator",
        has_system_keymap=bool(resolved_keymap),
    )
    return _facade().KeyTranslator(system_keymap=resolved_keymap, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_keystroke_emitter(self, translator: KeyTranslator):
    """Create the keystroke emitter for replaying events.

    Args:
        translator: The key translator used to map characters to key codes.

    Returns:
        A configured :class:`KeystrokeEmitter`.
    """
    self.log_entry(
        "interceptor_builder.py__build_keystroke_emitter",
        translator=translator,
    )
    return _facade().KeystrokeEmitter(translator=translator, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_clipboard_manager(self):
    """Create the clipboard helper component."""
    self.log_entry("interceptor_builder.py__build_clipboard_manager")
    return _facade().ClipboardManager(logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_name_transformer(self):
    """Create the clipboard name transformer."""
    self.log_entry("interceptor_builder.py__build_name_transformer")
    return _facade().ClipboardNameTransformer(logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_action_executor(self, keystroke_emitter: KeystrokeEmitter, clipboard_manager: ClipboardManager, name_transformer: ClipboardNameTransformer, bindings: list | None=None, sound_player: SoundPlayer | None=None, default_sound: str | None=None, command_variable_prefix: str='§', saved_command_store: SavedCommandStore | None=None, devbuild_status_notifier: DevbuildStatusNotifier | None=None):
    """Create the action executor for hotkey bindings.

    Args:
        keystroke_emitter: Emitter used to replay synthetic key events.
        clipboard_manager: Clipboard read/write helper.
        name_transformer: Transformer for clipboard text formatting.
        bindings: List of configured HotkeyBinding objects, injected so that
            the ``list_commands`` action can display all available shortcuts.
        sound_player: Player for per-binding sound effects.
        default_sound: Sound used when a binding has no sound of its own.
        saved_command_store: Runtime store shared by command save/search
            flows so newly saved commands are immediately searchable.
    """
    self.log_entry(
        "interceptor_builder.py__build_action_executor",
        keystroke_emitter=keystroke_emitter,
        clipboard_manager=clipboard_manager,
        name_transformer=name_transformer,
        bindings_count=len(bindings) if bindings else 0,
        devbuild_status_enabled=devbuild_status_notifier is not None,
    )
    return _facade().HotkeyActionExecutor(
        emitter=keystroke_emitter,
        clipboard_manager=clipboard_manager,
        name_transformer=name_transformer,
        logger=self.logger,
        bindings=bindings,
        sound_player=sound_player,
        default_sound=default_sound,
        command_variable_prefix=command_variable_prefix,
        saved_command_store=saved_command_store,
        devbuild_status_notifier=devbuild_status_notifier,
    )


def _impl_HotkeyInterceptorBuilder__build_sound_player(self):
    """Create the shared sound effect player for per-binding effects."""
    enabled = self.feature_flags.is_enabled(_facade().SOUND_EFFECTS)
    self.log_entry("interceptor_builder.py__build_sound_player", enabled=enabled)
    return _facade().SoundPlayer(enabled=enabled, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_api_command_executor(self, emitter, overlay):
    """Create the executor that turns a prompt into pasted shell commands.

    Returns ``None`` when the ``api_commands`` optional feature is
    deselected at install time, so the core keeps working without
    OpenRouter wiring. The executor is also None under a NullOverlayController
    (no display) since there is nowhere to show the result toast.
    """
    from .overlay.overlay_protocol import NullOverlayController

    if not self.feature_flags.is_enabled(_facade().API_COMMANDS):
        self.log_entry(
            "interceptor_builder.py__build_api_command_executor",
            enabled=False,
        )
        return None
    if isinstance(overlay, NullOverlayController):
        return None
    self.log_entry("interceptor_builder.py__build_api_command_executor", enabled=True)
    return _facade().ApiCommandExecutor(emitter=emitter, overlay=overlay, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_hotkey_handler(self, action_executor: HotkeyActionExecutor):
    """Create the hotkey handler for binding execution.

    Args:
        action_executor: The executor that performs each binding's action.

    Returns:
        A configured :class:`HotkeyHandler`.
    """
    self.log_entry(
        "interceptor_builder.py__build_hotkey_handler",
        action_executor=action_executor,
    )
    return _facade().HotkeyHandler(action_executor=action_executor, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_section_keycode_resolver(self, settings: HotkeySettings | None=None):
    """Create the section keycode resolver for device-specific mapping.

    Args:
        settings: Loaded hotkey settings supplying the configured section
            characters, or ``None`` to use the resolver defaults.

    Returns:
        A configured :class:`SectionKeycodeResolver`.
    """
    self.log_entry("interceptor_builder.py__build_section_keycode_resolver")
    section_chars = settings.get_section_chars() if settings else None
    return _facade().SectionKeycodeResolver(section_chars=section_chars, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_overlay(self):
    """Create the shared overlay controller.

    Returns a no-op controller when no selected feature needs overlay UI.
    The ``sequence_overlay`` component controls normal prefix suggestions,
    while ``kitty_overlays`` and ``notes_overlay`` still need this shared GTK
    helper for their own entry/list overlays.
    """
    enabled = any(
        self.feature_flags.is_enabled(feature)
        for feature in (_facade().SEQUENCE_OVERLAY, _facade().KITTY_OVERLAYS, _facade().NOTES_OVERLAY, _facade().DEVBUILD_STATUS)
    )
    if not enabled:
        self.log_entry("interceptor_builder.py__build_overlay", enabled=False)
        return _facade().NullOverlayController(logger=self.logger)
    self.log_entry("interceptor_builder.py__build_overlay", enabled=True)
    return _facade().build_overlay_controller(logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_devbuild_status_notifier(self, overlay: OverlayController):
    """Create the async §d presenter when the devbuild component is installed."""
    if not self.feature_flags.is_enabled(_facade().DEVBUILD_STATUS):
        return None
    return _facade().DevbuildStatusNotifier(
        overlay=overlay,
        project_root=_facade().Path(__file__).resolve().parent.parent,
        logger=self.logger,
    )


def _impl_HotkeyInterceptorBuilder__build_daily_overlay(self, notes_store: NotesStore | None):
    """Create the second overlay window hosting the right-side daily box.

    The daily box needs its own GTK helper process (like the deadline
    notifier) so it can sit beside the centred notes overlay without sharing
    that window. It is only built when the notes feature is active; when no
    display or PyGObject is available :func:`build_overlay_controller`
    returns a :class:`NullOverlayController`, disabling the box safely.

    Args:
        notes_store: Active notes store; ``None`` disables the notes feature
            and therefore the daily box.

    Returns:
        A daily-box overlay controller, or ``None`` when notes are disabled.
    """
    if notes_store is None:
        self.log_entry("interceptor_builder.py__build_daily_overlay", enabled=False)
        return None
    self.log_entry("interceptor_builder.py__build_daily_overlay", enabled=True)
    return _facade().build_overlay_controller(logger=self.logger)


def _impl_HotkeyInterceptorBuilder__apply_review_note_action(self, note_id: str, operation: Callable[[str], NoteEntry | None], *, session_id: str=''):
    """Capture a confirmed task's session before moving its note, then clean up.

    Parameters: self - builder with the monitor's cached identity provider;
        note_id - confirmed stable note id; operation - backup and store mutation;
        session_id - exact session selected during review, if available.
    Returns: affected note, or None when the operation did not change a note.
    """
    print(f"self={object.__repr__(self)} note_id={note_id} operation={operation} session_id={session_id}")
    # The move removes this note from monitor snapshots; capture ownership
    # first, including recovered sessions without a launch-env note link.
    provider = getattr(self, "_review_note_session_provider", None)
    if not session_id and provider is not None:
        session_id = provider(note_id)
    moved = operation(note_id)
    if moved is not None:
        try:
            if session_id:
                _facade().deactivate_session_by_id(session_id, logger=self.logger)
            else:
                _facade().deactivate_session_by_note_id(note_id, logger=self.logger)
        except Exception as error:  # cleanup must not undo a successful move
            print(f"session_cleanup_failed note_id={note_id} session_id={session_id} error={error}")
    print(moved)
    return moved


