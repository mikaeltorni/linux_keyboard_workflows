"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): fetch.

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
    run = runner or _facade().subprocess.run
    binary = _facade().Path.home() / ".local" / "bin" / "agent-command-center"
    command = str(binary) if binary.is_file() else _facade().shutil.which("agent-command-center")
    if not command:
        return "agent-command-center is not installed."
    env = _facade().os.environ.copy()
    local_bin = str(_facade().Path.home() / ".local" / "bin")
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
    except _facade().subprocess.TimeoutExpired:
        return "Listing worktrees timed out."
    text = str(getattr(result, "stdout", "") or "").strip()
    if int(getattr(result, "returncode", 0) or 0) != 0:
        err = str(getattr(result, "stderr", "") or "").strip()
        return text or err or "Could not list worktrees."
    return text or "No linked worktrees."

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
        instant = _facade().datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=_facade().timezone.utc)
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
    return event.type == _facade().ecodes.EV_KEY and _facade().ecodes.BTN_MISC <= event.code <= _facade().ecodes.BTN_TASK

