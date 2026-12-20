"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): list.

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

from .repo_clone_menu_CloneMenuRow import CloneMenuRow
from .repo_clone_menu_ClonePlanItem import ClonePlanItem
from .repo_clone_menu_GitCloneProgress import GitCloneProgress
from .repo_clone_menu_RemoteRepoInfo import RemoteRepoInfo
from .repo_clone_menu_constants import ProgressCallback, _IO_TIMEOUT_SECONDS, _REPO_LIST_LIMIT


def parse_iso_to_epoch(value: str | None) -> float | None:
    """Parse a GitHub ISO-8601 timestamp into a Unix epoch second.

    Args:
        value: Timestamp like ``2026-08-04T12:33:11Z``, or ``None``/empty.

    Returns:
        Epoch seconds as a float, or ``None`` when the value is missing or
        unparseable.
    """
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    # GitHub returns trailing Z; fromisoformat needs +00:00 on older Pythons
    # that still accept Z in 3.11+, but normalise for safety.
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = _facade().datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_facade().timezone.utc)
    return parsed.timestamp()

def normalize_owner(owner: str | None) -> str:
    """Return a cleaned GitHub owner/org login, or the default when empty.

    Strips whitespace, a leading ``@``, and a trailing slash. Also accepts a
    pasted ``owner/repo`` slug and keeps only the owner half so Ctrl+V of a
    full slug still works as an owner field.

    Args:
        owner: Raw owner text from the editor, clipboard, or settings.

    Returns:
        A non-empty owner login; :data:`DEFAULT_OWNER` when nothing usable
        remains after cleaning.
    """
    text = (owner or "").strip()
    if text.startswith("@"):
        text = text[1:].strip()
    # Paste of a full slug or URL fragment: keep the owner segment.
    if "github.com/" in text.lower():
        parts = text.rstrip("/").split("github.com/")[-1].split("/")
        text = parts[0] if parts else text
    if "/" in text:
        text = text.split("/", 1)[0].strip()
    text = text.strip().strip("/")
    return text or _facade().DEFAULT_OWNER

def parse_remote_repo_payload(raw: dict[str, Any], *, owner: str) -> RemoteRepoInfo | None:
    """Build a :class:`RemoteRepoInfo` from one ``gh``/GraphQL node dict.

    Args:
        raw: One repository object from ``gh repo list --json`` or GraphQL.
        owner: Owner login used when the payload omits ``nameWithOwner``.

    Returns:
        A filled info object, or ``None`` when the name is missing.
    """
    name = str(raw.get("name") or "").strip()
    if not name:
        return None
    full = str(raw.get("nameWithOwner") or raw.get("name_with_owner") or "").strip()
    if not full:
        full = f"{owner}/{name}"
    owner_login = full.split("/", 1)[0] if "/" in full else owner
    default_branch = "main"
    primary_committed_at: float | None = None
    branch_ref = raw.get("defaultBranchRef") or raw.get("default_branch_ref")
    if isinstance(branch_ref, dict):
        branch_name = str(branch_ref.get("name") or "").strip()
        if branch_name:
            default_branch = branch_name
        target = branch_ref.get("target")
        if isinstance(target, dict):
            primary_committed_at = _facade().parse_iso_to_epoch(
                target.get("committedDate") or target.get("committed_date")
            )
    elif isinstance(raw.get("defaultBranchRef"), str):
        default_branch = str(raw["defaultBranchRef"]).strip() or default_branch
    elif raw.get("defaultBranch"):
        default_branch = str(raw["defaultBranch"]).strip() or default_branch
    is_private = bool(raw.get("isPrivate") if "isPrivate" in raw else raw.get("is_private"))
    pushed_at = _facade().parse_iso_to_epoch(
        raw.get("pushedAt") or raw.get("pushed_at") or raw.get("updatedAt")
    )
    return _facade().RemoteRepoInfo(
        name=name,
        full_name=full,
        owner=owner_login,
        is_private=is_private,
        default_branch=default_branch,
        pushed_at=pushed_at,
        primary_committed_at=primary_committed_at,
    )

