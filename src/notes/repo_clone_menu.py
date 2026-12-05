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


@dataclass(frozen=True)
class CloneFetchProgress:
    """Live progress snapshot for a remote-list fetch (UI progress bar).

    Attributes:
        phase: Short machine-readable stage (``start``, ``cache``, ``connect``,
            ``page``, ``cli``, ``merge``, ``done``, ``error``).
        message: Human-readable status line for the overlay.
        found: How many remotes have been collected so far.
        total: Known total when the API reports one, else ``0``.
        page: GraphQL page number (1-based) while paging, else ``0``.
        owner: Owner currently being listed (may be empty for multi-owner).
        percent: Clamped 0–100 estimate for :func:`format_progress_bar`.
        from_cache: True when this update reflects a disk-cache hit.
        cache_age_seconds: Age of the cache entry when ``from_cache``, else
            ``None``.
    """

    phase: str
    message: str
    found: int = 0
    total: int = 0
    page: int = 0
    owner: str = ""
    percent: int = 0
    from_cache: bool = False
    cache_age_seconds: float | None = None


@dataclass(frozen=True)
class RemoteRepoInfo:
    """One remote GitHub repository returned by the list API.

    Attributes:
        name: Short repository name (folder name under the projects root).
        full_name: ``owner/name`` slug.
        owner: Owning user or organisation login.
        is_private: Whether the remote is private.
        default_branch: Primary branch name (``main``, ``master``, …).
        pushed_at: Unix epoch of last push to any branch, or ``None``.
        primary_committed_at: Unix epoch of the default-branch tip commit, or
            ``None`` when the API did not supply one.
    """

    name: str
    full_name: str
    owner: str
    is_private: bool
    default_branch: str
    pushed_at: float | None
    primary_committed_at: float | None = None


@dataclass(frozen=True)
class CloneMenuRow:
    """One clone-menu row: remote metadata merged with local and link status.

    Attributes:
        repo: Remote repository info.
        local_path: Absolute checkout path under the projects root, or ``None``
            when no matching folder exists.
        local_relative: Path relative to the projects root, or ``None``.
        linked_project_ids: Project ids whose ``path`` resolves to this checkout.
        linked_project_names: Display names parallel to ``linked_project_ids``.
        activity_age_seconds: Seconds since last remote activity (any branch).
        primary_age_seconds: Seconds since last change on the primary branch.
    """

    repo: RemoteRepoInfo
    local_path: str | None
    local_relative: str | None
    linked_project_ids: tuple[str, ...]
    linked_project_names: tuple[str, ...]
    activity_age_seconds: float | None
    primary_age_seconds: float | None

    @property
    def is_local(self) -> bool:
        """True when a checkout already exists under the projects folder."""
        return self.local_path is not None

    @property
    def is_linked(self) -> bool:
        """True when at least one project tag points at this checkout."""
        return bool(self.linked_project_ids)


@dataclass(frozen=True)
class ClonePlanItem:
    """One planned clone action for a multi-selected (or current) row.

    Attributes:
        full_name: ``owner/name`` slug passed to ``gh repo clone``.
        name: Short repo name (target folder under the projects root).
        default_branch: Primary branch to clone (``--branch`` / single-branch).
        target_path: Absolute destination directory under the projects root.
        action: ``"clone"`` when the checkout should be created, ``"skip"``
            when it already exists (or the destination path is occupied).
        reason: Human-readable skip reason, empty when ``action == "clone"``.
    """

    full_name: str
    name: str
    default_branch: str
    target_path: str
    action: str
    reason: str = ""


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
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


# Reject ages that would render as multi-decade noise (corrupt cache/API stamps
# near epoch 0 or raw millisecond values mis-read as seconds).
_MAX_SANE_AGE_SECONDS = 40 * 365 * 24 * 3600.0
# Reject timestamps more than a day in the future (clock skew allowance).
_FUTURE_SKEW_SECONDS = 86_400.0


def age_seconds_from_epoch(
    epoch: float | None, *, now: float | None = None
) -> float | None:
    """Return seconds elapsed since ``epoch``, clamped at zero.

    Args:
        epoch: Unix timestamp of an event, or ``None``.
        now: Current Unix time (injectable for tests).

    Returns:
        Non-negative age in seconds, or ``None`` when ``epoch`` is missing or
        clearly corrupt (non-numeric, absurd future, or age > 40 years).
    """
    if epoch is None:
        return None
    try:
        stamp = float(epoch)
    except (TypeError, ValueError):
        return None
    # Millisecond stamps occasionally leak from APIs; normalise to seconds.
    if stamp > 1e12:
        stamp = stamp / 1000.0
    current = time.time() if now is None else float(now)
    if stamp > current + _FUTURE_SKEW_SECONDS:
        return None
    age = current - stamp
    if age < 0:
        return 0.0
    if age > _MAX_SANE_AGE_SECONDS:
        return None
    return age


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
    return text or DEFAULT_OWNER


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
            primary_committed_at = parse_iso_to_epoch(
                target.get("committedDate") or target.get("committed_date")
            )
    elif isinstance(raw.get("defaultBranchRef"), str):
        default_branch = str(raw["defaultBranchRef"]).strip() or default_branch
    elif raw.get("defaultBranch"):
        default_branch = str(raw["defaultBranch"]).strip() or default_branch
    is_private = bool(raw.get("isPrivate") if "isPrivate" in raw else raw.get("is_private"))
    pushed_at = parse_iso_to_epoch(
        raw.get("pushedAt") or raw.get("pushed_at") or raw.get("updatedAt")
    )
    return RemoteRepoInfo(
        name=name,
        full_name=full,
        owner=owner_login,
        is_private=is_private,
        default_branch=default_branch,
        pushed_at=pushed_at,
        primary_committed_at=primary_committed_at,
    )


