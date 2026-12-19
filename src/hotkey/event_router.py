"""Route keyboard events through the hotkey sequence tracking pipeline.

This module provides EventRouter which encapsulates the event handling logic for
prefix-triggered sequences. It processes incoming events and returns decisions on
how to handle them (forward, flush, or execute binding).

Modules:
    - EventRouter: Routes events through the capture pipeline with early-return semantics.
"""

import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from typing import Callable
from evdev import InputEvent, ecodes
from ..base_component import BaseComponent
from ..command_usage_store import CommandUsageStore, format_relative_age
from ..code_review.controller import CodeReviewController
from ..saved_command_store import SavedCommandStore
from ..hotkey_binding import HotkeyBinding
from ..keyboard.translator import KeyTranslator
from ..notes.notes_store import NotesStore
from ..notes.sync_status import NotesSyncBadgeOverlay
from ..overlay.overlay_protocol import NullOverlayController, OverlayController
from ..overlay.history_code import CODE_ROW_START, render_history_lines
from ..overlay.notes_display import (
    HISTORY_FINISH_ROW_MARKER,
    HISTORY_USER_ROW_MARKER,
    PROMPT_HISTORY_COUNTER_ROW_MARKER,
    format_history_timestamp_suffix,
)
from .bind_directory_mode import BindDirectoryModeController
from . import notes_keymap
from .api_command_executor import ApiCommandExecutor
from .code_question import Question
from .command_mode import CommandModeController
from .focus_probe import (
    FocusProbe, xprop_active_kitty_window_center, xprop_active_kitty_window_geometry, xprop_active_kitty_window_title,
)
from .focused_transfer_launcher import (
    FocusedPromptCopyLauncher,
    FocusedPromptHistoryLauncher,
    FocusedTransferLauncher,
    StoppedCodexBatchTransferLauncher,
)
from .modifier_tracker import ModifierTracker
from .model_catalog import model_option_for
from .notes_help import render_terminal_help_page
from .notes_keymap import (
    BIND_DIRECTORY_KEYCODE,
    BRAIN_DUMP_GLOBAL_KEYCODE,
    FOCUSED_CODEX_INSTANCE_KEYCODE,
    FOCUSED_PROMPT_COPY_KEYCODE,
    FOCUSED_PROMPT_HISTORY_KEYCODE,
    FOCUSED_REVIEW_KEYCODE,
    PROMPT_HISTORY_ARROW_DIRECTIONS,
    PROMPT_HISTORY_MERGE_KEYCODE,
    SECTION_WINDOW_NOTE_ACTION_KEYCODES,
    FOCUSED_TRANSFER_KEYCODE,
    STOPPED_BATCH_TRANSFER_KEYCODE,
    HELP_KEYCODE,
    WINDOW_NOTE_ACTION_KEYCODES,
)
from .notes_mode_codex_instance import focused_codex_tmux_name
from .notes_mode import NotesModeController
from .saved_command_search_mode import SavedCommandSearchModeController
from .wheel_direction import WheelDirection, parse_wheel_direction