def remote_repo_to_dict(repo: RemoteRepoInfo) -> dict[str, Any]:
    """Serialize one remote for the disk cache.

    Args:
        repo: Remote metadata.

    Returns:
        JSON-ready dict (epochs as floats, ``null`` for missing timestamps).
    """
    return {
        "name": repo.name,
        "full_name": repo.full_name,
        "owner": repo.owner,
        "is_private": repo.is_private,
        "default_branch": repo.default_branch,
        "pushed_at": repo.pushed_at,
        "primary_committed_at": repo.primary_committed_at,
    }

def remote_repo_from_dict(raw: dict[str, Any]) -> RemoteRepoInfo | None:
    """Deserialize one remote from the disk cache.

    Args:
        raw: Cached object.

    Returns:
        :class:`RemoteRepoInfo` or ``None`` when the name is missing.
    """
    name = str(raw.get("name") or "").strip()
    if not name:
        return None
    full = str(raw.get("full_name") or raw.get("nameWithOwner") or "").strip()
    owner = str(raw.get("owner") or "").strip()
    if not full and owner:
        full = f"{owner}/{name}"
    if not owner and "/" in full:
        owner = full.split("/", 1)[0]
    if not full:
        full = name
    if not owner:
        owner = _facade().DEFAULT_OWNER
    pushed = raw.get("pushed_at")
    primary = raw.get("primary_committed_at")
    def _as_epoch(value: _facade().Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, str):
            # Accept ISO strings that slipped into older cache revisions.
            parsed = _facade().parse_iso_to_epoch(value)
            if parsed is not None:
                return parsed
            try:
                value = float(value)
            except ValueError:
                return None
        try:
            stamp = float(value)
        except (TypeError, ValueError):
            return None
        if stamp > 1e12:
            stamp = stamp / 1000.0
        return stamp

    pushed_at = _as_epoch(pushed)
    primary_at = _as_epoch(primary)
    return _facade().RemoteRepoInfo(
        name=name,
        full_name=full,
        owner=owner,
        is_private=bool(raw.get("is_private")),
        default_branch=str(raw.get("default_branch") or "main").strip() or "main",
        pushed_at=pushed_at,
        primary_committed_at=primary_at,
    )

def read_owner_repo_cache(
    owner: str,
    path: str | Path | None = None,
    *,
    now: float | None = None,
    logger: Any = None,
) -> tuple[list[RemoteRepoInfo], float] | None:
    """Load a cached remote list for ``owner`` if present.

    Args:
        owner: GitHub login.
        path: Optional cache file path.
        now: Clock for age (unused for load; kept for API symmetry).
        logger: Optional logger.

    Returns:
        ``(repos, fetched_at_epoch)`` or ``None`` when missing/malformed.
        Relative ages are recomputed later from stored timestamps vs wall clock.
    """
    del now  # load does not age-filter; caller checks TTL
    cleaned = _facade().normalize_owner(owner)
    settings_path = _facade().repo_cache_path(path)
    try:
        data = _facade().json.loads(settings_path.read_text(encoding="utf-8"))
        owners = data.get(_facade()._REPO_CACHE_OWNERS_KEY) or {}
        entry = owners.get(cleaned) or owners.get(cleaned.lower())
        if not isinstance(entry, dict):
            # Case-insensitive owner key lookup.
            for key, value in owners.items():
                if str(key).lower() == cleaned.lower() and isinstance(value, dict):
                    entry = value
                    break
            else:
                return None
        fetched_at = float(entry.get(_facade()._REPO_CACHE_FETCHED_AT_KEY) or 0.0)
        raw_repos = entry.get(_facade()._REPO_CACHE_REPOS_KEY) or []
        if not isinstance(raw_repos, list):
            return None
        repos: list[_facade().RemoteRepoInfo] = []
        for item in raw_repos:
            if not isinstance(item, dict):
                continue
            parsed = _facade().remote_repo_from_dict(item)
            if parsed is not None:
                repos.append(parsed)
        if not repos and fetched_at <= 0:
            return None
        repos.sort(
            key=lambda r: r.pushed_at if r.pushed_at is not None else -1.0,
            reverse=True,
        )
        return repos, fetched_at
    except (OSError, ValueError, TypeError, _facade().json.JSONDecodeError, KeyError) as error:
        if logger is not None:
            logger.file_log(
                "info",
                "repo_clone_menu.py:cache_read_miss",
                path=str(settings_path),
                owner=cleaned,
                reason=type(error).__name__,
            )
        return None