def _emit_progress(
    on_progress: ProgressCallback | None,
    progress: CloneFetchProgress,
) -> None:
    """Invoke ``on_progress`` best-effort (never raises into the list path)."""
    if on_progress is None:
        return
    try:
        on_progress(progress)
    except Exception:
        pass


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
        owner = DEFAULT_OWNER
    pushed = raw.get("pushed_at")
    primary = raw.get("primary_committed_at")
    def _as_epoch(value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, str):
            # Accept ISO strings that slipped into older cache revisions.
            parsed = parse_iso_to_epoch(value)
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
    return RemoteRepoInfo(
        name=name,
        full_name=full,
        owner=owner,
        is_private=bool(raw.get("is_private")),
        default_branch=str(raw.get("default_branch") or "main").strip() or "main",
        pushed_at=pushed_at,
        primary_committed_at=primary_at,
    )


def repo_cache_path(path: str | Path | None = None) -> Path:
    """Return the JSON file holding per-owner remote list caches.

    Args:
        path: Optional explicit file path (tests, alternate profiles).
    """
    if path is not None:
        return Path(path)
    return config_dir() / _REPO_CACHE_FILE_NAME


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
    cleaned = normalize_owner(owner)
    settings_path = repo_cache_path(path)
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
        owners = data.get(_REPO_CACHE_OWNERS_KEY) or {}
        entry = owners.get(cleaned) or owners.get(cleaned.lower())
        if not isinstance(entry, dict):
            # Case-insensitive owner key lookup.
            for key, value in owners.items():
                if str(key).lower() == cleaned.lower() and isinstance(value, dict):
                    entry = value
                    break
            else:
                return None
        fetched_at = float(entry.get(_REPO_CACHE_FETCHED_AT_KEY) or 0.0)
        raw_repos = entry.get(_REPO_CACHE_REPOS_KEY) or []
        if not isinstance(raw_repos, list):
            return None
        repos: list[RemoteRepoInfo] = []
        for item in raw_repos:
            if not isinstance(item, dict):
                continue
            parsed = remote_repo_from_dict(item)
            if parsed is not None:
                repos.append(parsed)
        if not repos and fetched_at <= 0:
            return None
        repos.sort(
            key=lambda r: r.pushed_at if r.pushed_at is not None else -1.0,
            reverse=True,
        )
        return repos, fetched_at
    except (OSError, ValueError, TypeError, json.JSONDecodeError, KeyError) as error:
        if logger is not None:
            logger.file_log(
                "info",
                "repo_clone_menu.py:cache_read_miss",
                path=str(settings_path),
                owner=cleaned,
                reason=type(error).__name__,
            )
        return None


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
    cleaned = normalize_owner(owner)
    settings_path = repo_cache_path(path)
    existing: dict[str, Any] = {}
    try:
        if settings_path.is_file():
            loaded = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        existing = {}
    owners = existing.get(_REPO_CACHE_OWNERS_KEY)
    if not isinstance(owners, dict):
        owners = {}
    # Drop any case-variant of the same owner before rewrite.
    owners = {
        key: value
        for key, value in owners.items()
        if str(key).lower() != cleaned.lower()
    }
    stamp = time.time() if fetched_at is None else float(fetched_at)
    owners[cleaned] = {
        _REPO_CACHE_FETCHED_AT_KEY: stamp,
        _REPO_CACHE_REPOS_KEY: [remote_repo_to_dict(r) for r in repos],
    }
    existing[_REPO_CACHE_OWNERS_KEY] = owners
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        json.dumps(existing, indent=2) + "\n", encoding="utf-8"
    )
    if logger is not None:
        logger.file_log(
            "info",
            "repo_clone_menu.py:cache_written",
            path=str(settings_path),
            owner=cleaned,
            count=len(repos),
        )


def cache_is_fresh(
    fetched_at: float,
    *,
    now: float | None = None,
    ttl_seconds: float = CLONE_REPO_CACHE_TTL_SECONDS,
) -> bool:
    """Return whether a cache stamp is still within the TTL window.

    Args:
        fetched_at: Epoch when the list was stored.
        now: Current epoch (injectable).
        ttl_seconds: Freshness window.
    """
    current = time.time() if now is None else float(now)
    return (current - float(fetched_at)) <= float(ttl_seconds)


def format_clone_fetch_progress_line(progress: CloneFetchProgress) -> str:
    """Return a single overlay line: progress bar + counts + status text.

    Args:
        progress: Latest fetch snapshot.

    Returns:
        A line like ``████░░░░  12/40  found 12 repos (page 1)``.
    """
    bar = format_progress_bar(progress.percent, width=12)
    if progress.total > 0:
        counts = f"{progress.found}/{progress.total}"
    else:
        counts = str(progress.found) if progress.found else "…"
    return f"   {bar}  {counts}  {progress.message}"


