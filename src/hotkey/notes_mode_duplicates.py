"""Live duplicate-detection for the notes overlay.

Background scanning of the compose buffer for near-duplicate notes, the
debounce ticker that refreshes the overlay while the scan runs, and the
status/summary blocks the renderer shows for the scan result.
"""

from __future__ import annotations

import math
import threading
import time

from ..notes.copy_notifier import (
    format_similar_notes_body,
)
from ..notes.notes_store import (
    NoteDuplicate,
)


class NotesDuplicatesMixin:
    """Live duplicate scanning and its overlay status blocks."""

    def _reset_live_duplicates(self) -> None:
        """Drop the live duplicate preview so a new compose starts empty.

        Called whenever the compose buffer is replaced wholesale (new note,
        edit of an existing note), keeping stale matches from the previous
        draft off the screen until the next scan runs.
        """
        self._live_dupe_matches = []
        self._live_dupe_text = None
        self._live_dupe_at = 0.0
        # The next draft restarts the initial-delay clock from its own first
        # keystroke rather than inheriting the previous draft's head start.
        self._live_dupe_typing_started_at = None
        with self._live_dupe_lock:
            self._live_dupe_pending = None
            self._live_dupe_scan_text = None
            self._live_dupe_error = None

    def _run_live_duplicate_scan(self, text: str) -> None:
        """Rank the store against ``text`` off the evdev thread.

        Args:
            text: Stripped compose buffer the scan was started for.

        The result (or the error message) is parked in ``_live_dupe_pending``
        and picked up by the next render, so the worker never touches UI state
        directly.
        """
        matches: list[NoteDuplicate] | None = None
        error: str | None = None
        try:
            matches = self.store.rank_similar_notes(text)
        except Exception as exc:  # pragma: no cover - store I/O guard
            # A failing preview must never block typing; surface it in the
            # status line and keep the last good result on screen.
            error = str(exc) or exc.__class__.__name__
            self.logger.warning("notes_mode.py live duplicate scan failed: %s", exc)
        with self._live_dupe_lock:
            self._live_dupe_pending = (text, matches, error)
        self.log_entry(
            "notes_mode.py_live_duplicate_scan_done",
            matches=len(matches) if matches is not None else -1,
            error=error,
        )
        # Repaint straight away instead of waiting up to a ticker second, so
        # the ranked list appears the moment the scan lands. An inline runner
        # is already inside a render, which will pick the result up itself.
        inline = self._live_dupe_launch_thread == threading.get_ident()
        if self.mode == "compose" and not inline:
            try:
                self.overlay.update(self._render_compose())
            except Exception as exc:  # pragma: no cover - overlay guard
                self.logger.warning(
                    "notes_mode.py live duplicate repaint failed: %s", exc
                )

    def _drain_live_duplicate_result(self, now: float) -> None:
        """Adopt a finished worker scan into the rendered preview state.

        Args:
            now: Monotonic timestamp recorded as the last successful scan time,
                which starts the countdown to the next refresh.
        """
        with self._live_dupe_lock:
            pending = self._live_dupe_pending
            self._live_dupe_pending = None
        if pending is None:
            return
        scanned_text, matches, error = pending
        if self._live_dupe_scan_text == scanned_text:
            self._live_dupe_scan_text = None
        self._live_dupe_error = error
        if matches is None:
            return
        self._live_dupe_matches = matches
        self._live_dupe_text = scanned_text
        self._live_dupe_at = now
        self.log_entry(
            "notes_mode.py_live_duplicates",
            matches=len(self._live_dupe_matches),
        )

    def _start_live_dupe_ticker(self) -> None:
        """Start the once-a-second repaint that animates the countdown.

        Without it the status line would only move when the user pressed a
        key, so a long ``dupecheck_interval`` looked frozen.
        """
        if self._live_dupe_ticker is not None and self._live_dupe_ticker.is_alive():
            return
        self._live_dupe_ticker_stop.clear()

        def _tick() -> None:
            while not self._live_dupe_ticker_stop.wait(1.0):
                if self.mode != "compose" or not self._editor.buffer.strip():
                    break
                try:
                    self.overlay.update(self._render_compose())
                except Exception as exc:  # pragma: no cover - overlay guard
                    self.logger.warning(
                        "notes_mode.py live duplicate ticker repaint failed: %s", exc
                    )
                    break

        self._live_dupe_ticker = threading.Thread(
            target=_tick, name="notes-live-dupecheck-ticker", daemon=True
        )
        self._live_dupe_ticker.start()
        self.log_entry("notes_mode.py_live_dupe_ticker_started")

    def _stop_live_dupe_ticker(self) -> None:
        """Stop the countdown repaint thread once the preview is gone."""
        if self._live_dupe_ticker is None:
            return
        self._live_dupe_ticker_stop.set()
        self._live_dupe_ticker = None
        self.log_entry("notes_mode.py_live_dupe_ticker_stopped")

    def _live_dupe_status(self, now: float) -> str:
        """Return the one-line processing indicator for the preview block.

        Args:
            now: Monotonic timestamp used for the countdown arithmetic.

        Returns:
            A status line stating that a scan is running, how many seconds
            remain until the next one, or the last failure.
        """
        if self._live_dupe_scan_text is not None:
            return "⟳ checking for duplicates…"
        if self._live_dupe_error is not None:
            return f"⚠ duplicate check failed: {self._live_dupe_error}"
        if self._live_dupe_text is None:
            started = self._live_dupe_typing_started_at
            if started is not None:
                waiting = self._dupecheck_initial_delay - (now - started)
                if waiting > 0:
                    return f"⟳ first duplicate check in {math.ceil(waiting)}s"
            return "⟳ checking for duplicates…"
        if self._editor.buffer.strip() == self._live_dupe_text:
            return "✓ up to date"
        remaining = self._dupecheck_interval - (now - self._live_dupe_at)
        remaining = max(0.0, remaining)
        return f"⟳ next duplicate check in {math.ceil(remaining)}s"

    def _live_duplicate_block(self) -> str:
        """Return the throttled "closest existing notes" block for the editor.

        The first scan of a draft waits ``_dupecheck_initial_delay`` seconds
        counted from the moment the user started writing the sentence, so a
        half-typed first word is never ranked. After that it rescans the store
        at most once per ``pa dupecheck_interval`` seconds,
        and only when the buffer changed since the last scan, so holding a key
        cannot spin the similarity engine. The scan runs on a worker thread;
        between refreshes the previous ranked result stays pinned under the
        typing field together with a status line saying whether a check is
        running and how long until the next one.

        Returns:
            The rendered block including a leading newline, or ``""`` when the
            buffer is blank.
        """
        text = self._editor.buffer.strip()
        if not text:
            if (
                self._live_dupe_matches
                or self._live_dupe_text is not None
                or self._live_dupe_scan_text is not None
            ):
                self._reset_live_duplicates()
            self._stop_live_dupe_ticker()
            return ""
        now = time.monotonic()
        if self._live_dupe_typing_started_at is None:
            # First non-blank render of this draft: the user just started
            # writing the sentence, so this is where the initial delay starts.
            self._live_dupe_typing_started_at = now
        self._drain_live_duplicate_result(now)
        due = (now - self._live_dupe_at) >= self._dupecheck_interval
        first_scan_due = (
            now - self._live_dupe_typing_started_at
        ) >= self._dupecheck_initial_delay
        if (
            self._live_dupe_scan_text is None
            and text != self._live_dupe_text
            and (due or self._live_dupe_text is None)
            and (self._live_dupe_text is not None or first_scan_due)
        ):
            self._live_dupe_scan_text = text
            self._live_dupe_error = None
            self._live_dupe_launch_thread = threading.get_ident()
            try:
                self._live_dupe_thread_runner(
                    lambda captured=text: self._run_live_duplicate_scan(captured)
                )
            finally:
                self._live_dupe_launch_thread = None
            # An inline runner (tests, or a cache-fast store) already finished
            # by now; pick the result up so the very same render shows it.
            self._drain_live_duplicate_result(time.monotonic())
        self._start_live_dupe_ticker()
        status = self._live_dupe_status(time.monotonic())
        if not self._live_dupe_matches:
            return "\n" + status
        return "\n" + format_similar_notes_body(self._live_dupe_matches) + "\n" + status