def list_owners_repos(
    owners: Sequence[str],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    limit_per_owner: int = _REPO_LIST_LIMIT,
    timeout: float = _IO_TIMEOUT_SECONDS,
    logger: DebugLogger | None = None,
    on_progress: ProgressCallback | None = None,
    use_cache: bool = True,
    force_refresh: bool = False,
    cache_path: str | Path | None = None,
    now: float | None = None,
) -> list[RemoteRepoInfo]:
    """List and merge remotes for several owners (favourite multi-select).

    Args:
        owners: Owner logins to query; duplicates are ignored (order preserved).
        runner: Subprocess runner (injectable for tests).
        limit_per_owner: Cap per owner list call.
        timeout: Per-call timeout.
        logger: Optional logger.
        on_progress: Optional live progress callback.
        use_cache: Prefer fresh disk cache per owner.
        force_refresh: Skip caches and re-fetch.
        cache_path: Optional cache path.
        now: Clock for cache freshness.

    Returns:
        Combined remotes de-duplicated by ``full_name``, sorted by activity.
    """
    seen_owners: set[str] = set()
    seen_repos: set[str] = set()
    merged: list[_facade().RemoteRepoInfo] = []
    owner_list = []
    for raw_owner in owners:
        cleaned = _facade().normalize_owner(raw_owner)
        key = cleaned.lower()
        if key in seen_owners:
            continue
        seen_owners.add(key)
        owner_list.append(cleaned)
    total_owners = max(len(owner_list), 1)
    for index, cleaned in enumerate(owner_list):
        _facade()._emit_progress(
            on_progress,
            _facade().CloneFetchProgress(
                phase="start",
                message=f"owner {index + 1}/{total_owners}: {cleaned}",
                owner=cleaned,
                percent=int(100 * index / total_owners),
            ),
        )
        for repo in _facade().list_owner_repos(
            cleaned,
            runner=runner,
            limit=limit_per_owner,
            timeout=timeout,
            logger=logger,
            on_progress=on_progress,
            use_cache=use_cache,
            force_refresh=force_refresh,
            cache_path=cache_path,
            now=now,
        ):
            full_key = repo.full_name.lower()
            if full_key in seen_repos:
                continue
            seen_repos.add(full_key)
            merged.append(repo)
    merged.sort(key=lambda r: r.pushed_at if r.pushed_at is not None else -1.0, reverse=True)
    return merged

def plan_clones(
    rows: Sequence[CloneMenuRow],
    *,
    projects_root: str | Path,
) -> list[ClonePlanItem]:
    """Build a primary-branch-only clone plan for the given (selected) rows.

    Already-present checkouts become ``skip`` items so the UI can report them
    without re-running ``git clone``. Destinations always sit directly under
    the projects root using the short repository name.

    Args:
        rows: Selected clone-menu rows (order preserved in the plan).
        projects_root: Projects folder that receives new clones.

    Returns:
        One :class:`ClonePlanItem` per input row.
    """
    root = _facade().Path(projects_root).expanduser()
    try:
        root = root.resolve(strict=False)
    except OSError:
        pass
    plan: list[_facade().ClonePlanItem] = []
    for row in rows:
        target = root / row.repo.name
        target_text = str(target)
        if row.local_path or target.exists():
            plan.append(
                _facade().ClonePlanItem(
                    full_name=row.repo.full_name,
                    name=row.repo.name,
                    default_branch=row.repo.default_branch,
                    target_path=target_text,
                    action="skip",
                    reason="already present",
                )
            )
            continue
        plan.append(
            _facade().ClonePlanItem(
                full_name=row.repo.full_name,
                name=row.repo.name,
                default_branch=row.repo.default_branch or "main",
                target_path=target_text,
                action="clone",
                reason="",
            )
        )
    return plan

