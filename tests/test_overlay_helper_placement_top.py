"""Tests for test_overlay_helper_placement: top scenarios (moved from tests/test_overlay_helper_placement.py)."""

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401



def test_top_center_show_repositions_after_window_realizes():
    """A corner toast must not anchor its left edge at the monitor centre.

    Regression: pre-map preferred width of ~1px made ``top-center`` compute
    x = (monitor_width - 1) // 2, so the toast started at the screen centre
    and "leaned right".
    """
    window = PostShowResizeWindow(preferred_width=1, preferred_height=1)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION top-center")
    helper.handle_line("SHOW")

    _assert_top_center_placement(window)




def test_top_center_update_repositions_after_window_realizes():
    window = PostShowResizeWindow(preferred_width=1, preferred_height=1)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION top-center")
    helper.handle_line("UPDATE deadline in 5m")

    assert window._visible is True
    _assert_top_center_placement(window)




def test_top_right_notification_stays_within_overlay_monitor_bounds():
    window = ResizingFakeWindow()
    helper = OverlayHelper(window=window, locator=FakeLocator())
    long_text = "workflow status " * 40

    helper.handle_line("POSITION top-right")
    helper.handle_line(f"UPDATE {long_text}")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    max_width = 500 - 2 * margin
    assert window.max_width == max_width
    x, y = window.moves[-1]
    width = window.preferred_width()
    assert width <= max_width
    assert x >= 100 + margin
    assert x + width <= 100 + 500 - margin
