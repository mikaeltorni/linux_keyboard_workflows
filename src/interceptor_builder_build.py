"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor_builder.py (SRP split): build.

The facade interceptor_builder.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

import atexit
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from .base_component import BaseComponent
from .hotkey.notes_drafts import NotesDrafts
from .notes.session_recovery import destination_key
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


def _impl_HotkeyInterceptorBuilder__build_confirm_overlay(self, notes_store: NotesStore | None):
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
    return _facade().build_overlay_controller(logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_notes_store(self):
    """Create the notes store backing the § notes overlay.

    The shared JSON document lives in the configured private Git checkout
    when valid, otherwise at the repository root. On first access it imports
    both legacy text files without deleting them.

    Parameters: self - interceptor builder.
    Returns: A configured :class:`NotesStore`, or ``None`` when the
        ``notes_overlay`` component is not installed, which disables the
        §+arrow notes feature.
    """
    print(f"self={object.__repr__(self)}", file=sys.stderr)
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
        self.log_entry("interceptor_builder.py__build_notes_store", enabled=False)
        print(None, file=sys.stderr)
        return None
    notes_path, legacy_current_path, legacy_used_path, sync = (
        self._resolve_notes_storage()
    )
    self.log_entry("interceptor_builder.py__build_notes_store", path=str(notes_path))
    result = _facade().NotesStore(
        path=notes_path,
        collection="current_notes",
        legacy_current_path=legacy_current_path,
        legacy_used_path=legacy_used_path,
        logger=self.logger,
        sync=sync,
    )
    if not _facade().os.environ.get("PHRASE_AUTOMATION_NOTES_FILE"):
        key = destination_key(legacy_current_path.with_suffix(".json"))
        result.drafts = NotesDrafts(notes_path.with_name(f".{notes_path.name}.{key}.drafts"))
    print(result, file=sys.stderr)
    return result


def _impl_HotkeyInterceptorBuilder__build_notes_history_store(self):
    """Create the used-notes history backing the § notes Home view.

    Notes leaving the active stash are appended to ``used_notes`` in the
    same JSON document and capped at :data:`NOTES_HISTORY_LIMIT` entries.

    Returns:
        A capped :class:`NotesStore`, or ``None`` when the ``notes_overlay``
        component is not installed.
    """
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
        self.log_entry("interceptor_builder.py__build_notes_history_store", enabled=False)
        return None
    history_path, legacy_current_path, legacy_used_path, sync = (
        self._resolve_notes_storage()
    )
    self.log_entry(
        "interceptor_builder.py__build_notes_history_store", path=str(history_path)
    )
    return _facade().NotesStore(
        path=history_path,
        collection="used_notes",
        max_entries=_facade().NOTES_HISTORY_LIMIT,
        legacy_current_path=legacy_current_path,
        legacy_used_path=legacy_used_path,
        logger=self.logger,
        sync=sync,
    )


def _impl_HotkeyInterceptorBuilder__build_notes_in_progress_store(self):
    """Create the in-progress store backing the § notes browse overlay.

    Tasks moved from the todo list with Enter (or demoted back with
    Shift+Left) live in ``in_progress_notes`` in the same JSON document.

    Returns:
        A :class:`NotesStore`, or ``None`` when the ``notes_overlay``
        component is not installed.
    """
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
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
    return _facade().NotesStore(
        path=notes_path,
        collection="in_progress_notes",
        legacy_current_path=legacy_current_path,
        legacy_used_path=legacy_used_path,
        logger=self.logger,
        sync=sync,
    )


def _impl_HotkeyInterceptorBuilder__build_notes_blocked_store(self):
    """Create the blocked store backing the § notes Blocked tab.

    Tasks that cannot be started yet (moved out of the todo/in-progress
    lists with ``b``) live in ``blocked_notes`` in the same JSON document.

    Returns:
        A :class:`NotesStore`, or ``None`` when the ``notes_overlay``
        component is not installed.
    """
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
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
    return _facade().NotesStore(
        path=notes_path,
        collection="blocked_notes",
        legacy_current_path=legacy_current_path,
        legacy_used_path=legacy_used_path,
        logger=self.logger,
        sync=sync,
    )


def _impl_HotkeyInterceptorBuilder__build_notes_scheduled_store(self):
    """Create the scheduled store backing the § notes Scheduled block.

    Tasks with a running relative schedule (``Ctrl+Y``) live in
    ``scheduled_notes`` in the same JSON document; once due they are
    promoted into ``in_progress_notes`` by the schedule runner.

    Returns:
        A :class:`NotesStore`, or ``None`` when the ``notes_overlay``
        component is not installed.
    """
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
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
    return _facade().NotesStore(
        path=notes_path,
        collection="scheduled_notes",
        legacy_current_path=legacy_current_path,
        legacy_used_path=legacy_used_path,
        logger=self.logger,
        sync=sync,
    )


def _impl_HotkeyInterceptorBuilder__build_notes_done_store(self):
    """Create the done-tasks store backing the § notes D view.

    Notes pasted or marked done with ``f`` (todo) or Right (in progress)
    move to ``done_notes`` in the
    same JSON document and are capped at :data:`NOTES_HISTORY_LIMIT`
    entries.

    Returns:
        A capped :class:`NotesStore`, or ``None`` when the ``notes_overlay``
        component is not installed.
    """
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
        self.log_entry("interceptor_builder.py__build_notes_done_store", enabled=False)
        return None
    notes_path, legacy_current_path, legacy_used_path, sync = (
        self._resolve_notes_storage()
    )
    self.log_entry(
        "interceptor_builder.py__build_notes_done_store", path=str(notes_path)
    )
    return _facade().NotesStore(
        path=notes_path,
        collection="done_notes",
        max_entries=_facade().NOTES_HISTORY_LIMIT,
        legacy_current_path=legacy_current_path,
        legacy_used_path=legacy_used_path,
        logger=self.logger,
        sync=sync,
    )


def _impl_HotkeyInterceptorBuilder__build_deadline_notifier(self, notes_store: NotesStore | None):
    """Create the independent due-note overlay poller when selected.

    Args:
        notes_store: Active notes store shared with the interactive notes UI.

    Returns:
        A configured notifier, or ``None`` when notes/notifications are off.
    """
    if notes_store is None or not self.feature_flags.is_enabled(_facade().DEADLINE_NOTIFICATIONS):
        self.log_entry("interceptor_builder.py__build_deadline_notifier", enabled=False)
        return None
    config_path = _facade().os.environ.get("PHRASE_AUTOMATION_DEADLINE_CONFIG")
    config = (
        _facade().DeadlineNotificationConfig.load(config_path)
        if config_path
        else _facade().DeadlineNotificationConfig.load()
    )
    self.log_entry(
        "interceptor_builder.py__build_deadline_notifier",
        enabled=True,
        corner=config.corner,
        rgb=config.rgb,
    )
    return _facade().DeadlineNotifier(
        store=notes_store,
        overlay=_facade().build_overlay_controller(logger=self.logger),
        config=config,
        logger=self.logger,
    )


def _impl_HotkeyInterceptorBuilder__build_workflow_notifier(self, notes_store: NotesStore | None):
    """Create the workflow-status corner notifier when notes are enabled.

    Args:
        notes_store: Active notes store shared with the interactive notes UI.

    Returns:
        A configured notifier, or ``None`` when the notes overlay is off.
    """
    if notes_store is None or not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
        self.log_entry("interceptor_builder.py__build_workflow_notifier", enabled=False)
        return None
    self.log_entry("interceptor_builder.py__build_workflow_notifier", enabled=True)
    return _facade().WorkflowNotifier(
        overlay=_facade().build_overlay_controller(logger=self.logger),
        logger=self.logger,
    )


def _impl_HotkeyInterceptorBuilder__build_github_activity_notifier(self, notes_store: NotesStore | None, sound_player: SoundPlayer):
    """Create the independent top-right GitHub activity presenter.

    Args:
        notes_store: Active notes store; its presence indicates that notes
            and project GitHub metrics are installed.
        sound_player: Shared asynchronous sound player for the short bling.

    Returns:
        A notifier with its own overlay process, or ``None`` when notes are
        disabled.
    """
    if notes_store is None or not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
        self.log_entry(
            "interceptor_builder.py__build_github_activity_notifier",
            enabled=False,
        )
        return None
    self.log_entry(
        "interceptor_builder.py__build_github_activity_notifier",
        enabled=True,
    )
    return _facade().GithubActivityNotifier(
        overlay=_facade().build_overlay_controller(logger=self.logger),
        sound_player=sound_player,
        logger=self.logger,
    )


def _impl_HotkeyInterceptorBuilder__build_github_activity_monitor(self, notes_store: NotesStore | None, notifier: GithubActivityNotifier | None):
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
    return _facade().GithubActivityMonitor(
        store=notes_store,
        notifier=notifier,
        logger=self.logger,
    )


def _impl_HotkeyInterceptorBuilder__build_reset_schedule_provider(self):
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
    provider = _facade().ResetScheduleProvider(logger=self.logger)
    if not provider.installed():
        self.log_entry("interceptor_builder.py__build_reset_schedule_provider", installed=False)
        return None
    self.log_entry("interceptor_builder.py__build_reset_schedule_provider", installed=True)
    return provider


def _impl_HotkeyInterceptorBuilder__build_focused_note_tracker(self, sequence_tracker: HotkeySequenceTracker):
    """Create the background focused-window to note-id provider."""
    tracker = _facade().FocusedNoteTracker(
        on_change=sequence_tracker.request_focused_note_refresh,
        logger=self.logger,
    )
    sequence_tracker.set_focused_note_id_provider(tracker.get_note_id)
    return tracker


def _impl_HotkeyInterceptorBuilder__build_agent_monitor_runner(self, *, sequence_tracker: HotkeySequenceTracker, notes_store: NotesStore, notes_in_progress_store: NotesStore, workflow_notifier: WorkflowNotifier | None=None):
    """Create the tmux-backed agent monitor and bind cached session ownership.

    Parameters: self - builder; sequence_tracker - Notes provider consumer;
        notes_store - todo/project store; notes_in_progress_store - source
        notes store; workflow_notifier - optional shutdown notifier.
    Returns: configured monitor, or None when notes are disabled.
    """
    print(f"self={object.__repr__(self)} sequence_tracker={sequence_tracker} notes_store={notes_store} notes_in_progress_store={notes_in_progress_store} workflow_notifier={workflow_notifier}")
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
        self.log_entry("interceptor_builder.py__build_agent_monitor_runner", enabled=False)
        print(None)
        return None
    self.log_entry("interceptor_builder.py__build_agent_monitor_runner", enabled=True)

    def _on_change() -> None:
        sequence_tracker.request_agent_monitor_refresh()

    def _read_handoff_notes():
        if notes_in_progress_store is None:
            return []
        return _facade().handoff_notes_from_stores(notes_store, notes_in_progress_store)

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
            repaired = _facade().repair_agent_task_conflicts(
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
    monitor = _facade().AgentMonitorRunner(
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


def _impl_HotkeyInterceptorBuilder__build_auto_shutdown_controller(self, workflow_notifier: WorkflowNotifier | None=None):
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
    config = _facade().AutoShutdownConfig.load()

    def _warn_shutdown_imminent(remaining_seconds: float) -> None:
        """Raise a corner toast that an armed shutdown is about to fire."""
        if workflow_notifier is None:
            return
        seconds = max(int(round(remaining_seconds)), 0)
        workflow_notifier.present_corner_toast(
            f"⏻ AUTO-SHUTDOWN IN {seconds}s\n"
            f"§+↓ then Alt+S to cancel — or run: "
            f"{' '.join(config.cancel_command)}",
            color=_facade()._css_color(_facade().SHUTDOWN_WARNING_RGB),
        )

    self.log_entry(
        "interceptor_builder.py__build_auto_shutdown_controller",
        arm_on_start=config.arm_on_start,
        idle_seconds=config.idle_seconds,
        warn_seconds=config.warn_seconds,
        command=list(config.command),
        cancel_command=list(config.cancel_command),
    )
    return _facade().AutoShutdownController(
        config,
        on_warning=_warn_shutdown_imminent,
        logger=self.logger,
    )


def _impl_HotkeyInterceptorBuilder__build_code_review_controller(self, *, overlay: OverlayController, notes_store: NotesStore | None, notes_in_progress_store: NotesStore | None, notes_done_store: NotesStore | None, workflow_notifier: WorkflowNotifier | None, notes_history_store: NotesStore | None=None, job_coordinator: JobCoordinator | None=None):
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
        not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY)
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
    completion = _facade().NotesCompletionService(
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

    def apply_reviewed_note(action: str, note_id: str, tmux_name: str) -> _facade().NoteEntry | None:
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

    controller = _facade().CodeReviewController(
        overlay=overlay,
        repository=_facade().GitReviewRepository(),
        state_store=_facade().ReviewStateStore(),
        commit_message_generator=_facade().OpenRouterCommitMessageGenerator(),
        cursor_launcher=lambda path, line: _facade().launch_cursor(path, line, logger=self.logger),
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

    controller.queued_review_hint = QueuedReviewHint(_facade().build_overlay_controller(logger=self.logger))
    controller.apply_reviewed_note = apply_reviewed_note
    print(controller)
    return controller


def _impl_HotkeyInterceptorBuilder__build_copy_notifier(self):
    """Create the clipboard-copy corner notifier when notes are enabled.

    Returns:
        A configured notifier, or ``None`` when the notes overlay is off.
    """
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
        self.log_entry("interceptor_builder.py__build_copy_notifier", enabled=False)
        return None
    self.log_entry("interceptor_builder.py__build_copy_notifier", enabled=True)
    return _facade().NotesCopyNotifier(
        overlay=_facade().build_overlay_controller(logger=self.logger),
        logger=self.logger,
    )


def _impl_HotkeyInterceptorBuilder__build_job_coordinator(self):
    """Create the background job coordinator and its taskbar indicator.

    Parameters: self - interceptor builder with notes feature flags.
    Returns: coordinator when Notes is enabled, otherwise None.
    """
    print(f"self={object.__repr__(self)}")
    if not self.feature_flags.is_enabled(_facade().NOTES_OVERLAY):
        self.log_entry(
            "interceptor_builder.py__build_job_coordinator", enabled=False
        )
        print(None)
        return None
    self.log_entry(
        "interceptor_builder.py__build_job_coordinator", enabled=True
    )
    queue = _facade().JobQueue()
    panel_overlay = _facade().build_overlay_controller(
        logger=self.logger, helper_module="src.notes.job_indicator_helper",
    )
    panel = _facade().JobPanel(panel_overlay, queue, logger=self.logger)
    _facade().atexit.register(panel.stop)
    coordinator = _facade().JobCoordinator(
        queue=queue, panel=panel, logger=self.logger
    )
    print(coordinator)
    return coordinator


def _impl_HotkeyInterceptorBuilder__build_command_usage_store(self):
    """Create the store tracking when each § sequence was last used.

    The backing JSON lives at the gitignored repo-root
    ``command_usage.json`` (runtime state, deliberately outside the
    committed config); ``PHRASE_AUTOMATION_COMMAND_USAGE_FILE`` overrides
    the path for tests and custom setups.

    Returns:
        A configured :class:`CommandUsageStore`.
    """
    project_root = _facade().Path(__file__).resolve().parent.parent
    path = _facade().Path(
        _facade().os.environ.get(
            "PHRASE_AUTOMATION_COMMAND_USAGE_FILE",
            project_root / "command_usage.json",
        )
    )
    self.log_entry("interceptor_builder.py__build_command_usage_store", path=path)
    return _facade().CommandUsageStore(path, logger=self.logger)


def _impl_HotkeyInterceptorBuilder__build_saved_command_store(self):
    """Create the gitignored runtime store for ``§scp``, ``§scg``, and ``§e``.

    ``PHRASE_AUTOMATION_SAVED_COMMANDS_FILE`` provides an isolated test or
    custom location; normal installations use ``saved_commands.json`` at the
    repository root, deliberately separate from notes and configuration.
    """
    project_root = _facade().Path(__file__).resolve().parent.parent
    path = _facade().Path(
        _facade().os.environ.get(
            "PHRASE_AUTOMATION_SAVED_COMMANDS_FILE",
            project_root / "saved_commands.json",
        )
    )
    self.log_entry("interceptor_builder.py__build_saved_command_store", path=path)
    return _facade().SavedCommandStore(path, logger=self.logger)


