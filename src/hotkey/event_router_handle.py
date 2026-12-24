"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): handle.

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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "event_router")


def _impl_EventRouter__maybe_start_capture(self, event: InputEvent):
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


def _impl_EventRouter__handle_wheel_event(self, direction: WheelDirection):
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
        ctrl_only = (self._modifiers.ctrl_pressed and not self._modifiers.alt_pressed
                     and not self._modifiers.shift_down)
        if ctrl_only and self._review.scroll_worktrees(direction):
            return False, None, None
        return self._review.handle_key(
            _facade().ecodes.KEY_DOWN if direction == "down" else _facade().ecodes.KEY_UP,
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


def _impl_EventRouter__maybe_open_notes_wheel(self, direction: WheelDirection):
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


def _impl_EventRouter__maybe_open_review(self, keycode: int):
    """Open worktree review when plain Right follows the bare section key.

    Holding Ctrl forces a review even for projects tagged with vibe mode,
    which otherwise skip the code reviewer. Alt is still reserved (it drives
    the Alt+←/→ project selection once the review is open) and never opens
    the overlay on its own.
    """
    if (
        self._review is None
        or self._context.buffer
        or keycode != _facade().ecodes.KEY_RIGHT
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


def _impl_EventRouter__maybe_open_review_for_kitty_title(self, keycode: int, target: dict[str, str] | None=None):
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
        or keycode != _facade().FOCUSED_REVIEW_KEYCODE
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


def _impl_EventRouter__handle_focused_prompt_copy_confirmation(self, event: InputEvent):
    """Resolve or cancel the selected-agent prompt-copy confirmation.

    Parameters: self - key router; event - incoming keyboard event.
    Returns: the input decision, or None without a pending confirmation.
    """
    title = self._pending_focused_prompt_copy_title
    if title is None:
        return None
    if event.value == 0 and self._modifiers.is_forwarded_down(event.code):
        return self._forward(event)
    if event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER) and event.value == 1:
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
    if event.code == _facade().ecodes.KEY_ESC and event.value == 1:
        self._pending_focused_prompt_copy_title = None
        self._pending_prompt_copy_session_id = ""
        self._hide_focused_prompt_copy_popup()
        self.log_entry("event_router.py__cancel_focused_prompt_copy")
        return False, None, None
    return False, None, None


def _impl_EventRouter__hide_focused_prompt_copy_popup(self):
    """Hide the confirmation surface used by focused prompt copy."""
    overlay = self._confirm_overlay or self.overlay
    overlay.hide()


def _impl_EventRouter__maybe_launch_focused_prompt_copy(self, keycode: int, target: dict[str, str] | None=None):
    """Start the non-destructive prompt-copy flow for F5.
    Parameters: self - key router; keycode - pressed key; target - optional hovered session.
    Returns: the key decision, or None when this action does not apply.
    """
    if (
        self._context.buffer
        or keycode != _facade().FOCUSED_PROMPT_COPY_KEYCODE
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


def _impl_EventRouter__jump_focused_prompt_history(self, direction: int):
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


def _impl_EventRouter__handle_focused_prompt_history(self, event: InputEvent):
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
    if event.code == _facade().ecodes.KEY_ESC and event.value == 1:
        self._close_focused_prompt_history()
    elif event.code == _facade().PROMPT_HISTORY_MERGE_KEYCODE and event.value == 1:
        self._toggle_focused_prompt_history_merge()
    elif event.code in _facade().PROMPT_HISTORY_ARROW_DIRECTIONS:
        direction = _facade().PROMPT_HISTORY_ARROW_DIRECTIONS[event.code]
        if self._modifiers.ctrl_pressed:
            self._jump_focused_prompt_history(direction)
        else:
            self._scroll_focused_prompt_history(direction)
    elif event.code in (_facade().ecodes.KEY_PAGEDOWN, _facade().ecodes.KEY_PAGEUP):
        self._scroll_focused_prompt_history(
            self._prompt_history_page_rows if event.code == _facade().ecodes.KEY_PAGEDOWN
            else -self._prompt_history_page_rows
        )
    elif event.code == _facade().ecodes.KEY_HOME:
        self._scroll_focused_prompt_history(-len(self._prompt_history_lines))
    elif event.code == _facade().ecodes.KEY_END:
        self._scroll_focused_prompt_history(len(self._prompt_history_lines))
    result = (False, None, None)
    print(result)
    return result


def _impl_EventRouter__handle_section_help(self, event: InputEvent):
    """Navigate or dismiss the terminal help sheet.

    Parameters: self - event router; event - received key event.
    Returns: the input routing decision.
    """
    if event.value != 1 and self._modifiers.is_forwarded_down(event.code):
        result = self._forward(event)
    elif event.value != 1:
        result = (False, None, None)
    elif event.code in (_facade().HELP_KEYCODE, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.log_entry("event_router.py_close_terminal_section_help", keycode=event.code)
        view = getattr(self, "_async_section_help", None)
        if view is not None:
            view.close()
        self._section_help_active = False
        self._section_help_page = 0
        self.overlay.hide()
        result = (False, None, None)
    elif event.code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        view = getattr(self, "_async_section_help", None)
        if view is not None and not view._running and view.pages:
            self._section_help_page = view.page
        delta = 1 if event.code == _facade().ecodes.KEY_RIGHT else -1
        self._section_help_page = max(0, self._section_help_page + delta)
        if view is not None and view.pages:
            self._section_help_page = min(self._section_help_page, view.pages - 1)
        self._queue_section_help_update()
        result = (False, None, None)
    else:
        result = (False, None, None)
    return result


def _impl_EventRouter_in_command_mode(self):
    """Return whether the colored command-entry overlay is active."""
    return self._command_mode.active or self._command_mode.awaiting


def _impl_EventRouter_in_notes_mode(self):
    """Return whether the § notes overlay (browse/compose) is active."""
    return self._notes is not None and self._notes.active


def _impl_EventRouter_in_section_help_mode(self):
    """Return whether the independent terminal § help sheet is active."""
    return self._section_help_active


def _impl_EventRouter_in_bind_directory_mode(self):
    """Return whether the § bind-directory overlay is active."""
    return self._bind_directory is not None and self._bind_directory.active


def _impl_EventRouter_in_saved_command_search_mode(self):
    """Return whether the project-aware ``§e`` search overlay is active."""
    return self._saved_command_search is not None and self._saved_command_search.active


def _impl_EventRouter__matching_bindings(self):
    """Return bindings that match the current buffer prefix.

    Returns:
        Bindings whose sequence starts with the current capture buffer.
    """
    return [binding for binding in self.bindings if binding.sequence.startswith(self._context.buffer)]


def _impl_EventRouter__handle_enter(self, event: InputEvent):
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


def _impl_EventRouter__handle_backspace(self, event: InputEvent):
    """Forward Backspace key events immediately to avoid swallowed deletion.

    Args:
        event: The Backspace key event to forward.

    Returns:
        A decision tuple forwarding Backspace after cancelling capture.
    """
    if self._context.active:
        self._reset()
    return self._forward(event)


def _impl_EventRouter__is_enter_keycode(self, keycode: int):
    """Return True when the provided keycode represents either Enter key.

    Args:
        keycode: The evdev key code to test.

    Returns:
        ``True`` for the main or keypad Enter key codes.
    """
    return keycode in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)


def _impl_EventRouter__is_backspace_keycode(self, keycode: int):
    """Return True when the provided keycode represents Backspace.

    Args:
        keycode: The evdev key code to test.

    Returns:
        ``True`` for the Backspace key code.
    """
    return keycode == _facade().ecodes.KEY_BACKSPACE


def _impl_EventRouter_in_review_mode(self):
    """Return whether the worktree code-review overlay is active."""
    return self._review is not None and self._review.active


def _impl_EventRouter__is_section_trigger(self, event: InputEvent):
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


def _impl_EventRouter__is_section_keycode(self, keycode: int):
    """Return True when the keycode matches any configured section key codes.

    Args:
        keycode: The evdev key code to test.

    Returns:
        ``True`` when the code is one of the configured section key codes.
    """
    return keycode in self.section_keycodes


