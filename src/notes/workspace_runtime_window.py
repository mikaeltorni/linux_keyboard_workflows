"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/workspace_runtime.py (SRP split): window.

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


def workspace_label(workspace: int | None) -> str:
    """Return the compact task/menu label for an optional workspace."""
    return f"W{workspace}" if workspace is not None else ""

def _window_ids_for_pid(
    pid: int,
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger=None,
) -> list[str]:
    """Return mapped X11 window ids owned by one process id."""
    executable_lookup = which or _facade().shutil.which
    xdotool = executable_lookup("xdotool")
    if not pid or not xdotool:
        return []
    search = [xdotool, "search", "--sync", "--pid", str(pid)]
    try:
        result = run(
            search,
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, _facade().subprocess.TimeoutExpired) as error:
        if logger is not None:
            logger.warn(
                "workspace_runtime.py:window_search_failed",
                pid=pid,
                error=str(error),
            )
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]