def parse_git_clone_progress_line(line: str) -> GitCloneProgress | None:
    """Parse one git ``--progress`` stderr line into stage + percent.

    Args:
        line: A single stderr line from ``git clone --progress``.

    Returns:
        Structured progress, or ``None`` when the line is not a progress line.
    """
    text = (line or "").strip()
    if not text:
        return None
    # git often rewrites the same line with CR; take the last segment.
    if "\r" in text:
        text = text.split("\r")[-1].strip()
    match = _facade()._GIT_PROGRESS_RE.match(text)
    if not match:
        return None
    try:
        percent = int(match.group("percent"))
    except (TypeError, ValueError):
        return None
    percent = max(0, min(percent, 100))
    stage = match.group("stage").strip()
    detail_parts = []
    if match.group("detail"):
        detail_parts.append(match.group("detail").strip())
    rest = (match.group("rest") or "").strip(" ,")
    if rest and rest.lower() != "done.":
        detail_parts.append(rest)
    detail = ", ".join(detail_parts)
    return _facade().GitCloneProgress(
        percent=percent,
        stage=stage,
        detail=detail,
        raw_line=text,
    )

def overall_clone_percent(
    *,
    repo_index: int,
    repo_count: int,
    stage_percent: int,
) -> int:
    """Map per-repo git stage percent into an overall multi-repo 0–100.

    Args:
        repo_index: Zero-based index of the repo currently cloning.
        repo_count: Total repos in this clone batch (at least 1).
        stage_percent: Current git stage percent for that repo (0–100).

    Returns:
        Overall percent across the batch.
    """
    count = max(int(repo_count), 1)
    index = max(0, min(int(repo_index), count - 1))
    stage = max(0, min(int(stage_percent), 100))
    return int((index * 100 + stage) / count)

def read_favourite_owners(
    path: str | Path | None = None, *, logger: Any = None
) -> list[str]:
    """Return the persisted favourite owner list (may be empty).

    A missing or malformed file yields an empty list so the menu still opens
    with :data:`DEFAULT_OWNER`. Unknown JSON keys are ignored (forward-compatible).

    Args:
        path: Optional explicit settings path.
        logger: Optional debug logger for fallback diagnostics.
    """
    settings_path = _facade().favourite_owners_path(path)
    try:
        raw = settings_path.read_text(encoding="utf-8")
        data = _facade().json.loads(raw)
        favourites = data.get(_facade()._FAVOURITES_KEY, [])
        if not isinstance(favourites, list):
            return []
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in favourites:
            owner = _facade().normalize_owner(str(item))
            key = owner.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(owner)
        return cleaned
    except (OSError, ValueError, TypeError, _facade().json.JSONDecodeError) as error:
        if logger is not None:
            logger.file_log(
                "info",
                "repo_clone_menu.py:favourites_default",
                path=str(settings_path),
                reason=type(error).__name__,
            )
        return []

def read_last_owner(
    path: str | Path | None = None, *, logger: Any = None
) -> str:
    """Return the last owner used in the clone menu, or :data:`DEFAULT_OWNER`.

    Args:
        path: Optional explicit settings path.
        logger: Optional debug logger.
    """
    settings_path = _facade().favourite_owners_path(path)
    try:
        raw = settings_path.read_text(encoding="utf-8")
        data = _facade().json.loads(raw)
        owner = data.get(_facade()._LAST_OWNER_KEY)
        if owner:
            return _facade().normalize_owner(str(owner))
    except (OSError, ValueError, TypeError, _facade().json.JSONDecodeError) as error:
        if logger is not None:
            logger.file_log(
                "info",
                "repo_clone_menu.py:last_owner_default",
                path=str(settings_path),
                reason=type(error).__name__,
            )
    return _facade().DEFAULT_OWNER

