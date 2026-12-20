"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): constants.

The facade repo_clone_menu.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence
from ..command_usage_store import format_relative_age
from ..debug_logger import DebugLogger
from ..overlay.notes_display import format_commit_age_suffix, format_progress_bar
from .dupecheck_settings import config_dir
from .project_unpushed import parse_github_slug

import importlib as _importlib


def _facade():
    """Return the facade module notes.repo_clone_menu (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.repo_clone_menu module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'repo_clone_menu')


# Default GitHub owner shown when the clone menu opens for the first time.
DEFAULT_OWNER = "mikaeltorni"

# Cap how many remotes we pull per owner so a huge org cannot freeze the UI.
_REPO_LIST_LIMIT = 200

# Seconds before abandoning a single ``gh`` / ``git`` subprocess.
_IO_TIMEOUT_SECONDS = 45.0

# How long a cached owner remote list stays fresh. Within this window the menu
# opens from disk only (ages still advance via wall-clock vs stored epochs);
# after it expires the next open re-fetches from GitHub with a progress bar.
CLONE_REPO_CACHE_TTL_SECONDS = 30 * 60

# Settings file under the phrase-automation config directory.
_FAVOURITES_FILE_NAME = "clone_owners.json"

_FAVOURITES_KEY = "favourites"

_LAST_OWNER_KEY = "last_owner"

# Disk cache of remote lists keyed by owner (separate from favourites).
_REPO_CACHE_FILE_NAME = "clone_repos_cache.json"

_REPO_CACHE_OWNERS_KEY = "owners"

_REPO_CACHE_FETCHED_AT_KEY = "fetched_at"

_REPO_CACHE_REPOS_KEY = "repos"

# GraphQL page size when listing an owner's repositories.
_GRAPHQL_PAGE_SIZE = 100

# Optional progress hook: invoked off the hotkey thread during network listing.
ProgressCallback = Callable[["CloneFetchProgress"], None]

# Reject ages that would render as multi-decade noise (corrupt cache/API stamps
# near epoch 0 or raw millisecond values mis-read as seconds).
_MAX_SANE_AGE_SECONDS = 40 * 365 * 24 * 3600.0

# Reject timestamps more than a day in the future (clock skew allowance).
_FUTURE_SKEW_SECONDS = 86_400.0

# Git progress lines look like:
#   "Receiving objects:  45% (1234/2500), 1.20 MiB | 500.00 KiB/s"
#   "Resolving deltas:  80% (400/500), done."
#   "remote: Counting objects: 100% (50/50), done."
_GIT_PROGRESS_RE = re.compile(
    r"^(?:remote:\s*)?"
    r"(?P<stage>"
    r"Counting objects|Compressing objects|Receiving objects|Resolving deltas"
    r"|Filtering content|Updating files|Checking out files"
    r")"
    r":\s*(?P<percent>\d+)%"
    r"(?:\s*\((?P<detail>[^)]*)\))?"
    r"(?P<rest>.*)$",
    re.IGNORECASE,
)

__all__ = [
    "DEFAULT_OWNER",
    "CLONE_REPO_CACHE_TTL_SECONDS",
    "RemoteRepoInfo",
    "CloneMenuRow",
    "ClonePlanItem",
    "CloneFetchProgress",
    "parse_iso_to_epoch",
    "age_seconds_from_epoch",
    "normalize_owner",
    "parse_remote_repo_payload",
    "remote_repo_to_dict",
    "remote_repo_from_dict",
    "repo_cache_path",
    "read_owner_repo_cache",
    "write_owner_repo_cache",
    "cache_is_fresh",
    "format_clone_fetch_progress_line",
    "list_owner_repos",
    "list_owners_repos",
    "index_local_checkouts",
    "index_local_checkouts_detailed",
    "resolve_local_checkout",
    "index_linked_project_paths",
    "build_clone_menu_rows",
    "plan_clones",
    "clone_repo_primary_branch",
    "GitCloneProgress",
    "parse_git_clone_progress_line",
    "overall_clone_percent",
    "suggest_project_label",
    "suggest_project_name",
    "format_git_progress_bar",
    "format_status_markers",
    "format_row_age_suffixes",
    "format_clone_row_label",
    "favourite_owners_path",
    "read_favourite_owners",
    "read_last_owner",
    "write_favourite_owners",
    "add_favourite_owner",
    "remove_favourite_owner",
    "write_last_owner",
]

