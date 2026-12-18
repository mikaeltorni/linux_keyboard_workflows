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


# How many used/deleted notes the § Home view retains. Old entries fall off the
# bottom once the history exceeds this, keeping the file small and the view
# focused on recently used notes.
NOTES_HISTORY_LIMIT = 200

# Dark danger red for the imminent-shutdown toast, matching the notes overlay's
# confirmation styling. Kept darkened so the white toast text stays readable.
SHUTDOWN_WARNING_RGB: tuple[int, int, int] = (153, 27, 27)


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

    def build(self) -> HotkeyInterceptor:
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
                atexit.register(shutdown)
        confirm_overlay = self._build_confirm_overlay(notes_store)
        if confirm_overlay is not None:
            shutdown = getattr(confirm_overlay, "shutdown", None)
            if shutdown is not None:
                atexit.register(shutdown)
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
            atexit.register(notifier.stop)
            interceptor.deadline_notifier = notifier
        if api_command_executor is not None:
            interceptor.api_command_executor = api_command_executor
        print(interceptor)
        return interceptor

    def _open_live_in_progress_workspace_sessions(
        self,
        notes_store: NotesStore | None,
        notes_in_progress_store: NotesStore | None,
    ) -> None:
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
                opened = open_in_progress_sessions_on_startup(
                    notes_in_progress_store.read_entries_sorted(),
                    notes_store.read_projects(),
                    tracker_agents=all_tracker_agents(read_tracker_state()),
                    notes_file=str(notes_in_progress_store.path),
                    claim=lambda: claim_startup_open_for_boot(),
                )
                print(f"startup_workspace_sessions opened={opened}")
            except Exception as error:
                print(f"startup_workspace_sessions_failed error={error}")
            print(None)

        threading.Thread(target=recover, name="in-progress-boot-restore", daemon=True).start()
        print(None)

    def _build_settings(self) -> HotkeySettings:
        """Create the settings loader."""
        self.log_entry("interceptor_builder.py__build_settings")
        return HotkeySettings(feature_flags=self.feature_flags, logger=self.logger)

    def _build_device_scorer(self) -> DeviceScorer:
        """Create the device scoring helper."""
        self.log_entry("interceptor_builder.py__build_device_scorer")
        return DeviceScorer(logger=self.logger)

    def _build_pointer_finder(self) -> PointerFinder:
        """Create the pointer finder for wheel-capable input devices."""
        self.log_entry("interceptor_builder.py__build_pointer_finder")
        return PointerFinder(logger=self.logger)

    def _build_keyboard_finder(self, scorer: DeviceScorer) -> KeyboardFinder:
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
        return KeyboardFinder(scorer=scorer, logger=self.logger)

    def _build_system_keymap(self) -> ResolvedKeymap | None:
        """Resolve the system keymap for layout-aware translations."""
        self.log_entry("interceptor_builder.py__build_system_keymap")
        resolver = SystemKeymapResolver(logger=self.logger)
        return resolver.resolve()

    def _build_translator(self, resolved_keymap: ResolvedKeymap | None) -> KeyTranslator:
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
        return KeyTranslator(system_keymap=resolved_keymap, logger=self.logger)

    def _build_keystroke_emitter(self, translator: KeyTranslator) -> KeystrokeEmitter:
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
        return KeystrokeEmitter(translator=translator, logger=self.logger)

    def _build_clipboard_manager(self) -> ClipboardManager:
        """Create the clipboard helper component."""
        self.log_entry("interceptor_builder.py__build_clipboard_manager")
        return ClipboardManager(logger=self.logger)

    def _build_name_transformer(self) -> ClipboardNameTransformer:
        """Create the clipboard name transformer."""
        self.log_entry("interceptor_builder.py__build_name_transformer")
        return ClipboardNameTransformer(logger=self.logger)

    def _build_action_executor(
        self,
        keystroke_emitter: KeystrokeEmitter,
        clipboard_manager: ClipboardManager,
        name_transformer: ClipboardNameTransformer,
        bindings: list | None = None,
        sound_player: SoundPlayer | None = None,
        default_sound: str | None = None,
        command_variable_prefix: str = "§",
        saved_command_store: SavedCommandStore | None = None,
        devbuild_status_notifier: DevbuildStatusNotifier | None = None,
    ) -> HotkeyActionExecutor:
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
        return HotkeyActionExecutor(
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

    def _build_sound_player(self) -> SoundPlayer:
        """Create the shared sound effect player for per-binding effects."""
        enabled = self.feature_flags.is_enabled(SOUND_EFFECTS)
        self.log_entry("interceptor_builder.py__build_sound_player", enabled=enabled)
        return SoundPlayer(enabled=enabled, logger=self.logger)

    def _build_api_command_executor(self, emitter, overlay) -> ApiCommandExecutor | None:
        """Create the executor that turns a prompt into pasted shell commands.

        Returns ``None`` when the ``api_commands`` optional feature is
        deselected at install time, so the core keeps working without
        OpenRouter wiring. The executor is also None under a NullOverlayController
        (no display) since there is nowhere to show the result toast.
        """
        from .overlay.overlay_protocol import NullOverlayController

        if not self.feature_flags.is_enabled(API_COMMANDS):
            self.log_entry(
                "interceptor_builder.py__build_api_command_executor",
                enabled=False,
            )
            return None
        if isinstance(overlay, NullOverlayController):
            return None
        self.log_entry("interceptor_builder.py__build_api_command_executor", enabled=True)
        return ApiCommandExecutor(emitter=emitter, overlay=overlay, logger=self.logger)

    def _build_hotkey_handler(self, action_executor: HotkeyActionExecutor) -> HotkeyHandler:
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
        return HotkeyHandler(action_executor=action_executor, logger=self.logger)

    def _build_section_keycode_resolver(
        self, settings: HotkeySettings | None = None
    ) -> SectionKeycodeResolver:
        """Create the section keycode resolver for device-specific mapping.

        Args:
            settings: Loaded hotkey settings supplying the configured section
                characters, or ``None`` to use the resolver defaults.

        Returns:
            A configured :class:`SectionKeycodeResolver`.
        """
        self.log_entry("interceptor_builder.py__build_section_keycode_resolver")
        section_chars = settings.get_section_chars() if settings else None
        return SectionKeycodeResolver(section_chars=section_chars, logger=self.logger)

    def _build_overlay(self) -> OverlayController:
        """Create the shared overlay controller.

        Returns a no-op controller when no selected feature needs overlay UI.
        The ``sequence_overlay`` component controls normal prefix suggestions,
        while ``kitty_overlays`` and ``notes_overlay`` still need this shared GTK
        helper for their own entry/list overlays.
        """
        enabled = any(
            self.feature_flags.is_enabled(feature)
            for feature in (SEQUENCE_OVERLAY, KITTY_OVERLAYS, NOTES_OVERLAY, DEVBUILD_STATUS)
        )
        if not enabled:
            self.log_entry("interceptor_builder.py__build_overlay", enabled=False)
            return NullOverlayController(logger=self.logger)
        self.log_entry("interceptor_builder.py__build_overlay", enabled=True)
        return build_overlay_controller(logger=self.logger)

    def _build_devbuild_status_notifier(
        self, overlay: OverlayController
    ) -> DevbuildStatusNotifier | None:
        """Create the async §d presenter when the devbuild component is installed."""
        if not self.feature_flags.is_enabled(DEVBUILD_STATUS):
            return None
        return DevbuildStatusNotifier(
            overlay=overlay,
            project_root=Path(__file__).resolve().parent.parent,
            logger=self.logger,
        )

    def _build_daily_overlay(
        self, notes_store: NotesStore | None
    ) -> OverlayController | None:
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
        return build_overlay_controller(logger=self.logger)

    def _build_confirm_overlay(
        self, notes_store: NotesStore | None
    ) -> OverlayController | None:
        """Create the dedicated notes confirmation popup overlay.

        Permanent-removal and clipboard-import prompts are shown in their own
        centred GTK helper window (like the daily box) so they stand apart from
        the notes list instead of being footer lines at the bottom of that
        window. It is only built when the notes feature is active; when no
        display or PyGObject is available :func:`build_overlay_controller`
        returns a :class:`NullOverlayController`, disabling the popup safely.

        Args:
            notes_store: Active notes store; ``None`` disables the notes feature
                and therefore the confirmation popup.

        Returns:
            A confirmation overlay controller, or ``None`` when notes are
            disabled.
        """
        if notes_store is None:
            self.log_entry("interceptor_builder.py__build_confirm_overlay", enabled=False)
            return None
        self.log_entry("interceptor_builder.py__build_confirm_overlay", enabled=True)
        return build_overlay_controller(logger=self.logger)

    def _build_notes_store(self) -> NotesStore | None:
        """Create the notes store backing the § notes overlay.

        The shared JSON document lives in the configured private Git checkout
        when valid, otherwise at the repository root. On first access it imports
        both legacy text files without deleting them.

        Returns:
            A configured :class:`NotesStore`, or ``None`` when the
            ``notes_overlay`` component is not installed, which disables the
            §+arrow notes feature.
        """
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry("interceptor_builder.py__build_notes_store", enabled=False)
            return None
        notes_path, legacy_current_path, legacy_used_path, sync = (
            self._resolve_notes_storage()
        )
        self.log_entry("interceptor_builder.py__build_notes_store", path=str(notes_path))
        return NotesStore(
            path=notes_path,
            collection="current_notes",
            legacy_current_path=legacy_current_path,
            legacy_used_path=legacy_used_path,
            logger=self.logger,
            sync=sync,
        )

    def _build_notes_history_store(self) -> NotesStore | None:
        """Create the used-notes history backing the § notes Home view.

        Notes leaving the active stash are appended to ``used_notes`` in the
        same JSON document and capped at :data:`NOTES_HISTORY_LIMIT` entries.

        Returns:
            A capped :class:`NotesStore`, or ``None`` when the ``notes_overlay``
            component is not installed.
        """
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry("interceptor_builder.py__build_notes_history_store", enabled=False)
            return None
        history_path, legacy_current_path, legacy_used_path, sync = (
            self._resolve_notes_storage()
        )
        self.log_entry(
            "interceptor_builder.py__build_notes_history_store", path=str(history_path)
        )
        return NotesStore(
            path=history_path,
            collection="used_notes",
            max_entries=NOTES_HISTORY_LIMIT,
            legacy_current_path=legacy_current_path,
            legacy_used_path=legacy_used_path,
            logger=self.logger,
            sync=sync,
        )

    def _build_notes_in_progress_store(self) -> NotesStore | None:
        """Create the in-progress store backing the § notes browse overlay.

        Tasks moved from the todo list with Enter (or demoted back with
        Shift+Left) live in ``in_progress_notes`` in the same JSON document.

        Returns:
            A :class:`NotesStore`, or ``None`` when the ``notes_overlay``
            component is not installed.
        """
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry(
                "interceptor_builder.py__build_notes_in_progress_store", enabled=False
            )
            return None
        notes_path, legacy_current_path, legacy_used_path, sync = (
            self._resolve_notes_storage()
        )
        self.log_entry(
            "interceptor_builder.py__build_notes_in_progress_store", path=str(notes_path)
        )
        return NotesStore(
            path=notes_path,
            collection="in_progress_notes",
            legacy_current_path=legacy_current_path,
            legacy_used_path=legacy_used_path,
            logger=self.logger,
            sync=sync,
        )

    def _build_notes_blocked_store(self) -> NotesStore | None:
        """Create the blocked store backing the § notes Blocked tab.

        Tasks that cannot be started yet (moved out of the todo/in-progress
        lists with ``b``) live in ``blocked_notes`` in the same JSON document.

        Returns:
            A :class:`NotesStore`, or ``None`` when the ``notes_overlay``
            component is not installed.
        """
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry(
                "interceptor_builder.py__build_notes_blocked_store", enabled=False
            )
            return None
        notes_path, legacy_current_path, legacy_used_path, sync = (
            self._resolve_notes_storage()
        )
        self.log_entry(
            "interceptor_builder.py__build_notes_blocked_store", path=str(notes_path)
        )
        return NotesStore(
            path=notes_path,
            collection="blocked_notes",
            legacy_current_path=legacy_current_path,
            legacy_used_path=legacy_used_path,
            logger=self.logger,
            sync=sync,
        )

    def _build_notes_scheduled_store(self) -> NotesStore | None:
        """Create the scheduled store backing the § notes Scheduled block.

        Tasks with a running relative schedule (``Ctrl+Y``) live in
        ``scheduled_notes`` in the same JSON document; once due they are
        promoted into ``in_progress_notes`` by the schedule runner.

        Returns:
            A :class:`NotesStore`, or ``None`` when the ``notes_overlay``
            component is not installed.
        """
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry(
                "interceptor_builder.py__build_notes_scheduled_store", enabled=False
            )
            return None
        notes_path, legacy_current_path, legacy_used_path, sync = (
            self._resolve_notes_storage()
        )
        self.log_entry(
            "interceptor_builder.py__build_notes_scheduled_store", path=str(notes_path)
        )
        return NotesStore(
            path=notes_path,
            collection="scheduled_notes",
            legacy_current_path=legacy_current_path,
            legacy_used_path=legacy_used_path,
            logger=self.logger,
            sync=sync,
        )

    def _build_notes_done_store(self) -> NotesStore | None:
        """Create the done-tasks store backing the § notes D view.

        Notes pasted or marked done with ``f`` (todo) or Right (in progress)
        move to ``done_notes`` in the
        same JSON document and are capped at :data:`NOTES_HISTORY_LIMIT`
        entries.

        Returns:
            A capped :class:`NotesStore`, or ``None`` when the ``notes_overlay``
            component is not installed.
        """
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry("interceptor_builder.py__build_notes_done_store", enabled=False)
            return None
        notes_path, legacy_current_path, legacy_used_path, sync = (
            self._resolve_notes_storage()
        )
        self.log_entry(
            "interceptor_builder.py__build_notes_done_store", path=str(notes_path)
        )
        return NotesStore(
            path=notes_path,
            collection="done_notes",
            max_entries=NOTES_HISTORY_LIMIT,
            legacy_current_path=legacy_current_path,
            legacy_used_path=legacy_used_path,
            logger=self.logger,
            sync=sync,
        )

    def _build_deadline_notifier(
        self,
        notes_store: NotesStore | None,
    ) -> DeadlineNotifier | None:
        """Create the independent due-note overlay poller when selected.

        Args:
            notes_store: Active notes store shared with the interactive notes UI.

        Returns:
            A configured notifier, or ``None`` when notes/notifications are off.
        """
        if notes_store is None or not self.feature_flags.is_enabled(DEADLINE_NOTIFICATIONS):
            self.log_entry("interceptor_builder.py__build_deadline_notifier", enabled=False)
            return None
        config_path = os.environ.get("PHRASE_AUTOMATION_DEADLINE_CONFIG")
        config = (
            DeadlineNotificationConfig.load(config_path)
            if config_path
            else DeadlineNotificationConfig.load()
        )
        self.log_entry(
            "interceptor_builder.py__build_deadline_notifier",
            enabled=True,
            corner=config.corner,
            rgb=config.rgb,
        )
        return DeadlineNotifier(
            store=notes_store,
            overlay=build_overlay_controller(logger=self.logger),
            config=config,
            logger=self.logger,
        )

    def _build_workflow_notifier(
        self,
        notes_store: NotesStore | None,
    ) -> WorkflowNotifier | None:
        """Create the workflow-status corner notifier when notes are enabled.

        Args:
            notes_store: Active notes store shared with the interactive notes UI.

        Returns:
            A configured notifier, or ``None`` when the notes overlay is off.
        """
        if notes_store is None or not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry("interceptor_builder.py__build_workflow_notifier", enabled=False)
            return None
        self.log_entry("interceptor_builder.py__build_workflow_notifier", enabled=True)
        return WorkflowNotifier(
            overlay=build_overlay_controller(logger=self.logger),
            logger=self.logger,
        )

    def _build_github_activity_notifier(
        self,
        notes_store: NotesStore | None,
        sound_player: SoundPlayer,
    ) -> GithubActivityNotifier | None:
        """Create the independent top-right GitHub activity presenter.

        Args:
            notes_store: Active notes store; its presence indicates that notes
                and project GitHub metrics are installed.
            sound_player: Shared asynchronous sound player for the short bling.

        Returns:
            A notifier with its own overlay process, or ``None`` when notes are
            disabled.
        """
        if notes_store is None or not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry(
                "interceptor_builder.py__build_github_activity_notifier",
                enabled=False,
            )
            return None
        self.log_entry(
            "interceptor_builder.py__build_github_activity_notifier",
            enabled=True,
        )
        return GithubActivityNotifier(
            overlay=build_overlay_controller(logger=self.logger),
            sound_player=sound_player,
            logger=self.logger,
        )

    def _build_github_activity_monitor(
        self,
        notes_store: NotesStore | None,
        notifier: GithubActivityNotifier | None,
    ) -> GithubActivityMonitor | None:
        """Create the nonblocking GitHub actor poller when notes are enabled.

        Args:
            notes_store: Store supplying linked project checkout paths.
            notifier: Dedicated top-right presenter for newly seen actors.

        Returns:
            A configured monitor, or ``None`` when either dependency is absent.
        """
        if notes_store is None or notifier is None:
            self.log_entry(
                "interceptor_builder.py__build_github_activity_monitor",
                enabled=False,
            )
            return None
        self.log_entry(
            "interceptor_builder.py__build_github_activity_monitor",
            enabled=True,
        )
        return GithubActivityMonitor(
            store=notes_store,
            notifier=notifier,
            logger=self.logger,
        )

    def _build_reset_schedule_provider(self) -> ResetScheduleProvider | None:
        """Create the reset-schedule reader when the taskbar service is present.

        The optional ``agentic-cli-status`` poller publishes each coding CLI's
        rate-limit windows (with reset instants) to its state directory. When
        that directory exists the poller is installed, so the provider is wired
        and the notes overlay offers ``R`` reset-scheduling. When it is absent
        the module is not installed and ``None`` is returned, hiding ``R``
        entirely — the documented behavior for a clean install without the
        taskbar service.

        Returns:
            A :class:`ResetScheduleProvider`, or ``None`` when the service's
            state directory is not present.
        """
        provider = ResetScheduleProvider(logger=self.logger)
        if not provider.installed():
            self.log_entry("interceptor_builder.py__build_reset_schedule_provider", installed=False)
            return None
        self.log_entry("interceptor_builder.py__build_reset_schedule_provider", installed=True)
        return provider

    def _build_focused_note_tracker(
        self,
        sequence_tracker: HotkeySequenceTracker,
    ) -> FocusedNoteTracker:
        """Create the background focused-window to note-id provider."""
        tracker = FocusedNoteTracker(
            on_change=sequence_tracker.request_focused_note_refresh,
            logger=self.logger,
        )
        sequence_tracker.set_focused_note_id_provider(tracker.get_note_id)
        return tracker

    def _build_agent_monitor_runner(
        self,
        *,
        sequence_tracker: HotkeySequenceTracker,
        notes_store: NotesStore,
        notes_in_progress_store: NotesStore,
        workflow_notifier: WorkflowNotifier | None = None,
    ) -> AgentMonitorRunner | None:
        """Create the tmux-backed agent monitor and bind cached session ownership.

        Parameters: self - builder; sequence_tracker - Notes provider consumer;
            notes_store - todo/project store; notes_in_progress_store - source
            notes store; workflow_notifier - optional shutdown notifier.
        Returns: configured monitor, or None when notes are disabled.
        """
        print(f"self={object.__repr__(self)} sequence_tracker={sequence_tracker} notes_store={notes_store} notes_in_progress_store={notes_in_progress_store} workflow_notifier={workflow_notifier}")
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry("interceptor_builder.py__build_agent_monitor_runner", enabled=False)
            print(None)
            return None
        self.log_entry("interceptor_builder.py__build_agent_monitor_runner", enabled=True)

        def _on_change() -> None:
            sequence_tracker.request_agent_monitor_refresh()

        def _read_handoff_notes():
            if notes_in_progress_store is None:
                return []
            return handoff_notes_from_stores(notes_store, notes_in_progress_store)

        def _sync_note_model(note_id: str, model: str) -> None:
            """Persist a pane-observed model on its linked agent note only."""
            if notes_in_progress_store is None:
                return
            entry = next(
                (
                    item
                    for item in notes_in_progress_store.read_entries_sorted()
                    if item.id == note_id
                ),
                None,
            )
            if entry is not None and entry.agent_model != model:
                notes_in_progress_store.update_agent_model_by_id(note_id, model)

        def _sync_note_task(note_id: str, task: str) -> None:
            """Persist the observed AI task summary on its linked note only.

            Stores the raw generated window title so the notes UI can keep
            rendering the AI summary after a reboot; nothing is ever
            regenerated, and an empty/missing title never clears the value.
            """
            if notes_in_progress_store is None:
                return
            entry = next(
                (
                    item
                    for item in notes_in_progress_store.read_entries_sorted()
                    if item.id == note_id
                ),
                None,
            )
            if entry is not None and entry.agent_task != task:
                notes_in_progress_store.update_agent_task_by_id(note_id, task)

        # Self-heal legacy documents once per start: before the monitor writes
        # anything, hand every AI summary that a pre-guard run copied onto
        # several notes back to its single owner, so the overlay cannot keep
        # advertising a foreign task description (and worktree) on a note.
        if notes_in_progress_store is not None:
            try:
                repaired = repair_agent_task_conflicts(
                    notes_in_progress_store, logger=self.logger
                )
                if repaired:
                    self.logger.warn(
                        "interceptor_builder.py:agent_task_conflicts_repaired",
                        conflicts=len(repaired),
                    )
            except OSError as error:  # notes document unreadable/locked
                self.logger.warn(
                    "interceptor_builder.py:agent_task_repair_failed",
                    error=str(error),
                )

        # Kitty outlines + full lifecycle derivation are owned by ACC's
        # long-lived tracker. PA only consumes the published status snapshot
        # for badges so a PA reload never clears outlines.
        self.logger.info(
            "interceptor_builder.py:agent_monitor_consumes_acc_status",
            outlines_owner="agent_command_center",
        )

        auto_shutdown = self._build_auto_shutdown_controller(workflow_notifier)
        sequence_tracker.set_auto_shutdown_controller(auto_shutdown)
        monitor = AgentMonitorRunner(
            on_change=_on_change,
            read_handoff_notes=_read_handoff_notes,
            sync_note_model=_sync_note_model,
            sync_note_task=_sync_note_task,
            auto_shutdown=auto_shutdown,
            logger=self.logger,
        )
        sequence_tracker.set_agent_status_provider(monitor.get_status)
        sequence_tracker.set_agent_title_provider(monitor.get_live_title)
        sequence_tracker.set_agent_model_provider(monitor.get_live_model)
        sequence_tracker.set_agent_session_provider(monitor.get_attachable_session_id)
        sequence_tracker.set_live_tmux_provider(monitor.get_live_tmux_session)
        sequence_tracker.set_review_session_provider(monitor.get_review_sessions)
        # F4 vibe confirm resolves the focused console via live Kitty titles.
        self._review_live_title_note_matcher = monitor.note_ids_for_window_title
        self._review_note_session_provider = monitor.get_attachable_session_id
        print(monitor)
        return monitor

    def _build_auto_shutdown_controller(
        self,
        workflow_notifier: WorkflowNotifier | None = None,
    ) -> AutoShutdownController:
        """Create the operator-armed idle-agent shutdown controller.

        The controller is always built so the notes-overlay arm hotkey works out
        of the box; it stays inert until armed and can never fire without a live
        agent session. Optional timing/command overrides are read from
        ``auto-shutdown.json`` (see :meth:`AutoShutdownConfig.load`).

        Args:
            workflow_notifier: Optional corner-toast notifier. When present, an
                imminent shutdown raises a red toast so the operator is warned
                even with the notes overlay closed.

        Returns:
            A configured, initially-disarmed :class:`AutoShutdownController`.
        """
        config = AutoShutdownConfig.load()

        def _warn_shutdown_imminent(remaining_seconds: float) -> None:
            """Raise a corner toast that an armed shutdown is about to fire."""
            if workflow_notifier is None:
                return
            seconds = max(int(round(remaining_seconds)), 0)
            workflow_notifier.present_corner_toast(
                f"⏻ AUTO-SHUTDOWN IN {seconds}s\n"
                f"§+↓ then Alt+S to cancel — or run: "
                f"{' '.join(config.cancel_command)}",
                color=_css_color(SHUTDOWN_WARNING_RGB),
            )

        self.log_entry(
            "interceptor_builder.py__build_auto_shutdown_controller",
            arm_on_start=config.arm_on_start,
            idle_seconds=config.idle_seconds,
            warn_seconds=config.warn_seconds,
            command=list(config.command),
            cancel_command=list(config.cancel_command),
        )
        return AutoShutdownController(
            config,
            on_warning=_warn_shutdown_imminent,
            logger=self.logger,
        )

    def _apply_review_note_action(
        self, note_id: str, operation: Callable[[str], NoteEntry | None], *, session_id: str = "",
    ) -> NoteEntry | None:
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
                    deactivate_session_by_id(session_id, logger=self.logger)
                else:
                    deactivate_session_by_note_id(note_id, logger=self.logger)
            except Exception as error:  # cleanup must not undo a successful move
                print(f"session_cleanup_failed note_id={note_id} session_id={session_id} error={error}")
        print(moved)
        return moved

    def _build_code_review_controller(
        self,
        *,
        overlay: OverlayController,
        notes_store: NotesStore | None,
        notes_in_progress_store: NotesStore | None,
        notes_done_store: NotesStore | None,
        workflow_notifier: WorkflowNotifier | None,
        notes_history_store: NotesStore | None = None,
        job_coordinator: JobCoordinator | None = None,
    ) -> CodeReviewController | None:
        """Create the focused reviewer and its backup-before-move callbacks.

        Parameters: self - builder; overlay - shared overlay; notes_store -
            todo/project store; notes_in_progress_store - source notes;
            notes_done_store - Done destination; workflow_notifier - optional
            Done notifier; notes_history_store - optional archive;
            job_coordinator - optional shared jobs panel.
        Returns: wired controller, or None when notes are disabled.
        """
        print(f"self={object.__repr__(self)} overlay={overlay} notes_store={notes_store} notes_in_progress_store={notes_in_progress_store} notes_done_store={notes_done_store} workflow_notifier={workflow_notifier} notes_history_store={notes_history_store} job_coordinator={job_coordinator}")
        if (
            not self.feature_flags.is_enabled(NOTES_OVERLAY)
            or notes_store is None
            or notes_in_progress_store is None
            or notes_done_store is None
        ):
            self.log_entry(
                "interceptor_builder.py__build_code_review_controller",
                enabled=False,
            )
            print(None)
            return None
        completion = NotesCompletionService(
            in_progress_store=notes_in_progress_store,
            done_store=notes_done_store,
            history_store=notes_history_store,
            todo_store=notes_store,
            logger=self.logger,
        )

        def complete_note(note_id: str, *, session_id: str = ""):
            """Complete the confirmed note and show its Done notification.

            Parameters: note_id - stable id of the confirmed in-progress note; session_id - exact session, if known.
            Returns: moved note, or None if it is no longer in progress.
            """
            print(f"note_id={note_id} session_id={session_id}")
            moved = self._apply_review_note_action(note_id, completion.complete, session_id=session_id)
            if moved is not None and workflow_notifier is not None:
                workflow_notifier.show_done(moved, notes_store)
            print(moved)
            return moved

        def archive_note(note_id: str, *, session_id: str = ""):
            """Archive the confirmed note with scoped session cleanup.

            Parameters: note_id - stable id of the confirmed in-progress note; session_id - exact session, if known.
            Returns: moved or removed note, or None if no mutation occurred.
            """
            print(f"note_id={note_id} session_id={session_id}")
            moved = self._apply_review_note_action(note_id, completion.archive, session_id=session_id)
            print(moved)
            return moved

        def delete_note(note_id: str, *, session_id: str = ""):
            """Remove the confirmed note with scoped session cleanup.

            Parameters: note_id - stable id of the confirmed in-progress note; session_id - exact session, if known.
            Returns: moved or removed note, or None if no mutation occurred.
            """
            print(f"note_id={note_id} session_id={session_id}")
            moved = self._apply_review_note_action(note_id, completion.delete, session_id=session_id)
            print(moved)
            return moved

        def todo_note(note_id: str, *, session_id: str = ""):
            """Return the confirmed note to Todo with scoped session cleanup.

            Parameters: note_id - stable id of the confirmed in-progress note; session_id - exact session, if known.
            Returns: moved or removed note, or None if no mutation occurred.
            """
            print(f"note_id={note_id} session_id={session_id}")
            moved = self._apply_review_note_action(note_id, completion.move_to_todo, session_id=session_id)
            print(moved)
            return moved

        def apply_reviewed_note(action: str, note_id: str, tmux_name: str) -> NoteEntry | None:
            """Apply one confirmed task action to its exact reviewed session.

            Parameters: action - requested note operation; note_id - confirmed note;
                tmux_name - reviewed ACC terminal identity.
            Returns: affected note, or None when no mutation occurred.
            """
            print(f"action={action} note_id={note_id} tmux_name={tmux_name}")
            operations = {
                "complete": complete_note, "archive": archive_note,
                "delete": delete_note, "todo": todo_note,
            }
            result = operations[action](note_id, session_id=tmux_name)
            print(result)
            return result

        self.log_entry(
            "interceptor_builder.py__build_code_review_controller",
            enabled=True,
        )
        def vibe_project_provider() -> set[str]:
            """Return lower-cased names/paths of vibe-mode projects.

            Read live from the shared notes store so toggling vibe mode in the
            projects submenu takes effect on the next § + Right without restarting
            the service. An unavailable store yields an empty set (no skipping).
            Includes path basenames so ACC titles like
            ``summary - phrase_automation - worktree`` classify as vibe.
            """
            if notes_store is None:
                return set()
            try:
                names: set[str] = set()
                for entry in notes_store.read_projects():
                    if not entry.vibe:
                        continue
                    for name in (entry.name, entry.path or ""):
                        if name:
                            names.add(name.casefold())
                    if entry.path:
                        tail = str(entry.path).rstrip("/").rsplit("/", 1)[-1]
                        if tail:
                            names.add(tail.casefold())
                return names
            except Exception:  # pragma: no cover - best-effort read
                return set()

        def resolve_note_ids_for_title(title: str) -> list[str]:
            """Map focused kitty title → one in-progress note (agent_task / live).

            Prefer persisted ``agent_task`` (synced from the live window title).
            A late-bound live-title matcher from the agent monitor is consulted
            next so a focused console still resolves when the store row lags.
            Never expands to every session on the project.
            """
            from .code_review.sessions import match_note_ids_for_agent_title

            try:
                pairs = [
                    (entry.id, entry.agent_task)
                    for entry in notes_in_progress_store.read_entries_sorted()
                    if entry.agent_task
                ]
            except Exception:  # pragma: no cover - defensive store read
                pairs = []
            matched = match_note_ids_for_agent_title(pairs, title)
            if matched:
                return matched
            live = getattr(self, "_review_live_title_note_matcher", None)
            if callable(live):
                try:
                    return list(live(title) or [])
                except Exception:  # pragma: no cover - defensive
                    return []
            return []

        from .hotkey.focus_probe import xprop_active_kitty_window_center

        controller = CodeReviewController(
            overlay=overlay,
            repository=GitReviewRepository(),
            state_store=ReviewStateStore(),
            commit_message_generator=OpenRouterCommitMessageGenerator(),
            cursor_launcher=lambda path, line: launch_cursor(path, line, logger=self.logger),
            complete_note=complete_note,
            archive_note=archive_note if notes_history_store is not None else None,
            delete_note=delete_note,
            todo_note=todo_note,
            job_coordinator=job_coordinator,
            vibe_project_provider=vibe_project_provider,
            resolve_note_ids_for_title=resolve_note_ids_for_title,
            focused_window_center_provider=xprop_active_kitty_window_center,
            logger=self.logger,
        )
        from .code_review.queued_review_hint import QueuedReviewHint

        controller.queued_review_hint = QueuedReviewHint(build_overlay_controller(logger=self.logger))
        controller.apply_reviewed_note = apply_reviewed_note
        print(controller)
        return controller

    def _build_copy_notifier(self) -> NotesCopyNotifier | None:
        """Create the clipboard-copy corner notifier when notes are enabled.

        Returns:
            A configured notifier, or ``None`` when the notes overlay is off.
        """
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry("interceptor_builder.py__build_copy_notifier", enabled=False)
            return None
        self.log_entry("interceptor_builder.py__build_copy_notifier", enabled=True)
        return NotesCopyNotifier(
            overlay=build_overlay_controller(logger=self.logger),
            logger=self.logger,
        )

    def _build_job_coordinator(self) -> JobCoordinator | None:
        """Create the background job coordinator and its taskbar indicator.

        Parameters: self - interceptor builder with notes feature flags.
        Returns: coordinator when Notes is enabled, otherwise None.
        """
        print(f"self={object.__repr__(self)}")
        if not self.feature_flags.is_enabled(NOTES_OVERLAY):
            self.log_entry(
                "interceptor_builder.py__build_job_coordinator", enabled=False
            )
            print(None)
            return None
        self.log_entry(
            "interceptor_builder.py__build_job_coordinator", enabled=True
        )
        queue = JobQueue()
        panel_overlay = build_overlay_controller(
            logger=self.logger, helper_module="src.notes.job_indicator_helper",
        )
        panel = JobPanel(panel_overlay, queue, logger=self.logger)
        atexit.register(panel.stop)
        coordinator = JobCoordinator(
            queue=queue, panel=panel, logger=self.logger
        )
        print(coordinator)
        return coordinator

    def _resolve_notes_storage(
        self,
    ) -> tuple[Path, Path, Path, NotesGitSync | None]:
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
        """
        if getattr(self, "_notes_storage_cache", None) is not None:
            return self._notes_storage_cache
        project_root = Path(__file__).resolve().parent.parent
        override = os.environ.get("PHRASE_AUTOMATION_NOTES_FILE")
        config = NotesGitConfig.load()
        persisted_path = (
            Path(override) if override else config.notes_path(project_root / "notes.json")
        )
        legacy_current_path = (
            persisted_path
            if persisted_path.suffix == ".txt"
            else persisted_path.with_name("notes.txt")
        )
        if persisted_path.suffix == ".txt":
            persisted_path = persisted_path.with_suffix(".json")
        legacy_used_path = Path(
            os.environ.get(
                "PHRASE_AUTOMATION_NOTES_HISTORY_FILE", project_root / "used_notes.txt"
            )
        )
        notes_path = persisted_path
        pre_commit_flush = None
        session_path = persisted_path
        if not override:
            session_path = resolve_session_working_copy_path(project_root)
            notes_path = session_path

            def _flush_notes_session() -> None:
                flush_session_working_copy(
                    session_path, persisted_path, logger=self.logger
                )

            pre_commit_flush = _flush_notes_session
            atexit.register(_flush_notes_session)
        sync = (
            NotesGitSync(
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
            seed_session_working_copy(
                persisted_path, session_path, logger=self.logger
            )
        self._notes_storage_cache = (
            notes_path,
            legacy_current_path,
            legacy_used_path,
            sync,
        )
        return self._notes_storage_cache

    def _build_command_usage_store(self) -> CommandUsageStore:
        """Create the store tracking when each § sequence was last used.

        The backing JSON lives at the gitignored repo-root
        ``command_usage.json`` (runtime state, deliberately outside the
        committed config); ``PHRASE_AUTOMATION_COMMAND_USAGE_FILE`` overrides
        the path for tests and custom setups.

        Returns:
            A configured :class:`CommandUsageStore`.
        """
        project_root = Path(__file__).resolve().parent.parent
        path = Path(
            os.environ.get(
                "PHRASE_AUTOMATION_COMMAND_USAGE_FILE",
                project_root / "command_usage.json",
            )
        )
        self.log_entry("interceptor_builder.py__build_command_usage_store", path=path)
        return CommandUsageStore(path, logger=self.logger)

    def _build_saved_command_store(self) -> SavedCommandStore:
        """Create the gitignored runtime store for ``§scp``, ``§scg``, and ``§e``.

        ``PHRASE_AUTOMATION_SAVED_COMMANDS_FILE`` provides an isolated test or
        custom location; normal installations use ``saved_commands.json`` at the
        repository root, deliberately separate from notes and configuration.
        """
        project_root = Path(__file__).resolve().parent.parent
        path = Path(
            os.environ.get(
                "PHRASE_AUTOMATION_SAVED_COMMANDS_FILE",
                project_root / "saved_commands.json",
            )
        )
        self.log_entry("interceptor_builder.py__build_saved_command_store", path=path)
        return SavedCommandStore(path, logger=self.logger)

    def _build_sequence_tracker(
        self,
        settings: HotkeySettings,
        translator: KeyTranslator,
        overlay: OverlayController | None = None,
        sound_player: SoundPlayer | None = None,
        notes_store: NotesStore | None = None,
        notes_in_progress_store: NotesStore | None = None,
        notes_blocked_store: NotesStore | None = None,
        notes_scheduled_store: NotesStore | None = None,
        notes_history_store: NotesStore | None = None,
        notes_done_store: NotesStore | None = None,
        daily_overlay: OverlayController | None = None,
        confirm_overlay: OverlayController | None = None,
        workflow_notifier: WorkflowNotifier | None = None,
        copy_notifier=None,
        clipboard_manager=None,
        job_coordinator=None,
        saved_command_store: SavedCommandStore | None = None,
        on_capture_started=None,
        review_controller: CodeReviewController | None = None,
    ) -> HotkeySequenceTracker:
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
        show_sequence_overlay = self.feature_flags.is_enabled(SEQUENCE_OVERLAY)
        self.log_entry(
            "interceptor_builder.py__build_sequence_tracker",
            bindings_count=len(bindings),
            show_sequence_overlay=show_sequence_overlay,
        )
        return HotkeySequenceTracker(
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

    def _build_interceptor(
        self,
        keyboard_finder: KeyboardFinder,
        pointer_finder: PointerFinder,
        hotkey_handler: HotkeyHandler,
        settings: HotkeySettings,
        keystroke_emitter: KeystrokeEmitter,
        sequence_tracker: HotkeySequenceTracker,
        section_keycode_resolver: SectionKeycodeResolver,
        translator: KeyTranslator,
    ) -> HotkeyInterceptor:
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
        return HotkeyInterceptor(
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
