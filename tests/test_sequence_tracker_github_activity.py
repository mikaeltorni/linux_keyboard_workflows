"""Contract for GitHub activity callbacks crossing the sequence tracker."""

from unittest.mock import MagicMock

from src.hotkey.sequence_tracker import HotkeySequenceTracker


def test_github_activity_callbacks_reach_event_router() -> None:
    """The builder's public tracker surface forwards both activity callbacks."""
    tracker = object.__new__(HotkeySequenceTracker)
    tracker._router = MagicMock()
    request = MagicMock()
    entries = (MagicMock(),)

    tracker.set_github_activity_refresh(request)
    tracker.queue_github_activity_poll_complete(entries)

    tracker._router.set_github_activity_refresh.assert_called_once_with(request)
    tracker._router.queue_github_activity_poll_complete.assert_called_once_with(entries)
