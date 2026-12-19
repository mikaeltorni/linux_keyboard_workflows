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


def _is_acc_worktree_list_binding(binding: HotkeyBinding) -> bool:
    """Return whether ``binding`` should open the ACC linked-worktree overlay."""
    if binding.action == "show_worktrees":
        return True
    command = (binding.command or "").strip()
    return binding.action == "launch_command" and "acc-session-worktrees" in command


def fetch_acc_worktree_list(
    *,
    runner: Callable[..., object] | None = None,
    title: str | None = None,
) -> str:
    """Return the ACC linked-worktree list for the focused window.

    Args:
        runner: Optional ``subprocess.run`` replacement used by tests.
        title: Focused Kitty title forwarded as ``--title``.

    Returns:
        Multi-line repo/worktree text, or a short error string.
    """
    run = runner or subprocess.run
    binary = Path.home() / ".local" / "bin" / "agent-command-center"
    command = str(binary) if binary.is_file() else shutil.which("agent-command-center")
    if not command:
        return "agent-command-center is not installed."
    env = os.environ.copy()
    local_bin = str(Path.home() / ".local" / "bin")
    env["PATH"] = f"{local_bin}:{env.get('PATH', '')}"
    argv = [command, "sessions", "worktrees"]
    if title:
        argv.extend(["--title", title])
    try:
        result = run(
            argv,
            capture_output=True,
            text=True,
            timeout=45,
            env=env,
        )
    except OSError as exc:
        return f"Could not list worktrees: {exc}"
    except subprocess.TimeoutExpired:
        return "Listing worktrees timed out."
    text = str(getattr(result, "stdout", "") or "").strip()
    if int(getattr(result, "returncode", 0) or 0) != 0:
        err = str(getattr(result, "stderr", "") or "").strip()
        return text or err or "Could not list worktrees."
    return text or "No linked worktrees."


# Keep the conversation wide and tall while leaving room for monitor edges and
# the popup's title/navigation rows. Long histories remain keyboard-scrollable.
_PROMPT_HISTORY_WIDTH = 120
# Reserve two rows for the above/below counters within the existing viewport.
_PROMPT_HISTORY_PAGE_ROWS = 28


def _format_history_timestamp(
    stamp: str, now: datetime, local_tz: tzinfo | None = None,
    *, include_relative_age: bool = True,
) -> str:
    """Show a local clock and optional age today, or a local date for older days.

    ``local_tz`` defaults to the system zone; callers may pass a fixed zone for
    deterministic tests. ``include_relative_age`` is false for agent replies
    whose preceding finish row already shows the age. Source timestamps without
    a zone are treated as UTC.
    """
    try:
        instant = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    local_at = instant.astimezone(local_tz)
    local_now = now.astimezone(local_tz)
    clock = local_at.strftime("%H:%M")
    if local_at.date() == local_now.date():
        if not include_relative_age:
            return clock
        elapsed = max(0, int((now - instant).total_seconds()))
        if elapsed < 3600:
            count = elapsed // 60
            unit = "minute"
        else:
            count = elapsed // 3600
            unit = "hour"
        plural = "" if count == 1 else "s"
        return f"{clock} · {count} {unit}{plural} ago"
    date = f"{local_at.day} {local_at:%b}"
    if local_at.year != local_now.year:
        date += f" {local_at.year}"
    return f"{date} {clock}"


@dataclass
class RouteContext:
    """Holds mutable sequence-capture state for the event routing pipeline."""

    active: bool = False
    buffer: str = ""
    captured_keycodes: list[int] = field(default_factory=list)
    # Highlighted suggestion index in the live list. Defaults to ``0`` (the top
    # hit) as soon as a prefix character is typed so the selector is visible
    # without an arrow press; ``None`` only before the first character. Reset to
    # ``0`` whenever the buffer changes.
    selection: int | None = None
    question: Question = field(default_factory=Question)


def _is_pointer_button_event(event: InputEvent) -> bool:
    """Return True for a mouse/trackpad button event.

    Button codes live in the ``BTN_*`` range (``EV_KEY`` type, codes 256-319),
    which is disjoint from the ``KEY_*`` range the hotkey pipeline owns. They are
    forwarded verbatim so clicks reach the desktop even while a § overlay (notes,
    command capture, or bind-directory) owns the keyboard — the program is
    keyboard-first, but the mouse must keep working while the interface is open.

    Args:
        event: The incoming evdev input event.

    Returns:
        True when ``event`` is a physical button press/release/autorepeat.
    """
    return event.type == ecodes.EV_KEY and ecodes.BTN_MISC <= event.code <= ecodes.BTN_TASK


