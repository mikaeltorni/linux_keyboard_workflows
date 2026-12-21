"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/workspace_runtime.py (SRP split): constants.

The facade workspace_runtime.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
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
from ..agent_monitor.mapper import select_direct_registry_entries_by_note_id
from ..agent_window_icons import agent_key_for_argv, ensure_agent_window_icon
from .kitty_outline import resolve_kitty_targets_for_tmux
from .primary_monitor import default_placement_monitor
from .acc_projects import effective_workspace
from .workspace_monitor_placement import (
    apply_workspace_monitor_placement,
    monitor_label,
    normalize_monitor,
    normalize_tile_mode,
    tile_label,
    tile_window_group,
)

import importlib as _importlib


def _facade():
    """Return the facade module notes.workspace_runtime (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.workspace_runtime module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'workspace_runtime')


KBW_WORKSPACE_ENV = "KBW_WORKSPACE"

KBW_MONITOR_ENV = "KBW_MONITOR"

KBW_TILE_ENV = "KBW_TILE"

WORKSPACE_WINDOW_TITLE_ENV = "KBW_WINDOW_TITLE"

KBW_IN_PROGRESS_NOTE_ID_ENV = "KBW_IN_PROGRESS_NOTE_ID"

# Outer terminals must not inherit a parent agent's identity: ACC treats it as
# a command typed in that agent's shell and replaces the supplied note link.
AGENT_OWNERSHIP_ENV_KEYS = (
    "ACC_FEATURE_KEY", "ACC_LABEL", "ACC_RUN_ID",
    "ACC_SESSION_RUN", "ACC_RAW_LAUNCH",
    "ACC_WORKFLOW_FILE",
)

WORKSPACE_COUNT = 10

_IDENTITY_LOG_LIMIT = 10

_TERMINAL_STARTUP_GRACE_SECONDS = 6.0

_TERMINAL_POLL_SECONDS = 0.25

_TERMINAL_STDERR_TAIL_CHARS = 400

_BOOT_ID_PATH = Path("/proc/sys/kernel/random/boot_id")

