"""Background wall-clock runner for persisted relative note schedules."""

from __future__ import annotations

import threading
from collections.abc import Callable

from ..base_component import BaseComponent


class ScheduleRunner(BaseComponent):
    """Periodically run due schedules without ever blocking keyboard input.

    Args:
        run_due: Callable which atomically promotes and launches expired notes.
        interval_seconds: Wall-clock poll interval; startup always checks first.
        logger: Shared application logger.
    """

    def __init__(self, run_due: Callable[[], int], interval_seconds: float = 1.0, logger=None):
        super().__init__(logger)
        self._run_due = run_due
        self._interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the worker and immediately recover expiries missed while offline."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="note-schedule-runner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the worker without waiting indefinitely during app shutdown."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                launched = self._run_due()
                if launched:
                    self.log_entry("schedule_runner.py:launched", count=launched)
            except Exception as error:  # pragma: no cover - defensive worker boundary
                if self.logger is not None:
                    self.logger.error("schedule_runner.py:run_due_failed", error=str(error))
            self._stop.wait(self._interval_seconds)
