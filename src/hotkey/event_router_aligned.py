"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): aligned.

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


def _impl_EventRouter_attach_external_edit_wakeup(self, wakeup: Callable[[], None] | None):
    """Wire the notes controller to wake the hotkey thread after VS Code closes."""
    if self._notes is not None:
        self._notes.set_external_edit_wakeup(wakeup)


def _impl_EventRouter_clear_failed_jobs(self):
    """Forward the taskbar failed-jobs cleanup request to Notes push management.

    Parameters: self - keyboard input dispatcher.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    if self._notes is not None:
        self._notes.clear_failed_jobs()
    print(None)


def _impl_EventRouter_drain_external_edit_completion(self):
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


def _impl_EventRouter_drain_agent_monitor_refresh(self):
    """Apply a queued agent-monitor browse refresh on the hotkey thread."""
    if self._notes is not None:
        self._notes.drain_agent_monitor_refresh()


def _impl_EventRouter__forward(self, event: InputEvent):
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


def _impl_EventRouter__handle_desktop_section_shortcut(self, event: InputEvent):
    """Pass Super- or left-Alt-modified section triggers to the desktop.

    Args:
        event: Incoming key event after modifier state has been observed.

    A forwarded section key remains forwarded until its release, even if
    the desktop modifier is released first. Both configured keycodes and
    layout-translated section characters use the normal capture predicate.
    Other Super and Alt chords, including Notes model slots, retain routing.
    """
    if not (self._modifiers.meta_pressed
            or _facade().ecodes.KEY_LEFTALT in self._modifiers.alt_down
            or self._modifiers.is_forwarded_down(event.code)):
        return None
    if not self._is_section_trigger(event):
        return None
    if event.value == 1:
        self.log_entry("event_router.py_desktop_section_passthrough", keycode=event.code)
    return self._forward(event)


def _impl_EventRouter__handle_ctrl_section_shortcut(self, event: InputEvent):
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


def _impl_EventRouter__handle_enter_event(self, event: InputEvent):
    """Handle Enter key events with early return semantics.

    Args:
        event: The evdev key event to inspect.

    Returns:
        A decision tuple when the event is an Enter key, else ``None``.
    """
    if self._is_enter_keycode(event.code):
        return self._handle_enter(event)
    return None


def _impl_EventRouter__handle_backspace_event(self, event: InputEvent):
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


def _impl_EventRouter__handle_captured_event(self, event: InputEvent):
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
        if event.code == _facade().ecodes.KEY_LEFTCTRL or event.code == _facade().ecodes.KEY_RIGHTCTRL:
            self._modifiers.ctrl_down.discard(event.code)
            self._modifiers.ctrl_pressed = bool(self._modifiers.ctrl_down)
            if event.code == _facade().ecodes.KEY_LEFTCTRL:
                self._modifiers.left_ctrl_pressed = (
                    _facade().ecodes.KEY_LEFTCTRL in self._modifiers.ctrl_down
                )
            return self._forward(event)
        if event.code == _facade().ecodes.KEY_LEFTSHIFT or event.code == _facade().ecodes.KEY_RIGHTSHIFT:
            self._modifiers.shift_down.discard(event.code)
            return self._forward(event)
        return False, None, None

    # Modifier presses during capture are swallowed so chords such as
    # Ctrl+Left (quick-add in progress) can follow § without flushing first.
    if event.value == 1 and event.code in (
        _facade().ecodes.KEY_LEFTCTRL,
        _facade().ecodes.KEY_RIGHTCTRL,
        _facade().ecodes.KEY_LEFTSHIFT,
        _facade().ecodes.KEY_RIGHTSHIFT,
        _facade().ecodes.KEY_LEFTALT,
        _facade().ecodes.KEY_RIGHTALT,
    ):
        return False, None, None

    # Esc cancels an in-progress capture silently. Without this the Esc
    # press has no character, falls through to the flush path below, and
    # the flush replays the captured § trigger — typing a literal § (plus
    # a synthetic Esc) into the focused app on every cancel.
    if event.value == 1 and event.code == _facade().ecodes.KEY_ESC:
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
        and event.code == _facade().ecodes.KEY_LEFT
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
    if event.code in _facade().SECTION_WINDOW_NOTE_ACTION_KEYCODES:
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


def _impl_EventRouter__dismiss_review_result_for_section(self, event: InputEvent):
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


def _impl_EventRouter__arm_focused_prompt_copy(self, title: str, *, session_id: str=''):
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


def _impl_EventRouter__build_focused_prompt_history(self, prompts: list[str | dict[str, str]], error: str | None):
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
    now = _facade().datetime.now(_facade().timezone.utc)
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
                option = _facade().model_option_for("ca", model)
                settings.append(" ".join((option.label if option else model).split()))
            effort = turn.get("effort")
            if isinstance(effort, str) and effort.strip():
                settings.append(" ".join(effort.split()))
            if settings:
                settings_rows += 1
                prompt = f"{prompt} | {' '.join(settings)}"
        side = "\t" if role == "user" else ""
        marker = (
            _facade().HISTORY_USER_ROW_MARKER if role == "user"
            else _facade().HISTORY_FINISH_ROW_MARKER if role == "work" else ""
        )
        lines.extend(_facade().render_history_lines(
            prompt, self._prompt_history_width, marker, side, self._prompt_history_merge_adjacent,
        ))
        if isinstance(turn, dict) and isinstance(stamp := turn.get("at"), str) and stamp:
            if label := _facade()._format_history_timestamp(
                stamp, now, include_relative_age=role != "agent",
            ):
                if lines[-1].startswith(_facade().CODE_ROW_START):
                    lines.append(marker + side + _facade().format_history_timestamp_suffix(label))
                else:
                    lines[-1] += _facade().format_history_timestamp_suffix(label)
        previous_role = role
    result = lines, message_starts, settings_rows
    print(result)
    return result


def _impl_EventRouter__close_focused_prompt_history(self):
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


def _impl_EventRouter__displayed_suggestions(self):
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


def _impl_EventRouter__aligned_suggestion_lines(self, bindings: list[HotkeyBinding]):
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


def _impl_EventRouter__complete_sequence(self, binding: HotkeyBinding):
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
    if _facade()._is_acc_worktree_list_binding(binding):
        return self._show_acc_worktrees()
    self._reset()
    return False, binding, None


def _impl_EventRouter_buffer(self):
    """Return the active sequence or command-entry buffer."""
    if self._command_mode.active:
        return self._command_mode.buffer
    if self.in_saved_command_search_mode:
        return self._saved_command_search.query
    return self._context.buffer


def _impl_EventRouter_consume_submitted_command(self):
    """Return and clear the command submitted from the colored overlay.

    Returns:
        The submitted command string, or ``None`` when none is pending.
    """
    return self._command_mode.consume_submitted_command()


def _impl_EventRouter_drain_api_command(self, ui):
    """Apply a finished API-command generation on the hotkey thread."""
    if self._api_command_executor is not None:
        self._api_command_executor.drain(ui)


def _impl_EventRouter_finish_api_command_overlay(self):
    """Close the api_command overlay after generation completes."""
    self._command_mode.finish_awaiting()


def _impl_EventRouter__flush_captured(self):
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


