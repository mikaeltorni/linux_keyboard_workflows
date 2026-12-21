"""Track prefix-triggered sequences after the section hotkey is pressed."""

from evdev import InputEvent, ecodes

from ..base_component import BaseComponent
from ..code_review.controller import CodeReviewController
from ..hotkey_binding import HotkeyBinding
from ..keyboard.translator import KeyTranslator
from .event_router import EventRouter


class HotkeySequenceTracker(BaseComponent):
    """
    Maintains state for sequences that start with the configured section key.

    Captured characters are matched against known bindings; unmatched sequences are
    replayed to the OS so keystrokes are not lost. Delegates event routing logic
    to :class:`EventRouter` while maintaining logging and state synchronization.
    """

    def __init__(
        self,
        section_keycodes: list[int],
        section_chars: list[str],
        bindings: list[HotkeyBinding],
        translator: KeyTranslator,
        overlay=None,
        show_sequence_overlay: bool = True,
        sound_player=None,
        notes_store=None,
        notes_in_progress_store=None,
        notes_blocked_store=None,
        notes_scheduled_store=None,
        notes_history_store=None,
        notes_done_store=None,
        daily_overlay=None,
        confirm_overlay=None,
        workflow_notifier=None,
        copy_notifier=None,
        clipboard_manager=None,
        job_coordinator=None,
        on_capture_started=None,
        config_path: str | None = None,
        cwd_resolver=None,
        bind_runner=None,
        usage_store=None,
        saved_command_store=None,
        review_controller: CodeReviewController | None = None,
        focused_transfer_launcher=None,
        stopped_batch_transfer_launcher=None,
        focused_prompt_copy_launcher=None,
        logger=None,
    ):
        """
        Initialize the tracker with the configured section key and bindings.

        Args:
            section_keycodes: Numeric evdev key codes representing the section hotkey.
            section_chars: Character representations of the section hotkey.
            bindings: List of configured hotkey bindings.
            translator: Utility for translating key codes to characters.
            overlay: Controller for the on-screen sequence overlay. Defaults to a
                no-op controller when omitted.
            show_sequence_overlay: When False, suppress normal sequence
                suggestion popups while preserving overlay-backed command and
                notes modes.
            sound_player: Optional SoundPlayer for command-overlay entry sounds.
            notes_store: Backing store for the § notes overlay, or None to
                disable the notes feature.
            notes_in_progress_store: Store of in-progress tasks for the browse
                overlay's upper list block, or None when notes are disabled.
            notes_blocked_store: Store of blocked tasks (cannot be started yet)
                for the browse overlay's Blocked tab, or None when disabled.
            notes_scheduled_store: Store of counting-down tasks for the browse
                overlay's Scheduled block, or None when disabled.
            notes_history_store: Capped store of used/deleted notes shown by the
                § notes Home view, or None to disable that view.
            notes_done_store: Store of tasks marked done shown by the § notes
                D view, or None to disable that view.
            daily_overlay: Independent overlay controller for the right-side
                daily-task box, or None to disable it.
            confirm_overlay: Independent overlay controller for centered
                delete and clipboard-import confirmation popups, or None to keep
                the inline prompts.
            workflow_notifier: Optional workflow-status corner notifier for
                yellow in-progress and green done toasts.
            copy_notifier: Optional corner notifier confirming a ``Ctrl+C``
                clipboard copy of the selected note.
            clipboard_manager: Optional clipboard helper used by ``Ctrl+C`` to
                copy the selected note's full text.
            job_coordinator: Optional multi-job background progress coordinator for
                the bottom-right corner panel.
            on_capture_started: Optional non-blocking callback that dismisses a
                transient overlay before the next § command begins.
            config_path: Resolved JSON config path for §+Page Up bind-directory
                saves; when omitted the bind overlay is disabled.
            cwd_resolver: Callable returning the directory to bind.
            bind_runner: Callable invoked on Enter to persist the binding.
            usage_store: Optional CommandUsageStore recording sequence
                executions for the overlay's recency ages and ordering.
            saved_command_store: Runtime store powering project-aware ``§e``
                saved-command search.
            review_controller: Worktree review UI opened with ``§+Right``.
            focused_transfer_launcher: Non-blocking callback used by ``F6``
                to open ACC's focused-session transfer menu.
            stopped_batch_transfer_launcher: Non-blocking callback used by
                ``F7`` to open ACC's STOPPED Codex batch destination picker.
            logger: Debug logger instance used for entry logs.
            focused_prompt_copy_launcher: Optional title-scoped worker used by
                the global prompt-copy confirmation flow.
        """
        self._router = EventRouter(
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
            config_path=config_path,
            cwd_resolver=cwd_resolver,
            bind_runner=bind_runner,
            usage_store=usage_store,
            saved_command_store=saved_command_store,
            review_controller=review_controller,
            focused_transfer_launcher=focused_transfer_launcher,
            stopped_batch_transfer_launcher=stopped_batch_transfer_launcher,
            focused_prompt_copy_launcher=focused_prompt_copy_launcher,
            logger=logger,
        )
        super().__init__(logger)
        self.log_entry(
            "hotkey_sequence_tracker.py_HotkeySequenceTracker.__init__",
            section_keycodes=section_keycodes,
            section_chars=section_chars,
            bindings_count=len(bindings),
            translator=translator,
            show_sequence_overlay=show_sequence_overlay,
        )

    @property
    def section_keycodes(self) -> list[int]:
        """Return the current section key codes."""
        return sorted(self._router.section_keycodes)

    @property
    def section_chars(self) -> list[str]:
        """Return the current section characters."""
        return sorted(self._router.section_chars) if hasattr(self._router, 'section_chars') else []

    @property
    def bindings(self) -> list[HotkeyBinding]:
        """Return the configured bindings."""
        return self._router.bindings

    @property
    def translator(self) -> KeyTranslator:
        """Return the key translator."""
        return self._router.translator

    @property
    def active(self) -> bool:
        """Return whether a sequence capture is currently active."""
        return self._router._context.active

    @property
    def wheel_capture_active(self) -> bool:
        """Return whether the current § interaction needs wheel navigation."""
        return self._router.wheel_capture_active

    def can_discard_browse_arrow_repeat(self, keycode: int) -> bool:
        """Identify repeats that only move the Notes browse selection.

        Parameters: self - sequence tracker; keycode - repeated vertical arrow.
        Returns: whether the repeat can be discarded without affecting another action.
        """
        notes = self._router._notes
        modifiers = self._router._modifiers
        return (
            notes is not None
            and notes.active
            and notes.mode == "view"
            and notes._sweep_code is None
            and not self._router.in_review_mode
            and not self._router._prompt_history_active
            and not modifiers.shift_down
            and not modifiers.ctrl_pressed
            and not modifiers.alt_pressed
            and not modifiers.meta_pressed
            and not modifiers.is_forwarded_down(keycode)
        )

    @property
    def buffer(self) -> str:
        """Return the current capture buffer."""
        return self._router.buffer

    @property
    def captured_keycodes(self) -> list[int]:
        """Return the currently captured key codes."""
        return list(self._router._context.captured_keycodes)

    def attach_external_edit_wakeup(self, wakeup) -> None:
        """Wire the notes controller to wake the hotkey thread after VS Code closes."""
        self._router.attach_external_edit_wakeup(wakeup)

    def set_acc_hover_target(self, target: dict[str, str]) -> None:
        """Pass the taskbar's current hover identity to the key router.

        Parameters: self - sequence tracker; target - hovered session or an empty mapping.
        Returns: None.
        """
        # This is called by the evdev loop for recurring hover messages.
        self._router.set_acc_hover_target(target)

    def open_acc_session_close(self, tmux_name: str) -> None:
        """Forward a taskbar close to the focused review router.

        Parameters: self - sequence tracker; tmux_name - exact registered terminal.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} tmux_name={tmux_name}")
        self._router.open_acc_session_close(tmux_name)
        print(None)

    _return_held = False

    def handle_review_return(self, event: InputEvent) -> bool:
        """Consume a return press and its repeats and release only after a handoff.
        Parameters: self - sequence tracker; event - return key event.
        Returns: whether the input loop should suppress this event.
        """
        print(f"{self=} {event=}")
        from .notes_keymap import REVIEW_RETURN_KEYCODE, ctrl_super

        modifiers = self._router._modifiers
        review = self._router._review
        handled = False
        if event.code == REVIEW_RETURN_KEYCODE:
            if event.value == 1:
                self._return_held = bool(
                    ctrl_super(modifiers.ctrl_pressed, modifiers.meta_pressed,
                               modifiers.shift_down, modifiers.alt_pressed)
                    and review is not None and review.return_to_review()
                )
            handled = self._return_held
            if event.value == 0:
                self._return_held = False
        print(handled)
        return handled

    def request_review_decline(self) -> None:
        """Forward a GTK decline request to the active review.
        Parameters: self - sequence tracker.
        Returns: None.
        """
        print(f"{self=}")
        if self._router._review is not None:
            self._router._review.request_decline()
        print(None)

    def open_review_editor(self) -> None:
        """Forward a GTK button click to the current review.
        Parameters: self - sequence tracker.
        Returns: None.
        """
        print(f"{self=}")
        if self._router._review is not None:
            self._router._review.open_editor()
        print(None)

    def open_queued_push_review(self) -> None:
        """Forward the taskbar batch gesture to the review owner.

        Parameters: self - keyboard input dispatcher.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._router.open_queued_push_review()
        print(None)

    def clear_failed_jobs(self) -> None:
        """Forward the taskbar failed-jobs cleanup gesture to the router.

        Parameters: self - keyboard input dispatcher.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._router.clear_failed_jobs()
        print(None)

    def open_acc_session_review(self, outline_id: str) -> None:
        """Route one ACC frame request to the review entrypoint.

        Parameters: self - input handler; outline_id - stable ACC frame identity.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} outline_id={outline_id}")
        self._router.open_acc_session_review(outline_id)
        print(None)

    def drain_external_edit_completion(self) -> None:
        """Apply a finished Ctrl+E edit on the hotkey thread."""
        self._router.drain_external_edit_completion()

    def set_github_activity_refresh(self, request) -> None:
        """Forward the activity screen's nonblocking scan request callback."""
        self._router.set_github_activity_refresh(request)

    def queue_github_activity_poll_complete(self, entries) -> None:
        """Forward a completed activity scan to the notes overlay."""
        self._router.queue_github_activity_poll_complete(entries)

    def set_agent_status_provider(self, provider) -> None:
        """Register live agent-run snapshots for in-progress browse rows."""
        self._router.set_agent_status_provider(provider)

    def set_focused_note_id_provider(self, provider) -> None:
        """Register the cached note id linked to the active Kitty window."""
        self._router.set_focused_note_id_provider(provider)

    def request_focused_note_refresh(self) -> None:
        """Queue a notes repaint after the focused-window mapping changes."""
        self._router.request_focused_note_refresh()

    def set_auto_shutdown_controller(self, controller) -> None:
        """Register the operator-armed idle-agent shutdown controller.

        Args:
            controller: The ``AutoShutdownController`` the active list toggles
                with Alt+S, or ``None`` to unwire it.
        """
        self._router.set_auto_shutdown_controller(controller)

    def set_agent_title_provider(self, provider) -> None:
        """Register cached generated Kitty titles for in-progress rows."""
        self._router.set_agent_title_provider(provider)

    def set_agent_model_provider(self, provider) -> None:
        """Register cached live Claude/Codex model ids for in-progress rows."""
        self._router.set_agent_model_provider(provider)

    def set_agent_session_provider(self, provider) -> None:
        """Register cached attachable ACC session ids for in-progress Enter."""
        self._router.set_agent_session_provider(provider)

    def set_live_tmux_provider(self, provider) -> None:
        """Register cached live ``acc-*`` tmux names for focus-vs-launch."""
        self._router.set_live_tmux_provider(provider)

    def set_reset_schedule_provider(self, provider) -> None:
        """Register the agentic-cli-status reset reader for R reset-scheduling."""
        self._router.set_reset_schedule_provider(provider)

    def set_review_session_provider(self, provider) -> None:
        """Register cached live worktree sessions with both consumers.

        The review controller uses the snapshot to list reviewable sessions;
        the notes controller uses the same records to resolve which checkout an
        In Progress row is running in for its behind-master badge.
        """
        if self._router._review is not None:
            self._router._review.set_session_provider(provider)
        self._router.set_review_session_provider(provider)

    def set_acc_completion_poller(self, poller):
        """Pass the ACC completion poller to the notes controller.

        Parameters: self - sequence tracker; poller - background completion poller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} poller={poller}")
        self._router.set_acc_completion_poller(poller)
        print(None)

    def update_acc_completion_alerts(self, alerts):
        """Forward a worker's current completion alerts to notes.

        Parameters: self - sequence tracker; alerts - pending alerts keyed by note id.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} alerts={alerts}")
        self._router.update_acc_completion_alerts(alerts)
        print(None)

    def request_agent_monitor_refresh(self) -> None:
        """Queue a browse overlay refresh after agent-status changes."""
        self._router.request_agent_monitor_refresh()

    def drain_agent_monitor_refresh(self) -> None:
        """Apply a queued agent-monitor browse refresh on the hotkey thread."""
        self._router.drain_agent_monitor_refresh()

    def set_api_command_executor(self, executor) -> None:
        """Forward the API-command executor to the router for its drain step."""
        self._router.set_api_command_executor(executor)

    def drain_api_command(self, ui) -> None:
        """Apply a finished API-command generation on the hotkey thread."""
        self._router.drain_api_command(ui)

    def set_api_command_status(self, status: str) -> None:
        """Update the in-overlay status line for an active api_command prompt."""
        self._router.set_api_command_status(status)

    def finish_api_command_overlay(self) -> None:
        """Close the api_command overlay after generation completes."""
        self._router.finish_api_command_overlay()

    def run_due_schedules(self) -> int:
        """Delegate persistent schedule expiry checks to the notes controller."""
        return self._router.run_due_schedules()

    def update_section_keycodes(self, section_keycodes: list[int]) -> None:
        """Replace the active section key codes after device-specific resolution.

        Args:
            section_keycodes: Numeric evdev key codes representing the section hotkey.
        """
        self.log_entry(
            "hotkey_sequence_tracker.py_update_section_keycodes",
            section_keycodes=section_keycodes,
        )
        self._router.update_section_keycodes(section_keycodes)

    def reset_after_input_loss(self, *, reason: str) -> None:
        """Drop active capture and held-key state after evdev topology loss.

        Args:
            reason: Diagnostic description of the device loss or replacement.
        """
        self._router.reset_after_input_loss(reason=reason)

    def handle_event(self, event: InputEvent):
        """Update state based on the incoming event, returning handling instructions.

        Args:
            event: evdev input event from the grabbed keyboard device.

        Returns:
            A SequenceDecision representing how to handle this event.
        """
        forward, binding, flush = self._router.route(event)

        # Log keystrokes during capture or at trigger press
        if (
            self.active
            or self._router.in_command_mode
            or self._router.in_notes_mode
            or self._router.in_bind_directory_mode
            or self._router.in_saved_command_search_mode
            or self._is_section_trigger(event)
        ):
            self._log_keystroke_event(event)

        return SequenceDecision(
            forward_event=forward,
            binding=binding,
            flush_keycodes=flush,
            command_text=self._router.consume_submitted_command(),
        )

    def _is_section_trigger(self, event: InputEvent) -> bool:
        """Return True when an event represents the section key or character.

        Args:
            event: The evdev input event to inspect.

        Returns:
            ``True`` when the event is a press of a section key code or a key
            producing a configured section character.
        """
        if event.value != 1:
            return False
        if self._router._is_section_keycode(event.code):
            return True
        char = self.translator.keycode_to_char(event.code)
        return bool(char and char in self._router.section_chars)

    def _log_keystroke_event(self, event: InputEvent) -> None:
        """Log keystroke events only during or at the start of capture.

        Args:
            event: The evdev input event to record via the keystroke log.
        """
        code_name = ecodes.KEY.get(getattr(event, "code", None), None)
        self.logger.log_keystroke(
            "hotkey_sequence_tracker.py_handle_event",
            event_type=getattr(event, "type", None),
            event_code=getattr(event, "code", None),
            event_code_name=code_name,
            event_value=getattr(event, "value", None),
            active=self.active,
            buffer=self.buffer,
            ctrl_pressed=self._router._modifiers.ctrl_pressed,
        )


from dataclasses import dataclass  # noqa: E402 - moved to top for RouteContext usage

@dataclass
class SequenceDecision:
    """Represents how the interceptor should handle a single input event."""

    forward_event: bool = False
    binding: HotkeyBinding | None = None
    flush_keycodes: list[int] | None = None
    # Free-form command typed into the colored command overlay (command_overlay
    # bindings only); None for every other kind of decision.
    command_text: str | None = None
