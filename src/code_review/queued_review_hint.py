"""Non-focusing corner hint for the next queued review."""

from __future__ import annotations

import threading

from ..notes.project_unpushed import UnpushedPushCandidate


class QueuedReviewHint:
    """Own a dedicated toast and one expiring F5 target."""

    def __init__(self, overlay, *, timer_factory=threading.Timer):
        """Create a passive hint.

        Parameters: self - hint; overlay - dedicated corner overlay; timer_factory - expiry scheduler.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} overlay={overlay} timer_factory={timer_factory}")
        self.overlay = overlay
        self.timer_factory = timer_factory
        self.lock = threading.RLock()
        self.timer = None
        self.candidate = None
        self.generation = 0
        print(None)

    def show(self, text: str, candidate: UnpushedPushCandidate | None, *, present: bool = True) -> None:
        """Arm the next blocker or a waiting status for ten seconds, optionally rendering the toast.

        Parameters: self - hint; text - message; candidate - actionable blocker, if present;
            present - whether to draw the corner toast; arming (F5 target, expiry timer) happens either way.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} text={text} candidate={candidate} present={present}")
        with self.lock:
            self.dismiss()
            self.candidate = candidate
            generation = self.generation
            if present:
                keys = "F5 = open review · Esc = dismiss" if candidate else "Esc = dismiss"
                self.overlay.present_corner_toast(f"{text}\n{keys}", corner="top-center", color="rgba(66, 45, 92, 0.96)")
            self.timer = self.timer_factory(10.0, lambda: self.dismiss(generation))
            self.timer.daemon = True
            self.timer.start()
        print(None)

    def dismiss(self, generation: int | None = None) -> None:
        """Hide this hint without changing review or queue state.

        Parameters: self - hint; generation - optional expiry identity.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} generation={generation}")
        with self.lock:
            if self.timer is not None and (generation is None or generation == self.generation):
                self.timer.cancel()
                self.timer = None
                self.candidate = None
                self.overlay.hide()
            if generation is None or generation == self.generation:
                self.generation += 1
        print(None)

    def take(self) -> UnpushedPushCandidate | None:
        """Consume the visible action once and hide its toast.

        Parameters: self - hint.
        Returns: the selected blocker, or None without a live F5 action.
        """
        print(f"self={object.__repr__(self)}")
        with self.lock:
            result = self.candidate
            if result is not None:
                self.dismiss()
        print(result)
        return result
