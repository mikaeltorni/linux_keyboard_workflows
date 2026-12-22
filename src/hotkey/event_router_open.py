"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): open.

The facade event_router.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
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
from .desktop_shortcuts import desktop_key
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

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.event_router (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.event_router module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'event_router')


def _impl_EventRouter_reset_after_input_loss(self, *, reason: str):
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


def _impl_EventRouter_open_acc_session_close(self, tmux_name: str):
    """Open the F4 close flow for the explicitly selected taskbar terminal.

    Parameters: self - key router; tmux_name - exact registered terminal.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} tmux_name={tmux_name}")
    if self._review is not None and not self._context.active and not self._review.active:
        self._review.open_for_title(tmux_name, tmux_name=tmux_name)
    print(None)


def _impl_EventRouter_open_queued_push_review(self):
    """Forward the taskbar batch gesture to the review owner.

    Parameters: self - keyboard input dispatcher.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    if self._notes is not None and not self._context.active:
        self._notes.open_queued_push_review()
    print(None)


def _impl_EventRouter_open_acc_session_review(self, outline_id: str):
    """Route one ACC frame request to the review entrypoint.

    Parameters: self - input handler; outline_id - stable ACC frame identity.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} outline_id={outline_id}")
    if self._notes is not None and not self._context.active:
        self._notes.open_acc_session_review(outline_id)
    print(None)


def _impl_EventRouter_queue_github_activity_poll_complete(self, entries):
    """Queue a completed scan for repaint on the input loop."""
    if self._notes is not None:
        self._notes.queue_github_activity_poll_complete(entries)


def _impl_EventRouter_request_focused_note_refresh(self):
    """Queue a notes repaint after the active-window mapping changes."""
    if self._notes is not None:
        self._notes.request_focused_note_refresh()


def _impl_EventRouter_request_agent_monitor_refresh(self):
    """Queue a browse refresh after background agent-status changes."""
    if self._notes is not None:
        self._notes.request_agent_monitor_refresh()


def _impl_EventRouter_route(self, event: InputEvent):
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
    wheel_direction = _facade().parse_wheel_direction(event)
    if wheel_direction is not None:
        if self._modifiers.meta_pressed:
            return True, None, None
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
    if _facade()._is_pointer_button_event(event):
        self._modifiers.note_forwarded(event)
        return True, None, None

    # Non-key events are always forwarded
    if event.type != _facade().ecodes.EV_KEY:
        return True, None, None

    self._modifiers.observe(event)
    question = self._context.question
    if desktop_key(event, self._modifiers, self.in_notes_mode,
                   self.in_review_mode or question.editing, self._acc_hover_target):
        return self._forward(event)
    # A repeat from a key already captured before Super must not navigate
    # the overlay or be delivered as a desktop press without its key-down.
    if event.value == 2 and self._modifiers.meta_pressed:
        return False, None, None
    if question.consume(event, self._modifiers, self.translator):
        return False, None, None

    if (
        event.value == 1
        and event.code in (_facade().ecodes.KEY_ESC, _facade().notes_keymap.QUEUED_REVIEW_OPEN_KEYCODE)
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
        if event.code == _facade().ecodes.KEY_ESC and event.value == 1:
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
        elif event.value == 1 and event.code == _facade().ecodes.KEY_ESC:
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


def _impl_EventRouter__route_review(self, event):
    """Keep review navigation and the shared question shortcut together.
    Parameters: self - router, event - observed review key.
    Returns: routing decision.

    Silent on the input thread.
    """
    if event.code == _facade().notes_keymap.CODE_QUESTION_KEYCODE:
        decision = self._maybe_handle_console_function_key(event)
        if decision is not None:
            return decision
    if event.value == 0:
        if self._modifiers.is_forwarded_down(event.code):
            return self._forward(event)
        return False, None, None
    if event.value == 2 and event.code not in {
        _facade().ecodes.KEY_UP,
        _facade().ecodes.KEY_DOWN,
        _facade().ecodes.KEY_PAGEUP,
        _facade().ecodes.KEY_PAGEDOWN,
    }:
        return False, None, None
    modifiers = self._modifiers
    if (event.code in notes_keymap.REVIEW_SKIP_KEYS
            and modifiers.alt_down == notes_keymap.REVIEW_SKIP_MODIFIERS
            and not (modifiers.ctrl_pressed or modifiers.shift_down or modifiers.meta_pressed)):
        return self._review.skip_walkthrough()
    if (
        event.code in notes_keymap.REVIEW_SKIP_KEYS
        and modifiers.alt_down == notes_keymap.REVIEW_SKIP_MODIFIERS
        and modifiers.ctrl_pressed
        and not (modifiers.shift_down or modifiers.meta_pressed)
        and self._review.queue_skip_enabled()
    ):
        return self._review.skip_queue()
    return self._review.handle_key(
        event.code,
        shift_down=bool(self._modifiers.shift_down),
        ctrl_down=self._modifiers.ctrl_pressed,
        alt_down=self._modifiers.alt_pressed,
    )


def _impl_EventRouter__review_input_passthrough(self):
    """Return whether the visible review result should not capture input."""
    review = self._review
    return (
        review is not None
        and review.active
        and getattr(review, "input_passthrough", False) is True
    )


def _impl_EventRouter__render_focused_prompt_history(self):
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
            f"{_facade().PROMPT_HISTORY_COUNTER_ROW_MARKER}… {above} "
            f"{above_unit} available above"
        )
    lines.extend(rows)
    if below:
        below_unit = "line" if below == 1 else "lines"
        lines.append(
            f"{_facade().PROMPT_HISTORY_COUNTER_ROW_MARKER}… {below} {below_unit} below"
        )
    lines.extend([
        "", "Ctrl+↑/↓ block  ↑/↓ wheel  PgUp/PgDn page  F3 "
        + ("split code" if self._prompt_history_merge_adjacent else "merge code")
        + "  Esc close",
    ])
    result = '\n'.join(lines)
    print(result)
    return result


def _impl_EventRouter__queue_section_help_update(self):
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


def _impl_EventRouter__render_section_help(self):
    """Render the current page of terminal-only § help."""
    return _facade().render_terminal_help_page(
        self._section_help_page,
        self._section_help_row_budget(),
    )


def _impl_EventRouter__open_compose_from_capture(self):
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


def _impl_EventRouter__render_overlay(self, matching_bindings: list[HotkeyBinding]):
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


def _impl_EventRouter__reset(self):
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


