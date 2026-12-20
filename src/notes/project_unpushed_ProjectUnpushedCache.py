"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): ProjectUnpushedCache.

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

from .project_unpushed_branch import compute_local_only_count
from .project_unpushed_constants import _UNPUSHED_TTL_SECONDS


class ProjectUnpushedCache:
    """TTL cache of project Git commit counts keyed by repository path.

    The browse-list footer uses :meth:`peek` plus :meth:`prime` so the first
    paint never runs Git on the hotkey thread (same contract as
    :class:`~src.notes.worktree_behind.WorktreeBehindCache`). :meth:`get` cold-
    fills synchronously when a caller asks for a cold value. Its default
    counter measures local-only commits; a caller can supply another Git count
    such as :func:`compute_off_main_count`. Stale entries return the last known
    value and refresh in the background.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _UNPUSHED_TTL_SECONDS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
        count_function: Callable[..., int | None] = compute_local_only_count,
        metric_name: str = "local_only",
    ) -> None:
        """Create an empty cache.

        Args:
            ttl_seconds: How long a successful lookup stays fresh.
            runner: Subprocess runner used for Git lookups (injectable).
            logger: Centralized debug logger; defaults to a private instance.
            on_update: Optional callback after a background refresh *changes* a
                stored count, so the overlay can repaint. Invoked off the
                caller's thread; must not block.
            thread_factory: Starts a background worker for a zero-argument
                callable. Defaults to a daemon :class:`threading.Thread`; tests
                pass ``lambda target: None`` to schedule without running Git.
            count_function: Git counter used to fill cache entries.
            metric_name: Label included in cache logs for this counter.
        """
        self._ttl = max(float(ttl_seconds), 0.0)
        self._runner = runner
        self._logger = logger or _facade().DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory
        self._count_function = count_function
        self._metric_name = str(metric_name)
        self._lock = _facade().threading.Lock()
        # path -> (count_or_None, computed_at_monotonic, refresh_in_flight)
        self._entries: dict[str, tuple[int | None, float, bool]] = {}

    def get(self, repo_path: str | Path | None) -> int | None:
        """Return the configured Git count for ``repo_path``, using the cache.

        A cold cache entry is filled with a short-timeout synchronous lookup so
        the first notes-list paint can show ``(N)`` without waiting for a later
        keystroke. Subsequent paints within the TTL return the stored value
        with no Git work. When an entry goes stale the last known value is
        returned immediately and a background worker refreshes it, so the
        hotkey thread is not blocked on multi-repo Git during navigation.

        Args:
            repo_path: Project-tagged repository path, or ``None`` when the
                project has no path.

        Returns:
            Configured commit count, or ``None`` when unavailable / pathless.
        """
        if repo_path is None:
            return None
        path_text = str(repo_path).strip()
        if not path_text:
            return None
        try:
            key = str(_facade().Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return None
        now = _facade().time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                # Cold miss: compute once under a short timeout so the footer
                # can show brackets on the first open paint.
                pass
            else:
                count, computed_at, in_flight = entry
                age = now - computed_at
                stale = computed_at == 0.0 or age > self._ttl
                if not stale:
                    return count
                if not in_flight:
                    self._entries[key] = (count, computed_at, True)
                    self._spawn_refresh(key)
                    self._logger.log_entry(
                        "project_unpushed.py:cache_stale_refresh",
                        path=key,
                        age=round(age, 3),
                        last_count=count,
                    )
                return count
        # Cold path (no lock held during Git).
        count = self._count_function(key, runner=self._runner)
        with self._lock:
            self._entries[key] = (count, _facade().time.monotonic(), False)
        self._logger.log_entry(
            "project_unpushed.py:cache_cold_fill",
            path=key,
            count=count,
            metric=self._metric_name,
        )
        return count

    def peek(self, repo_path: str | Path | None) -> int | None:
        """Return the cached count without scheduling a refresh.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            Last known count or ``None``.
        """
        if repo_path is None:
            return None
        path_text = str(repo_path).strip()
        if not path_text:
            return None
        try:
            key = str(_facade().Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return None
        with self._lock:
            entry = self._entries.get(key)
            return None if entry is None else entry[0]

    def prime(self, repo_paths: Iterable[str | Path | None]) -> None:
        """Schedule background refreshes for missing or stale paths.

        Returns immediately; Git never runs on the caller thread. Duplicate
        paths and in-flight refreshes collapse to one worker.

        Args:
            repo_paths: Project-tagged paths about to be drawn. ``None`` and
                blank entries are ignored.
        """
        now = _facade().time.monotonic()
        stale: list[str] = []
        with self._lock:
            for repo_path in repo_paths:
                key = self._normalize_key(repo_path)
                if key is None:
                    continue
                entry = self._entries.get(key)
                if entry is None:
                    self._entries[key] = (None, 0.0, True)
                    stale.append(key)
                    continue
                count, computed_at, in_flight = entry
                if in_flight:
                    continue
                if computed_at != 0.0 and (now - computed_at) <= self._ttl:
                    continue
                self._entries[key] = (count, computed_at, True)
                stale.append(key)
        if stale:
            self._logger.log_entry(
                "project_unpushed.py:cache_prime",
                path_count=len(stale),
            )
        for key in stale:
            self._spawn_refresh(key)

    def put(self, repo_path: str | Path, count: int | None) -> None:
        """Store a computed count (used by tests and the background worker).

        Args:
            repo_path: Repository path key.
            count: Ahead count, or ``None`` when unavailable.
        """
        try:
            key = str(_facade().Path(str(repo_path)).expanduser().resolve(strict=False))
        except OSError:
            return
        with self._lock:
            self._entries[key] = (count, _facade().time.monotonic(), False)

    @staticmethod
    def _normalize_key(repo_path: str | Path | None) -> str | None:
        """Resolve ``repo_path`` to a stable cache key, or ``None`` if empty."""
        if repo_path is None:
            return None
        path_text = str(repo_path).strip()
        if not path_text:
            return None
        try:
            return str(_facade().Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return None

    def invalidate(
        self,
        repo_path: str | Path | None,
        *,
        recompute: bool = True,
    ) -> None:
        """Drop or refresh the cached count for ``repo_path`` after a push.

        Args:
            repo_path: Repository path to invalidate.
            recompute: When True (default), recompute immediately and store the
                new count so the footer updates without waiting for TTL. When
                False, only marks the entry stale for the next :meth:`get`.
        """
        if repo_path is None:
            return
        path_text = str(repo_path).strip()
        if not path_text:
            return
        try:
            key = str(_facade().Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return
        if recompute:
            count = self._count_function(key, runner=self._runner)
            with self._lock:
                self._entries[key] = (count, _facade().time.monotonic(), False)
            self._logger.log_entry(
                "project_unpushed.py:cache_invalidated_recompute",
                path=key,
                count=count,
                metric=self._metric_name,
            )
            return
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return
            count, _computed_at, _in_flight = entry
            self._entries[key] = (count, 0.0, False)
        self._logger.log_entry(
            "project_unpushed.py:cache_invalidated",
            path=key,
        )

    def _spawn_refresh(self, key: str) -> None:
        """Start a daemon worker that recomputes ``key`` and stores the result."""
        if self._thread_factory is not None:
            self._thread_factory(lambda: self._refresh_one(key))
            return
        worker = _facade().threading.Thread(
            target=self._refresh_one,
            args=(key,),
            name=f"project-unpushed-{_facade().Path(key).name}",
            daemon=True,
        )
        worker.start()

    def _refresh_one(self, key: str) -> None:
        """Compute the unpushed count for ``key`` and update the cache entry."""
        count = self._count_function(key, runner=self._runner)
        with self._lock:
            previous = self._entries.get(key)
            self._entries[key] = (count, _facade().time.monotonic(), False)
        changed = previous is None or previous[0] != count
        self._logger.log_entry(
            "project_unpushed.py:cache_refreshed",
            path=key,
            count=count,
            changed=changed,
            metric=self._metric_name,
        )
        if changed and self._on_update is not None:
            try:
                self._on_update()
            except Exception as error:  # pragma: no cover - defensive UI boundary
                self._logger.log_entry(
                    "project_unpushed.py:cache_on_update_failed",
                    path=key,
                    error=str(error),
                )

