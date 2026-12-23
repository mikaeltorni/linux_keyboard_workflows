"""Auto-hide timer behavior shared by the toast presenters.

The mixins expect the presenter to set ``_timer_lock`` and ``_hide_timer``.
"""

from __future__ import annotations

import threading


class HideTimerMixin:
    """Cancel the pending auto-hide timer of a toast."""

    _timer_lock: threading.Lock
    _hide_timer: threading.Timer | None

    def _cancel_hide_timer(self) -> None:
        """Cancel a pending auto-hide timer, if any.

        Parameters: self - toast presenter.
        Returns: None.
        """
        with self._timer_lock:
            timer = self._hide_timer
            self._hide_timer = None
        if timer is not None:
            timer.cancel()


class DismissibleToastMixin(HideTimerMixin):
    """Stop a toast, or wait until it has hidden itself.

    The presenter must also set ``overlay`` and ``hide_seconds``.
    """

    def stop(self) -> None:
        """Cancel any pending auto-hide timer and shut down the overlay.

        Parameters: self - toast presenter.
        Returns: None.
        """
        self._cancel_hide_timer()
        self.overlay.hide()
        shutdown = getattr(self.overlay, "shutdown", None)
        if shutdown is not None:
            shutdown()

    def wait_for_dismiss(self, timeout: float | None = None) -> None:
        """Block until the current toast auto-hides or ``timeout`` elapses.

        Parameters: self - toast presenter; timeout - optional upper bound in
            seconds; defaults to the hide duration plus a short grace period.
        Returns: None.
        """
        wait = timeout if timeout is not None else self.hide_seconds + 0.5
        timer = None
        with self._timer_lock:
            timer = self._hide_timer
        if timer is not None:
            timer.join(timeout=wait)
