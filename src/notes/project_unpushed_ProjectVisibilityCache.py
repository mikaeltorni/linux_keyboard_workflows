"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): ProjectVisibilityCache.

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

from .project_unpushed_constants import VisibilityKind, _VISIBILITY_TTL_SECONDS


class ProjectVisibilityCache:
    """TTL cache of GitHub private/public classification for project menus.

    Hotkey-thread callers use :meth:`get`, which **never** runs ``gh`` inline:
    a cold miss returns ``None`` and schedules a background classify; a stale
    entry returns the last known value and refreshes off-thread. Network work
    must never stall the evdev loop (same constraint as
    :class:`ProjectUnpushedCache`, but visibility is network-bound so there is
    no synchronous cold fill). Tests inject results with :meth:`put`.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _VISIBILITY_TTL_SECONDS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Create an empty visibility cache.

        Parameters: self - the cache; ttl_seconds - how long a classification
            stays fresh; runner - subprocess runner for gh; logger - debug
            logger, or None; on_update - callback after a classify stores a
            value, or None; thread_factory - worker starter, or None for a
            daemon thread.
        Returns: None.
        """
        print(
            f"self={object.__repr__(self)} ttl_seconds={ttl_seconds} "
            f"runner={runner} logger={logger} on_update={on_update} "
            f"thread_factory={thread_factory}"
        )
        self._ttl = max(float(ttl_seconds), 0.0)
        self._runner = runner
        self._logger = logger or _facade().DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory
        self._lock = _facade().threading.Lock()
        # path -> (visibility_or_None, computed_at_monotonic, refresh_in_flight)
        self._entries: dict[str, tuple[_facade().VisibilityKind | None, float, bool]] = {}
        print(None)

    def get(self, repo_path: str | Path | None) -> VisibilityKind | None:
        """Return cached visibility for ``repo_path`` without blocking on ``gh``.

        Args:
            repo_path: Project-tagged repository path, or ``None`` when the
                project has no path.

        Returns:
            ``"private"``, ``"public"``, or ``"unknown"`` when known; ``None``
            when the path is empty or classification has not completed yet.
        """
        key = self._normalize_key(repo_path)
        if key is None:
            return None
        now = _facade().time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self._entries[key] = (None, 0.0, True)
                self._spawn_refresh(key)
                self._logger.log_entry(
                    "project_unpushed.py:visibility_cache_cold",
                    path=key,
                )
                return None
            visibility, computed_at, in_flight = entry
            age = now - computed_at
            stale = computed_at == 0.0 or age > self._ttl
            if not stale:
                return visibility
            if not in_flight:
                self._entries[key] = (visibility, computed_at, True)
                self._spawn_refresh(key)
                self._logger.log_entry(
                    "project_unpushed.py:visibility_cache_stale_refresh",
                    path=key,
                    age=round(age, 3),
                    last_visibility=visibility,
                )
            return visibility

    def peek(self, repo_path: str | Path | None) -> VisibilityKind | None:
        """Return the cached visibility without scheduling a refresh.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            Last known visibility or ``None``.
        """
        key = self._normalize_key(repo_path)
        if key is None:
            return None
        with self._lock:
            entry = self._entries.get(key)
            return None if entry is None else entry[0]

    def put(
        self,
        repo_path: str | Path,
        visibility: VisibilityKind | None,
    ) -> None:
        """Store a classification (tests, push-plan seeding, background worker).

        Args:
            repo_path: Repository path key.
            visibility: Classification result, or ``None`` when unavailable.
        """
        key = self._normalize_key(repo_path)
        if key is None:
            return
        with self._lock:
            self._entries[key] = (visibility, _facade().time.monotonic(), False)
        self._logger.log_entry(
            "project_unpushed.py:visibility_cache_put",
            path=key,
            visibility=visibility,
        )

    def prefetch(self, repo_paths: Iterable[str | Path | None]) -> None:
        """Schedule classification for each non-empty path (hotkey-safe).

        Args:
            repo_paths: Project-tagged paths to warm; empties and duplicates
                are skipped. Each path uses :meth:`get` so already-fresh
                entries are left alone.
        """
        seen: set[str] = set()
        for repo_path in repo_paths:
            key = self._normalize_key(repo_path)
            if key is None or key in seen:
                continue
            seen.add(key)
            self.get(key)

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

    def _spawn_refresh(self, key: str) -> None:
        """Start a worker that classifies ``key`` and stores the result.

        Parameters: self - the visibility cache; key - resolved repository path.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} key={key}")
        if self._thread_factory is not None:
            self._thread_factory(lambda: self._refresh_one(key))
            print(None)
            return
        worker = _facade().threading.Thread(
            target=self._refresh_one,
            args=(key,),
            name=f"project-visibility-{_facade().Path(key).name}",
            daemon=True,
        )
        worker.start()
        print(None)

    def _refresh_one(self, key: str) -> None:
        """Classify ``key`` via ``gh`` and update the cache entry."""
        visibility = _facade().classify_repo_visibility(
            key, runner=self._runner, logger=self._logger
        )
        with self._lock:
            self._entries[key] = (visibility, _facade().time.monotonic(), False)
        self._logger.log_entry(
            "project_unpushed.py:visibility_cache_refreshed",
            path=key,
            visibility=visibility,
        )
        callback = self._on_update
        if callback is not None:
            try:
                callback()
            except Exception as error:
                self._logger.log_entry(
                    "project_unpushed.py:visibility_cache_on_update_failed",
                    path=key,
                    error=str(error),
                )

