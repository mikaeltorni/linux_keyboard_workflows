"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): maybe.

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


def _impl_EventRouter__maybe_launch_focused_transfer(self, keycode: int, target: dict[str, str] | None=None):
    """Launch ACC's focused-session transfer menu for bare ``F6``.

    The callback's contract is non-blocking: the default implementation
    defers the X11 title probe and ACC process spawn to a daemon worker, so
    this method only resets capture state and returns control to evdev.

    Parameters: self - key router; keycode - pressed key; target - optional hovered session.
    Returns: the key decision, or None when this action does not apply.
    """
    if (
        self._context.buffer
        or keycode != _facade().FOCUSED_TRANSFER_KEYCODE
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


def _impl_EventRouter__maybe_launch_stopped_batch_transfer(self, keycode: int):
    """Schedule the title-free STOPPED Codex batch picker for bare F7."""
    if (
        self._context.buffer
        or keycode != _facade().STOPPED_BATCH_TRANSFER_KEYCODE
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


def _impl_EventRouter__maybe_launch_focused_prompt_history(self, keycode: int, target: dict[str, str] | None=None):
    """Fetch the selected session's history and show Phrase's overlay.
    Parameters: self - key router; keycode - pressed key; target - optional hovered session.
    Returns: the key decision, or None when this action does not apply.
    """
    if (
        self._context.buffer
        or keycode != _facade().FOCUSED_PROMPT_HISTORY_KEYCODE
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


def _impl_EventRouter__maybe_run_window_note_action(self, keycode: int, target: dict[str, str] | None=None):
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
    action = _facade().WINDOW_NOTE_ACTION_KEYCODES.get(keycode)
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


def _impl_EventRouter__maybe_open_codex_instance(self, keycode: int, target: dict[str, str] | None=None):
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
    if keycode != _facade().FOCUSED_CODEX_INSTANCE_KEYCODE:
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


def _impl_EventRouter__maybe_open_notes(self, keycode: int):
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


def _impl_EventRouter__maybe_open_section_help(self, keycode: int):
    """Open terminal help for a bare section-key F1 sequence.

    Parameters: self - event router; keycode - key following the section prefix.
    Returns: a swallowed decision when opened, otherwise None.
    """
    if self._context.buffer or keycode != _facade().HELP_KEYCODE:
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


def _impl_EventRouter__maybe_open_bind_directory(self, keycode: int, target: dict[str, str] | None=None):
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
        decision = self._bind_directory.enter(target_path=path) if _facade().Path(path).is_absolute() else None
    else:
        decision = self._bind_directory.open_for_trigger(keycode)
    if decision is None:
        return None
    self._context.active = False
    self._context.buffer = ""
    self._context.captured_keycodes = []
    return decision


def _impl_EventRouter__maybe_navigate_suggestions(self, keycode: int):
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
    if keycode == _facade().ecodes.KEY_LEFT:
        return self._open_compose_from_capture()
    # Up/Down/Right operate on the visible list, so only act when it is shown.
    if not self.show_sequence_overlay:
        return None
    if keycode not in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN, _facade().ecodes.KEY_RIGHT):
        return None
    suggestions = self._displayed_suggestions()
    if not suggestions:
        # No hits to move to or select; swallow so the arrow neither reaches
        # the focused app nor flushes the in-progress sequence.
        return False, None, None
    last = len(suggestions) - 1
    if keycode == _facade().ecodes.KEY_RIGHT:
        index = min(self._context.selection or 0, last)
        self.log_entry(
            "event_router.py__maybe_navigate_suggestions_select", index=index
        )
        return self._complete_sequence(suggestions[index])
    # The top row is highlighted by default (selection 0), so arrows move
    # relative to it and wrap around the ends of the list.
    current = self._context.selection if self._context.selection is not None else 0
    if keycode == _facade().ecodes.KEY_DOWN:
        self._context.selection = current + 1 if current < last else 0
    else:
        self._context.selection = current - 1 if current > 0 else last
    self.overlay.update(self._render_overlay(self._matching_bindings()))
    return False, None, None


def _impl_EventRouter__maybe_navigate_suggestions_wheel(self, direction: WheelDirection):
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


def _impl_EventRouter__maybe_open_todo_quick_compose(self):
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


def _impl_EventRouter__maybe_open_global_brain_dump(self, event: InputEvent):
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
        or event.code != _facade().BRAIN_DUMP_GLOBAL_KEYCODE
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


def _impl_EventRouter__maybe_handle_queued_review_hint(self, event: InputEvent):
    """Route only bare F5 and observe Escape while a queue hint is visible.

    Parameters: self - hotkey router; event - incoming keyboard event.
    Returns: whether the queue action consumed the key.
    """
    print(f"self={object.__repr__(self)} event={event}")
    if event.value != 1 or event.code not in (_facade().ecodes.KEY_ESC, _facade().notes_keymap.QUEUED_REVIEW_OPEN_KEYCODE):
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


def _impl_EventRouter__maybe_handle_console_function_key(self, event: InputEvent):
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
    action = _facade().notes_keymap.console_function_key_action(event.code)
    if action is None:
        return None
    target = self._acc_hover_target if _facade().time.monotonic() < self._acc_hover_expiry else {}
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