def list_owner_repos(
    owner: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    limit: int = _REPO_LIST_LIMIT,
    timeout: float = _IO_TIMEOUT_SECONDS,
    logger: DebugLogger | None = None,
    on_progress: ProgressCallback | None = None,
    use_cache: bool = True,
    force_refresh: bool = False,
    cache_path: str | Path | None = None,
    now: float | None = None,
) -> list[RemoteRepoInfo]:
    """List remote repositories for a GitHub owner/org via ``gh``.

    Prefers a fresh disk cache (when ``use_cache`` and not ``force_refresh``)
    so reopening the menu skips network. Otherwise prefers GraphQL (with live
    progress per page) so each row carries last-push and default-branch tip
    dates, falling back to ``gh repo list --json``. Successful network fetches
    rewrite the per-owner cache (activity timestamps included).

    Args:
        owner: GitHub user or organisation login.
        runner: Subprocess runner (injectable for tests).
        limit: Maximum repositories to return (newest push first).
        timeout: Seconds before abandoning a single ``gh`` invocation.
        logger: Optional centralized logger for boundary failures.
        on_progress: Optional live progress callback (off hotkey thread).
        use_cache: When True, return a fresh cache hit without network.
        force_refresh: When True, skip the cache and re-fetch from GitHub.
        cache_path: Optional disk-cache path (tests).
        now: Clock for cache freshness (injectable).

    Returns:
        Remote repositories sorted by ``pushed_at`` descending (newest first).
        Empty list on failure (caller surfaces an overlay message).
    """
    log = logger or DebugLogger()
    cleaned = normalize_owner(owner)
    current = time.time() if now is None else float(now)

    if use_cache and not force_refresh:
        cached = read_owner_repo_cache(cleaned, cache_path, now=current, logger=log)
        if cached is not None:
            repos, fetched_at = cached
            if cache_is_fresh(fetched_at, now=current):
                age = max(current - fetched_at, 0.0)
                _emit_progress(
                    on_progress,
                    CloneFetchProgress(
                        phase="cache",
                        message=f"cached · {len(repos)} repos",
                        found=len(repos),
                        total=len(repos),
                        owner=cleaned,
                        percent=100,
                        from_cache=True,
                        cache_age_seconds=age,
                    ),
                )
                log.log_entry(
                    "repo_clone_menu.py:list_owner_repos_cache_hit",
                    owner=cleaned,
                    count=len(repos),
                    age_seconds=age,
                )
                return repos

    _emit_progress(
        on_progress,
        CloneFetchProgress(
            phase="connect",
            message=f"connecting to GitHub… ({cleaned})",
            owner=cleaned,
            percent=5,
        ),
    )
    repos = _list_owner_repos_graphql(
        cleaned,
        runner=runner,
        limit=limit,
        timeout=timeout,
        logger=log,
        on_progress=on_progress,
    )
    if repos is None:
        _emit_progress(
            on_progress,
            CloneFetchProgress(
                phase="cli",
                message=f"GraphQL unavailable — trying gh repo list…",
                owner=cleaned,
                percent=40,
            ),
        )
        repos = _list_owner_repos_cli(
            cleaned,
            runner=runner,
            limit=limit,
            timeout=timeout,
            logger=log,
            on_progress=on_progress,
        )
    repos.sort(key=lambda r: r.pushed_at if r.pushed_at is not None else -1.0, reverse=True)
    try:
        write_owner_repo_cache(
            cleaned, repos, cache_path, fetched_at=current, logger=log
        )
    except OSError as error:
        log.log_entry(
            "repo_clone_menu.py:cache_write_failed",
            owner=cleaned,
            error=str(error),
        )
    _emit_progress(
        on_progress,
        CloneFetchProgress(
            phase="done",
            message=f"listed {len(repos)} repos",
            found=len(repos),
            total=len(repos),
            owner=cleaned,
            percent=100,
        ),
    )
    log.log_entry(
        "repo_clone_menu.py:list_owner_repos",
        owner=cleaned,
        count=len(repos),
        force_refresh=force_refresh,
    )
    return repos


