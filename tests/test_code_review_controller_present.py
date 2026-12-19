"""Tests for test_code_review_controller: present scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_present_anchors_review_overlay_on_vertical_monitor(tmp_path, monkeypatch):
    """Opening review arms CENTER_AT at the vertical monitor centre before show.

    Parameters: tmp_path - isolated fixture directory; monkeypatch - pytest
        fixture replacing the module-level probe with a fixed vertical target.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    target = ReviewTarget((3840, 120, 1080, 1920), (4380, 1080), "vertical", "vertical")
    monkeypatch.setattr(controller_module, "probe_review_target", lambda **kwargs: target)
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()
    assert ("center_at", 4380, 1080) in overlay.calls
    center_index = next(i for i, call in enumerate(overlay.calls) if call[0] == "center_at")
    show_index = next(i for i, call in enumerate(overlay.calls) if call[0] == "show")
    assert center_index < show_index
    print(overlay.calls)




def test_present_stays_on_primary_monitor_when_mode_is_primary(tmp_path, monkeypatch):
    """primary mode arms no anchor so the helper keeps the primary monitor.

    Parameters: tmp_path - isolated fixture directory; monkeypatch - pytest
        fixture setting the env var and stubbing the probe with a primary target.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv(REVIEW_MONITOR_ENV, "primary")
    target = ReviewTarget((0, 0, 3840, 2160), None, "primary", "primary")
    monkeypatch.setattr(controller_module, "probe_review_target", lambda **kwargs: target)
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()
    assert not any(call[0] == "center_at" for call in overlay.calls)
    assert any(call[0] == "show" for call in overlay.calls)
    print(overlay.calls)




def test_present_stays_on_primary_when_probe_failed(tmp_path, monkeypatch):
    """A failed probe arms no anchor; placement falls back to the primary monitor.

    Parameters: tmp_path - isolated fixture directory; monkeypatch - pytest
        fixture stubbing the probe with a failed target.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.delenv(REVIEW_MONITOR_ENV, raising=False)
    target = ReviewTarget(None, None, "primary", "probe-failed")
    monkeypatch.setattr(controller_module, "probe_review_target", lambda **kwargs: target)
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()
    assert not any(call[0] == "center_at" for call in overlay.calls)
    assert controller._screen_height_px is None
    print(overlay.calls)
