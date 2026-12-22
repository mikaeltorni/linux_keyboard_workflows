"""Placement of the compact close box apart from the full-screen review."""
from dataclasses import replace

import pytest
from evdev import ecodes

import src.code_review.controller as controller_module
from src.code_review.review_monitor import ReviewTarget
from tests.test_code_review_controller_support import _controller

VERTICAL = ReviewTarget((3840, 1544, 2160, 3840), (4920, 3464), "vertical", "vertical")
PRIMARY = ReviewTarget((0, 2160, 3840, 2160), None, "primary", "primary")


def frames(calls):
    """Pair each painted text with its colour and the anchor in force.

    Parameters: calls - recorded overlay calls.
    Returns: list of (colour, anchor, text) frames.
    """
    print(f"calls={len(calls)}")
    result, color, anchor = [], None, None
    for call in calls:
        if call[0] == "hide":
            anchor = None
        elif call[0] == "color":
            color = call[1]
        elif call[0] in ("center_at", "above_taskbar_at"):
            anchor = call
        elif call[0] == "update":
            result.append((color, anchor, call[1]))
    print(f"frames={len(result)}")
    return result


def close_controller(tmp_path, monkeypatch, target):
    """Build a controller whose session needs a review before closing.

    Parameters: tmp_path - isolated checkout; monkeypatch - pytest fixture; target - review monitor.
    Returns: controller and its recording overlay.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} target={target}")
    monkeypatch.setattr(controller_module, "probe_review_target", lambda **_kwargs: target)
    controller, overlay, *_ = _controller(tmp_path)
    session = replace(
        controller.session_provider()[0], review_worktrees=(str(tmp_path),), tmux_name="acc-one",
    )
    controller.session_provider = lambda: [session]
    controller.focused_window_center_provider = lambda: (400, 300)
    result = controller, overlay
    print(result)
    return result


def finish_review(controller):
    """View every file, then press Enter to reach the close question.

    Parameters: controller - open review controller.
    Returns: None.
    """
    print(f"controller={object.__repr__(controller)}")
    for key in (ecodes.KEY_RIGHT, ecodes.KEY_RIGHT, ecodes.KEY_ENTER):
        controller.handle_key(key)
    assert controller.pending_completion is not None
    print(None)


@pytest.mark.parametrize("target", [VERTICAL, PRIMARY], ids=["vertical", "primary"])
def test_console_close_box_uses_console_centre(tmp_path, monkeypatch, target):
    """Keep the review on its monitor and put the finished box on the console.

    Parameters: tmp_path - isolated checkout; monkeypatch - pytest fixture; target - review monitor.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} target={target}")
    controller, overlay = close_controller(tmp_path, monkeypatch, target)
    controller.open_for_title("first - Demo - feature/review")
    finish_review(controller)
    painted = frames(overlay.calls)
    review = [frame for frame in painted if frame[0] == controller_module.CODE_REVIEW_OVERLAY_COLOR]
    expected = ("center_at", *target.anchor_center) if target.anchor_center else None
    assert review and all(anchor == expected for _, anchor, _ in review), painted
    assert painted[-1][:2] == (controller_module.VIBE_COMPLETE_OVERLAY_COLOR, ("center_at", 400, 300))
    print(None)
