"""Workspace-aware terminal and tmux helpers for project-linked note work.

The notes UI records a workspace on each project tag. This module keeps all
desktop and tmux subprocesses behind injectable helpers so the evdev hotkey
thread only schedules work and never waits on a window manager or terminal.

Done-path session cleanup deactivates the linked ACC tmux session **and**
closes the specific Kitty OS window that was attached to it (resolved from the
live attach client's Kitty env / platform window id while the session is still
identifiable). Benching uses the same window resolution but closes only the
Kitty window, leaving the tmux session alive for a later reopen. Missing
tooling or an unresolvable window soft-fails with a log warning; the note move
to Done or bench still succeeds.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from ..agent_monitor.launches import select_direct_registry_entries_by_note_id
from ..agent_window_icons import agent_key_for_argv, ensure_agent_window_icon
from .kitty_targets import resolve_kitty_targets_for_tmux
from .primary_monitor import default_placement_monitor
from .acc_projects import effective_workspace
from .workspace_monitor_placement import (
    apply_workspace_monitor_placement,
    monitor_label,
    normalize_monitor,
    normalize_tile_mode,
    schedule_window_retile_after_close,
    tile_label,
    tile_window_group,
    tile_window_group_after_close,
)

from .workspace_runtime_await import _await_terminal_startup, _close_stderr_sink, _deactivate_tmux_and_close_window, build_workspace_launch_env, claim_startup_open_for_boot, close_platform_window, close_tmux_attached_window, current_workspace, deactivate_session_by_id
from .workspace_runtime_constants import AGENT_OWNERSHIP_ENV_KEYS, KBW_IN_PROGRESS_NOTE_ID_ENV, KBW_MONITOR_ENV, KBW_TILE_ENV, KBW_WORKSPACE_ENV, WORKSPACE_COUNT, WORKSPACE_WINDOW_TITLE_ENV, _BOOT_ID_PATH, _IDENTITY_LOG_LIMIT, _TERMINAL_POLL_SECONDS, _TERMINAL_STARTUP_GRACE_SECONDS, _TERMINAL_STDERR_TAIL_CHARS
from .workspace_runtime_deactivate import _default_attached, _default_boot_id, _default_close_window, _default_has_session, _default_kill_tmux, _default_launch_window, _default_resolve_window, _default_session_rows, _default_startup_marker_path, _move_window_to_desktop, deactivate_session_by_note_id, has_tmux_session, launch_terminal_window, move_window_to_workspace, normalize_workspace, open_live_in_progress_sessions
from .workspace_runtime_outer import _outer_environment, _read_stderr_tail, _report_launch_failure, _spawn_terminal, _terminal_commands, _terminal_stderr_sink, _watch_terminal_launch, place_window_in_workspace, read_session_registry_rows, resolve_tmux_kitty_platform_window_id, run_terminal_placement, switch_to_workspace
from .workspace_runtime_window import _window_ids_for_pid, workspace_label

