"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): constants.

The facade project_unpushed.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Literal, Sequence
from ..debug_logger import DebugLogger
from ..overlay.notes_display import format_visibility_indicator

import importlib as _importlib


def _facade():
    """Return the facade module notes.project_unpushed (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.project_unpushed module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'project_unpushed')


# Re-compute a path's unpushed count at most this often while the notes list
# stays open, so navigation/autorepeat never spins Git on every paint.
_UNPUSHED_TTL_SECONDS = 30.0

# Visibility classification needs network (``gh``); cache longer than unpushed
# counts and never cold-fill on the hotkey thread.
_VISIBILITY_TTL_SECONDS = 120.0

# Cap a single Git lookup so a stuck subprocess cannot freeze the worker.
_GIT_TIMEOUT_SECONDS = 1.0

# Visibility / push may need network; still capped so a hung gh cannot hang forever.
_GH_TIMEOUT_SECONDS = 8.0

_PUSH_TIMEOUT_SECONDS = 120.0

# Cap preview commit lines so a huge ahead set still fits a popup.
_PREVIEW_COMMIT_LIMIT = 40

VisibilityKind = Literal["private", "public", "unknown"]

PushGate = Literal["private_direct", "public_preview", "nothing"]

__all__ = [
    "LocalBranchPushTarget",
    "ProjectUnpushedCache",
    "ProjectVisibilityCache",
    "UnpushedCommit",
    "UnpushedPushCandidate",
    "UnpushedPushPlan",
    "VisibilityKind",
    "build_local_branch_push_plan",
    "build_unpushed_push_plan",
    "classify_repo_visibility",
    "compute_local_only_count",
    "compute_off_main_count",
    "compute_unpushed_count",
    "format_public_push_preview",
    "format_push_result_body",
    "list_local_branch_push_targets",
    "list_unpushed_commits",
    "parse_github_slug",
    "push_unpushed_repos",
    "repo_display_identity",
]

