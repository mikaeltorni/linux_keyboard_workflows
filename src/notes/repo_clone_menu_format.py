"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): format.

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
from .repo_clone_menu_RemoteRepoInfo import RemoteRepoInfo
from .repo_clone_menu_constants import ProgressCallback, _IO_TIMEOUT_SECONDS, _REPO_LIST_LIMIT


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
    log = logger or _facade().DebugLogger()
    cleaned = _facade().normalize_owner(owner)
    current = _facade().time.time() if now is None else float(now)

    if use_cache and not force_refresh:
        cached = _facade().read_owner_repo_cache(cleaned, cache_path, now=current, logger=log)
        if cached is not None:
            repos, fetched_at = cached
            if _facade().cache_is_fresh(fetched_at, now=current):
                age = max(current - fetched_at, 0.0)
                _facade()._emit_progress(
                    on_progress,
                    _facade().CloneFetchProgress(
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

    _facade()._emit_progress(
        on_progress,
        _facade().CloneFetchProgress(
            phase="connect",
            message=f"connecting to GitHub… ({cleaned})",
            owner=cleaned,
            percent=5,
        ),
    )
    repos = _facade()._list_owner_repos_graphql(
        cleaned,
        runner=runner,
        limit=limit,
        timeout=timeout,
        logger=log,
        on_progress=on_progress,
    )
    if repos is None:
        _facade()._emit_progress(
            on_progress,
            _facade().CloneFetchProgress(
                phase="cli",
                message=f"GraphQL unavailable — trying gh repo list…",
                owner=cleaned,
                percent=40,
            ),
        )
        repos = _facade()._list_owner_repos_cli(
            cleaned,
            runner=runner,
            limit=limit,
            timeout=timeout,
            logger=log,
            on_progress=on_progress,
        )
    repos.sort(key=lambda r: r.pushed_at if r.pushed_at is not None else -1.0, reverse=True)
    try:
        _facade().write_owner_repo_cache(
            cleaned, repos, cache_path, fetched_at=current, logger=log
        )
    except OSError as error:
        log.log_entry(
            "repo_clone_menu.py:cache_write_failed",
            owner=cleaned,
            error=str(error),
        )
    _facade()._emit_progress(
        on_progress,
        _facade().CloneFetchProgress(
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
        payload = _facade().json.loads(result.stdout or "[]")
    except _facade().json.JSONDecodeError:
        logger.log_entry("repo_clone_menu.py:list_cli_bad_json", owner=owner)
        return []
    if not isinstance(payload, list):
        return []
    repos: list[_facade().RemoteRepoInfo] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        parsed = _facade().parse_remote_repo_payload(item, owner=owner)
        if parsed is not None:
            repos.append(parsed)
            if len(repos) % 10 == 0 or len(repos) == 1:
                _facade()._emit_progress(
                    on_progress,
                    _facade().CloneFetchProgress(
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
    repos: list[_facade().RemoteRepoInfo] = []
    cursor: str | None = None
    remaining = max(1, int(limit))
    saw_success = False
    page_num = 0
    total_count = 0
    while remaining > 0:
        page = min(_facade()._GRAPHQL_PAGE_SIZE, remaining)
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
            payload = _facade().json.loads(result.stdout or "{}")
        except _facade().json.JSONDecodeError:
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
            parsed = _facade().parse_remote_repo_payload(item, owner=owner)
            if parsed is not None:
                repos.append(parsed)
                remaining -= 1
                if remaining <= 0:
                    break
        if progress_total > 0:
            percent = 10 + int(80 * min(len(repos), progress_total) / progress_total)
        else:
            percent = min(10 + page_num * 25, 90)
        _facade()._emit_progress(
            on_progress,
            _facade().CloneFetchProgress(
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
    by_name, _by_slug = _facade().index_local_checkouts_detailed(projects_root)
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
    base = _facade().Path(projects_root).expanduser()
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
        if prev is None or _facade().Path(prev).name.lower() != name_key:
            by_name[name_key] = abs_path
        slug = _facade()._checkout_github_slug(abs_path, runner=runner, timeout=timeout)
        if slug:
            slug_key = slug.lower()
            repo_part = slug_key.split("/", 1)[-1]
            prev_slug = by_slug.get(slug_key)
            # Prefer the folder whose basename matches the GitHub repo name.
            if prev_slug is None:
                by_slug[slug_key] = abs_path
            elif (
                _facade().Path(abs_path).name.lower() == repo_part
                and _facade().Path(prev_slug).name.lower() != repo_part
            ):
                by_slug[slug_key] = abs_path
    return by_name, by_slug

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
        expanded = str(_facade().Path(str(path)).expanduser())
        keys = {expanded}
        try:
            keys.add(str(_facade().Path(expanded).resolve(strict=False)))
        except OSError:
            pass
        for key in keys:
            bucket = linked.setdefault(key, [])
            if pair not in bucket:
                bucket.append(pair)
    return linked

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
    act_label = _facade().format_relative_age(act) if act is not None else None
    pri_label = _facade().format_relative_age(pri) if pri is not None else None
    if act_label is None and pri_label is None:
        return ""
    if act_label is not None and pri_label is not None:
        # Same compact label (e.g. both "5h" or both "1y"): paint once.
        if act_label == pri_label:
            base = _facade().format_commit_age_suffix(act)
            return f"{base} · {branch}" if base else ""
        # Distinct: activity first, then primary branch with plain age text so
        # two full ◷ markers do not smash into "1y1y".
        base = _facade().format_commit_age_suffix(act)
        return f"{base} · {branch} {pri_label}" if base else f" {branch} {pri_label}"
    if act_label is not None:
        return _facade().format_commit_age_suffix(act)
    # Primary only.
    base = _facade().format_commit_age_suffix(pri)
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
    status = _facade().format_status_markers(row)
    ages = _facade().format_row_age_suffixes(row)
    return (
        f"{cursor}{check}{privacy}{row.repo.full_name}{status}{ages}"
    )

