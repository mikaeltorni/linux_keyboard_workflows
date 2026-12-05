"""Background GitHub star and fork counts for project-tagged repositories.

The UI calls :meth:`ProjectGithubStatsCache.get` on the input thread. It only
reads memory there; a daemon worker resolves the checkout's GitHub origin and
calls the repository REST endpoint through the already-installed ``gh`` CLI.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..debug_logger import DebugLogger
from .project_unpushed import parse_github_slug

_GIT_TIMEOUT_SECONDS = 1.0
_GH_TIMEOUT_SECONDS = 8.0
_STATS_TTL_SECONDS = 300.0


@dataclass(frozen=True)
class ProjectGithubStats:
    """The two API counters and identity of a single GitHub repository."""

    stars: int
    forks: int
    repo_slug: str = ""


def fetch_github_stats(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger: DebugLogger | None = None,
) -> ProjectGithubStats | None:
    """Read ``stargazers_count`` and ``forks_count`` from GitHub's repo API.

    Args:
        repo_path: Local checkout whose origin names the GitHub repository.
        runner: Injectable subprocess runner for Git and ``gh api``.
        logger: Centralized logger; failures are recorded without remote URLs.

    Returns:
        Counts when the origin and API response are usable, otherwise ``None``.
    """
    log = logger or DebugLogger()
    if not repo_path:
        return None
    try:
        repo = Path(repo_path).expanduser().resolve(strict=False)
        if not repo.is_dir():
            return None
        remote = runner(
            ["git", "remote", "get-url", "origin"],
            cwd=str(repo), text=True, capture_output=True, check=False,
            timeout=_GIT_TIMEOUT_SECONDS,
        )
        if remote.returncode != 0:
            log.log_entry("project_github_stats.py:origin_unavailable", path=str(repo))
            return None
        slug = parse_github_slug(remote.stdout or "")
        if slug is None:
            log.log_entry("project_github_stats.py:origin_not_github", path=str(repo))
            return None
        response = runner(
            ["gh", "api", f"repos/{slug}"],
            cwd=str(repo), text=True, capture_output=True, check=False,
            timeout=_GH_TIMEOUT_SECONDS,
        )
        if response.returncode != 0:
            log.log_entry(
                "project_github_stats.py:api_failed", path=str(repo),
                returncode=response.returncode,
            )
            return None
        payload = json.loads(response.stdout or "")
        if not isinstance(payload, dict):
            log.log_entry("project_github_stats.py:invalid_response", path=str(repo))
            return None
        stars = payload.get("stargazers_count")
        forks = payload.get("forks_count")
        if not all(type(value) is int and value >= 0 for value in (stars, forks)):
            log.log_entry("project_github_stats.py:invalid_counts", path=str(repo))
            return None
        stats = ProjectGithubStats(stars, forks, slug)
        log.log_entry(
            "project_github_stats.py:api_loaded", path=str(repo),
            stars=stars, forks=forks,
        )
        return stats
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        log.log_entry(
            "project_github_stats.py:lookup_failed", path=str(repo_path),
            error=str(error),
        )
        return None


class ProjectGithubStatsCache:
    """Keep API lookups off the input thread and repaint when counts arrive."""

    def __init__(
        self,
        *,
        ttl_seconds: float = _STATS_TTL_SECONDS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Create a TTL cache with injectable external calls for tests.

        Args:
            ttl_seconds: Minimum interval between API requests for one repo.
            runner: Subprocess runner used by the background worker.
            logger: Centralized diagnostic logger.
            on_update: Callback when counts change after a fetch.
            thread_factory: Injectable worker launcher for quiet tests.
        """
        self._ttl = max(float(ttl_seconds), 0.0)
        self._runner = runner
        self._logger = logger or DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory
        self._lock = threading.Lock()
        # path -> (last_good_counts, captured_at, refresh_in_flight)
        self._entries: dict[
            str, tuple[ProjectGithubStats | None, float | None, bool]
        ] = {}

    def get(self, repo_path: str | Path | None) -> ProjectGithubStats | None:
        """Return cached counts and refresh a missing or stale value in background.

        Args:
            repo_path: Local checkout path, or ``None`` for an unlinked project.

        Returns:
            Last good counts, or ``None`` before a successful API lookup.
        """
        if not repo_path:
            return None
        try:
            key = str(Path(repo_path).expanduser().resolve(strict=False))
        except OSError:
            return None
        now = time.monotonic()
        event = ""
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                stats = None
                self._entries[key] = (None, None, True)
                event = "cache_miss"
            else:
                stats, captured_at, in_flight = entry
                if not in_flight and (
                    captured_at is None or now - captured_at >= self._ttl
                ):
                    self._entries[key] = (stats, captured_at, True)
                    event = "cache_stale_refresh"
        if not event:
            return stats
        self._logger.log_entry(f"project_github_stats.py:{event}", path=key)
        task = lambda: self._refresh_one(key)
        if self._thread_factory is not None:
            self._thread_factory(task)
        else:
            threading.Thread(
                target=task, name=f"project-github-{Path(key).name}", daemon=True,
            ).start()
        return stats

    def _refresh_one(self, key: str) -> None:
        """Fetch one checkout and notify the overlay if its value changed."""
        try:
            stats = fetch_github_stats(key, runner=self._runner, logger=self._logger)
        except Exception as error:  # Worker boundary must release in-flight state.
            self._logger.log_entry(
                "project_github_stats.py:worker_failed", path=key, error=str(error),
            )
            stats = None
        with self._lock:
            prior = self._entries.get(key, (None, None, False))[0]
            current = stats if stats is not None else prior
            self._entries[key] = (current, time.monotonic(), False)
        self._logger.log_entry(
            "project_github_stats.py:cache_refreshed", path=key,
            available=stats is not None, changed=current != prior,
        )
        if current != prior and self._on_update is not None:
            try:
                self._on_update()
            except Exception as error:
                self._logger.log_entry(
                    "project_github_stats.py:on_update_failed", path=key,
                    error=str(error),
                )
