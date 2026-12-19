"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): remove.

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

from .repo_clone_menu_RemoteRepoInfo import RemoteRepoInfo


def repo_cache_path(path: str | Path | None = None) -> Path:
    """Return the JSON file holding per-owner remote list caches.

    Args:
        path: Optional explicit file path (tests, alternate profiles).
    """
    if path is not None:
        return _facade().Path(path)
    return _facade().config_dir() / _facade()._REPO_CACHE_FILE_NAME

def write_owner_repo_cache(
    owner: str,
    repos: Sequence[RemoteRepoInfo],
    path: str | Path | None = None,
    *,
    fetched_at: float | None = None,
    logger: Any = None,
) -> None:
    """Persist a remote list for ``owner``, preserving other owners' entries.

    Args:
        owner: GitHub login.
        repos: Remotes to store (activity timestamps included).
        path: Optional cache file path.
        fetched_at: Wall-clock epoch of this fetch; defaults to now.
        logger: Optional logger.
    """
    cleaned = _facade().normalize_owner(owner)
    settings_path = _facade().repo_cache_path(path)
    existing: dict[str, _facade().Any] = {}
    try:
        if settings_path.is_file():
            loaded = _facade().json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
    except (OSError, ValueError, TypeError, _facade().json.JSONDecodeError):
        existing = {}
    owners = existing.get(_facade()._REPO_CACHE_OWNERS_KEY)
    if not isinstance(owners, dict):
        owners = {}
    # Drop any case-variant of the same owner before rewrite.
    owners = {
        key: value
        for key, value in owners.items()
        if str(key).lower() != cleaned.lower()
    }
    stamp = _facade().time.time() if fetched_at is None else float(fetched_at)
    owners[cleaned] = {
        _facade()._REPO_CACHE_FETCHED_AT_KEY: stamp,
        _facade()._REPO_CACHE_REPOS_KEY: [_facade().remote_repo_to_dict(r) for r in repos],
    }
    existing[_facade()._REPO_CACHE_OWNERS_KEY] = owners
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        _facade().json.dumps(existing, indent=2) + "\n", encoding="utf-8"
    )
    if logger is not None:
        logger.file_log(
            "info",
            "repo_clone_menu.py:cache_written",
            path=str(settings_path),
            owner=cleaned,
            count=len(repos),
        )

def resolve_local_checkout(
    repo: RemoteRepoInfo,
    *,
    by_name: dict[str, str],
    by_slug: dict[str, str],
    projects_root: str | Path,
) -> str | None:
    """Return the absolute local path for ``repo`` when a checkout exists.

    Prefers the folder named like the repo under the projects root, then any
    top-level checkout whose ``origin`` slug matches ``owner/name``.

    Args:
        repo: Remote repository metadata.
        by_name: From :func:`index_local_checkouts_detailed`.
        by_slug: From :func:`index_local_checkouts_detailed`.
        projects_root: Projects folder (for basename preference).
    """
    by_folder = by_name.get(repo.name.lower())
    by_remote = by_slug.get(repo.full_name.lower())
    if by_folder and by_remote and by_folder != by_remote:
        # Prefer the path that sits at projects_root/<name>.
        root = _facade().Path(projects_root).expanduser()
        preferred = root / repo.name
        try:
            if preferred.resolve(strict=False) == _facade().Path(by_folder).resolve(strict=False):
                return by_folder
        except OSError:
            pass
        return by_folder
    return by_folder or by_remote

def suggest_project_label(repo_name: str) -> str:
    """Suggest a short ACC-style project identifier from a repo folder name.

    Examples: ``phrase_automation`` → ``PA``, ``agent_command_center`` → ``ACC``,
    ``webar-demo`` → ``WD``. Matches the short tags users type in project config
    (shown left of the color square).

    Args:
        repo_name: Short repository / folder name.

    Returns:
        1–4 character upper-case label, or ``""`` when empty.
    """
    text = (repo_name or "").strip()
    if not text:
        return ""
    parts = [p for p in _facade().re.split(r"[_\-\s.]+", text) if p]
    if len(parts) >= 2:
        initials = "".join(p[0] for p in parts if p[0].isalnum())
        return initials[:4].upper()
    alnum = "".join(c for c in text if c.isalnum())
    return alnum[:3].upper()

def suggest_project_name(repo_name: str) -> str:
    """Suggest a human project display name from a repo folder name.

    Args:
        repo_name: Short repository name.

    Returns:
        Title-cased words joined by spaces (``phrase_automation`` →
        ``Phrase Automation``).
    """
    text = (repo_name or "").strip()
    if not text:
        return ""
    parts = [p for p in _facade().re.split(r"[_\-\s.]+", text) if p]
    return " ".join(p[:1].upper() + p[1:] for p in parts)

def write_favourite_owners(
    owners: Sequence[str],
    path: str | Path | None = None,
    *,
    last_owner: str | None = None,
    logger: Any = None,
) -> list[str]:
    """Persist favourite owners (and optional last-owner) and return cleaned list.

    Preserves unknown top-level keys already present in the settings file so a
    newer checkout's extra fields survive a write from this revision.

    Args:
        owners: Favourite owner logins to store.
        path: Optional explicit settings path.
        last_owner: When set, also update the last-used owner field.
        logger: Optional debug logger.

    Returns:
        The cleaned favourites list actually written.
    """
    settings_path = _facade().favourite_owners_path(path)
    existing: dict[str, _facade().Any] = {}
    try:
        if settings_path.is_file():
            loaded = _facade().json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
    except (OSError, ValueError, TypeError, _facade().json.JSONDecodeError):
        existing = {}
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in owners:
        owner = _facade().normalize_owner(str(item))
        key = owner.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(owner)
    existing[_facade()._FAVOURITES_KEY] = cleaned
    if last_owner is not None:
        existing[_facade()._LAST_OWNER_KEY] = _facade().normalize_owner(last_owner)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        _facade().json.dumps(existing, indent=2) + "\n", encoding="utf-8"
    )
    if logger is not None:
        logger.file_log(
            "info",
            "repo_clone_menu.py:favourites_written",
            path=str(settings_path),
            count=len(cleaned),
        )
    return cleaned

def remove_favourite_owner(
    owner: str,
    path: str | Path | None = None,
    *,
    logger: Any = None,
) -> list[str]:
    """Remove ``owner`` from favourites (case-insensitive) and return the list."""
    cleaned = _facade().normalize_owner(owner)
    current = [
        o
        for o in _facade().read_favourite_owners(path, logger=logger)
        if o.lower() != cleaned.lower()
    ]
    return _facade().write_favourite_owners(current, path, logger=logger)

def write_last_owner(
    owner: str,
    path: str | Path | None = None,
    *,
    logger: Any = None,
) -> str:
    """Persist the last-used owner without dropping existing favourites.

    Args:
        owner: Owner login to remember.
        path: Optional settings path.
        logger: Optional logger.

    Returns:
        The cleaned owner that was stored.
    """
    favourites = _facade().read_favourite_owners(path, logger=logger)
    cleaned = _facade().normalize_owner(owner)
    _facade().write_favourite_owners(
        favourites, path, last_owner=cleaned, logger=logger
    )
    return cleaned

