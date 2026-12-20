"""Explicit keyboard bypass for the active review walkthrough."""


def skip_walkthrough(self):
    """Dismiss a push review or reuse the scoped close-review bypass.

    Parameters: self - active review controller.
    Returns: the input consumption decision, without authorizing any Git action.

    Silent on the input thread. The controller's reentrant lock keeps the
    selected mode stable until the ordinary close or skip handler takes over.
    """
    with self._lock:
        if (not self.active or self.accepting or self.pending_completion is not None
                or self._vibe_confirm_ui or self._edits or self._decline_generation == self._generation):
            return False, None, None
        if self._push_review:
            return self.close()
        if self.sessions and (self._required_close or self._completion_review):
            self._skip_review()
        return False, None, None
