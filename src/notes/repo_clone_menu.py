"""GitHub clone browser: remote list, local/link status, clone plan, favourites.

The projects menu (P) opens a clone submenu that lists remote repositories for
one or more GitHub owners. Each row merges remote metadata with:

* whether a checkout already exists under the projects folder (``~/projects``)
* whether any project tag is already linked to that checkout path

Rows sort by last remote activity (newest first) and reuse the notes/projects
relative-age helpers for display. Cloning always targets the repository's
primary/default branch only (``main`` / ``master`` / whatever GitHub reports).

All network and filesystem work is injectable so the hotkey/evdev thread never
blocks on ``gh`` or ``git clone``. Favourite owners and the remote-list cache
live in small local JSON files (not the shared notes document) so concurrent
checkouts are not affected and note bodies stay untouched.

The remote list is cached per owner so reopening the menu is instant; relative
ages still recompute from cached activity timestamps against the wall clock.
A full network refresh (with live progress) runs on cache miss, expiry, or an
explicit reload (R).

Components:
    - RemoteRepoInfo: One remote repository from GitHub.
    - CloneMenuRow: Remote + local checkout + project-link status + ages.
    - ClonePlanItem: One planned clone (or skip) for a selected row.
    - CloneFetchProgress: Live progress for the off-thread list fetch.
    - list_owner_repos / build_clone_menu_rows / plan_clones: pure pipeline.
    - Per-owner disk cache for remote metadata (config dir).
    - Favourite-owner read/write helpers (config dir, not notes.json).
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

from .repo_clone_menu_CloneFetchProgress import CloneFetchProgress
from .repo_clone_menu_CloneMenuRow import CloneMenuRow
from .repo_clone_menu_ClonePlanItem import ClonePlanItem
from .repo_clone_menu_GitCloneProgress import GitCloneProgress
from .repo_clone_menu_RemoteRepoInfo import RemoteRepoInfo
from .repo_clone_menu_add import _checkout_github_slug, _clone_streaming, _emit_progress, add_favourite_owner, age_seconds_from_epoch, build_clone_menu_rows, cache_is_fresh, clone_repo_primary_branch, favourite_owners_path, format_clone_fetch_progress_line, format_git_progress_bar, format_status_markers
from .repo_clone_menu_constants import CLONE_REPO_CACHE_TTL_SECONDS, DEFAULT_OWNER, ProgressCallback, _FAVOURITES_FILE_NAME, _FAVOURITES_KEY, _FUTURE_SKEW_SECONDS, _GIT_PROGRESS_RE, _GRAPHQL_PAGE_SIZE, _IO_TIMEOUT_SECONDS, _LAST_OWNER_KEY, _MAX_SANE_AGE_SECONDS, _REPO_CACHE_FETCHED_AT_KEY, _REPO_CACHE_FILE_NAME, _REPO_CACHE_OWNERS_KEY, _REPO_CACHE_REPOS_KEY, _REPO_LIST_LIMIT, __all__
from .repo_clone_menu_format import _list_owner_repos_cli, _list_owner_repos_graphql, format_clone_row_label, format_row_age_suffixes, index_linked_project_paths, index_local_checkouts, index_local_checkouts_detailed, list_owner_repos
from .repo_clone_menu_list import list_owners_repos, normalize_owner, overall_clone_percent, parse_git_clone_progress_line, parse_iso_to_epoch, parse_remote_repo_payload, plan_clones, read_favourite_owners, read_last_owner, read_owner_repo_cache, remote_repo_from_dict, remote_repo_to_dict
from .repo_clone_menu_remove import remove_favourite_owner, repo_cache_path, resolve_local_checkout, suggest_project_label, suggest_project_name, write_favourite_owners, write_last_owner, write_owner_repo_cache