from .event_router_RouteContext import RouteContext
from .event_router_aligned import _impl_EventRouter__aligned_suggestion_lines, _impl_EventRouter__arm_focused_prompt_copy, _impl_EventRouter__build_focused_prompt_history, _impl_EventRouter__close_focused_prompt_history, _impl_EventRouter__complete_sequence, _impl_EventRouter__dismiss_review_result_for_section, _impl_EventRouter__displayed_suggestions, _impl_EventRouter__flush_captured, _impl_EventRouter__forward, _impl_EventRouter__handle_backspace_event, _impl_EventRouter__handle_captured_event, _impl_EventRouter__handle_ctrl_section_shortcut, _impl_EventRouter__handle_desktop_section_shortcut, _impl_EventRouter__handle_enter_event, _impl_EventRouter_attach_external_edit_wakeup, _impl_EventRouter_buffer, _impl_EventRouter_clear_failed_jobs, _impl_EventRouter_consume_submitted_command, _impl_EventRouter_drain_agent_monitor_refresh, _impl_EventRouter_drain_api_command, _impl_EventRouter_drain_external_edit_completion, _impl_EventRouter_finish_api_command_overlay
from .event_router_constants import _PROMPT_HISTORY_PAGE_ROWS, _PROMPT_HISTORY_WIDTH
from .event_router_fetch import _format_history_timestamp, _is_acc_worktree_list_binding, _is_pointer_button_event, fetch_acc_worktree_list
from .event_router_handle import _impl_EventRouter__handle_backspace, _impl_EventRouter__handle_enter, _impl_EventRouter__handle_focused_prompt_copy_confirmation, _impl_EventRouter__handle_focused_prompt_history, _impl_EventRouter__handle_section_help, _impl_EventRouter__handle_wheel_event, _impl_EventRouter__hide_focused_prompt_copy_popup, _impl_EventRouter__is_backspace_keycode, _impl_EventRouter__is_enter_keycode, _impl_EventRouter__is_section_keycode, _impl_EventRouter__is_section_trigger, _impl_EventRouter__jump_focused_prompt_history, _impl_EventRouter__matching_bindings, _impl_EventRouter__maybe_launch_focused_prompt_copy, _impl_EventRouter__maybe_open_notes_wheel, _impl_EventRouter__maybe_open_review, _impl_EventRouter__maybe_open_review_for_kitty_title, _impl_EventRouter__maybe_start_capture, _impl_EventRouter_in_bind_directory_mode, _impl_EventRouter_in_command_mode, _impl_EventRouter_in_notes_mode, _impl_EventRouter_in_review_mode, _impl_EventRouter_in_saved_command_search_mode, _impl_EventRouter_in_section_help_mode
from .event_router_maybe import _impl_EventRouter__maybe_handle_console_function_key, _impl_EventRouter__maybe_handle_queued_review_hint, _impl_EventRouter__maybe_launch_focused_prompt_history, _impl_EventRouter__maybe_launch_focused_transfer, _impl_EventRouter__maybe_launch_stopped_batch_transfer, _impl_EventRouter__maybe_navigate_suggestions, _impl_EventRouter__maybe_navigate_suggestions_wheel, _impl_EventRouter__maybe_open_bind_directory, _impl_EventRouter__maybe_open_codex_instance, _impl_EventRouter__maybe_open_global_brain_dump, _impl_EventRouter__maybe_open_notes, _impl_EventRouter__maybe_open_section_help, _impl_EventRouter__maybe_open_todo_quick_compose, _impl_EventRouter__maybe_run_window_note_action
from .event_router_open import _impl_EventRouter__open_compose_from_capture, _impl_EventRouter__queue_section_help_update, _impl_EventRouter__render_focused_prompt_history, _impl_EventRouter__render_overlay, _impl_EventRouter__render_section_help, _impl_EventRouter__reset, _impl_EventRouter__review_input_passthrough, _impl_EventRouter__route_review, _impl_EventRouter_open_acc_session_close, _impl_EventRouter_open_acc_session_review, _impl_EventRouter_open_queued_push_review, _impl_EventRouter_queue_github_activity_poll_complete, _impl_EventRouter_request_agent_monitor_refresh, _impl_EventRouter_request_focused_note_refresh, _impl_EventRouter_reset_after_input_loss, _impl_EventRouter_route
from .event_router_run import _impl_EventRouter__scroll_focused_prompt_history, _impl_EventRouter__section_help_row_budget, _impl_EventRouter__show_acc_worktrees, _impl_EventRouter__show_focused_prompt_history, _impl_EventRouter__sort_by_recency, _impl_EventRouter__start_capture, _impl_EventRouter__suggestion_age, _impl_EventRouter__suggestion_description, _impl_EventRouter__toggle_focused_prompt_history_merge, _impl_EventRouter_run_due_schedules, _impl_EventRouter_set_acc_completion_poller, _impl_EventRouter_set_acc_hover_target, _impl_EventRouter_set_agent_model_provider, _impl_EventRouter_set_agent_session_provider, _impl_EventRouter_set_agent_status_provider, _impl_EventRouter_set_agent_title_provider, _impl_EventRouter_set_api_command_executor, _impl_EventRouter_set_api_command_status, _impl_EventRouter_set_auto_shutdown_controller, _impl_EventRouter_set_focused_note_id_provider, _impl_EventRouter_set_github_activity_refresh, _impl_EventRouter_set_live_tmux_provider, _impl_EventRouter_set_reset_schedule_provider, _impl_EventRouter_set_review_session_provider, _impl_EventRouter_update_acc_completion_alerts, _impl_EventRouter_update_section_keycodes, _impl_EventRouter_wheel_capture_active



