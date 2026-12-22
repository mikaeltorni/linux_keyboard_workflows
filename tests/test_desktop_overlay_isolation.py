"""Keep test runs from publishing indicators on the operator's desktop."""

from unittest.mock import MagicMock

from src.feature_flags import NOTES_OVERLAY, FeatureFlags
from src.interceptor_builder import HotkeyInterceptorBuilder
from src.overlay import overlay_controller
from src.overlay.overlay_protocol import NullOverlayController


def test_builder_does_not_publish_a_second_jobs_indicator(monkeypatch):
    """Build background jobs as an ordinary test does on a graphical desktop.

    Parameters: monkeypatch - simulates a usable display and records helper launches.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    spawn = MagicMock()
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(overlay_controller, "_find_gi_interpreter", lambda: "/usr/bin/python3")
    monkeypatch.setattr(overlay_controller, "SubprocessOverlayController", spawn)
    builder = HotkeyInterceptorBuilder(feature_flags=FeatureFlags({NOTES_OVERLAY}))
    coordinator = builder._build_job_coordinator()
    try:
        spawn.assert_not_called()
        assert isinstance(coordinator.panel.overlay, NullOverlayController)
    finally:
        coordinator.panel.stop()
    print(None)
