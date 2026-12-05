"""Polling deadline notifier backed by the structured notes store."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..base_component import BaseComponent
from .notes_store import NOTIFICATION_COLLECTIONS, NoteEntry, NotesStore

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "phrase-automation" / "deadline-notifications.json"
VALID_CORNERS = ("top-left", "top-center", "top-right", "bottom-right", "bottom-left")


@dataclass(frozen=True)
class DeadlineNotificationConfig:
    """Visual and timing settings for due-note overlays."""

    rgb: tuple[int, int, int] = (220, 70, 50)
    corner: str = "top-center"
    poll_seconds: float = 15.0

    @classmethod
    def load(cls, path: str | Path = DEFAULT_CONFIG_PATH) -> "DeadlineNotificationConfig":
        """Load validated settings, falling back safely when absent or malformed."""
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            rgb_values = raw.get("rgb", list(cls().rgb))
            rgb = tuple(max(0, min(int(value), 255)) for value in rgb_values)
            if len(rgb) != 3:
                raise ValueError("rgb must have three channels")
            corner = str(raw.get("corner", cls().corner))
            if corner not in VALID_CORNERS:
                corner = cls().corner
            if corner == "top-right":
                # Legacy configs pinned toasts to the top-right corner; all
                # notification types now surface at top-center instead.
                corner = "top-center"
            return cls(
                rgb=rgb,  # type: ignore[arg-type]
                corner=corner,
                poll_seconds=max(float(raw.get("poll_seconds", 15)), 1),
            )
        except (FileNotFoundError, OSError, ValueError, TypeError, json.JSONDecodeError):
            return cls()

    def css_color(self) -> str:
        """Return the configured RGB channels as an opaque-enough CSS color."""
        return f"rgba({self.rgb[0]}, {self.rgb[1]}, {self.rgb[2]}, 0.94)"


class DeadlineNotifier(BaseComponent):
    """Keep due notes visible in a dedicated corner overlay until handled."""

    def __init__(
        self,
        store: NotesStore,
        overlay,
        config: DeadlineNotificationConfig,
        logger=None,
    ):
        """Initialize a persistent notifier without starting its polling thread."""
        self.store = store
        self.overlay = overlay
        self.config = config
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state_lock = threading.RLock()
        self._active: dict[str, NoteEntry] = {}
        super().__init__(logger)
        self.store.subscribe_notification_dismissed(self.dismiss)

    def start(self) -> None:
        """Start one idempotent daemon polling thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run,
            name="phrase-automation-deadlines",
            daemon=True,
        )
        self._thread.start()
        self.logger.info(
            "deadline_notifier.py:start",
            poll_seconds=self.config.poll_seconds,
            corner=self.config.corner,
            notification_collections=NOTIFICATION_COLLECTIONS,
        )

    def stop(self) -> None:
        """Stop polling and hide/shut down the dedicated overlay."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self.overlay.hide()
        shutdown = getattr(self.overlay, "shutdown", None)
        if shutdown is not None:
            shutdown()

    def check_once(self, now: datetime | None = None) -> int:
        """Display newly due notes and keep them visible until acknowledged."""
        due = self.store.read_due(now)
        due_by_id = {entry.id: entry for entry in due}
        with self._state_lock:
            previous_ids = set(self._active)
            self._active = due_by_id
            new_ids = set(due_by_id) - previous_ids
            changed = set(due_by_id) != previous_ids
            active = list(self._active.values())
        if changed:
            self._render_active(active)
        if new_ids:
            self.logger.info(
                "deadline_notifier.py:display",
                note_ids=sorted(new_ids),
                corner=self.config.corner,
                notification_collections=NOTIFICATION_COLLECTIONS,
            )
        return len(new_ids)

    def dismiss(self, note_id: str) -> None:
        """Dismiss one visible note after N, Right, or Ctrl+Right acknowledges it."""
        with self._state_lock:
            if self._active.pop(note_id, None) is None:
                return
            active = list(self._active.values())
        self._render_active(active)
        self.logger.info(
            "deadline_notifier.py:dismiss",
            note_id=note_id,
            remaining=len(active),
        )

    def _render_active(self, entries: list[NoteEntry]) -> None:
        """Render all active deadline alerts, or hide the overlay when none remain."""
        if not entries:
            self.overlay.hide()
            return
        set_hover_dim_enabled = getattr(self.overlay, "set_hover_dim_enabled", None)
        if set_hover_dim_enabled is not None:
            set_hover_dim_enabled(True)
        self.overlay.set_color(self.config.css_color())
        self.overlay.set_position(self.config.corner)
        self.overlay.update("\n".join(f"⏰ {entry.text}" for entry in entries))

    def _run(self) -> None:
        """Poll until stopped; recoverable storage errors are logged and retried."""
        while not self._stop.is_set():
            try:
                self.check_once()
            except (OSError, ValueError) as error:
                self.logger.warn("deadline_notifier.py:poll", error=str(error))
            self._stop.wait(self.config.poll_seconds)