class EventRouter(BaseComponent):
    """Routes keyboard events through the hotkey sequence tracking pipeline.

    Processes incoming events and returns decisions on how to handle them:
    - Forward event immediately (no capture needed)
    - Flush captured keycodes (replay to OS)
    - Execute a matched binding (hotkey completed)

    The router maintains internal state for active captures and delegates
    character translation to the provided KeyTranslator.
    """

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

    def update_section_keycodes(self, section_keycodes: list[int]) -> None:
        """Replace the active section key codes after device-specific resolution.

        Args:
            section_keycodes: Numeric evdev key codes representing the section hotkey.
        """
        self.log_entry(
            "event_router.py_update_section_keycodes",
            section_keycodes=section_keycodes,
        )
        self.section_keycodes = set(section_keycodes)

    def reset_after_input_loss(self, *, reason: str) -> None:
        """Cancel capture state whose release events were lost with a device.

        Parameters: self - router, reason - cause of the device reset.
        Returns: None.

        Keep stdout silent on the input thread to avoid blocking device forwarding.
        """
        self.logger.info(
            "event_router.py_input_state_reset",
            reason=reason,
            capture_active=self._context.active,
            command_mode=self._command_mode.active,
            notes_mode=self._notes is not None and self._notes.active,
            bind_directory_mode=(
                self._bind_directory is not None and self._bind_directory.active
            ),
        )
        self._close_focused_prompt_history()
        self._reset()
        self._context.question.reset()
        self._modifiers.reset_after_input_loss()
        self._acc_hover_expiry = 0.0

    def run_due_schedules(self) -> int:
        """Run expired note schedules outside the keyboard event loop."""
        if self._notes is None:
            return 0
        return self._notes.run_due_schedules()

    def attach_external_edit_wakeup(self, wakeup: Callable[[], None] | None) -> None:
        """Wire the notes controller to wake the hotkey thread after VS Code closes."""
        if self._notes is not None:
            self._notes.set_external_edit_wakeup(wakeup)

    def set_acc_hover_target(self, target: dict[str, str]) -> None:
        """Remember the latest live taskbar target for console shortcut routing.

        Parameters: self - key router; target - exact hovered session or an empty mapping.
        Returns: None.
        """
        # This is called by the evdev loop for recurring hover messages.
        self._acc_hover_target = target
        self._acc_hover_expiry = time.monotonic() + 1.5

    def open_acc_session_close(self, tmux_name: str) -> None:
        """Open the F4 close flow for the explicitly selected taskbar terminal.

        Parameters: self - key router; tmux_name - exact registered terminal.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} tmux_name={tmux_name}")
        if self._review is not None and not self._context.active and not self._review.active:
            self._review.open_for_title(tmux_name, tmux_name=tmux_name)
        print(None)

    def open_queued_push_review(self) -> None:
        """Forward the taskbar batch gesture to the review owner.

        Parameters: self - keyboard input dispatcher.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self._notes is not None and not self._context.active:
            self._notes.open_queued_push_review()
        print(None)

    def clear_failed_jobs(self) -> None:
        """Forward the taskbar failed-jobs cleanup request to Notes push management.

        Parameters: self - keyboard input dispatcher.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self._notes is not None:
            self._notes.clear_failed_jobs()
        print(None)

    def open_acc_session_review(self, outline_id: str) -> None:
        """Route one ACC frame request to the review entrypoint.

        Parameters: self - input handler; outline_id - stable ACC frame identity.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} outline_id={outline_id}")
        if self._notes is not None and not self._context.active:
            self._notes.open_acc_session_review(outline_id)
        print(None)

    def drain_external_edit_completion(self) -> None:
        """Apply finished Notes workers on the hotkey thread.

        The compatibility method name predates project-prompt generation. VS
        Code edit completion, project-prompt progress, goal-refinement progress
        and task-split results all share the same interceptor wakeup pipe so no
        worker touches the GTK overlay directly.

        Goal refinement must drain here and not only from ``handle``: its
        worker spends minutes in git reads and two OpenRouter calls, and
        without a wakeup-driven drain the overlay keeps repainting only on key
        events, so the bar freezes on whatever percent the last keystroke
        painted (the F8 "stuck at 9% / Reading existing prompt…" hang) even
        though the pipeline already finished.
        """
        if self._notes is not None:
            self._notes.drain_external_edit_completion()
            self._notes.drain_focused_note_refresh()
            self._notes.drain_project_prompt_progress()
            self._notes.drain_goal_refinement_progress()
            self._notes.drain_task_split_progress()
            self._notes.drain_brain_dump_progress()
            self._notes.drain_date_phrase_result()
            self._notes.drain_github_activity_poll_complete()

    def set_github_activity_refresh(self, request: Callable[[], None] | None) -> None:
        """Let the activity screen request a scan without blocking input."""
        if self._notes is not None:
            self._notes.set_github_activity_refresh(request)

    def queue_github_activity_poll_complete(self, entries) -> None:
        """Queue a completed scan for repaint on the input loop."""
        if self._notes is not None:
            self._notes.queue_github_activity_poll_complete(entries)

    def set_agent_status_provider(self, provider) -> None:
        """Register the monitor snapshot provider on the notes controller."""
        if self._notes is not None:
            self._notes.set_agent_status_provider(provider)

    def set_focused_note_id_provider(self, provider) -> None:
        """Register the cached note id associated with the focused window."""
        if self._notes is not None:
            self._notes.set_focused_note_id_provider(provider)

    def request_focused_note_refresh(self) -> None:
        """Queue a notes repaint after the active-window mapping changes."""
        if self._notes is not None:
            self._notes.request_focused_note_refresh()

    def set_auto_shutdown_controller(self, controller) -> None:
        """Register the idle-agent shutdown controller on the notes controller.

        Args:
            controller: The ``AutoShutdownController`` backing the Alt+S toggle
                and the pinned countdown banner, or ``None`` to unwire it.
        """
        if self._notes is not None:
            self._notes.set_auto_shutdown_controller(controller)

    def set_agent_title_provider(self, provider) -> None:
        """Register cached generated Kitty titles on the notes controller."""
        if self._notes is not None:
            self._notes.set_agent_title_provider(provider)

    def set_agent_model_provider(self, provider) -> None:
        """Register cached live Claude/Codex model ids on the notes controller."""
        if self._notes is not None:
            self._notes.set_agent_model_provider(provider)

    def set_agent_session_provider(self, provider) -> None:
        """Register cached attachable ACC session ids on the notes controller."""
        if self._notes is not None:
            self._notes.set_agent_session_provider(provider)

    def set_live_tmux_provider(self, provider) -> None:
        """Register cached live ``acc-*`` tmux names on the notes controller."""
        if self._notes is not None:
            self._notes.set_live_tmux_provider(provider)

    def set_review_session_provider(self, provider) -> None:
        """Register cached live worktree sessions on the notes controller."""
        if self._notes is not None:
            self._notes.set_review_session_provider(provider)

    def set_reset_schedule_provider(self, provider) -> None:
        """Register the agentic-cli-status reset reader on the notes controller."""
        if self._notes is not None:
            self._notes.set_reset_schedule_provider(provider)

    def set_acc_completion_poller(self, poller):
        """Connect the completion poller to the notes controller.

        Parameters: self - event router; poller - background completion poller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} poller={poller}")
        if self._notes is not None:
            self._notes.set_acc_completion_poller(poller)
        print(None)

    def update_acc_completion_alerts(self, alerts):
        """Pass pending completion alerts to the notes controller.

        Parameters: self - event router; alerts - pending alerts keyed by note id.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} alerts={alerts}")
        if self._notes is not None:
            self._notes.update_acc_completion_alerts(alerts)
        print(None)

    def request_agent_monitor_refresh(self) -> None:
        """Queue a browse refresh after background agent-status changes."""
        if self._notes is not None:
            self._notes.request_agent_monitor_refresh()

    def drain_agent_monitor_refresh(self) -> None:
        """Apply a queued agent-monitor browse refresh on the hotkey thread."""
        if self._notes is not None:
            self._notes.drain_agent_monitor_refresh()

    def route(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Route an incoming event through the capture pipeline.

        Parameters: self - router, event - input from a grabbed device.
        Returns: forward flag, optional binding and optional keys to flush.

        Keep stdout silent on the input thread to avoid blocking device forwarding.
        """
        self.drain_external_edit_completion()
        self.drain_agent_monitor_refresh()
        self.log_verbose(
            "event_router.py_route",
            event=event,
            active=self._context.active,
            command_mode=self._command_mode.active,
        )
        wheel_direction = parse_wheel_direction(event)
        if wheel_direction is not None:
            if self._prompt_history_active:
                self._scroll_focused_prompt_history(3 if wheel_direction == "down" else -3)
                return False, None, None
            wheel_decision = self._handle_wheel_event(wheel_direction)
            if wheel_decision is not None:
                return wheel_decision
            return True, None, None

        # Pointer button presses/releases (mouse clicks, trackpad taps) are
        # forwarded unchanged. They arrive as EV_KEY events but in the disjoint
        # BTN_* code range, so the hotkey pipeline never treats them as keys.
        # Forwarding them here — before any mode/overlay handler can swallow them
        # — keeps the mouse fully working while any § interface is open, which is
        # the whole point of the program being keyboard-first yet mouse-friendly.
        if _is_pointer_button_event(event):
            self._modifiers.note_forwarded(event)
            return True, None, None

        # Non-key events are always forwarded
        if event.type != ecodes.EV_KEY:
            return True, None, None

        self._modifiers.observe(event)
        question = self._context.question
        if question.editing and self._modifiers.is_forwarded_down(event.code):
            return self._forward(event)
        if question.consume(event, self._modifiers, self.translator):
            return False, None, None

        if (
            event.value == 1
            and event.code in (ecodes.KEY_ESC, notes_keymap.QUEUED_REVIEW_OPEN_KEYCODE)
            and getattr(getattr(self._review, "queued_review_hint", None), "timer", None) is not None
            and self._maybe_handle_queued_review_hint(event)
        ):
            return False, None, None

        desktop_section = self._handle_desktop_section_shortcut(event)
        if desktop_section is not None:
            return desktop_section

        if self._prompt_history_active:
            return self._handle_focused_prompt_history(event)
        if self._prompt_history_pending:
            if event.code == ecodes.KEY_ESC and event.value == 1:
                self._close_focused_prompt_history()
                return False, None, None
            if event.value == 1:
                # Typing again cancels an in-flight query instead of showing a
                # delayed popup over the user's next action.
                self._close_focused_prompt_history()
                return self._forward(event)
            if self._modifiers.is_forwarded_down(event.code):
                return self._forward(event)
            return False, None, None

        prompt_copy_confirmation = self._handle_focused_prompt_copy_confirmation(event)
        if prompt_copy_confirmation is not None:
            return prompt_copy_confirmation

        if self._review is not None and getattr(self._review, "preparing_open", False) is True:
            if event.value == 1 and self._is_section_trigger(event):
                self._review.close()
            elif event.value == 1 and event.code == ecodes.KEY_ESC:
                return self._review.close()
            elif event.value == 1 or self._modifiers.is_forwarded_down(event.code):
                return self._forward(event)
            else:
                return False, None, None

        # A completed F4 result is visual-only: forward every key, including
        # modifier chords, while its independent auto-close timer is running.
        # The § trigger is the one exception — it dismisses the background card
        # and continues into normal capture so the notes menu stays reachable.
        if self._review_input_passthrough():
            if not self._dismiss_review_result_for_section(event):
                return self._forward(event)

        # Early-return handlers
        ctrl_decision = self._handle_ctrl_section_shortcut(event)
        if ctrl_decision is not None:
            return ctrl_decision

        # Worktree review owns arrows while open. Releases already seen by the
        # desktop are still forwarded so no modifier can become stuck.
        if self._review is not None and self._review.active:
            return self._route_review(event)

        # Notes mode (browse/compose) likewise owns every key while open: it has
        # its own arrow/Enter/Backspace semantics, so it runs before the generic
        # early-return handlers.
        if self._notes is not None and self._notes.active:
            return self._notes.handle(
                event,
                shift_down=self._modifiers.shift_down,
                ctrl_down=self._modifiers.ctrl_pressed,
                alt_down=self._modifiers.alt_pressed,
                meta_down=self._modifiers.meta_pressed,
                left_alt_down=self._modifiers.left_alt_pressed,
                left_ctrl_down=self._modifiers.left_ctrl_pressed,
                right_ctrl_down=self._modifiers.right_ctrl_pressed,
                caps_lock=self._modifiers.caps_lock,
                forwarded_down=self._modifiers.forwarded_down,
                forward=self._forward,
            )

        # §+F1 is a desktop entry point, not a notes-mode entry point. Keep its
        # small terminal-only sheet independent so discovering terminal/session
        # controls never opens the notes list or touches its menu state.
        if self._section_help_active:
            return self._handle_section_help(event)

        if self._bind_directory is not None and self._bind_directory.active:
            return self._bind_directory.handle(
                event,
                shift_down=self._modifiers.shift_down,
                ctrl_down=self._modifiers.ctrl_pressed,
                caps_lock=self._modifiers.caps_lock,
                forwarded_down=self._modifiers.forwarded_down,
                forward=self._forward,
            )

        if self._saved_command_search is not None and self._saved_command_search.active:
            return self._saved_command_search.handle(
                event,
                shift_down=self._modifiers.shift_down,
                ctrl_down=self._modifiers.ctrl_pressed,
                caps_lock=self._modifiers.caps_lock,
                forwarded_down=self._modifiers.forwarded_down,
                forward=self._forward,
            )

        # Command mode swallows everything (it has its own Enter/Backspace
        # semantics), so it must run before the generic early-return handlers.
        if self._command_mode.active:
            return self._command_mode.handle(
                event,
                shift_down=self._modifiers.shift_down,
                ctrl_down=self._modifiers.ctrl_pressed,
                caps_lock=self._modifiers.caps_lock,
                forwarded_down=self._modifiers.forwarded_down,
                forward=self._forward,
            )

        # Alt+Shift+Left is the one global brain-dump chord: it works straight
        # from the desktop with no § prefix and no overlay open. It runs after
        # every mode that owns the whole keyboard (above) so those keep
        # priority, but before the § capture handlers so it also rescues an
        # in-progress sequence.
        global_brain_dump = self._maybe_open_global_brain_dump(event)
        if global_brain_dump is not None:
            return global_brain_dump

        # Bare console function keys (F1, F4–F12) act directly on the focused
        # terminal with no § prefix and no modifier. They run after every mode
        # that owns the whole keyboard (notes, review, …) so those keep
        # priority, and only while no § capture is active.
        console_key_decision = self._maybe_handle_console_function_key(event)
        if console_key_decision is not None:
            return console_key_decision

        enter_decision = self._handle_enter_event(event)
        if enter_decision is not None:
            return enter_decision

        backspace_decision = self._handle_backspace_event(event)
        if backspace_decision is not None:
            return backspace_decision

        # Start capture on section trigger press
        start_decision = self._maybe_start_capture(event)
        if start_decision is not None:
            return start_decision

        # If not active, forward the event
        if not self._context.active:
            return self._forward(event)

        # Process captured events
        return self._handle_captured_event(event)

    def _route_review(self, event):
        """Keep review navigation and the shared question shortcut together.
        Parameters: self - router, event - observed review key.
        Returns: routing decision.

        Silent on the input thread.
        """
        if event.code == notes_keymap.CODE_QUESTION_KEYCODE:
            decision = self._maybe_handle_console_function_key(event)
            if decision is not None:
                return decision
        if event.value == 0:
            if self._modifiers.is_forwarded_down(event.code):
                return self._forward(event)
            return False, None, None
        if event.value == 2 and event.code not in {
            ecodes.KEY_UP,
            ecodes.KEY_DOWN,
            ecodes.KEY_PAGEUP,
            ecodes.KEY_PAGEDOWN,
        }:
            return False, None, None
        return self._review.handle_key(
            event.code,
            shift_down=bool(self._modifiers.shift_down),
            ctrl_down=self._modifiers.ctrl_pressed,
            alt_down=self._modifiers.alt_pressed,
        )

    def _forward(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Forward an event and track its press/release so releases never get stuck.

        A keycode whose press is forwarded to the OS is recorded as held; its
        release clears the record. This lets :meth:`_handle_captured_event`
        recognise releases of keys (e.g. a held AltGr) that were pressed before
        capture began and must be forwarded even while a sequence is active.

        Args:
            event: The evdev key event being forwarded to the OS.

        Returns:
            A decision tuple instructing the caller to forward the event.
        """
        self.log_verbose("event_router.py__forward", event=event)
        self._modifiers.note_forwarded(event)
        return True, None, None

    def _handle_desktop_section_shortcut(
        self, event: InputEvent
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Pass Super- or left-Alt-modified section triggers to the desktop.

        Args:
            event: Incoming key event after modifier state has been observed.

        A forwarded section key remains forwarded until its release, even if
        the desktop modifier is released first. Both configured keycodes and
        layout-translated section characters use the normal capture predicate.
        Other Super and Alt chords, including Notes model slots, retain routing.
        """
        if not (self._modifiers.meta_pressed
                or ecodes.KEY_LEFTALT in self._modifiers.alt_down
                or self._modifiers.is_forwarded_down(event.code)):
            return None
        if not self._is_section_trigger(event):
            return None
        if event.value == 1:
            self.log_entry("event_router.py_desktop_section_passthrough", keycode=event.code)
        return self._forward(event)

    def _handle_ctrl_section_shortcut(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Handle Ctrl+section combinations that should cancel or suppress capture.

        Args:
            event: The evdev key event to inspect.

        Returns:
            ``None`` to continue the pipeline, or a decision tuple that cancels
            any active capture when Ctrl+section is pressed.
        """
        if event.value != 1 or not self._is_section_keycode(event.code):
            return None
        # Ctrl+section always cancels: it suppresses a capture-in-progress and is
        # a no-op suppression otherwise, so only the Ctrl state needs checking.
        if self._modifiers.ctrl_pressed:
            self.log_entry("event_router.py__handle_ctrl_section_shortcut", event=event)
            self._reset()
            return False, None, None
        return None

    def _handle_enter_event(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Handle Enter key events with early return semantics.

        Args:
            event: The evdev key event to inspect.

        Returns:
            A decision tuple when the event is an Enter key, else ``None``.
        """
        if self._is_enter_keycode(event.code):
            return self._handle_enter(event)
        return None

    def _handle_backspace_event(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Forward Backspace immediately and cancel any active hotkey capture.

        Backspace is handled here, before the captured-event dispatcher, so a
        plain deletion is never swallowed. Archiving the focused console's
        task moved off §+Backspace to the bare F11 function key (see
        :meth:`_maybe_handle_console_function_key`).

        Args:
            event: The evdev key event to inspect.

        Returns:
            A decision tuple when the event is Backspace, else ``None``.
        """
        if self._is_backspace_keycode(event.code):
            return self._handle_backspace(event)
        return None

    def _maybe_start_capture(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Start capture when a section trigger is pressed and capture is inactive.

        Args:
            event: The evdev key event to inspect.

        Returns:
            A decision tuple when capture starts, else ``None``.
        """
        if self._context.active or event.value != 1:
            return None
        if self._is_section_trigger(event):
            return self._start_capture(event.code)
        return None

    def _handle_captured_event(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Process captured events while a sequence is active.

        Args:
            event: The evdev key event to fold into the active capture buffer.

        Returns:
            A decision tuple: complete a binding, flush captured codes when no
            binding matches, or swallow the event while waiting for more input.
        """
        self.log_verbose("event_router.py__handle_captured_event", event=event)
        if event.value != 1:
            # Always release keys that were already pressed into the OS (e.g. a
            # modifier held across the section-trigger press); otherwise their
            # release is swallowed and the modifier stays stuck down.
            if self._modifiers.is_forwarded_down(event.code):
                return self._forward(event)
            # Also forward releases of held Ctrl/Shift modifiers that were observed
            # but not explicitly forwarded before capture started, so they don't stay
            # stuck down and cause unintended modifier behavior in subsequent keys.
            if event.code == ecodes.KEY_LEFTCTRL or event.code == ecodes.KEY_RIGHTCTRL:
                self._modifiers.ctrl_down.discard(event.code)
                self._modifiers.ctrl_pressed = bool(self._modifiers.ctrl_down)
                if event.code == ecodes.KEY_LEFTCTRL:
                    self._modifiers.left_ctrl_pressed = (
                        ecodes.KEY_LEFTCTRL in self._modifiers.ctrl_down
                    )
                return self._forward(event)
            if event.code == ecodes.KEY_LEFTSHIFT or event.code == ecodes.KEY_RIGHTSHIFT:
                self._modifiers.shift_down.discard(event.code)
                return self._forward(event)
            return False, None, None

        # Modifier presses during capture are swallowed so chords such as
        # Ctrl+Left (quick-add in progress) can follow § without flushing first.
        if event.value == 1 and event.code in (
            ecodes.KEY_LEFTCTRL,
            ecodes.KEY_RIGHTCTRL,
            ecodes.KEY_LEFTSHIFT,
            ecodes.KEY_RIGHTSHIFT,
            ecodes.KEY_LEFTALT,
            ecodes.KEY_RIGHTALT,
        ):
            return False, None, None

        # Esc cancels an in-progress capture silently. Without this the Esc
        # press has no character, falls through to the flush path below, and
        # the flush replays the captured § trigger — typing a literal § (plus
        # a synthetic Esc) into the focused app on every cancel.
        if event.value == 1 and event.code == ecodes.KEY_ESC:
            self.log_entry("event_router.py__captured_esc_cancel", event=event)
            self._reset()
            return False, None, None

        # Pressing the section trigger again mid-capture restarts the capture
        # with an empty buffer instead of being folded into it as a '§'
        # character. Previously the '§' matched no binding prefix, so a double
        # tap flushed [§, §] and typed two literal § characters into the app.
        if event.value == 1 and self._is_section_keycode(event.code):
            self.log_entry("event_router.py__captured_section_restart", event=event)
            self._reset()
            return self._start_capture(event.code)

        # Ctrl+Left opens the amber quick-add compose editor at any point after
        # § (empty buffer or mid-sequence). Plain Left still opens the blue
        # compose editor via the notes and suggestion navigators below.
        if (
            event.value == 1
            and self._modifiers.ctrl_pressed
            and event.code == ecodes.KEY_LEFT
        ):
            quick_decision = self._maybe_open_todo_quick_compose()
            if quick_decision is not None:
                return quick_decision

        review_decision = self._maybe_open_review(event.code)
        if review_decision is not None:
            return review_decision

        prompt_copy_confirmation = self._handle_focused_prompt_copy_confirmation(event)
        if prompt_copy_confirmation is not None:
            return prompt_copy_confirmation

        # Directly after the § prefix (empty buffer), a §-scoped window-action
        # key acts on the note linked to the focused kitty console. Only the
        # keys in SECTION_WINDOW_NOTE_ACTION_KEYCODES (Home) remain §-bound;
        # F11/F12 archive/delete are bare function keys now. It falls through
        # when no in-progress note is resolved, so the notes openers below
        # keep their keys.
        if event.code in SECTION_WINDOW_NOTE_ACTION_KEYCODES:
            window_action_decision = self._maybe_run_window_note_action(event.code)
            if window_action_decision is not None:
                return window_action_decision

        # Directly after the § prefix (empty buffer), an arrow/Home key opens the
        # notes overlay instead of being treated as a (charless) sequence key.
        section_help_decision = self._maybe_open_section_help(event.code)
        if section_help_decision is not None:
            return section_help_decision

        notes_decision = self._maybe_open_notes(event.code)
        if notes_decision is not None:
            return notes_decision

        # Mid-sequence arrows drive the live suggestion list (e.g. §c cd dirs)
        # rather than flushing: Up/Down move the highlight, Right selects it,
        # and Left starts a new note. Only fires with a non-empty buffer so the
        # bare §+arrow notes openers above stay reachable.
        nav_decision = self._maybe_navigate_suggestions(event.code)
        if nav_decision is not None:
            return nav_decision

        char = self.translator.keycode_to_char(event.code)
        self._context.captured_keycodes.append(event.code)
        if not char:
            self.log_entry(
                "event_router.py_empty_buffer_charless_flush",
                keycode=event.code,
            )
            return self._flush_captured()

        self._context.buffer += char
        # A newly typed character refilters and reorders the list, so any prior
        # arrow highlight no longer refers to a stable row. Reset to the top hit
        # so the selector is immediately visible on the first row without the
        # user having to press an arrow key first.
        self._context.selection = 0
        matching_bindings = self._matching_bindings()
        # ``§e`` is intentionally reserved for saved-command search only when
        # no configured binding begins with e, preserving existing custom
        # bindings that already claim that prefix.
        if (
            self._context.buffer == "e"
            and not matching_bindings
            and self._saved_command_search is not None
        ):
            self._context.active = False
            self._context.buffer = ""
            self._context.captured_keycodes = []
            self._context.selection = None
            return self._saved_command_search.enter()
        if self.show_sequence_overlay:
            self.overlay.update(self._render_overlay(matching_bindings))
        if not matching_bindings:
            return self._flush_captured()

        exact_matches = [binding for binding in matching_bindings if binding.sequence == self._context.buffer]
        longer_matches = [binding for binding in matching_bindings if len(binding.sequence) > len(self._context.buffer)]

        if exact_matches and not longer_matches:
            return self._complete_sequence(exact_matches[0])

        return False, None, None

    def _review_input_passthrough(self) -> bool:
        """Return whether the visible review result should not capture input."""
        review = self._review
        return (
            review is not None
            and review.active
            and getattr(review, "input_passthrough", False) is True
        )

    def _dismiss_review_result_for_section(self, event: InputEvent) -> bool:
        """Close a background F4 result card when § is pressed on top of it.

        The completed F4 card is informational only, yet it owns the shared
        overlay surface and its passthrough forwards every key to the focused
        app. Without this, pressing § while the card is up typed a literal §
        into that app and the notes menu could not be opened at all until the
        auto-close timer expired.

        Args:
            event: The evdev key event seen while the result card is visible.

        Returns:
            ``True`` when the event was a § trigger press and the card was
            dismissed, so the caller must continue with normal § handling;
            ``False`` when the event should keep passing through untouched.
        """
        review = self._review
        if review is None or event.value != 1 or not self._is_section_trigger(event):
            return False
        self.log_entry(
            "event_router.py__dismiss_review_result_for_section",
            keycode=event.code,
        )
        review.close()
        return True

    def _handle_wheel_event(
        self, direction: WheelDirection
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Intercept wheel steps during § empty-buffer capture or notes mode.

        Args:
            direction: Parsed scroll direction from a ``REL_WHEEL`` event.

        Returns:
            A route decision when the wheel step was consumed, or ``None`` to
            forward the event to the focused application.
        """
        if self._review_input_passthrough() or (
            self._review is not None and getattr(self._review, "preparing_open", False) is True
        ):
            return None
        if self._review is not None and self._review.active:
            return self._review.handle_key(
                ecodes.KEY_DOWN if direction == "down" else ecodes.KEY_UP,
                shift_down=bool(self._modifiers.shift_down),
                ctrl_down=self._modifiers.ctrl_pressed,
                alt_down=self._modifiers.alt_pressed,
            )
        if self._saved_command_search is not None and self._saved_command_search.active:
            return self._saved_command_search.handle_wheel(direction)
        if self._notes is not None and self._notes.wheel_navigation_active:
            return self._notes.handle_wheel(
                direction,
                shift_down=self._modifiers.shift_down,
                ctrl_down=self._modifiers.ctrl_pressed,
                alt_down=self._modifiers.alt_pressed,
                left_alt_down=self._modifiers.left_alt_pressed,
                left_ctrl_down=self._modifiers.left_ctrl_pressed,
                right_ctrl_down=self._modifiers.right_ctrl_pressed,
                caps_lock=self._modifiers.caps_lock,
                forwarded_down=self._modifiers.forwarded_down,
                forward=self._forward,
            )
        # While a § prefix has been typed past the bare trigger (e.g. ``§c``),
        # the wheel scrolls the live suggestion list instead of reaching the
        # focused app. With an empty buffer the bare § wheel still opens notes.
        if self._context.active and not self._context.buffer:
            return self._maybe_open_notes_wheel(direction)
        if self._context.active and self._context.buffer:
            return self._maybe_navigate_suggestions_wheel(direction)
        return None

    def _maybe_open_notes_wheel(
        self, direction: WheelDirection
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open notes mode when a wheel step follows the § prefix directly.

        Only fires while the capture buffer is empty, matching the bare
        §+arrow openers.

        Args:
            direction: Parsed scroll direction from a ``REL_WHEEL`` event.

        Returns:
            A decision swallowing the wheel step when notes mode opened, else
            ``None``.
        """
        if self._notes is None or self._context.buffer:
            return None
        decision = self._notes.open_for_wheel(direction)
        if decision is None:
            return None
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        return decision

    def _maybe_open_review(
        self, keycode: int
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open worktree review when plain Right follows the bare section key.

        Holding Ctrl forces a review even for projects tagged with vibe mode,
        which otherwise skip the code reviewer. Alt is still reserved (it drives
        the Alt+←/→ project selection once the review is open) and never opens
        the overlay on its own.
        """
        if (
            self._review is None
            or self._context.buffer
            or keycode != ecodes.KEY_RIGHT
            or self._modifiers.alt_pressed
        ):
            return None
        # Ctrl overrides vibe mode: include its sessions in this review pass.
        # Without Ctrl, vibe-mode project sessions are filtered out by the
        # controller using the names populated from the notes store.
        force = self._modifiers.ctrl_pressed
        decision = self._review.open(force=force)
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        return decision

    def _maybe_open_review_for_kitty_title(
        self, keycode: int, target: dict[str, str] | None = None,
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open title-scoped review or vibe-complete on the bare F4 key.

        Fires on the console function key F4 (the old §+0 / keypad-0 chord)
        while a kitty terminal owns the focused OS window. The controller
        scopes to the project named in that window's title (Agent Command
        Center publishes ``ai - project - worktree`` titles):

        - Non-vibe projects open the title-scoped code review.
        - Vibe-mode projects complete the linked in-progress note (no full
          review accept walk).

        When focus is not on a kitty window the caller forwards the key to the
        app, so F4 keeps working in non-terminal windows.

        Args:
            keycode: The pressed evdev key code.
            target: Optional hovered ACC session metadata.

        Returns:
            A decision swallowing the key when title handling ran, else
            ``None``.
        """
        if (
            self._review is None
            or self._context.buffer
            or keycode != FOCUSED_REVIEW_KEYCODE
        ):
            return None
        try:
            title = (target["title"] or target["session_id"]) if target else self._kitty_title_provider()
        except Exception as error:  # pragma: no cover - defensive probe guard
            self.log_entry(
                "event_router.py__maybe_open_review_for_kitty_title",
                error=str(error),
            )
            title = None
        self.log_entry(
            "event_router.py__maybe_open_review_for_kitty_title",
            title=title,
        )
        if not title:
            return None
        if target:
            decision = self._review.open_for_title(title, tmux_name=target["tmux_name"])
        else:
            decision = self._review.open_for_title(title)
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        return decision

    def _handle_focused_prompt_copy_confirmation(
        self, event: InputEvent
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Resolve or cancel the selected-agent prompt-copy confirmation.

        Parameters: self - key router; event - incoming keyboard event.
        Returns: the input decision, or None without a pending confirmation.
        """
        title = self._pending_focused_prompt_copy_title
        if title is None:
            return None
        if event.value == 0 and self._modifiers.is_forwarded_down(event.code):
            return self._forward(event)
        if event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER) and event.value == 1:
            self._pending_focused_prompt_copy_title = None
            self._hide_focused_prompt_copy_popup()
            self.log_entry(
                "event_router.py__confirm_focused_prompt_copy",
                title=title,
            )
            session_id = self._pending_prompt_copy_session_id
            self._pending_prompt_copy_session_id = ""
            if session_id:
                self._focused_prompt_copy_launcher.confirm(title, session_id=session_id)
            else:
                self._focused_prompt_copy_launcher.confirm(title)
            return False, None, None
        if event.code == ecodes.KEY_ESC and event.value == 1:
            self._pending_focused_prompt_copy_title = None
            self._pending_prompt_copy_session_id = ""
            self._hide_focused_prompt_copy_popup()
            self.log_entry("event_router.py__cancel_focused_prompt_copy")
            return False, None, None
        return False, None, None

    def _hide_focused_prompt_copy_popup(self) -> None:
        """Hide the confirmation surface used by focused prompt copy."""
        overlay = self._confirm_overlay or self.overlay
        overlay.hide()

    def _arm_focused_prompt_copy(self, title: str, *, session_id: str = "") -> None:
        """Show the Enter-confirm prompt for the selected console.

        Parameters: self - key router; title - console title; session_id - hovered ACC id when available.
        Returns: None.
        """
        if not title:
            return
        self._pending_focused_prompt_copy_title = title
        self._pending_prompt_copy_session_id = session_id
        overlay = self._confirm_overlay or self.overlay
        overlay.set_color("rgba(24, 78, 119, 0.95)")
        overlay.show("", centered=True)
        overlay.update(
            f"📋 copy the {'hovered' if session_id else 'focused'} agent prompt to clipboard?  "
            "enter-confirm  esc-cancel"
        )
        self.log_entry("event_router.py__arm_focused_prompt_copy")

    def _maybe_launch_focused_prompt_copy(
        self, keycode: int, target: dict[str, str] | None = None
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Start the non-destructive prompt-copy flow for F5.
        Parameters: self - key router; keycode - pressed key; target - optional hovered session.
        Returns: the key decision, or None when this action does not apply.
        """
        if (
            self._context.buffer
            or keycode != FOCUSED_PROMPT_COPY_KEYCODE
            or self._modifiers.ctrl_pressed
            or self._modifiers.alt_pressed
            or bool(self._modifiers.shift_down)
        ):
            return None
        self.log_entry("event_router.py__maybe_launch_focused_prompt_copy")
        if target:
            self._focused_prompt_copy_launcher.launch(session_id=target["session_id"], title=target["title"])
        else:
            self._focused_prompt_copy_launcher.launch()
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        return False, None, None

    def _maybe_launch_focused_transfer(
        self, keycode: int, target: dict[str, str] | None = None
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Launch ACC's focused-session transfer menu for bare ``F6``.

        The callback's contract is non-blocking: the default implementation
        defers the X11 title probe and ACC process spawn to a daemon worker, so
        this method only resets capture state and returns control to evdev.

        Parameters: self - key router; keycode - pressed key; target - optional hovered session.
        Returns: the key decision, or None when this action does not apply.
        """
        if (
            self._context.buffer
            or keycode != FOCUSED_TRANSFER_KEYCODE
            or self._modifiers.ctrl_pressed
            or self._modifiers.alt_pressed
            or bool(self._modifiers.shift_down)
        ):
            return None
        self.log_entry("event_router.py__maybe_launch_focused_transfer")
        if target:
            self._focused_transfer_launcher(session_id=target["session_id"])
        else:
            self._focused_transfer_launcher()
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        return False, None, None

    def _maybe_launch_stopped_batch_transfer(
        self, keycode: int
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Schedule the title-free STOPPED Codex batch picker for bare F7."""
        if (
            self._context.buffer
            or keycode != STOPPED_BATCH_TRANSFER_KEYCODE
            or self._modifiers.ctrl_pressed
            or self._modifiers.alt_pressed
            or bool(self._modifiers.shift_down)
        ):
            return None
        self.log_entry("event_router.py__maybe_launch_stopped_batch_transfer")
        self._stopped_batch_transfer_launcher()
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        return False, None, None

    def _maybe_launch_focused_prompt_history(
        self, keycode: int, target: dict[str, str] | None = None
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Fetch the selected session's history and show Phrase's overlay.
        Parameters: self - key router; keycode - pressed key; target - optional hovered session.
        Returns: the key decision, or None when this action does not apply.
        """
        if (
            self._context.buffer
            or keycode != FOCUSED_PROMPT_HISTORY_KEYCODE
            or self._modifiers.ctrl_pressed
            or self._modifiers.alt_pressed
            or bool(self._modifiers.shift_down)
        ):
            return None
        self.log_entry("event_router.py__maybe_launch_focused_prompt_history")
        with self._prompt_history_lock:
            self._prompt_history_pending = True
        self.overlay.hide()
        if target:
            self._focused_prompt_history_launcher(session_id=target["session_id"])
        else:
            self._focused_prompt_history_launcher()
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        return False, None, None

    def _show_focused_prompt_history(
        self, title: str, prompts: list[str | dict[str, str]], error: str | None,
        center: tuple[int, int] | tuple[int, int, int, int] | None,
    ) -> None:
        """Render a centered conversation with compact per-turn model settings.

        Each completed-work description carries the catalog display name and
        recorded effort for that turn, without repeating metadata on its prompt row.

        Parameters: self - instance receiving the operation;
        title - history popup heading;
        prompts - ordered conversation turns;
        error - history query error or None;
        center - focused window center, optionally followed by width and height
        Returns: None.

        """
        print(f"self={object.__repr__(self)} title={title} prompts={prompts} error={error} center={center}")
        with self._prompt_history_lock:
            if not self._prompt_history_pending:
                print(None)
                return
            self._prompt_history_pending = False
            self._prompt_history_active = True
            self._prompt_history_title = title
            self._prompt_history_offset = 0
            viewport = None
            self._prompt_history_width = _PROMPT_HISTORY_WIDTH
            self._prompt_history_page_rows = _PROMPT_HISTORY_PAGE_ROWS
            if center is not None and len(center) == 4:
                viewport = (max(1, int(center[2] * 0.9)), max(1, int(center[3] * 0.9)))
                # Reserve padding and header/footer rows; conservative character
                # metrics keep content readable even in a small focused console.
                self._prompt_history_width = max(8, (viewport[0] - 16) // 12)
                self._prompt_history_page_rows = max(1, (viewport[1] - 16) // 26 - 7)
            self._prompt_history_merge_adjacent = True
            self._prompt_history_prompts = prompts
            self._prompt_history_error = error
            lines, message_starts, settings_rows = self._build_focused_prompt_history(prompts, error)
            self._prompt_history_lines = lines
            self._prompt_history_message_starts = message_starts
            overlay = self._confirm_overlay or self.overlay
            if center is not None and hasattr(overlay, "set_center_at"):
                if viewport is not None:
                    overlay.set_center_at(*center[:2], *viewport)
                else:
                    overlay.set_center_at(*center)
            overlay.set_color("rgba(24, 62, 126, 0.94)")
            overlay.show("", centered=True)
            overlay.update(self._render_focused_prompt_history())
        self.log_entry(
            "event_router.py__show_focused_prompt_history",
            prompt_count=len(prompts), model_settings_rows=settings_rows, error=bool(error),
        )
        print(None)

    def _build_focused_prompt_history(
        self, prompts: list[str | dict[str, str]], error: str | None,
    ) -> tuple[list[str], list[int], int]:
        """Build conversation rows using the current code merge mode.

        Parameters: self - router; prompts - original transcript turns; error - query failure or None.
        Returns: display rows, message offsets and model metadata row count.
        """
        print(f"self={object.__repr__(self)} prompts={prompts} error={error}")
        lines: list[str] = []
        message_starts: list[int] = []
        settings_rows = 0
        if error:
            lines.append(error)
        elif not prompts:
            lines.append("No user prompts were found for this session.")
        now = datetime.now(timezone.utc)
        previous_role: str | None = None
        for turn in prompts:
            prompt = turn if isinstance(turn, str) else turn["text"]
            role = "user" if isinstance(turn, str) else turn["role"]
            # A finish header and its following reply form one visual block
            # and one navigation stop, with their existing colors intact.
            if not (previous_role == "work" and role == "agent"):
                if lines:
                    lines.append("")
                message_starts.append(len(lines))
            if isinstance(turn, dict) and role == "work":
                settings: list[str] = []
                model = turn.get("model")
                if isinstance(model, str) and model.strip():
                    option = model_option_for("ca", model)
                    settings.append(" ".join((option.label if option else model).split()))
                effort = turn.get("effort")
                if isinstance(effort, str) and effort.strip():
                    settings.append(" ".join(effort.split()))
                if settings:
                    settings_rows += 1
                    prompt = f"{prompt} | {' '.join(settings)}"
            side = "\t" if role == "user" else ""
            marker = (
                HISTORY_USER_ROW_MARKER if role == "user"
                else HISTORY_FINISH_ROW_MARKER if role == "work" else ""
            )
            lines.extend(render_history_lines(
                prompt, self._prompt_history_width, marker, side, self._prompt_history_merge_adjacent,
            ))
            if isinstance(turn, dict) and isinstance(stamp := turn.get("at"), str) and stamp:
                if label := _format_history_timestamp(
                    stamp, now, include_relative_age=role != "agent",
                ):
                    if lines[-1].startswith(CODE_ROW_START):
                        lines.append(marker + side + format_history_timestamp_suffix(label))
                    else:
                        lines[-1] += format_history_timestamp_suffix(label)
            previous_role = role
        result = lines, message_starts, settings_rows
        print(result)
        return result

    def _toggle_focused_prompt_history_merge(self) -> None:
        """Toggle code merging without fetching history or losing the current message.

        Parameters: self - router with an open history view.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        with self._prompt_history_lock:
            starts = self._prompt_history_message_starts
            current = max((index for index, start in enumerate(starts)
                           if start <= self._prompt_history_offset), default=0)
            relative = self._prompt_history_offset - (starts[current] if starts else 0)
            self._prompt_history_merge_adjacent = not self._prompt_history_merge_adjacent
            lines, starts, _ = self._build_focused_prompt_history(
                self._prompt_history_prompts, self._prompt_history_error,
            )
            self._prompt_history_lines = lines
            self._prompt_history_message_starts = starts
            start = starts[current] if starts else 0
            end = starts[current + 1] if current + 1 < len(starts) else len(lines)
            self._prompt_history_offset = start + min(relative, max(0, end - start - 1))
            (self._confirm_overlay or self.overlay).update(self._render_focused_prompt_history())
        print(None)

    def _render_focused_prompt_history(self) -> str:
        """Render one scrollable page without exceeding the overlay viewport.

        Parameters: self - instance receiving the operation
        Returns: the formatted visible history page.
        """
        print(f"self={object.__repr__(self)}")
        rows = self._prompt_history_lines[
            self._prompt_history_offset:self._prompt_history_offset + self._prompt_history_page_rows
        ]
        above = self._prompt_history_offset
        below = max(len(self._prompt_history_lines) - above - len(rows), 0)
        lines = [self._prompt_history_title, "─" * self._prompt_history_width]
        if above:
            above_unit = "line" if above == 1 else "lines"
            lines.append(
                f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… {above} "
                f"{above_unit} available above"
            )
        lines.extend(rows)
        if below:
            below_unit = "line" if below == 1 else "lines"
            lines.append(
                f"{PROMPT_HISTORY_COUNTER_ROW_MARKER}… {below} {below_unit} below"
            )
        lines.extend([
            "", "Ctrl+↑/↓ block  ↑/↓ wheel  PgUp/PgDn page  F3 "
            + ("split code" if self._prompt_history_merge_adjacent else "merge code")
            + "  Esc close",
        ])
        result = '\n'.join(lines)
        print(result)
        return result

    def _scroll_focused_prompt_history(self, delta: int) -> None:
        """Move the page and redraw only when its visible rows change.

        Parameters: self - instance receiving the operation;
        delta - number of history rows to move
        Returns: None.
        """
        print(f"self={object.__repr__(self)} delta={delta}")
        with self._prompt_history_lock:
            if not self._prompt_history_active:
                print(None)
                return
            # Allow a short last message to align with the top after a jump.
            last_message = (self._prompt_history_message_starts[-1]
                            if self._prompt_history_message_starts else 0)
            offset = min(max(self._prompt_history_offset + delta, 0),
                         max(len(self._prompt_history_lines) - self._prompt_history_page_rows,
                             last_message, 0))
            if offset != self._prompt_history_offset:
                self._prompt_history_offset = offset
                (self._confirm_overlay or self.overlay).update(
                    self._render_focused_prompt_history())
        print(None)

    def _jump_focused_prompt_history(self, direction: int) -> None:
        """Align the next or previous message boundary with the viewport top."""
        with self._prompt_history_lock:
            if not self._prompt_history_active:
                return
            starts = self._prompt_history_message_starts
            candidates = (start for start in (starts if direction > 0 else reversed(starts))
                          if (start - self._prompt_history_offset) * direction > 0)
            target = next(candidates, None)
            if target is not None:
                self._prompt_history_offset = target
                (self._confirm_overlay or self.overlay).update(
                    self._render_focused_prompt_history())

    def _close_focused_prompt_history(self) -> None:
        """Dismiss the floating popup or cancel a pending title query."""
        with self._prompt_history_lock:
            active = self._prompt_history_active
            self._prompt_history_active = False
            self._prompt_history_pending = False
            self._prompt_history_lines = []
            self._prompt_history_message_starts = []
            if active:
                overlay = self._confirm_overlay or self.overlay
                overlay.hide()
                overlay.set_color(None)
        self.log_entry("event_router.py__close_focused_prompt_history", visible=active)

    def _handle_focused_prompt_history(
        self, event: InputEvent,
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Keep keyboard navigation inside the popup until Esc dismisses it.

        Parameters: self - instance receiving the operation;
        event - keyboard navigation event
        Returns: forwarding decision, optional binding and key codes.
        """
        print(f"self={object.__repr__(self)} event={event}")
        if event.value == 0 and self._modifiers.is_forwarded_down(event.code):
            result = self._forward(event)
            print(result)
            return result
        if event.value not in (1, 2):
            result = (False, None, None)
            print(result)
            return result
        if event.code == ecodes.KEY_ESC and event.value == 1:
            self._close_focused_prompt_history()
        elif event.code == PROMPT_HISTORY_MERGE_KEYCODE and event.value == 1:
            self._toggle_focused_prompt_history_merge()
        elif event.code in PROMPT_HISTORY_ARROW_DIRECTIONS:
            direction = PROMPT_HISTORY_ARROW_DIRECTIONS[event.code]
            if self._modifiers.ctrl_pressed:
                self._jump_focused_prompt_history(direction)
            else:
                self._scroll_focused_prompt_history(direction)
        elif event.code in (ecodes.KEY_PAGEDOWN, ecodes.KEY_PAGEUP):
            self._scroll_focused_prompt_history(
                self._prompt_history_page_rows if event.code == ecodes.KEY_PAGEDOWN
                else -self._prompt_history_page_rows
            )
        elif event.code == ecodes.KEY_HOME:
            self._scroll_focused_prompt_history(-len(self._prompt_history_lines))
        elif event.code == ecodes.KEY_END:
            self._scroll_focused_prompt_history(len(self._prompt_history_lines))
        result = (False, None, None)
        print(result)
        return result

    def _maybe_run_window_note_action(
        self, keycode: int, target: dict[str, str] | None = None
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Confirm a window-scoped note action for its bound key.

        Mirrors the F4 title path: fires only while the capture buffer is
        empty and a kitty terminal owns the focused OS window, then hands the
        window title to the review controller, which resolves the linked
        in-progress note and shows an on-window confirmation.

        Keys are looked up in
        :data:`~.notes_keymap.WINDOW_NOTE_ACTION_KEYCODES` (bare F11 archives,
        bare F12 deletes, § + Home returns the task to the todo list). When the
        focused window resolves to no in-progress note the controller returns
        ``None`` and the key falls through to its normal handling, so the
        existing browse openers are unaffected.

        Args:
            keycode: The pressed evdev key code.
            target: Optional hovered ACC session metadata.

        Returns:
            A decision swallowing the key when a confirm opened, else ``None``.
        """
        if self._review is None or self._context.buffer:
            return None
        action = WINDOW_NOTE_ACTION_KEYCODES.get(keycode)
        if action is None:
            return None
        try:
            title = (target["title"] or target["session_id"]) if target else self._kitty_title_provider()
        except Exception as error:  # pragma: no cover - defensive probe guard
            self.log_entry(
                "event_router.py__maybe_run_window_note_action",
                action=action,
                error=str(error),
            )
            title = None
        self.log_entry(
            "event_router.py__maybe_run_window_note_action",
            action=action,
            title=title,
        )
        if not title:
            return None
        if target:
            decision = self._review.open_for_title_action(title, action, tmux_name=target["tmux_name"])
        else:
            decision = self._review.open_for_title_action(title, action)
        if decision is None:
            return None
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        return decision

    def _maybe_open_codex_instance(
        self, keycode: int, target: dict[str, str] | None = None
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open the Codex login picker on the bare F9 function key.

        F9 is the old §+¨ / §+å chord; bare ¨/å keep typing normally. Only
        fires while the capture buffer is empty so a mid-sequence F9 is
        unaffected.

        Args:
            keycode: The pressed evdev key code.
            target: Optional hovered ACC session metadata.

        Returns:
            A decision swallowing the key when the picker opened, else ``None``.
        """
        if self._notes is None or self._context.buffer:
            return None
        if keycode != FOCUSED_CODEX_INSTANCE_KEYCODE:
            return None
        try:
            tmux_name = target["tmux_name"] if target else (self._codex_tmux_provider() or "")
        except Exception as error:  # pragma: no cover - defensive probe guard
            self.logger.warn(
                "event_router.py__maybe_open_codex_instance",
                error=str(error),
            )
            tmux_name = ""
        self.logger.info(
            "event_router.py__maybe_open_codex_instance",
            tmux_name=tmux_name,
        )
        decision = self._notes.open_codex_instance_menu(tmux_name)
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        return decision

    def _maybe_open_notes(
        self, keycode: int
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open notes mode when an arrow/Home key follows the § prefix directly.

        Only fires while the capture buffer is empty (i.e. the key pressed
        immediately after §) so arrow keys typed mid-sequence are unaffected.

        Args:
            keycode: The pressed evdev key code.

        Returns:
            A decision swallowing the key when notes mode opened, else ``None``.
        """
        if self._notes is None or self._context.buffer:
            return None
        decision = self._notes.open_for_trigger(keycode)
        if decision is None:
            return None
        # The § capture is superseded by notes mode; clear it without hiding the
        # overlay, which notes mode has just re-shown for its own display.
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        return decision

    def _queue_section_help_update(self) -> None:
        """Queue the terminal help page without waiting on the input loop.

        Parameters: self - event router.
        Returns: None.
        """
        from .help_worker import AsyncHelpView

        view = getattr(self, "_async_section_help", None)
        if view is None:
            view = AsyncHelpView(self.overlay)
            self._async_section_help = view
        view.request({"page": self._section_help_page, "rows": self._section_help_row_budget(),
                      "query": "", "active": False, "terminal": True})

    def _maybe_open_section_help(
        self, keycode: int
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open terminal help for a bare section-key F1 sequence.

        Parameters: self - event router; keycode - key following the section prefix.
        Returns: a swallowed decision when opened, otherwise None.
        """
        if self._context.buffer or keycode != HELP_KEYCODE:
            result = None
        else:
            self._section_help_active = True
            self._section_help_page = 0
            self._context.active = False
            self._context.buffer = ""
            self._context.captured_keycodes = []
            self._context.selection = None
            self.log_entry("event_router.py_open_terminal_section_help")
            self.overlay.show("", centered=True)
            self.overlay.update("Loading terminal hotkey help…")
            self._queue_section_help_update()
            result = (False, None, None)
        return result

    def _handle_section_help(
        self, event: InputEvent
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Navigate or dismiss the terminal help sheet.

        Parameters: self - event router; event - received key event.
        Returns: the input routing decision.
        """
        if event.value != 1 and self._modifiers.is_forwarded_down(event.code):
            result = self._forward(event)
        elif event.value != 1:
            result = (False, None, None)
        elif event.code in (HELP_KEYCODE, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry("event_router.py_close_terminal_section_help", keycode=event.code)
            view = getattr(self, "_async_section_help", None)
            if view is not None:
                view.close()
            self._section_help_active = False
            self._section_help_page = 0
            self.overlay.hide()
            result = (False, None, None)
        elif event.code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            view = getattr(self, "_async_section_help", None)
            if view is not None and not view._running and view.pages:
                self._section_help_page = view.page
            delta = 1 if event.code == ecodes.KEY_RIGHT else -1
            self._section_help_page = max(0, self._section_help_page + delta)
            if view is not None and view.pages:
                self._section_help_page = min(self._section_help_page, view.pages - 1)
            self._queue_section_help_update()
            result = (False, None, None)
        else:
            result = (False, None, None)
        return result

    def _section_help_row_budget(self) -> int:
        """Return the existing overlay row budget without opening notes.

        Notes mode computes the monitor-aware budget during controller setup;
        reuse that cached value when available. The fallback keeps the direct
        desktop entry point independent in configurations without notes.
        """
        return max(getattr(self._notes, "_max_visible_rows", 40), 1)

    def _render_section_help(self) -> str:
        """Render the current page of terminal-only § help."""
        return render_terminal_help_page(
            self._section_help_page,
            self._section_help_row_budget(),
        )

    def _maybe_open_bind_directory(
        self, keycode: int, target: dict[str, str] | None = None
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open bind-directory mode on the bare F10 function key.

        F10 is the old §+Page Up chord. Only fires while the capture buffer is
        empty so a mid-sequence F10 is unaffected.

        Args:
            keycode: The pressed evdev key code.
            target: Optional hovered ACC session metadata.

        Returns:
            A decision swallowing the key when bind mode opened, else ``None``.
        """
        if self._bind_directory is None or self._context.buffer:
            return None
        if target:
            path = target["worktree"]
            decision = self._bind_directory.enter(target_path=path) if Path(path).is_absolute() else None
        else:
            decision = self._bind_directory.open_for_trigger(keycode)
        if decision is None:
            return None
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        return decision

    def _maybe_navigate_suggestions(
        self, keycode: int
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Drive the live suggestion list with arrow keys while a prefix is typed.

        With a non-empty capture buffer (e.g. after ``§c``) the arrow keys act on
        the suggestion overlay instead of being flushed as charless sequence
        keys:

        - ``Up`` / ``Down`` move the highlighted row (which starts on the top
          hit), wrapping around the ends of the list.
        - ``Right`` executes the highlighted binding (the top hit by default,
          since the highlight starts there).
        - ``Left`` has no role while narrowing a sequence, so it starts a new
          note — matching the bare §+Left compose opener at any point.

        Args:
            keycode: The pressed evdev key code.

        Returns:
            A decision swallowing/executing the key when it drives the list, or
            ``None`` to let the key fall through to normal sequence handling
            (including the empty-buffer case, left untouched here).
        """
        if not self._context.buffer:
            return None
        if keycode == ecodes.KEY_LEFT:
            return self._open_compose_from_capture()
        # Up/Down/Right operate on the visible list, so only act when it is shown.
        if not self.show_sequence_overlay:
            return None
        if keycode not in (ecodes.KEY_UP, ecodes.KEY_DOWN, ecodes.KEY_RIGHT):
            return None
        suggestions = self._displayed_suggestions()
        if not suggestions:
            # No hits to move to or select; swallow so the arrow neither reaches
            # the focused app nor flushes the in-progress sequence.
            return False, None, None
        last = len(suggestions) - 1
        if keycode == ecodes.KEY_RIGHT:
            index = min(self._context.selection or 0, last)
            self.log_entry(
                "event_router.py__maybe_navigate_suggestions_select", index=index
            )
            return self._complete_sequence(suggestions[index])
        # The top row is highlighted by default (selection 0), so arrows move
        # relative to it and wrap around the ends of the list.
        current = self._context.selection if self._context.selection is not None else 0
        if keycode == ecodes.KEY_DOWN:
            self._context.selection = current + 1 if current < last else 0
        else:
            self._context.selection = current - 1 if current > 0 else last
        self.overlay.update(self._render_overlay(self._matching_bindings()))
        return False, None, None

    def _maybe_navigate_suggestions_wheel(
        self, direction: WheelDirection
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Scroll the live suggestion list with the mouse wheel mid-sequence.

        Fires only while the § capture has a non-empty buffer (e.g. after
        ``§c``) so the wheel moves the highlighted suggestion up/down instead of
        being forwarded to the focused app. The empty-buffer case (bare §) is
        handled separately by :meth:`_maybe_open_notes_wheel`, which opens notes
        — that keeps the bare §+scroll-to-notes behaviour intact.

        Args:
            direction: Parsed scroll direction (``"up"`` or ``"down"``).

        Returns:
            A decision swallowing the wheel step after moving the highlight, or
            ``None`` when there is no suggestion list to scroll (the step is then
            forwarded by the caller).
        """
        if not self.show_sequence_overlay:
            return None
        suggestions = self._displayed_suggestions()
        if not suggestions:
            return None
        last = len(suggestions) - 1
        current = self._context.selection if self._context.selection is not None else 0
        if direction == "down":
            self._context.selection = current + 1 if current < last else 0
        else:
            self._context.selection = current - 1 if current > 0 else last
        self.overlay.update(self._render_overlay(self._matching_bindings()))
        return False, None, None

    def _open_compose_from_capture(
        self,
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Abandon the in-progress sequence and open a fresh note compose editor.

        Returns:
            The compose-open decision, or ``None`` when notes are disabled so the
            Left key falls through to normal (charless) sequence flushing.
        """
        if self._notes is None:
            return None
        self.log_entry("event_router.py__open_compose_from_capture")
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        return self._notes.enter_compose()

    def _maybe_open_todo_quick_compose(
        self,
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open the amber quick-add compose when Ctrl+Left follows §.

        Fires at any point during capture — immediately after the § prefix or
        mid-sequence — abandoning the in-progress sequence buffer.

        Returns:
            A decision swallowing the key when quick-compose opened, else ``None``
            when notes are disabled.
        """
        if self._notes is None:
            return None
        self.log_entry("event_router.py__maybe_open_todo_quick_compose")
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        return self._notes.enter_todo_quick_compose()

    def _maybe_open_global_brain_dump(
        self, event: InputEvent
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Open the brain dump capture on the global ``Alt+Shift+Left`` chord.

        This is the only notes entry point that needs no § prefix and no open
        overlay — the point of a brain dump is to catch a thought from whatever
        app currently has focus. Shift is required because bare ``Alt+Left`` is
        the universal "Back" chord (browsers, file managers, document viewers);
        swallowing it globally would break Back everywhere, so the unshifted
        form stays scoped to the notes overlay itself.

        Any § capture in progress is abandoned, mirroring
        :meth:`_maybe_open_todo_quick_compose`.

        Args:
            event: The evdev key event being routed.

        Returns:
            A decision swallowing the chord when the brain dump opened, else
            ``None`` so routing continues.
        """
        if (
            self._notes is None
            or event.value != 1
            or event.code != BRAIN_DUMP_GLOBAL_KEYCODE
            or not self._modifiers.alt_pressed
            or not self._modifiers.shift_down
        ):
            return None
        self.log_entry("event_router.py__maybe_open_global_brain_dump")
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        return self._notes.enter_brain_dump_compose()

    def _maybe_handle_queued_review_hint(self, event: InputEvent) -> bool:
        """Route only bare F5 and observe Escape while a queue hint is visible.

        Parameters: self - hotkey router; event - incoming keyboard event.
        Returns: whether the queue action consumed the key.
        """
        print(f"self={object.__repr__(self)} event={event}")
        if event.value != 1 or event.code not in (ecodes.KEY_ESC, notes_keymap.QUEUED_REVIEW_OPEN_KEYCODE):
            print(False)
            return False
        if self._review is None or any((
            self._modifiers.ctrl_pressed, self._modifiers.alt_pressed,
            self._modifiers.shift_down, self._modifiers.meta_pressed,
        )):
            print(False)
            return False
        handler = getattr(self._review, "handle_queued_review_hint", None)
        allow_open = not (
            self._context.active or self._prompt_history_active or self._prompt_history_pending
            or self._pending_focused_prompt_copy_title is not None
            or self._section_help_active or self._command_mode.active
            or (self._bind_directory is not None and self._bind_directory.active)
            or (self._saved_command_search is not None and self._saved_command_search.active)
            or (self._notes is not None and self._notes.active and not self._review.active)
        )
        result = handler is not None and handler(event.code, allow_open=allow_open) is True
        print(result)
        return result

    def _maybe_handle_console_function_key(
        self, event: InputEvent
    ) -> tuple[bool, HotkeyBinding | None, list[int] | None] | None:
        """Dispatch the console action for the hovered or focused agent.

        The keys that act directly on the focused console used to require the
        § prefix; they are now plain function keys resolved through
        :func:`~.notes_keymap.console_function_key_action`, one distinct key
        per action. This runs only while no § capture is active (a mid-sequence
        F-key keeps its old flush behavior) and leaves Ctrl/Alt/Shift chords
        to the app. Super is accepted while a taskbar tile is hovered.

        Parameters: self - router, event - observed key event.
        Returns: routing decision or None to continue dispatch.

        Keep stdout silent on the input thread to avoid blocking device forwarding.
        """
        # No synchronous print here: this runs on the evdev input thread, where
        # a blocking stdout write would freeze the whole desktop input path.
        self.log_verbose("event_router.py__maybe_handle_console_function_key", event=event)
        if event.value != 1 or self._context.active:
            return None
        action = notes_keymap.console_function_key_action(event.code)
        if action is None:
            return None
        target = self._acc_hover_target if time.monotonic() < self._acc_hover_expiry else {}
        if (
            self._modifiers.ctrl_pressed
            or self._modifiers.alt_pressed
            or self._modifiers.shift_down
            or (self._modifiers.meta_pressed and not target)
        ):
            return None
        self.log_entry(
            "event_router.py_console_function_key",
            action=action,
            keycode=event.code,
        )
        if action == "code_question":
            review = self._review if self._review and self._review.active else None
            if self._context.question.start(event.code, target, review):
                return False, None, None
            return None
        if action == "review_title":
            decision = self._maybe_open_review_for_kitty_title(event.code, target)
            # Without a focused kitty console there is nothing to review; let
            # the app see the key instead of swallowing it.
            result = self._forward(event) if decision is None and not target else decision
        elif action == "prompt_copy":
            result = self._maybe_launch_focused_prompt_copy(event.code, target)
        elif action == "transfer":
            result = self._maybe_launch_focused_transfer(event.code, target)
        elif action == "stopped_batch_transfer":
            result = self._maybe_launch_stopped_batch_transfer(event.code)
        elif action == "prompt_history":
            result = self._maybe_launch_focused_prompt_history(event.code, target)
        elif action == "codex_instance":
            result = self._maybe_open_codex_instance(event.code, target)
        elif action == "bind_directory":
            result = self._maybe_open_bind_directory(event.code, target)
        else:
            # Window-scoped note actions (F11 archive, F12 delete): fall through
            # to forwarding when the focused window resolves to no note.
            decision = self._maybe_run_window_note_action(event.code, target)
            result = self._forward(event) if decision is None and not target else decision
        self.log_verbose(
            "event_router.py_console_function_key_result",
            action=action,
            result=result,
        )
        return (False, None, None) if result is None and target else result

    def _displayed_suggestions(self) -> list[HotkeyBinding]:
        """Return the suggestions as rendered: recency-sorted.

        Kept in one place so arrow navigation and :meth:`_render_overlay` index
        the same ordered list. When :data:`MAX_SUGGESTIONS` is set, the list is
        truncated to that many entries; ``None`` returns every match so nothing
        is hidden behind an overflow hint.
        """
        matches = self._sort_by_recency(self._matching_bindings())
        if self.MAX_SUGGESTIONS is None:
            return matches
        return matches[: self.MAX_SUGGESTIONS]

    def _start_capture(self, keycode: int) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Begin capturing keys after the section hotkey has been pressed.

        Args:
            keycode: The section-trigger key code that opened the capture.

        Returns:
            A decision tuple swallowing the trigger key while capture begins.
        """
        self.log_entry("event_router.py__start_capture", keycode=keycode)
        if self.on_capture_started is not None:
            try:
                self.on_capture_started()
            except Exception as error:  # pragma: no cover - defensive callback boundary
                self.logger.warn("event_router.py_capture_started_callback_failed", error=str(error))
        self._context.active = True
        self._context.buffer = ""
        self._context.captured_keycodes = [keycode]
        self._context.selection = None
        if self._saved_command_search is not None:
            self._saved_command_search.prepare()
        # The overlay is centred on the configured primary monitor (rather than
        # anchored at the text caret) so the live suggestion list stays in a
        # stable place as it grows. It opens empty: with no prefix typed yet
        # every binding would match, so the list is intentionally suppressed
        # until the first key.
        if self.show_sequence_overlay:
            self.overlay.show("", centered=True)
        print("§ prefix detected. Type your sequence (e.g., w or pa).")
        return False, None, None

    def _render_overlay(self, matching_bindings: list[HotkeyBinding]) -> str:
        """Render the overlay text: the typed prefix plus matching suggestions.

        The first line echoes the captured prefix so the user sees what has been
        typed (those keystrokes are suppressed from the focused app). Subsequent
        lines list every binding whose sequence starts with that prefix, so the
        full set of matches is shown with no overflow hint. An empty prefix renders an
        empty string so nothing is shown before the user commits to a letter.

        When a usage store is configured, recently used bindings float to the
        top (most recent first) and their compact last-used age (e.g.
        ``5m ago``) is right-aligned in a shared column a fixed gap past the
        longest description, so the ages line up on the right. Never-used
        bindings follow in their configuration order with no age.

        Args:
            matching_bindings: Bindings whose sequence starts with the current
                capture buffer (already computed by the caller).

        Returns:
            The multi-line overlay text, or ``""`` when the buffer is empty.
        """
        buffer = self._context.buffer
        if not buffer:
            return ""
        lines = [buffer]
        shown = (
            self._sort_by_recency(matching_bindings)
            if self.MAX_SUGGESTIONS is None
            else self._sort_by_recency(matching_bindings)[: self.MAX_SUGGESTIONS]
        )
        suggestion_lines = self._aligned_suggestion_lines(shown)
        # Once the user arrow-navigates, prefix a ▶ marker on the highlighted row
        # (and a matching indent on the rest) so the selection is visible.
        if self._context.selection is not None and suggestion_lines:
            selected = min(self._context.selection, len(suggestion_lines) - 1)
            suggestion_lines = [
                ("▶ " if index == selected else "  ") + line
                for index, line in enumerate(suggestion_lines)
            ]
        lines.extend(suggestion_lines)
        self.log_entry(
            "event_router.py__render_overlay",
            buffer=buffer,
            matches=len(matching_bindings),
            shown=len(shown),
        )
        return "\n".join(lines)

    def _sort_by_recency(self, matching_bindings: list[HotkeyBinding]) -> list[HotkeyBinding]:
        """Order suggestions with the most recently used bindings on top.

        Bindings the usage store has seen sort first, newest use first; bindings
        never used keep their existing (configuration) order after them. With no
        usage store configured the list is returned unchanged.

        Args:
            matching_bindings: Bindings whose sequence starts with the current
                capture buffer, in configuration order.

        Returns:
            The suggestions reordered for display.
        """
        if self.usage_store is None:
            return matching_bindings
        used: list[tuple[float, HotkeyBinding]] = []
        unused: list[HotkeyBinding] = []
        for binding in matching_bindings:
            timestamp = self.usage_store.last_used_at(binding.sequence)
            if timestamp is None:
                unused.append(binding)
            else:
                used.append((timestamp, binding))
        used.sort(key=lambda pair: pair[0], reverse=True)
        return [binding for _, binding in used] + unused

    def _aligned_suggestion_lines(self, bindings: list[HotkeyBinding]) -> list[str]:
        """Render suggestion lines with last-used ages right-aligned in a column.

        Each binding's description is rendered first; any binding with a recorded
        last-used time gets an ``"<age> ago"`` label placed in a shared column a
        fixed :data:`AGE_COLUMN_GAP` past the longest description, so the ages
        line up on the far right regardless of description length.

        Args:
            bindings: The suggestions to render, already ordered for display.

        Returns:
            One formatted line per binding.
        """
        descriptions = [self._suggestion_description(binding) for binding in bindings]
        ages = [self._suggestion_age(binding) for binding in bindings]
        if not any(ages):
            return descriptions
        age_column = max(len(description) for description in descriptions) + self.AGE_COLUMN_GAP
        lines = []
        for description, age in zip(descriptions, ages):
            if age:
                lines.append(f"{description.ljust(age_column)}{age}")
            else:
                lines.append(description)
        return lines

    @staticmethod
    def _suggestion_description(binding: HotkeyBinding) -> str:
        """Return the description part of a suggestion line for ``binding``.

        ``change_directory`` bindings show only ``"<sequence> — <project>"``
        because the project name already identifies the target and the prose
        description is redundant (e.g. ``cm — installation_scripts``). Other
        bindings keep their full ``"<sequence> — [<project> —] <description>"``.

        Args:
            binding: The matching hotkey binding to describe.

        Returns:
            The sequence label with no age suffix.
        """
        if binding.action == "change_directory" and binding.project_name:
            return f"{binding.sequence} — {binding.project_name}"
        description = binding.description or binding.action
        if binding.project_name:
            return f"{binding.sequence} — {binding.project_name} — {description}"
        return f"{binding.sequence} — {description}"

    def _suggestion_age(self, binding: HotkeyBinding) -> str:
        """Return the ``"<age> ago"`` label for ``binding``, or an empty string.

        Args:
            binding: The matching hotkey binding to describe.

        Returns:
            A label like ``"5m ago"`` when the usage store has a record for the
            sequence, otherwise ``""``.
        """
        if self.usage_store is None:
            return ""
        timestamp = self.usage_store.last_used_at(binding.sequence)
        if timestamp is None:
            return ""
        return f"{format_relative_age(time.time() - timestamp)} ago"

    def _complete_sequence(self, binding: HotkeyBinding) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Return a decision to execute the matched binding and reset state.

        Args:
            binding: The hotkey binding whose sequence was matched exactly.

        Returns:
            A decision tuple: open command mode for command-entry bindings,
            or hand the binding back to the caller for execution.
        """
        self.log_entry("event_router.py__complete_sequence", sequence=binding.sequence)
        if self.usage_store is not None:
            self.usage_store.record(binding.sequence)
        if binding.action in ("command_overlay", "api_command", "save_project_command", "save_global_command"):
            self._context.active = False
            self._context.buffer = ""
            self._context.captured_keycodes = []
            return self._command_mode.enter(binding)
        if _is_acc_worktree_list_binding(binding):
            return self._show_acc_worktrees()
        self._reset()
        return False, binding, None

    def _show_acc_worktrees(self) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Keep the § overlay open and fill it with the ACC worktree list."""
        self.log_entry("event_router.py__show_acc_worktrees")
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        title = ""
        try:
            title = str(self._kitty_title_provider() or "").strip()
        except Exception as exc:
            self.log_entry("event_router.py__show_acc_worktrees_title_failed", error=str(exc))
        self.overlay.show("Linked worktrees…", centered=True)
        listing = fetch_acc_worktree_list(title=title or None)
        self.overlay.update(f"Linked worktrees\n{listing}")
        return False, None, None

    @property
    def in_command_mode(self) -> bool:
        """Return whether the colored command-entry overlay is active."""
        return self._command_mode.active or self._command_mode.awaiting

    @property
    def in_notes_mode(self) -> bool:
        """Return whether the § notes overlay (browse/compose) is active."""
        return self._notes is not None and self._notes.active

    @property
    def in_section_help_mode(self) -> bool:
        """Return whether the independent terminal § help sheet is active."""
        return self._section_help_active

    @property
    def in_bind_directory_mode(self) -> bool:
        """Return whether the § bind-directory overlay is active."""
        return self._bind_directory is not None and self._bind_directory.active

    @property
    def in_saved_command_search_mode(self) -> bool:
        """Return whether the project-aware ``§e`` search overlay is active."""
        return self._saved_command_search is not None and self._saved_command_search.active

    @property
    def wheel_capture_active(self) -> bool:
        """Return whether a § interaction currently needs vertical wheel input.

        Pointer devices are grabbed only for these wheel-navigable states; all
        other § modes leave normal mouse scrolling entirely to the desktop.
        """
        return (
            self._prompt_history_active
            or self._context.active
            or (
                self.in_review_mode
                and not self._review_input_passthrough()
                and getattr(self._review, "preparing_open", False) is not True
            )
            or self.in_saved_command_search_mode
            or (
            self._notes is not None and self._notes.wheel_navigation_active
            )
        )

    @property
    def buffer(self) -> str:
        """Return the active sequence or command-entry buffer."""
        if self._command_mode.active:
            return self._command_mode.buffer
        if self.in_saved_command_search_mode:
            return self._saved_command_search.query
        return self._context.buffer

    def consume_submitted_command(self) -> str | None:
        """Return and clear the command submitted from the colored overlay.

        Returns:
            The submitted command string, or ``None`` when none is pending.
        """
        return self._command_mode.consume_submitted_command()

    def set_api_command_executor(self, executor: ApiCommandExecutor) -> None:
        """Register the API-command executor used by the drain step."""
        self._api_command_executor = executor

    def drain_api_command(self, ui) -> None:
        """Apply a finished API-command generation on the hotkey thread."""
        if self._api_command_executor is not None:
            self._api_command_executor.drain(ui)

    def set_api_command_status(self, status: str) -> None:
        """Update the in-overlay status line for an active api_command prompt."""
        self._command_mode.set_status(status)

    def finish_api_command_overlay(self) -> None:
        """Close the api_command overlay after generation completes."""
        self._command_mode.finish_awaiting()

    def _flush_captured(self) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Replay captured key codes when no binding matches.

        Returns:
            A decision tuple carrying the captured key codes to replay to the OS.
        """
        # The section trigger that opened the capture is never replayed: the
        # user pressed it as a hotkey prefix, not as text, so emitting it types
        # a literal § into the focused app on every aborted capture.
        captured = [
            keycode
            for keycode in self._context.captured_keycodes
            if not self._is_section_keycode(keycode)
        ]
        self.log_entry(
            "event_router.py__flush_captured",
            captured=captured,
            dropped_section_triggers=len(self._context.captured_keycodes) - len(captured),
        )
        self._reset()
        return False, None, captured if captured else None

    def _matching_bindings(self) -> list[HotkeyBinding]:
        """Return bindings that match the current buffer prefix.

        Returns:
            Bindings whose sequence starts with the current capture buffer.
        """
        return [binding for binding in self.bindings if binding.sequence.startswith(self._context.buffer)]

    def _reset(self) -> None:
        """Clear capture state, invalidate pending help, and hide the overlay.

        Parameters: self - event router.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        view = getattr(self, "_async_section_help", None)
        if self._review is not None and getattr(self._review, "preparing_open", False) is True:
            self._review.close()
        if view is not None:
            view.close()
        self.log_entry("event_router.py__reset")
        if self._pending_focused_prompt_copy_title is not None:
            self._pending_focused_prompt_copy_title = None
            self._pending_prompt_copy_session_id = ""
            self._hide_focused_prompt_copy_popup()
        self._section_help_active = False
        self._section_help_page = 0
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        if self._command_mode.active:
            self._command_mode.reset()
        elif self._notes is not None and self._notes.active:
            self._notes.reset()
        elif self._bind_directory is not None and self._bind_directory.active:
            self._bind_directory.reset()
        elif self._saved_command_search is not None and self._saved_command_search.active:
            self._saved_command_search.reset()
        elif self.show_sequence_overlay:
            self.overlay.hide()
        print(None)

    def _handle_enter(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Accept the highlighted suggestion on Enter, else forward the key.

        While a prefix is being narrowed with the live suggestion list on screen,
        Enter accepts the highlighted binding exactly like Right does (falling
        back to the top hit when the user has not moved the highlight). Otherwise
        Enter is forwarded immediately, cancelling any active capture so it never
        has interception side effects.

        Args:
            event: The Enter key event to inspect.

        Returns:
            A decision executing the highlighted suggestion, or forwarding Enter.
        """
        if (
            event.value == 1
            and self._context.active
            and self._context.buffer
            and self.show_sequence_overlay
        ):
            suggestions = self._displayed_suggestions()
            if suggestions:
                index = min(self._context.selection or 0, len(suggestions) - 1)
                self.log_entry("event_router.py__handle_enter_select", index=index)
                return self._complete_sequence(suggestions[index])
        if self._context.active:
            self._reset()
        return self._forward(event)

    def _handle_backspace(self, event: InputEvent) -> tuple[bool, HotkeyBinding | None, list[int] | None]:
        """Forward Backspace key events immediately to avoid swallowed deletion.

        Args:
            event: The Backspace key event to forward.

        Returns:
            A decision tuple forwarding Backspace after cancelling capture.
        """
        if self._context.active:
            self._reset()
        return self._forward(event)

    def _is_enter_keycode(self, keycode: int) -> bool:
        """Return True when the provided keycode represents either Enter key.

        Args:
            keycode: The evdev key code to test.

        Returns:
            ``True`` for the main or keypad Enter key codes.
        """
        return keycode in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)

    def _is_backspace_keycode(self, keycode: int) -> bool:
        """Return True when the provided keycode represents Backspace.

        Args:
            keycode: The evdev key code to test.

        Returns:
            ``True`` for the Backspace key code.
        """
        return keycode == ecodes.KEY_BACKSPACE

    @property
    def in_review_mode(self) -> bool:
        """Return whether the worktree code-review overlay is active."""
        return self._review is not None and self._review.active

    def _is_section_trigger(self, event: InputEvent) -> bool:
        """Return whether an event's key is a configured § trigger.

        Matches either a configured section keycode or a key whose translated
        character is one of the configured section characters, so layouts that
        move § keep working.

        Args:
            event: The evdev key event to inspect.

        Returns:
            ``True`` when the event's key opens a § capture.
        """
        if event.code in self.section_keycodes:
            return True
        char = self.translator.keycode_to_char(event.code)
        return bool(char and char in self.section_chars)

    def _is_section_keycode(self, keycode: int) -> bool:
        """Return True when the keycode matches any configured section key codes.

        Args:
            keycode: The evdev key code to test.

        Returns:
            ``True`` when the code is one of the configured section key codes.
        """
        return keycode in self.section_keycodes