def _list_owner_repos_cli(
    owner: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    limit: int,
    timeout: float,
    logger: DebugLogger,
    on_progress: ProgressCallback | None = None,
) -> list[RemoteRepoInfo]:
    """List repos with ``gh repo list --json`` (no default-branch tip date)."""
    try:
        result = runner(
            [
                "gh",
                "repo",
                "list",
                owner,
                "--limit",
                str(max(1, int(limit))),
                "--json",
                "name,nameWithOwner,isPrivate,pushedAt,updatedAt,defaultBranchRef",
            ],
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception as error:
        logger.log_entry(
            "repo_clone_menu.py:list_cli_exception",
            owner=owner,
            error=str(error),
        )
        return []
    if result.returncode != 0:
        logger.log_entry(
            "repo_clone_menu.py:list_cli_failed",
            owner=owner,
            returncode=result.returncode,
            stderr=(result.stderr or "")[:200],
        )
        return []
    try:
        payload = json.loads(result.stdout or "[]")
    except json.JSONDecodeError:
        logger.log_entry("repo_clone_menu.py:list_cli_bad_json", owner=owner)
        return []
    if not isinstance(payload, list):
        return []
    repos: list[RemoteRepoInfo] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        parsed = parse_remote_repo_payload(item, owner=owner)
        if parsed is not None:
            repos.append(parsed)
            if len(repos) % 10 == 0 or len(repos) == 1:
                _emit_progress(
                    on_progress,
                    CloneFetchProgress(
                        phase="cli",
                        message=f"parsing names… {len(repos)} found",
                        found=len(repos),
                        owner=owner,
                        percent=min(40 + len(repos), 90),
                    ),
                )
    return repos


def _list_owner_repos_graphql(
    owner: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    limit: int,
    timeout: float,
    logger: DebugLogger,
    on_progress: ProgressCallback | None = None,
) -> list[RemoteRepoInfo] | None:
    """List repos via GitHub GraphQL; return ``None`` to trigger CLI fallback.

    Reports ``totalCount`` and per-page found counts through ``on_progress`` so
    the overlay can show a live bar while paging. Returns an empty list for a
    real empty owner, and ``None`` only when the GraphQL call itself failed.
    """
    query = """
    query($login: String!, $first: Int!, $after: String) {
      repositoryOwner(login: $login) {
        repositories(
          first: $first
          after: $after
          orderBy: {field: PUSHED_AT, direction: DESC}
          ownerAffiliations: [OWNER]
        ) {
          totalCount
          pageInfo { hasNextPage endCursor }
          nodes {
            name
            nameWithOwner
            isPrivate
            pushedAt
            updatedAt
            defaultBranchRef {
              name
              target { ... on Commit { committedDate } }
            }
          }
        }
      }
    }
    """
    repos: list[RemoteRepoInfo] = []
    cursor: str | None = None
    remaining = max(1, int(limit))
    saw_success = False
    page_num = 0
    total_count = 0
    while remaining > 0:
        page = min(_GRAPHQL_PAGE_SIZE, remaining)
        page_num += 1
        cmd = [
            "gh",
            "api",
            "graphql",
            "-f",
            f"query={query}",
            "-F",
            f"login={owner}",
            "-F",
            f"first={page}",
        ]
        if cursor:
            cmd.extend(["-F", f"after={cursor}"])
        try:
            result = runner(
                cmd,
                text=True,
                capture_output=True,
                check=False,
                timeout=timeout,
            )
        except Exception as error:
            logger.log_entry(
                "repo_clone_menu.py:graphql_exception",
                owner=owner,
                error=str(error),
            )
            return None if not saw_success else repos
        if result.returncode != 0:
            logger.log_entry(
                "repo_clone_menu.py:graphql_failed",
                owner=owner,
                returncode=result.returncode,
                stderr=(result.stderr or "")[:200],
            )
            return None if not saw_success else repos
        try:
            payload = json.loads(result.stdout or "{}")
        except json.JSONDecodeError:
            logger.log_entry("repo_clone_menu.py:graphql_bad_json", owner=owner)
            return None if not saw_success else repos
        saw_success = True
        owner_node = (payload.get("data") or {}).get("repositoryOwner")
        if owner_node is None:
            # Owner does not exist or is inaccessible.
            return repos
        connection = owner_node.get("repositories") or {}
        try:
            total_count = int(connection.get("totalCount") or total_count or 0)
        except (TypeError, ValueError):
            total_count = total_count or 0
        # Cap the progress denominator at the request limit.
        progress_total = min(total_count, limit) if total_count else 0
        nodes = connection.get("nodes") or []
        for item in nodes:
            if not isinstance(item, dict):
                continue
            parsed = parse_remote_repo_payload(item, owner=owner)
            if parsed is not None:
                repos.append(parsed)
                remaining -= 1
                if remaining <= 0:
                    break
        if progress_total > 0:
            percent = 10 + int(80 * min(len(repos), progress_total) / progress_total)
        else:
            percent = min(10 + page_num * 25, 90)
        _emit_progress(
            on_progress,
            CloneFetchProgress(
                phase="page",
                message=(
                    f"found {len(repos)} repos"
                    + (f" of ~{progress_total}" if progress_total else "")
                    + f" · page {page_num}"
                ),
                found=len(repos),
                total=progress_total,
                page=page_num,
                owner=owner,
                percent=min(percent, 95),
            ),
        )
        page_info = connection.get("pageInfo") or {}
        if not page_info.get("hasNextPage") or remaining <= 0:
            break
        cursor = page_info.get("endCursor")
        if not cursor:
            break
    return repos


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
    merged: list[RemoteRepoInfo] = []
    owner_list = []
    for raw_owner in owners:
        cleaned = normalize_owner(raw_owner)
        key = cleaned.lower()
        if key in seen_owners:
            continue
        seen_owners.add(key)
        owner_list.append(cleaned)
    total_owners = max(len(owner_list), 1)
    for index, cleaned in enumerate(owner_list):
        _emit_progress(
            on_progress,
            CloneFetchProgress(
                phase="start",
                message=f"owner {index + 1}/{total_owners}: {cleaned}",
                owner=cleaned,
                percent=int(100 * index / total_owners),
            ),
        )
        for repo in list_owner_repos(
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


def index_local_checkouts(projects_root: str | Path) -> dict[str, str]:
    """Map lowercased folder names under ``projects_root`` to absolute paths.

    Only top-level directories that look like git checkouts (contain a ``.git``
    entry) are indexed — matching how the projects folder is normally laid out
    and how ``gh repo clone owner/name`` places a new clone.

    Args:
        projects_root: Projects folder (typically ``~/projects``).

    Returns:
        ``{repo_name_lower: absolute_path}`` for each top-level git checkout.
    """
    by_name, _by_slug = index_local_checkouts_detailed(projects_root)
    return by_name


def index_local_checkouts_detailed(
    projects_root: str | Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = 2.0,
) -> tuple[dict[str, str], dict[str, str]]:
    """Index top-level git checkouts by folder name and by GitHub slug.

    Folder-name matching covers the common ``~/projects/<repo>`` layout.
    Slug matching (``owner/repo`` from ``origin``) still marks a checkout as
    present when the folder was renamed or the remote name differs from the
    directory name — the failure mode users hit as "I already cloned this".

    When several folders map to the same name/slug, prefer the path whose
    basename equals the repo name (canonical clone location).

    Args:
        projects_root: Projects folder (typically ``~/projects``).
        runner: Subprocess runner for ``git remote get-url`` (injectable).
        timeout: Per-checkout git timeout in seconds.

    Returns:
        ``(by_name_lower, by_slug_lower)`` absolute-path maps.
    """
    base = Path(projects_root).expanduser()
    try:
        base = base.resolve(strict=False)
    except OSError:
        return {}, {}
    if not base.is_dir():
        return {}, {}
    by_name: dict[str, str] = {}
    by_slug: dict[str, str] = {}
    try:
        entries = list(base.iterdir())
    except OSError:
        return {}, {}
    for child in entries:
        try:
            if not child.is_dir():
                continue
            if not (child / ".git").exists():
                continue
        except OSError:
            continue
        abs_path = str(child)
        name_key = child.name.lower()
        # Prefer basename-aligned path when colliding.
        prev = by_name.get(name_key)
        if prev is None or Path(prev).name.lower() != name_key:
            by_name[name_key] = abs_path
        slug = _checkout_github_slug(abs_path, runner=runner, timeout=timeout)
        if slug:
            slug_key = slug.lower()
            repo_part = slug_key.split("/", 1)[-1]
            prev_slug = by_slug.get(slug_key)
            # Prefer the folder whose basename matches the GitHub repo name.
            if prev_slug is None:
                by_slug[slug_key] = abs_path
            elif (
                Path(abs_path).name.lower() == repo_part
                and Path(prev_slug).name.lower() != repo_part
            ):
                by_slug[slug_key] = abs_path
    return by_name, by_slug


def _checkout_github_slug(
    repo_path: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> str | None:
    """Return ``owner/repo`` for a checkout's origin, or ``None``."""
    try:
        result = runner(
            ["git", "remote", "get-url", "origin"],
            cwd=repo_path,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None
    return parse_github_slug((result.stdout or "").strip())


def index_linked_project_paths(
    projects: Iterable[Any],
) -> dict[str, list[tuple[str, str]]]:
    """Map resolved absolute checkout paths to ``(project_id, name)`` pairs.

    Args:
        projects: Iterable of objects with ``id``, ``name``, and optional
            ``path`` attributes (typically :class:`ProjectEntry`).

    Returns:
        ``{resolved_path: [(id, name), ...]}`` for every project with a path.
        Also indexes the unresolved expanduser path so symlink/resolve
        differences between the store and the scanner still match.
    """
    linked: dict[str, list[tuple[str, str]]] = {}
    for project in projects:
        path = getattr(project, "path", None)
        if not path:
            continue
        project_id = str(getattr(project, "id", "") or "")
        project_name = str(getattr(project, "name", "") or project_id)
        if not project_id:
            continue
        pair = (project_id, project_name)
        expanded = str(Path(str(path)).expanduser())
        keys = {expanded}
        try:
            keys.add(str(Path(expanded).resolve(strict=False)))
        except OSError:
            pass
        for key in keys:
            bucket = linked.setdefault(key, [])
            if pair not in bucket:
                bucket.append(pair)
    return linked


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
        root = Path(projects_root).expanduser()
        preferred = root / repo.name
        try:
            if preferred.resolve(strict=False) == Path(by_folder).resolve(strict=False):
                return by_folder
        except OSError:
            pass
        return by_folder
    return by_folder or by_remote


def build_clone_menu_rows(
    remotes: Sequence[RemoteRepoInfo],
    *,
    projects_root: str | Path,
    projects: Sequence[Any] = (),
    now: float | None = None,
    local_index: dict[str, str] | None = None,
    local_slug_index: dict[str, str] | None = None,
    linked_index: dict[str, list[tuple[str, str]]] | None = None,
) -> list[CloneMenuRow]:
    """Merge remote repos with local checkouts and project-path links.

    Args:
        remotes: Remote repository list (already sorted or not).
        projects_root: Projects folder used for local checkout detection.
        projects: Project tags used for link detection.
        now: Clock for age computation (injectable).
        local_index: Optional precomputed ``name_lower → abs path`` map.
        local_slug_index: Optional ``owner/repo → abs path`` map from remotes.
        linked_index: Optional precomputed ``abs path → [(id, name)]`` map.

    Returns:
        Rows sorted by remote activity (newest first). Missing ``pushed_at``
        sorts last.
    """
    if local_index is not None and local_slug_index is not None:
        by_name, by_slug = local_index, local_slug_index
    elif local_index is not None:
        by_name, by_slug = local_index, {}
    else:
        by_name, by_slug = index_local_checkouts_detailed(projects_root)
    links_map = (
        linked_index
        if linked_index is not None
        else index_linked_project_paths(projects)
    )
    root = Path(projects_root).expanduser()
    try:
        root_resolved = str(root.resolve(strict=False))
    except OSError:
        root_resolved = str(root)
    current = time.time() if now is None else float(now)
    rows: list[CloneMenuRow] = []
    for repo in remotes:
        local_abs = resolve_local_checkout(
            repo, by_name=by_name, by_slug=by_slug, projects_root=root_resolved
        )
        local_rel: str | None = None
        if local_abs:
            try:
                local_rel = os.path.relpath(local_abs, root_resolved)
            except ValueError:
                local_rel = Path(local_abs).name
        link_pairs: list[tuple[str, str]] = []
        if local_abs:
            link_pairs = list(links_map.get(local_abs, []))
            try:
                resolved_local = str(Path(local_abs).resolve(strict=False))
            except OSError:
                resolved_local = local_abs
            for pair in links_map.get(resolved_local, []):
                if pair not in link_pairs:
                    link_pairs.append(pair)
        # Also match when a project path equals root/name even if the folder
        # is not currently a git checkout (stale tag still counts as linked).
        if not link_pairs:
            candidate = str(Path(root_resolved) / repo.name)
            link_pairs = list(links_map.get(candidate, []))
            if link_pairs and local_abs is None:
                try:
                    if Path(candidate).is_dir():
                        local_abs = candidate
                        local_rel = repo.name
                except OSError:
                    pass
        activity_age = age_seconds_from_epoch(repo.pushed_at, now=current)
        primary_age = age_seconds_from_epoch(repo.primary_committed_at, now=current)
        rows.append(
            CloneMenuRow(
                repo=repo,
                local_path=local_abs,
                local_relative=local_rel,
                linked_project_ids=tuple(pid for pid, _ in link_pairs),
                linked_project_names=tuple(name for _, name in link_pairs),
                activity_age_seconds=activity_age,
                primary_age_seconds=primary_age,
            )
        )
    rows.sort(
        key=lambda row: (
            row.repo.pushed_at is not None,
            row.repo.pushed_at if row.repo.pushed_at is not None else -1.0,
        ),
        reverse=True,
    )
    return rows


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
    root = Path(projects_root).expanduser()
    try:
        root = root.resolve(strict=False)
    except OSError:
        pass
    plan: list[ClonePlanItem] = []
    for row in rows:
        target = root / row.repo.name
        target_text = str(target)
        if row.local_path or target.exists():
            plan.append(
                ClonePlanItem(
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
            ClonePlanItem(
                full_name=row.repo.full_name,
                name=row.repo.name,
                default_branch=row.repo.default_branch or "main",
                target_path=target_text,
                action="clone",
                reason="",
            )
        )
    return plan


@dataclass(frozen=True)
class GitCloneProgress:
    """One git-style clone progress sample (Receiving objects / Resolving deltas).

    Attributes:
        percent: 0–100 stage percent when git reports one, else ``-1``.
        stage: Human stage name (``Receiving objects``, ``Resolving deltas``, …).
        detail: Remainder of the line (counts, sizes, rates).
        raw_line: Full stripped progress line from git stderr.
    """

    percent: int
    stage: str
    detail: str
    raw_line: str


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
    match = _GIT_PROGRESS_RE.match(text)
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
    return GitCloneProgress(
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
    parts = [p for p in re.split(r"[_\-\s.]+", text) if p]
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
    parts = [p for p in re.split(r"[_\-\s.]+", text) if p]
    return " ".join(p[:1].upper() + p[1:] for p in parts)


def format_git_progress_bar(percent: int, *, width: int = 24) -> str:
    """Return a filled block bar for git-style progress (0–100).

    Args:
        percent: Completion percent.
        width: Bar width in cells.

    Returns:
        A string of ``width`` block characters (shared progress vocabulary).
    """
    return format_progress_bar(percent, width=width)


def clone_repo_primary_branch(
    item: ClonePlanItem,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = 600.0,
    logger: DebugLogger | None = None,
    on_progress: Callable[[GitCloneProgress], None] | None = None,
    popen: Callable[..., Any] | None = None,
) -> tuple[bool, str]:
    """Clone one plan item's primary branch into its target path.

    Uses ``gh repo clone`` with ``--progress --branch --single-branch`` so only
    the primary branch is fetched and git stderr can drive a live progress bar
    (Receiving objects / Resolving deltas). Skip items return success without
    I/O. When ``on_progress`` is set, clones stream via :func:`subprocess.Popen`
    (or injectable ``popen``); otherwise a blocking ``runner`` is used.

    Args:
        item: Planned clone or skip.
        runner: Blocking subprocess runner (tests / no-progress path).
        timeout: Clone timeout in seconds (best-effort for streaming path).
        logger: Optional logger.
        on_progress: Optional callback for each parsed git progress sample.
        popen: Optional ``Popen`` factory (injectable for streaming tests).

    Returns:
        ``(ok, message)`` where ``message`` is a short status string.
    """
    log = logger or DebugLogger()
    if item.action == "skip":
        log.log_entry(
            "repo_clone_menu.py:clone_skipped",
            full_name=item.full_name,
            reason=item.reason,
        )
        return True, item.reason or "already present"
    target = Path(item.target_path)
    if target.exists():
        return True, "already present"
    parent = target.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        log.log_entry(
            "repo_clone_menu.py:clone_mkdir_failed",
            path=str(parent),
            error=str(error),
        )
        return False, f"cannot create {parent}: {error}"
    branch = item.default_branch or "main"
    cmd = [
        "gh",
        "repo",
        "clone",
        item.full_name,
        str(target),
        "--",
        "--progress",
        "--branch",
        branch,
        "--single-branch",
    ]
    if on_progress is not None:
        return _clone_streaming(
            cmd,
            item=item,
            branch=branch,
            timeout=timeout,
            logger=log,
            on_progress=on_progress,
            popen=popen or subprocess.Popen,
        )
    try:
        result = runner(
            cmd,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception as error:
        log.log_entry(
            "repo_clone_menu.py:clone_exception",
            full_name=item.full_name,
            error=str(error),
        )
        return False, str(error)
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "clone failed").strip()
        log.log_entry(
            "repo_clone_menu.py:clone_failed",
            full_name=item.full_name,
            returncode=result.returncode,
            stderr=err[:300],
        )
        return False, err[:200]
    log.log_entry(
        "repo_clone_menu.py:clone_ok",
        full_name=item.full_name,
        path=str(target),
        branch=branch,
    )
    return True, f"cloned {branch}"


def _clone_streaming(
    cmd: list[str],
    *,
    item: ClonePlanItem,
    branch: str,
    timeout: float,
    logger: DebugLogger,
    on_progress: Callable[[GitCloneProgress], None],
    popen: Callable[..., Any],
) -> tuple[bool, str]:
    """Run clone with stderr streaming and progress callbacks."""
    try:
        proc = popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
    except Exception as error:
        logger.log_entry(
            "repo_clone_menu.py:clone_popen_failed",
            full_name=item.full_name,
            error=str(error),
        )
        return False, str(error)
    stderr_chunks: list[str] = []
    try:
        assert proc.stderr is not None
        # Git progress rewrites with CR; read character-buffered chunks.
        buffer = ""
        deadline = time.monotonic() + max(float(timeout), 1.0)
        while True:
            if time.monotonic() > deadline:
                proc.kill()
                return False, "clone timed out"
            ch = proc.stderr.read(1)
            if ch == "":
                break
            buffer += ch
            if ch in ("\n", "\r"):
                line = buffer.strip("\n\r")
                buffer = ""
                if not line:
                    continue
                stderr_chunks.append(line)
                parsed = parse_git_clone_progress_line(line)
                if parsed is not None:
                    try:
                        on_progress(parsed)
                    except Exception:
                        pass
        if buffer.strip():
            stderr_chunks.append(buffer.strip())
            parsed = parse_git_clone_progress_line(buffer)
            if parsed is not None:
                try:
                    on_progress(parsed)
                except Exception:
                    pass
        returncode = proc.wait(timeout=max(float(timeout), 1.0))
    except Exception as error:
        try:
            proc.kill()
        except Exception:
            pass
        logger.log_entry(
            "repo_clone_menu.py:clone_stream_exception",
            full_name=item.full_name,
            error=str(error),
        )
        return False, str(error)
    if returncode != 0:
        err = "\n".join(stderr_chunks)[-200:] or "clone failed"
        logger.log_entry(
            "repo_clone_menu.py:clone_failed",
            full_name=item.full_name,
            returncode=returncode,
            stderr=err[:300],
        )
        return False, err[:200]
    # Final 100% tick so UIs close the bar cleanly.
    try:
        on_progress(
            GitCloneProgress(
                percent=100,
                stage="Done",
                detail=branch,
                raw_line=f"Done: {branch}",
            )
        )
    except Exception:
        pass
    logger.log_entry(
        "repo_clone_menu.py:clone_ok",
        full_name=item.full_name,
        path=item.target_path,
        branch=branch,
    )
    return True, f"cloned {branch}"


def format_status_markers(row: CloneMenuRow) -> str:
    """Return compact on-disk / linked status tags for a clone-menu row.

    Args:
        row: Merged row.

    Returns:
        A short suffix like `` [✓disk · linked:PhraseAutomation]``,
        `` [✓disk · not linked]``, or `` [need clone]`` so already-cloned
        checkouts are obvious at a glance (not just "remote/unlinked").
    """
    if row.is_local:
        if row.is_linked:
            names = ", ".join(row.linked_project_names[:2])
            if len(row.linked_project_names) > 2:
                names += f" +{len(row.linked_project_names) - 2}"
            linked = f"linked:{names}" if names else "linked"
        else:
            linked = "not linked"
        return f" [✓disk · {linked}]"
    return " [need clone]"


def format_row_age_suffixes(row: CloneMenuRow) -> str:
    """Return activity / primary-branch ages without duplicate ``1y1y`` noise.

    Uses the same compact age vocabulary as the projects menu
    (:func:`format_relative_age` / :func:`format_commit_age_suffix`).

    * Last activity (any branch) is the primary number, via the shared ``◷``
      marker.
    * Primary-branch age is appended **only** when its compact label differs
      (so ``◷5h ◷5h(main)`` / ``1y1y`` never appears).
    * When they match: `` ◷5h · main``.
    * When they differ: `` ◷5h · main 2d``.

    Args:
        row: Merged row with computed ages.

    Returns:
        Age suffix text (may be empty when no usable timestamps exist).
    """
    act = row.activity_age_seconds
    pri = row.primary_age_seconds
    branch = row.repo.default_branch or "main"
    act_label = format_relative_age(act) if act is not None else None
    pri_label = format_relative_age(pri) if pri is not None else None
    if act_label is None and pri_label is None:
        return ""
    if act_label is not None and pri_label is not None:
        # Same compact label (e.g. both "5h" or both "1y"): paint once.
        if act_label == pri_label:
            base = format_commit_age_suffix(act)
            return f"{base} · {branch}" if base else ""
        # Distinct: activity first, then primary branch with plain age text so
        # two full ◷ markers do not smash into "1y1y".
        base = format_commit_age_suffix(act)
        return f"{base} · {branch} {pri_label}" if base else f" {branch} {pri_label}"
    if act_label is not None:
        return format_commit_age_suffix(act)
    # Primary only.
    base = format_commit_age_suffix(pri)
    return f"{base} · {branch}" if base else ""


def format_clone_row_label(
    row: CloneMenuRow,
    *,
    selected: bool = False,
    marked: bool = False,
) -> str:
    """Return one overlay line for a clone-menu row (no trailing newline).

    Args:
        row: Merged row.
        selected: Whether the cursor sits on this row (▶ marker).
        marked: Whether Space multi-select has marked this row (☑).

    Returns:
        A single display line.
    """
    cursor = "▶ " if selected else "  "
    check = "☑ " if marked else "  "
    privacy = "🔒 " if row.repo.is_private else ""
    status = format_status_markers(row)
    ages = format_row_age_suffixes(row)
    return (
        f"{cursor}{check}{privacy}{row.repo.full_name}{status}{ages}"
    )


# ---------------------------------------------------------------------------
# Favourite owners (local settings — not the shared notes document)
# ---------------------------------------------------------------------------


def favourite_owners_path(path: str | Path | None = None) -> Path:
    """Return the JSON file holding favourite GitHub owners.

    Args:
        path: Optional explicit file path (tests, alternate profiles).
    """
    if path is not None:
        return Path(path)
    return config_dir() / _FAVOURITES_FILE_NAME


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
    settings_path = favourite_owners_path(path)
    try:
        raw = settings_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        favourites = data.get(_FAVOURITES_KEY, [])
        if not isinstance(favourites, list):
            return []
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in favourites:
            owner = normalize_owner(str(item))
            key = owner.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(owner)
        return cleaned
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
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
    settings_path = favourite_owners_path(path)
    try:
        raw = settings_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        owner = data.get(_LAST_OWNER_KEY)
        if owner:
            return normalize_owner(str(owner))
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
        if logger is not None:
            logger.file_log(
                "info",
                "repo_clone_menu.py:last_owner_default",
                path=str(settings_path),
                reason=type(error).__name__,
            )
    return DEFAULT_OWNER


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
    settings_path = favourite_owners_path(path)
    existing: dict[str, Any] = {}
    try:
        if settings_path.is_file():
            loaded = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        existing = {}
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in owners:
        owner = normalize_owner(str(item))
        key = owner.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(owner)
    existing[_FAVOURITES_KEY] = cleaned
    if last_owner is not None:
        existing[_LAST_OWNER_KEY] = normalize_owner(last_owner)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        json.dumps(existing, indent=2) + "\n", encoding="utf-8"
    )
    if logger is not None:
        logger.file_log(
            "info",
            "repo_clone_menu.py:favourites_written",
            path=str(settings_path),
            count=len(cleaned),
        )
    return cleaned


def add_favourite_owner(
    owner: str,
    path: str | Path | None = None,
    *,
    logger: Any = None,
) -> list[str]:
    """Append ``owner`` to favourites if missing and return the new list."""
    current = read_favourite_owners(path, logger=logger)
    cleaned = normalize_owner(owner)
    if cleaned.lower() not in {o.lower() for o in current}:
        current.append(cleaned)
    return write_favourite_owners(current, path, logger=logger)


def remove_favourite_owner(
    owner: str,
    path: str | Path | None = None,
    *,
    logger: Any = None,
) -> list[str]:
    """Remove ``owner`` from favourites (case-insensitive) and return the list."""
    cleaned = normalize_owner(owner)
    current = [
        o
        for o in read_favourite_owners(path, logger=logger)
        if o.lower() != cleaned.lower()
    ]
    return write_favourite_owners(current, path, logger=logger)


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
    favourites = read_favourite_owners(path, logger=logger)
    cleaned = normalize_owner(owner)
    write_favourite_owners(
        favourites, path, last_owner=cleaned, logger=logger
    )
    return cleaned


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