class EventRouter(BaseComponent):
    """Routes keyboard events through the hotkey sequence tracking pipeline.

Processes incoming events and returns decisions on how to handle them:
- Forward event immediately (no capture needed)
- Flush captured keycodes (replay to OS)
- Execute a matched binding (hotkey completed)

The router maintains internal state for active captures and delegates
character translation to the provided KeyTranslator."""
    # Maximum number of matching command suggestions rendered in the overlay
    # while a sequence is being typed. ``None`` shows *every* binding that
    # matches the typed prefix, so a long list (e.g. pressing ``§c``) is fully
    # visible instead of being capped with a hidden ``(+N more)`` tail. The
    # overlay grows to its natural height (vertical scroll is disabled), so the
    # complete set of matches always appears. Set this to an int to restore a
    # hard cap.
    MAX_SUGGESTIONS: int | None = None

    # Spaces inserted between the longest suggestion description and the
    # right-aligned last-used age column, so the ages never crowd the text
    # (roughly a few tab stops of breathing room on a monospace overlay).
    AGE_COLUMN_GAP = 8

    def __init__(
        self,
        section_keycodes: list[int],
        section_chars: list[str],
        bindings: list[HotkeyBinding],
        translator: KeyTranslator,
        overlay: OverlayController | None = None,
        show_sequence_overlay: bool = True,
        sound_player=None,
        notes_store: NotesStore | None = None,
        notes_in_progress_store: NotesStore | None = None,
        notes_blocked_store: NotesStore | None = None,
        notes_scheduled_store: NotesStore | None = None,
        notes_history_store: NotesStore | None = None,
        notes_done_store: NotesStore | None = None,
        daily_overlay: OverlayController | None = None,
        confirm_overlay: OverlayController | None = None,
        workflow_notifier=None,
        copy_notifier=None,
        clipboard_manager=None,
        job_coordinator=None,
        on_capture_started: Callable[[], None] | None = None,
        config_path: str | None = None,
        cwd_resolver: Callable[[], str] | None = None,
        bind_runner: Callable[..., int] | None = None,
        usage_store: CommandUsageStore | None = None,
        saved_command_store: SavedCommandStore | None = None,
        review_controller: CodeReviewController | None = None,
        kitty_title_provider: Callable[[], str | None] | None = None,
        codex_tmux_provider: Callable[[], str] | None = None,
        focused_transfer_launcher: Callable[[], None] | None = None,
        stopped_batch_transfer_launcher: Callable[[], None] | None = None,
        focused_prompt_copy_launcher=None,
        focused_prompt_history_launcher: Callable[[], None] | None = None,
        logger=None,
    ):
        """Initialize the router with configuration and dependencies.

        Parameters: self - instance receiving the operation;
        section_keycodes - Numeric evdev key codes representing the section hotkey.;
        section_chars - Character representations of the section hotkey.;
        bindings - List of configured hotkey bindings to match against.;
        translator - Utility for translating key codes to characters.;
        overlay - Controller for the on-screen sequence overlay. Defaults to a no-op controller so headless environments and tests are unaffected.;
        show_sequence_overlay - When False, suppress normal sequence suggestion popups while still allowing command and notes overlays to use the shared overlay controller.;
        sound_player - Optional SoundPlayer used to play a binding's sound the moment command mode opens (other bindings play sound at execution).;
        notes_store - Backing store for the § notes overlay. When omitted the notes feature is disabled (no §+arrow triggers fire).;
        notes_in_progress_store - Store of in-progress tasks for the browse overlay's upper list block; when omitted that block is empty.;
        notes_blocked_store - notes blocked store configuration;
        notes_scheduled_store - notes scheduled store configuration;
        notes_history_store - Capped store of used/deleted notes shown by the § notes Home view; when omitted that view shows nothing.;
        notes_done_store - Store of tasks marked done shown by the § notes D view; when omitted pasting falls back to the history store.;
        daily_overlay - Independent overlay controller (its own GTK helper) for the right-side daily-task box; when omitted the box is disabled and no daily-task panel is shown.;
        confirm_overlay - Independent overlay controller (its own GTK helper) for the centered delete-confirmation popup; when omitted the Shift+Delete confirmation is shown inline at the list bottom.;
        workflow_notifier - Optional workflow-status corner notifier for yellow in-progress and green done toasts.;
        copy_notifier - Optional corner notifier confirming a ``Ctrl+C`` clipboard copy of the selected note.;
        clipboard_manager - Optional clipboard helper used by ``Ctrl+C`` to copy the selected note's full text.;
        job_coordinator - Optional multi-job background progress coordinator for the bottom-right corner panel (export compress, system prompts).;
        on_capture_started - Non-blocking callback used to dismiss transient overlays before a new § command begins.;
        config_path - Resolved JSON config path for §+Page Up bind-directory saves; when omitted the bind overlay is disabled.;
        cwd_resolver - Callable returning the directory to bind; injected for tests and defaults to the focused terminal cwd.;
        bind_runner - Callable invoked on Enter to persist the binding.;
        usage_store - Optional store recording when each sequence was last executed; drives the recency ages and most-recently-used ordering in the suggestion overlay. When omitted the overlay keeps plain configuration order with no age annotations.;
        saved_command_store - Runtime store powering the project-aware ``§e`` command search. When omitted, the reserved search trigger is unavailable (useful for isolated tests).;
        review_controller - Worktree review UI opened by bare ``§+Right``.;
        kitty_title_provider - Callable returning the focused kitty OS window title (or ``None`` when a kitty window is not focused). Drives the ``F4`` title-scoped review entry; defaults to the xprop-backed :func:`xprop_active_kitty_window_title`.;
        codex_tmux_provider - Callable resolving the focused Kitty window to its attached ACC Codex tmux session. Drives ``F9`` and defaults to PID/window matching via tmux client environments.;
        focused_transfer_launcher - Non-blocking callback for ``F6``. It defaults to a daemon worker that resolves the focused Kitty title and asks ACC to open its shared transfer menu.;
        stopped_batch_transfer_launcher - Non-blocking callback for ``F7``. It defaults to ACC's STOPPED Codex batch destination picker.;
        focused_prompt_copy_launcher - Optional title-scoped worker used by the global prompt-copy confirmation flow.;
        focused_prompt_history_launcher - Optional non-blocking title-scoped worker for the global F8 prompt-history popup.;
        logger - Debug logger instance used for entry logs, shared with the modifier tracker and command-mode controller it owns.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} section_keycodes={section_keycodes} section_chars={section_chars} bindings={bindings} translator={translator} overlay={overlay} show_sequence_overlay={show_sequence_overlay} sound_player={sound_player} notes_store={notes_store} notes_in_progress_store={notes_in_progress_store} notes_blocked_store={notes_blocked_store} notes_scheduled_store={notes_scheduled_store} notes_history_store={notes_history_store} notes_done_store={notes_done_store} daily_overlay={daily_overlay} confirm_overlay={confirm_overlay} workflow_notifier={workflow_notifier} copy_notifier={copy_notifier} clipboard_manager={clipboard_manager} job_coordinator={job_coordinator} on_capture_started={on_capture_started} config_path={config_path} cwd_resolver={cwd_resolver} bind_runner={bind_runner} usage_store={usage_store} saved_command_store={saved_command_store} review_controller={review_controller} kitty_title_provider={kitty_title_provider} codex_tmux_provider={codex_tmux_provider} focused_transfer_launcher={focused_transfer_launcher} stopped_batch_transfer_launcher={stopped_batch_transfer_launcher} focused_prompt_copy_launcher={focused_prompt_copy_launcher} focused_prompt_history_launcher={focused_prompt_history_launcher} logger={logger}")
        self.section_keycodes = set(section_keycodes)
        self.section_chars = set(section_chars)
        self.bindings = bindings
        self.translator = translator
        self.overlay = overlay or NullOverlayController(logger=logger)
        self.show_sequence_overlay = show_sequence_overlay
        self.sound_player = sound_player
        self.usage_store = usage_store
        self._saved_command_search = (
            SavedCommandSearchModeController(
                store=saved_command_store,
                translator=self.translator,
                overlay=self.overlay,
                logger=logger,
            )
            if saved_command_store is not None
            else None
        )
        self.on_capture_started = on_capture_started
        self._context = RouteContext()
        self._section_help_active = False
        self._section_help_page = 0
        self._modifiers = ModifierTracker(logger=logger)
        self._api_command_executor = None
        self._command_mode = CommandModeController(
            translator=self.translator,
            overlay=self.overlay,
            sound_player=self.sound_player,
            logger=logger,
        )
        self._notes_store = notes_store
        self._review = review_controller
        self._kitty_title_provider = (
            kitty_title_provider or xprop_active_kitty_window_title
        )
        self._codex_tmux_provider = codex_tmux_provider or focused_codex_tmux_name
        self._confirm_overlay = confirm_overlay
        self._pending_focused_prompt_copy_title: str | None = None
        self._pending_prompt_copy_session_id = ""
        self._acc_hover_target: dict[str, str] = {}
        self._acc_hover_expiry = 0.0
        self._prompt_history_lock = threading.Lock()
        self._prompt_history_pending = False
        self._prompt_history_active = False
        self._prompt_history_title = "Prompt history"
        self._prompt_history_lines: list[str] = []
        self._prompt_history_message_starts: list[int] = []
        self._prompt_history_offset = 0
        self._focused_transfer_launcher = focused_transfer_launcher or (
            FocusedTransferLauncher(
                title_provider=self._kitty_title_provider,
                logger=getattr(logger, "_logger", logger) if logger is not None else None,
            ).launch
        )
        self._stopped_batch_transfer_launcher = stopped_batch_transfer_launcher or (
            StoppedCodexBatchTransferLauncher(
                logger=getattr(logger, "_logger", logger) if logger is not None else None,
            ).launch
        )
        self._focused_prompt_copy_launcher = focused_prompt_copy_launcher or (
            FocusedPromptCopyLauncher(
                title_provider=self._kitty_title_provider,
                title_ready=self._arm_focused_prompt_copy,
                logger=getattr(logger, "_logger", logger) if logger is not None else None,
            )
        )
        self._focused_prompt_history_launcher = focused_prompt_history_launcher or (
            FocusedPromptHistoryLauncher(
                title_provider=self._kitty_title_provider,
                center_provider=xprop_active_kitty_window_geometry,
                history_ready=self._show_focused_prompt_history,
                logger=getattr(logger, "_logger", logger) if logger is not None else None,
            ).launch
        )
        self._notes = (
            NotesModeController(
                store=notes_store,
                translator=self.translator,
                overlay=NotesSyncBadgeOverlay(self.overlay, logger=logger),
                in_progress_store=notes_in_progress_store,
                blocked_store=notes_blocked_store,
                scheduled_store=notes_scheduled_store,
                history_store=notes_history_store,
                done_store=notes_done_store,
                focus_probe=FocusProbe(logger=logger),
                daily_overlay=daily_overlay,
                confirm_overlay=confirm_overlay,
                workflow_notifier=workflow_notifier,
                clipboard_manager=clipboard_manager,
                copy_notifier=copy_notifier,
                job_coordinator=job_coordinator,
                review_controller=review_controller,
                logger=logger,
            )
            if notes_store is not None
            else None
        )
        self._bind_directory = (
            BindDirectoryModeController(
                config_path=config_path,
                translator=self.translator,
                overlay=self.overlay,
                cwd_resolver=cwd_resolver,
                bind_runner=bind_runner,
                logger=logger,
            )
            if config_path
            else None
        )
        super().__init__(logger)
        self.log_entry(
            "event_router.py_EventRouter.__init__",
            section_keycodes=sorted(self.section_keycodes),
            section_chars=sorted(self.section_chars),
            bindings_count=len(bindings),
            show_sequence_overlay=self.show_sequence_overlay,
        )
        print(None)

    def update_section_keycodes(self, section_keycodes: list[int]):
        return _impl_EventRouter_update_section_keycodes(self, section_keycodes)
    def reset_after_input_loss(self, *, reason: str):
        return _impl_EventRouter_reset_after_input_loss(self, reason=reason)
    def run_due_schedules(self):
        return _impl_EventRouter_run_due_schedules(self)
    def attach_external_edit_wakeup(self, wakeup: Callable[[], None] | None):
        return _impl_EventRouter_attach_external_edit_wakeup(self, wakeup)
    def set_acc_hover_target(self, target: dict[str, str]):
        return _impl_EventRouter_set_acc_hover_target(self, target)
    def open_acc_session_close(self, tmux_name: str):
        return _impl_EventRouter_open_acc_session_close(self, tmux_name)
    def open_queued_push_review(self):
        return _impl_EventRouter_open_queued_push_review(self)
    def clear_failed_jobs(self):
        return _impl_EventRouter_clear_failed_jobs(self)
    def open_acc_session_review(self, outline_id: str):
        return _impl_EventRouter_open_acc_session_review(self, outline_id)
    def drain_external_edit_completion(self):
        return _impl_EventRouter_drain_external_edit_completion(self)
    def set_github_activity_refresh(self, request: Callable[[], None] | None):
        return _impl_EventRouter_set_github_activity_refresh(self, request)
    def queue_github_activity_poll_complete(self, entries):
        return _impl_EventRouter_queue_github_activity_poll_complete(self, entries)
    def set_agent_status_provider(self, provider):
        return _impl_EventRouter_set_agent_status_provider(self, provider)
    def set_focused_note_id_provider(self, provider):
        return _impl_EventRouter_set_focused_note_id_provider(self, provider)
    def request_focused_note_refresh(self):
        return _impl_EventRouter_request_focused_note_refresh(self)
    def set_auto_shutdown_controller(self, controller):
        return _impl_EventRouter_set_auto_shutdown_controller(self, controller)
    def set_agent_title_provider(self, provider):
        return _impl_EventRouter_set_agent_title_provider(self, provider)
    def set_agent_model_provider(self, provider):
        return _impl_EventRouter_set_agent_model_provider(self, provider)
    def set_agent_session_provider(self, provider):
        return _impl_EventRouter_set_agent_session_provider(self, provider)
    def set_live_tmux_provider(self, provider):
        return _impl_EventRouter_set_live_tmux_provider(self, provider)
    def set_review_session_provider(self, provider):
        return _impl_EventRouter_set_review_session_provider(self, provider)
    def set_reset_schedule_provider(self, provider):
        return _impl_EventRouter_set_reset_schedule_provider(self, provider)
    def set_acc_completion_poller(self, poller):
        return _impl_EventRouter_set_acc_completion_poller(self, poller)
    def update_acc_completion_alerts(self, alerts):
        return _impl_EventRouter_update_acc_completion_alerts(self, alerts)
    def request_agent_monitor_refresh(self):
        return _impl_EventRouter_request_agent_monitor_refresh(self)
    def drain_agent_monitor_refresh(self):
        return _impl_EventRouter_drain_agent_monitor_refresh(self)
    def route(self, event: InputEvent):
        return _impl_EventRouter_route(self, event)
    def _route_review(self, event):
        return _impl_EventRouter__route_review(self, event)
    def _forward(self, event: InputEvent):
        return _impl_EventRouter__forward(self, event)
    def _handle_desktop_section_shortcut(self, event: InputEvent):
        return _impl_EventRouter__handle_desktop_section_shortcut(self, event)
    def _handle_ctrl_section_shortcut(self, event: InputEvent):
        return _impl_EventRouter__handle_ctrl_section_shortcut(self, event)
    def _handle_enter_event(self, event: InputEvent):
        return _impl_EventRouter__handle_enter_event(self, event)
    def _handle_backspace_event(self, event: InputEvent):
        return _impl_EventRouter__handle_backspace_event(self, event)
    def _maybe_start_capture(self, event: InputEvent):
        return _impl_EventRouter__maybe_start_capture(self, event)
    def _handle_captured_event(self, event: InputEvent):
        return _impl_EventRouter__handle_captured_event(self, event)
    def _review_input_passthrough(self):
        return _impl_EventRouter__review_input_passthrough(self)
    def _dismiss_review_result_for_section(self, event: InputEvent):
        return _impl_EventRouter__dismiss_review_result_for_section(self, event)
    def _handle_wheel_event(self, direction: WheelDirection):
        return _impl_EventRouter__handle_wheel_event(self, direction)
    def _maybe_open_notes_wheel(self, direction: WheelDirection):
        return _impl_EventRouter__maybe_open_notes_wheel(self, direction)
    def _maybe_open_review(self, keycode: int):
        return _impl_EventRouter__maybe_open_review(self, keycode)
    def _maybe_open_review_for_kitty_title(self, keycode: int, target: dict[str, str] | None=None):
        return _impl_EventRouter__maybe_open_review_for_kitty_title(self, keycode, target)
    def _handle_focused_prompt_copy_confirmation(self, event: InputEvent):
        return _impl_EventRouter__handle_focused_prompt_copy_confirmation(self, event)
    def _hide_focused_prompt_copy_popup(self):
        return _impl_EventRouter__hide_focused_prompt_copy_popup(self)
    def _arm_focused_prompt_copy(self, title: str, *, session_id: str=''):
        return _impl_EventRouter__arm_focused_prompt_copy(self, title, session_id=session_id)
    def _maybe_launch_focused_prompt_copy(self, keycode: int, target: dict[str, str] | None=None):
        return _impl_EventRouter__maybe_launch_focused_prompt_copy(self, keycode, target)
    def _maybe_launch_focused_transfer(self, keycode: int, target: dict[str, str] | None=None):
        return _impl_EventRouter__maybe_launch_focused_transfer(self, keycode, target)
    def _maybe_launch_stopped_batch_transfer(self, keycode: int):
        return _impl_EventRouter__maybe_launch_stopped_batch_transfer(self, keycode)
    def _maybe_launch_focused_prompt_history(self, keycode: int, target: dict[str, str] | None=None):
        return _impl_EventRouter__maybe_launch_focused_prompt_history(self, keycode, target)
    def _show_focused_prompt_history(self, title: str, prompts: list[str | dict[str, str]], error: str | None, center: tuple[int, int] | tuple[int, int, int, int] | None):
        return _impl_EventRouter__show_focused_prompt_history(self, title, prompts, error, center)
    def _build_focused_prompt_history(self, prompts: list[str | dict[str, str]], error: str | None):
        return _impl_EventRouter__build_focused_prompt_history(self, prompts, error)
    def _toggle_focused_prompt_history_merge(self):
        return _impl_EventRouter__toggle_focused_prompt_history_merge(self)
    def _render_focused_prompt_history(self):
        return _impl_EventRouter__render_focused_prompt_history(self)
    def _scroll_focused_prompt_history(self, delta: int):
        return _impl_EventRouter__scroll_focused_prompt_history(self, delta)
    def _jump_focused_prompt_history(self, direction: int):
        return _impl_EventRouter__jump_focused_prompt_history(self, direction)
    def _close_focused_prompt_history(self):
        return _impl_EventRouter__close_focused_prompt_history(self)
    def _handle_focused_prompt_history(self, event: InputEvent):
        return _impl_EventRouter__handle_focused_prompt_history(self, event)
    def _maybe_run_window_note_action(self, keycode: int, target: dict[str, str] | None=None):
        return _impl_EventRouter__maybe_run_window_note_action(self, keycode, target)
    def _maybe_open_codex_instance(self, keycode: int, target: dict[str, str] | None=None):
        return _impl_EventRouter__maybe_open_codex_instance(self, keycode, target)
    def _maybe_open_notes(self, keycode: int):
        return _impl_EventRouter__maybe_open_notes(self, keycode)
    def _queue_section_help_update(self):
        return _impl_EventRouter__queue_section_help_update(self)
    def _maybe_open_section_help(self, keycode: int):
        return _impl_EventRouter__maybe_open_section_help(self, keycode)
    def _handle_section_help(self, event: InputEvent):
        return _impl_EventRouter__handle_section_help(self, event)
    def _section_help_row_budget(self):
        return _impl_EventRouter__section_help_row_budget(self)
    def _render_section_help(self):
        return _impl_EventRouter__render_section_help(self)
    def _maybe_open_bind_directory(self, keycode: int, target: dict[str, str] | None=None):
        return _impl_EventRouter__maybe_open_bind_directory(self, keycode, target)
    def _maybe_navigate_suggestions(self, keycode: int):
        return _impl_EventRouter__maybe_navigate_suggestions(self, keycode)
    def _maybe_navigate_suggestions_wheel(self, direction: WheelDirection):
        return _impl_EventRouter__maybe_navigate_suggestions_wheel(self, direction)
    def _open_compose_from_capture(self):
        return _impl_EventRouter__open_compose_from_capture(self)
    def _maybe_open_todo_quick_compose(self):
        return _impl_EventRouter__maybe_open_todo_quick_compose(self)
    def _maybe_open_global_brain_dump(self, event: InputEvent):
        return _impl_EventRouter__maybe_open_global_brain_dump(self, event)
    def _maybe_handle_queued_review_hint(self, event: InputEvent):
        return _impl_EventRouter__maybe_handle_queued_review_hint(self, event)
    def _maybe_handle_console_function_key(self, event: InputEvent):
        return _impl_EventRouter__maybe_handle_console_function_key(self, event)
    def _displayed_suggestions(self):
        return _impl_EventRouter__displayed_suggestions(self)
    def _start_capture(self, keycode: int):
        return _impl_EventRouter__start_capture(self, keycode)
    def _render_overlay(self, matching_bindings: list[HotkeyBinding]):
        return _impl_EventRouter__render_overlay(self, matching_bindings)
    def _sort_by_recency(self, matching_bindings: list[HotkeyBinding]):
        return _impl_EventRouter__sort_by_recency(self, matching_bindings)
    def _aligned_suggestion_lines(self, bindings: list[HotkeyBinding]):
        return _impl_EventRouter__aligned_suggestion_lines(self, bindings)
    @staticmethod
    def _suggestion_description(binding: HotkeyBinding):
        return _impl_EventRouter__suggestion_description(binding)
    def _suggestion_age(self, binding: HotkeyBinding):
        return _impl_EventRouter__suggestion_age(self, binding)
    def _complete_sequence(self, binding: HotkeyBinding):
        return _impl_EventRouter__complete_sequence(self, binding)
    def _show_acc_worktrees(self):
        return _impl_EventRouter__show_acc_worktrees(self)
    @property
    def in_command_mode(self):
        return _impl_EventRouter_in_command_mode(self)
    @property
    def in_notes_mode(self):
        return _impl_EventRouter_in_notes_mode(self)
    @property
    def in_section_help_mode(self):
        return _impl_EventRouter_in_section_help_mode(self)
    @property
    def in_bind_directory_mode(self):
        return _impl_EventRouter_in_bind_directory_mode(self)
    @property
    def in_saved_command_search_mode(self):
        return _impl_EventRouter_in_saved_command_search_mode(self)
    @property
    def wheel_capture_active(self):
        return _impl_EventRouter_wheel_capture_active(self)
    @property
    def buffer(self):
        return _impl_EventRouter_buffer(self)
    def consume_submitted_command(self):
        return _impl_EventRouter_consume_submitted_command(self)
    def set_api_command_executor(self, executor: ApiCommandExecutor):
        return _impl_EventRouter_set_api_command_executor(self, executor)
    def drain_api_command(self, ui):
        return _impl_EventRouter_drain_api_command(self, ui)
    def set_api_command_status(self, status: str):
        return _impl_EventRouter_set_api_command_status(self, status)
    def finish_api_command_overlay(self):
        return _impl_EventRouter_finish_api_command_overlay(self)
    def _flush_captured(self):
        return _impl_EventRouter__flush_captured(self)
    def _matching_bindings(self):
        return _impl_EventRouter__matching_bindings(self)
    def _reset(self):
        return _impl_EventRouter__reset(self)
    def _handle_enter(self, event: InputEvent):
        return _impl_EventRouter__handle_enter(self, event)
    def _handle_backspace(self, event: InputEvent):
        return _impl_EventRouter__handle_backspace(self, event)
    def _is_enter_keycode(self, keycode: int):
        return _impl_EventRouter__is_enter_keycode(self, keycode)
    def _is_backspace_keycode(self, keycode: int):
        return _impl_EventRouter__is_backspace_keycode(self, keycode)
    @property
    def in_review_mode(self):
        return _impl_EventRouter_in_review_mode(self)
    def _is_section_trigger(self, event: InputEvent):
        return _impl_EventRouter__is_section_trigger(self, event)
    def _is_section_keycode(self, keycode: int):
        return _impl_EventRouter__is_section_keycode(self, keycode)
