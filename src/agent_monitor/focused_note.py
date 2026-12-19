"""Cache the note id belonging to the currently focused Kitty window.

The X11 and ``/proc`` probes run on a daemon worker. The notes renderer reads
only the cached id, and changes wake the hotkey loop so it can repaint safely.
"""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable, Mapping

from ..base_component import BaseComponent
from ..hotkey import focus_probe
from ..hotkey.focus_probe import xprop_active_kitty_window, xprop_active_window_id
from ..notes.kitty_outline import (
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    environ_from_pid,
)

_UNSEEN = object()


class FocusedNoteTracker(BaseComponent):
    """Publish the In Progress note id associated with the active Kitty window.

    Args:
        run: Optional ``subprocess.run`` replacement for X11 probes.
        environ_for: Optional PID environment reader, used to resolve a Kitty
            process back to its launched In Progress note.
        on_change: Non-blocking callback invoked when the cached note id
            changes. It must queue work for the hotkey thread rather than touch
            GTK directly.
        poll_seconds: Delay between active-window id probes.
        logger: Shared application logger.
    """

    def __init__(
        self,
        *,
        run: Callable[..., object] | None = None,
        environ_for: Callable[[int], Mapping[str, str]] | None = None,
        on_change: Callable[[], None] | None = None,
        poll_seconds: float = 0.25,
        logger=None,
    ) -> None:
        super().__init__(logger)
        self._run = run or subprocess.run
        self._environ_for = environ_for or environ_from_pid
        self._on_change = on_change
        self._poll_seconds = max(float(poll_seconds), 0.05)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_window_id: int | None | object = _UNSEEN
        self._note_id: str | None = None

    def get_note_id(self) -> str | None:
        """Return the last focused note id without probing the desktop."""
        with self._lock:
            return self._note_id

    def poll_once(self) -> bool:
        """Refresh the focus mapping on the monitor worker.
        Parameters: self - active window tracker.
        Returns: whether the linked note changed.
        """
        print(f"self={object.__repr__(self)}")
        window_id = xprop_active_window_id(run=self._run)
        with self._lock:
            if (
                self._active_window_id is not _UNSEEN
                and window_id == self._active_window_id
            ):
                print(False)
                return False
            self._active_window_id = window_id

        note_id: str | None = None
        focused = None
        if window_id is not None:
            focused = xprop_active_kitty_window(run=self._run, window_id=window_id)
            if focused is not None:
                environment = self._environ_for(focused.pid)
                note_id = (
                    environment.get(PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV) or ""
                ).strip() or None

        focus_probe.active_kitty = focused
        with self._lock:
            changed = note_id != self._note_id
            self._note_id = note_id
        if not changed:
            print(False)
            return False

        self.logger.info(
            "focused_note.py:focus_changed",
            note_id=note_id,
            window_id=window_id,
        )
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception as error:
                self.logger.warn(
                    "focused_note.py:focus_change_callback_failed",
                    error=str(error),
                )
        print(True)
        return True

    def start(self) -> None:
        """Start the daemon poller once; no X11 calls run on the input loop."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._poll_loop,
                name="focused-note-tracker",
                daemon=True,
            )
            thread = self._thread
        thread.start()
        self.logger.info("focused_note.py:tracker_started", poll_seconds=self._poll_seconds)

    def stop(self) -> None:
        """Stop the daemon poller and wait briefly for any active X11 probe."""
        self._stop_event.set()
        with self._lock:
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
        self.logger.info("focused_note.py:tracker_stopped")

    def _poll_loop(self) -> None:
        """Poll focus until stopped, recording failures without killing the worker."""
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except (OSError, subprocess.TimeoutExpired, ValueError) as error:
                self.logger.warn("focused_note.py:focus_probe_failed", error=str(error))
            except Exception as error:
                self.logger.warn(
                    "focused_note.py:focus_probe_unexpected_failure",
                    error=str(error),
                )
            self._stop_event.wait(self._poll_seconds)
