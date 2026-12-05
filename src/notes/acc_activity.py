"""Read ACC's shared activity snapshot away from the keyboard event loop."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path


class AccActivityCache:
    """Keep the latest ACC workspace activity in an in-memory display cache."""

    def __init__(self, home=None, on_update=None, ttl_seconds=5.0, thread_factory=None, logger=None):
        """Create an empty cache for ACC's activity snapshot.

        Parameters: self - cache; home - optional user home; on_update - optional repaint callback; ttl_seconds - minimum refresh interval; thread_factory - optional worker launcher; logger - optional compatibility logger.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} home={home} on_update={on_update} ttl_seconds={ttl_seconds} thread_factory={thread_factory} logger={logger}")
        self._path = Path(os.environ.get("CODEX_AGENT_TRACKER_STATE_DIR", Path(home or Path.home()) / ".local/state/codex-agent-tracker")) / "daily_activity.json"
        self._on_update = on_update
        self._ttl = max(float(ttl_seconds), 0.0)
        self._thread_factory = thread_factory
        self._lock = threading.Lock()
        self._next = 0.0
        self._in_flight = False
        self._data = {}
        print(None)

    def prime(self, paths=()):
        """Schedule a snapshot read without waiting on file I/O.

        Parameters: self - cache; paths - compatibility argument for project rows.
        Returns: None.
        """
        launch = False
        with self._lock:
            now = time.monotonic()
            if not self._in_flight and now >= self._next:
                self._in_flight = True
                self._next = now + self._ttl
                launch = True
        if launch:
            if self._thread_factory is not None:
                self._thread_factory(self._refresh)
            else:
                threading.Thread(target=self._refresh, name="acc-activity-reader", daemon=True).start()

    def workspace(self, *, trace=False):
        """Return cached workspace day maps without performing I/O.

        Parameters: self - cache.
            trace - enable synchronous diagnostics.
        Returns: copied commits, star gains, star losses, tokens and runtime mappings.
        """
        if trace:
            print(f"self={self} trace={trace}")
        with self._lock:
            daily = self._data.get("daily") if isinstance(self._data.get("daily"), dict) else {}
            result = {key: dict(daily.get(key)) if isinstance(daily.get(key), dict) else {} for key in ("commits", "stars", "tokens", "minus_stars")}
            runtime = daily.get("runtime")
            if isinstance(runtime, dict):
                result["runtime"] = {day: dict(cell) for day, cell in runtime.items() if isinstance(cell, dict)}
        if trace:
            print(result)
        return result

    def project(self, path, *, trace=False):
        """Return cached activity for one registered project.

        Parameters: self - cache; path - optional project checkout path.
            trace - enable synchronous diagnostics.
        Returns: copied commits, star gains, star losses and token mappings.
        """
        if trace:
            print(f"self={self} path={path} trace={trace}")
        key = os.path.abspath(os.path.expanduser(os.fspath(path))) if path else ""
        with self._lock:
            aliases = self._data.get("aliases") if isinstance(self._data.get("aliases"), dict) else {}
            key = aliases.get(key, key)
            projects = self._data.get("projects") if isinstance(self._data.get("projects"), dict) else {}
            project = projects.get(key) if isinstance(projects.get(key), dict) else {}
            result = {name: dict(project.get(name)) if isinstance(project.get(name), dict) else {} for name in ("commits", "stars", "tokens", "minus_stars")}
        if trace:
            print(result)
        return result

    def peek(self, path):
        """Return cached commit days for compatibility with Notes graph callers.

        Parameters: self - cache; path - optional project checkout path.
        Returns: copied commit counts for the project.
        """
        result = self.project(path)["commits"]
        return result

    def _refresh(self):
        """Refresh the snapshot on a worker and request repaint after changes.

        Parameters: self - cache.
        Returns: None.
        """
        print(f"self={self}")
        try:
            value = json.loads(self._path.read_text(encoding="utf-8"))
            value = value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            value = {}
        with self._lock:
            changed = value != self._data
            self._data = value
            self._in_flight = False
        if changed and self._on_update is not None:
            self._on_update()
        print(None)
