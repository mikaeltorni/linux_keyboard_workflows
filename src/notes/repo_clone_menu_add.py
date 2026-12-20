"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/repo_clone_menu.py (SRP split): add.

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

from .repo_clone_menu_CloneFetchProgress import CloneFetchProgress
from .repo_clone_menu_CloneMenuRow import CloneMenuRow
from .repo_clone_menu_ClonePlanItem import ClonePlanItem
from .repo_clone_menu_GitCloneProgress import GitCloneProgress
from .repo_clone_menu_RemoteRepoInfo import RemoteRepoInfo
from .repo_clone_menu_constants import CLONE_REPO_CACHE_TTL_SECONDS, ProgressCallback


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
    current = _facade().time.time() if now is None else float(now)
    if stamp > current + _facade()._FUTURE_SKEW_SECONDS:
        return None
    age = current - stamp
    if age < 0:
        return 0.0
    if age > _facade()._MAX_SANE_AGE_SECONDS:
        return None
    return age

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
    current = _facade().time.time() if now is None else float(now)
    return (current - float(fetched_at)) <= float(ttl_seconds)

def format_clone_fetch_progress_line(progress: CloneFetchProgress) -> str:
    """Return a single overlay line: progress bar + counts + status text.

    Args:
        progress: Latest fetch snapshot.

    Returns:
        A line like ``████░░░░  12/40  found 12 repos (page 1)``.
    """
    bar = _facade().format_progress_bar(progress.percent, width=12)
    if progress.total > 0:
        counts = f"{progress.found}/{progress.total}"
    else:
        counts = str(progress.found) if progress.found else "…"
    return f"   {bar}  {counts}  {progress.message}"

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
    return _facade().parse_github_slug((result.stdout or "").strip())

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
        by_name, by_slug = _facade().index_local_checkouts_detailed(projects_root)
    links_map = (
        linked_index
        if linked_index is not None
        else _facade().index_linked_project_paths(projects)
    )
    root = _facade().Path(projects_root).expanduser()
    try:
        root_resolved = str(root.resolve(strict=False))
    except OSError:
        root_resolved = str(root)
    current = _facade().time.time() if now is None else float(now)
    rows: list[_facade().CloneMenuRow] = []
    for repo in remotes:
        local_abs = _facade().resolve_local_checkout(
            repo, by_name=by_name, by_slug=by_slug, projects_root=root_resolved
        )
        local_rel: str | None = None
        if local_abs:
            try:
                local_rel = _facade().os.path.relpath(local_abs, root_resolved)
            except ValueError:
                local_rel = _facade().Path(local_abs).name
        link_pairs: list[tuple[str, str]] = []
        if local_abs:
            link_pairs = list(links_map.get(local_abs, []))
            try:
                resolved_local = str(_facade().Path(local_abs).resolve(strict=False))
            except OSError:
                resolved_local = local_abs
            for pair in links_map.get(resolved_local, []):
                if pair not in link_pairs:
                    link_pairs.append(pair)
        # Also match when a project path equals root/name even if the folder
        # is not currently a git checkout (stale tag still counts as linked).
        if not link_pairs:
            candidate = str(_facade().Path(root_resolved) / repo.name)
            link_pairs = list(links_map.get(candidate, []))
            if link_pairs and local_abs is None:
                try:
                    if _facade().Path(candidate).is_dir():
                        local_abs = candidate
                        local_rel = repo.name
                except OSError:
                    pass
        activity_age = _facade().age_seconds_from_epoch(repo.pushed_at, now=current)
        primary_age = _facade().age_seconds_from_epoch(repo.primary_committed_at, now=current)
        rows.append(
            _facade().CloneMenuRow(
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

def format_git_progress_bar(percent: int, *, width: int = 24) -> str:
    """Return a filled block bar for git-style progress (0–100).

    Args:
        percent: Completion percent.
        width: Bar width in cells.

    Returns:
        A string of ``width`` block characters (shared progress vocabulary).
    """
    return _facade().format_progress_bar(percent, width=width)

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
    log = logger or _facade().DebugLogger()
    if item.action == "skip":
        log.log_entry(
            "repo_clone_menu.py:clone_skipped",
            full_name=item.full_name,
            reason=item.reason,
        )
        return True, item.reason or "already present"
    target = _facade().Path(item.target_path)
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
        return _facade()._clone_streaming(
            cmd,
            item=item,
            branch=branch,
            timeout=timeout,
            logger=log,
            on_progress=on_progress,
            popen=popen or _facade().subprocess.Popen,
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
            stdout=_facade().subprocess.PIPE,
            stderr=_facade().subprocess.PIPE,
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
        deadline = _facade().time.monotonic() + max(float(timeout), 1.0)
        while True:
            if _facade().time.monotonic() > deadline:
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
                parsed = _facade().parse_git_clone_progress_line(line)
                if parsed is not None:
                    try:
                        on_progress(parsed)
                    except Exception:
                        pass
        if buffer.strip():
            stderr_chunks.append(buffer.strip())
            parsed = _facade().parse_git_clone_progress_line(buffer)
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
            _facade().GitCloneProgress(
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

def favourite_owners_path(path: str | Path | None = None) -> Path:
    """Return the JSON file holding favourite GitHub owners.

    Args:
        path: Optional explicit file path (tests, alternate profiles).
    """
    if path is not None:
        return _facade().Path(path)
    return _facade().config_dir() / _facade()._FAVOURITES_FILE_NAME

def add_favourite_owner(
    owner: str,
    path: str | Path | None = None,
    *,
    logger: Any = None,
) -> list[str]:
    """Append ``owner`` to favourites if missing and return the new list."""
    current = _facade().read_favourite_owners(path, logger=logger)
    cleaned = _facade().normalize_owner(owner)
    if cleaned.lower() not in {o.lower() for o in current}:
        current.append(cleaned)
    return _facade().write_favourite_owners(current, path, logger=logger)

