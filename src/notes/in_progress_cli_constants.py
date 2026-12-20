"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/in_progress_cli.py (SRP split): constants.

The facade in_progress_cli.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any
from ..debug_logger import DebugLogger
from ..keyboard_passthrough import (
    disable_keyboard_passthrough,
    enable_keyboard_passthrough,
)
from .browse_filter import FILTER_NONE, BrowseFilterState
from .git_sync import NotesGitConfig, NotesGitSync
from .notes_store import NotesStore
from .session_working_copy import (
    flush_session_working_copy,
    resolve_session_working_copy_path,
    seed_session_working_copy,
)

import importlib as _importlib


def _facade():
    """Return the facade module notes.in_progress_cli (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.in_progress_cli module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'in_progress_cli')


IN_PROGRESS_COLLECTION = "in_progress_notes"

PHRASE_AUTOMATION_NOTES_FILE_ENV = "PHRASE_AUTOMATION_NOTES_FILE"

# How long the identifier dialog may stay open before failing closed.
_PROJECT_IDENTIFIER_DIALOG_TIMEOUT_S = 600

# Jump sequences after § must stay short and alphanumeric.
_JUMP_SEQUENCE_RE = re.compile(r"[^a-z0-9]+")

# Callback: (absolute path to bind, suggested basename) -> typed identifier or None.
PromptProjectIdentifier = Callable[[str, str], str | None]

# Back-compat alias used by older tests/callers that still pass confirm_add_project.
ConfirmAddProject = PromptProjectIdentifier

RandomColor = Callable[[], tuple[int, int, int]]

