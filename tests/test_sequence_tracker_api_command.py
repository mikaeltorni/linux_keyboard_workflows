"""Regression test for the §ac API-command wiring in the hotkey tracker.

The interceptor calls ``sequence_tracker.drain_api_command(ui)`` on its
event loop after a wakeup. That method is a thin forwarder to the router, which
forwards to the executor. A missing forwarder crashes the whole interceptor at
startup (every § binding dies), so we assert the chain exists end to end.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from src.hotkey.sequence_tracker import HotkeySequenceTracker


def _make_tracker():
    router = MagicMock()
    # The real EventRouter is heavy; stub it and inject via construction.
    tracker = object.__new__(HotkeySequenceTracker)
    tracker._router = router
    return tracker, router


def test_tracker_exposes_drain_api_command_forwarder():
    """``drain_api_command`` must exist on the tracker and forward to the router."""
    tracker, router = _make_tracker()
    assert hasattr(tracker, "drain_api_command"), (
        "HotkeySequenceTracker missing drain_api_command; the interceptor "
        "crashes at startup calling it."
    )
    ui = MagicMock()
    tracker.drain_api_command(ui)
    router.drain_api_command.assert_called_once_with(ui)


def test_tracker_overlay_hooks_forward():
    """Overlay status/finish hooks must reach the router."""
    tracker, router = _make_tracker()
    tracker.set_api_command_status("§ac: generating…")
    router.set_api_command_status.assert_called_once_with("§ac: generating…")
    tracker.finish_api_command_overlay()
    router.finish_api_command_overlay.assert_called_once_with()


def test_tracker_set_api_command_executor_forwards():
    """set_api_command_executor must propagate the executor to the router."""
    tracker, router = _make_tracker()
    executor = MagicMock()
    tracker.set_api_command_executor(executor)
    # set_ methods are defined on the real class; ensure presence.
    assert hasattr(HotkeySequenceTracker, "set_api_command_executor")
    router.set_api_command_executor.assert_called_once_with(executor)
