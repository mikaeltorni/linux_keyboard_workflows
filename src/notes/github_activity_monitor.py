"""Subscribe to ACC's published GitHub star/fork activity log.

ACC is the source of truth: its tracker polls the linked repositories'
stargazers and records starred, unstarred and forked events -- including the
username of who removed a star -- into
``$CODEX_AGENT_TRACKER_STATE_DIR/github_activity.json``. This monitor only
reads that document on its own daemon thread, so the notes UI and the
dedicated notifier stay dependent on ACC and never call the GitHub API
themselves. The first poll establishes a baseline without notifications;
later polls announce each newly recorded gain and each -REDSTAR removal.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Callable

from ..base_component import BaseComponent
from .notes_store import GithubActivityEntry

POLL_SECONDS = 60.0
ACC_STATE_DIR_ENV = "CODEX_AGENT_TRACKER_STATE_DIR"
ACC_DEFAULT_STATE_DIR = Path.home() / ".local/state/codex-agent-tracker"
ACC_ACTIVITY_FILENAME = "github_activity.json"
ACTIVITY_KINDS = ("starred", "unstarred", "forked")
REQUIRED_FIELDS = ("kind", "repository", "username", "occurred_at", "detected_at")


def acc_github_activity_path(home: Path | None = None) -> Path:
    """Return ACC's published GitHub activity document path.

    Args:
        home: User home used when ``CODEX_AGENT_TRACKER_STATE_DIR`` is unset.

    Returns:
        Path of ``github_activity.json`` inside ACC's state directory.
    """
    override = os.environ.get(ACC_STATE_DIR_ENV)
    if override:
        return Path(override) / ACC_ACTIVITY_FILENAME
    base = home if home is not None else Path.home()
    return base / ".local" / "state" / "codex-agent-tracker" / ACC_ACTIVITY_FILENAME


def github_activity_from_value(value: object) -> GithubActivityEntry | None:
    """Validate one decoded activity record.

    Args:
        value: Decoded JSON value from ACC's activity document.

    Returns:
        A :class:`GithubActivityEntry`, or ``None`` when invalid.
    """
    if not isinstance(value, dict) or value.get("kind") not in ACTIVITY_KINDS:
        return None
    if not all(isinstance(value.get(name), str) and value[name] for name in REQUIRED_FIELDS):
        return None
    return GithubActivityEntry(
        kind=str(value["kind"]),
        repository=str(value["repository"]),
        username=str(value["username"]),
        occurred_at=str(value["occurred_at"]),
        detected_at=str(value["detected_at"]),
    )


def read_acc_github_activity(path: str | Path) -> tuple[GithubActivityEntry, ...]:
    """Read ACC's published activity entries, oldest first.

    Args:
        path: ACC ``github_activity.json`` path.

    Returns:
        Validated activity entries; empty when the file is missing or damaged.
    """
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        document = {}
    raw = document.get("entries") if isinstance(document, dict) else None
    if not isinstance(raw, list):
        return ()
    return tuple(
        entry
        for value in raw
        if (entry := github_activity_from_value(value)) is not None
    )


def entry_key(entry: GithubActivityEntry) -> tuple[str, str, str, str]:
    """Return the dedupe key for one activity entry.

    Args:
        entry: Validated activity entry.

    Returns:
        ``(kind, repository, username, occurred_at)``, case-folded.
    """
    return (
        entry.kind,
        entry.repository.casefold(),
        entry.username.casefold(),
        entry.occurred_at,
    )


class GithubActivityMonitor(BaseComponent):
    """Watch ACC's activity log and notify for newly recorded actors."""

    def __init__(
        self,
        store,
        notifier,
        *,
        poll_seconds: float = POLL_SECONDS,
        activity_path: str | Path | None = None,
        reader: Callable[[str | Path], tuple[GithubActivityEntry, ...]] = read_acc_github_activity,
        logger=None,
    ) -> None:
        """Initialize the subscriber without starting its worker thread.

        Args:
            store: Notes store, used only to seed the seen-set from legacy entries.
            notifier: Dedicated presenter for newly recorded gains and removals.
            poll_seconds: Interval between reads of ACC's activity document.
            activity_path: Optional ACC document path override for tests.
            reader: Injectable reader for tests.
            logger: Shared debug logger.
        """
        self.store = store
        self.notifier = notifier
        self.poll_seconds = max(float(poll_seconds), 1.0)
        self._activity_path = (
            Path(activity_path) if activity_path is not None else acc_github_activity_path()
        )
        self._reader = reader
        self._seen: set[tuple[str, str, str, str]] = set()
        self._latest_activity: tuple[GithubActivityEntry, ...] = ()
        self._stop_event = threading.Event()
        self._condition = threading.Condition()
        self._refresh_pending = False
        self._poll_complete: Callable[[], None] | None = None
        self._thread: threading.Thread | None = None
        self._first_poll = True
        super().__init__(logger)
        for entry in self.store.read_github_activity():
            self._seen.add(entry_key(entry))
        self._load_activity()

    def latest_activity(self) -> tuple[GithubActivityEntry, ...]:
        """Return the last worker-loaded log without any file I/O."""
        return self._latest_activity

    def _load_activity(self) -> None:
        """Merge ACC's published activity with legacy notes entries.

        ACC's poller cannot see removals that happened before its first
        baseline, so entries still only present in the legacy notes log are
        unioned in (deduped by entry key) to keep old -REDSTAR rows visible.
        """
        acc_entries = self._reader(self._activity_path)
        seen = {entry_key(entry) for entry in acc_entries}
        merged = list(acc_entries)
        for entry in self.store.read_github_activity():
            if entry_key(entry) not in seen:
                seen.add(entry_key(entry))
                merged.append(entry)
        self._latest_activity = tuple(merged)

    def start(self) -> None:
        """Start one daemon polling thread, if it is not already running."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="github-activity-monitor",
            daemon=True,
        )
        self._thread.start()
        self.logger.info(
            "github_activity_monitor.py:start",
            poll_seconds=self.poll_seconds,
            activity_path=str(self._activity_path),
        )

    def stop(self) -> None:
        """Request monitor shutdown and briefly join its worker."""
        self._stop_event.set()
        with self._condition:
            self._condition.notify_all()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    def request_refresh(self) -> None:
        """Wake the worker for an immediate scan without blocking the caller."""
        with self._condition:
            self._refresh_pending = True
            self._condition.notify_all()
        self.logger.info("github_activity_monitor.py:refresh_requested")

    def set_poll_complete(self, callback: Callable[[], None] | None) -> None:
        """Register the UI wakeup callback invoked after each completed scan."""
        self._poll_complete = callback

    def _run(self) -> None:
        """Poll immediately, then at the configured interval until stopped."""
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception as error:  # pragma: no cover - worker boundary
                self.logger.warn(
                    "github_activity_monitor.py:poll_failed",
                    error=str(error),
                )
            with self._condition:
                self._condition.wait_for(
                    lambda: self._stop_event.is_set() or self._refresh_pending,
                    timeout=self.poll_seconds,
                )
                self._refresh_pending = False

    def poll_once(self) -> None:
        """Read ACC's activity document once and announce newly recorded events."""
        self._load_activity()
        try:
            fresh = [
                entry
                for entry in self._latest_activity
                if entry_key(entry) not in self._seen
            ]
            self._seen.update(entry_key(entry) for entry in self._latest_activity)
            if not self._first_poll:
                for entry in fresh:
                    if entry.kind == "unstarred":
                        self.notifier.show_loss("star", entry.repository, entry.username)
                    elif entry.kind == "starred":
                        self.notifier.show_gain("star", entry.repository, entry.username)
                    elif entry.kind == "forked":
                        self.notifier.show_gain("fork", entry.repository, entry.username)
        finally:
            self._first_poll = False
            self.logger.info("github_activity_monitor.py:poll_complete")
            callback = self._poll_complete
            if callback is not None:
                try:
                    callback()
                except Exception as error:  # pragma: no cover - UI boundary
                    self.logger.warn(
                        "github_activity_monitor.py:poll_callback_failed",
                        error=str(error),
                    )
