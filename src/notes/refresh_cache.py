"""Last known fact per checkout, refreshed on a thread so the hotkey thread never waits."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from ..debug_logger import DebugLogger
from .checkout_key import checkout_key

# Capture time of an entry that is due for a refresh.
_STALE = float("-inf")


class RefreshCache:
    """Serve cached values at once and reload the ones older than a time limit."""

    def __init__(
        self,
        load: Callable[[str], Any],
        *,
        ttl_seconds: float,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Create an empty cache.

        Parameters: self - cache; load - reads one checkout; ttl_seconds - how long a value
            stays fresh; logger - debug log; on_update - called after a value changed;
            thread_factory - runs a refresh, by default on a daemon thread.
        Returns: None.
        """
        print(f"ttl_seconds={ttl_seconds}", file=sys.stderr)
        self._load = load
        self._ttl = max(float(ttl_seconds), 0.0)
        self._logger = logger or DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory or _start_daemon
        self._lock = threading.Lock()
        # path -> (value, captured_at_monotonic, refresh_in_flight)
        self._entries: dict[str, tuple[Any, float, bool]] = {}
        print(None, file=sys.stderr)

    def peek(self, repo_path: str | Path | None) -> Any:
        """Return the cached value without starting any work.

        Parameters: self - cache; repo_path - project path.
        Returns: the last value, or None when nothing is known.
        """
        # No trace: every indicator redraw calls this once per project.
        return self._known(repo_path)

    def get(self, repo_path: str | Path | None) -> Any:
        """Return the cached value and refresh it in the background when it is old.

        Parameters: self - cache; repo_path - project path.
        Returns: the last value, or None when nothing is known.
        """
        # No trace: the input thread calls this and must never wait for output.
        result = self.peek(repo_path)
        self.prime([repo_path])
        return result

    def _known(self, repo_path: str | Path | None) -> Any:
        """Return the stored value.

        Parameters: self - cache; repo_path - project path.
        Returns: the value as it was loaded, or None when nothing is known.
        """
        # No trace: every indicator redraw calls this once per project.
        with self._lock:
            entry = self._entries.get(checkout_key(repo_path) or "")
        return None if entry is None else entry[0]

    def put(self, repo_path: str | Path | None, value: Any, *, fresh: bool = True) -> None:
        """Store a value.

        Parameters: self - cache; repo_path - project path; value - value to store;
            fresh - False when it should be reloaded at the next chance.
        Returns: None.
        """
        # No trace: the input thread calls this and must never wait for output.
        key = checkout_key(repo_path)
        if key is not None:
            with self._lock:
                in_flight = self._entries.get(key, (None, _STALE, False))[2]
                self._entries[key] = (value, time.monotonic() if fresh else _STALE, in_flight)

    def prime(self, repo_paths: Iterable[str | Path | None]) -> None:
        """Reload missing and old values in the background.

        Parameters: self - cache; repo_paths - project paths about to be drawn.
        Returns: None, at once.
        """
        # No trace: the input thread calls this and must never wait for output.
        due: list[str] = []
        now = time.monotonic()
        keys = {key for key in map(checkout_key, repo_paths) if key is not None}
        with self._lock:
            for key in sorted(keys):
                value, captured_at, in_flight = self._entries.get(key, (None, _STALE, False))
                if not in_flight and now - captured_at > self._ttl:
                    self._entries[key] = (value, captured_at, True)
                    due.append(key)
        for key in due:
            self._thread_factory(lambda key=key: self._refresh(key))

    def reload(self, repo_path: str | Path | None) -> None:
        """Load a value now, for a caller that knows it changed.

        Parameters: self - cache; repo_path - project path.
        Returns: None.
        """
        print(f"repo_path={repo_path}", file=sys.stderr)
        key = checkout_key(repo_path)
        if key is not None:
            self._refresh(key)
        print(None, file=sys.stderr)

    def _refresh(self, key: str) -> None:
        """Reload one checkout and announce a changed value.

        Parameters: self - cache; key - resolved checkout path.
        Returns: None; a failed read keeps the last value.
        """
        print(f"key={key}", file=sys.stderr)
        previous = self._known(key)
        try:
            value = self._load(key)
        except (OSError, ValueError) as error:
            self._logger.log_entry("refresh_cache.py:load_failed", path=key, error=str(error))
            value = previous
        with self._lock:
            self._entries[key] = (value, time.monotonic(), False)
        if value != previous and self._on_update is not None:
            try:
                self._on_update()
            except Exception as error:  # pragma: no cover - defensive UI boundary
                self._logger.log_entry("refresh_cache.py:on_update_failed", path=key, error=str(error))
        print(None, file=sys.stderr)


def _start_daemon(work: Callable[[], None]) -> None:
    """Run work on a daemon thread.

    Parameters: work - function without arguments.
    Returns: None.
    """
    # No trace: the input thread calls this and must never wait for output.
    threading.Thread(target=work, name="notes-refresh", daemon=True).start()
