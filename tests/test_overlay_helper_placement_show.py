"""Tests for test_overlay_helper_placement: show scenarios (moved from tests/test_overlay_helper_placement.py)."""

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401



def test_show_center_places_overlay_at_monitor_center():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")

    assert window.moves[-1] == _expected_centered_move(window)
    _assert_all_moves_keep_monitor_center(window)




def test_show_center_repositions_after_window_realizes():
    """Placement must use the mapped window size, not the pre-show estimate."""
    window = PostShowResizeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")

    _assert_final_placement_matches_window(window)




def test_show_center_resets_stale_corner_position():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION bottom-left")
    helper.handle_line("SHOW CENTER")

    assert window.moves[-1] == _expected_centered_move(window)




def test_show_marks_window_visible_again():
    """Showing after a hide re-enables text-driven remaps."""
    overlay = _make_reusable_overlay()

    overlay.show()
    overlay.hide()
    overlay.show()
    assert overlay._visible is True

    overlay.set_text("visible again")
    assert overlay._window.show_all_calls == 3




def test_show_then_update_remaps_window_after_hide():
    """The SHOW+UPDATE pair used by corner toasts makes the popup visible."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW")
    helper.handle_line("HIDE")
    helper.handle_line("POSITION top-center")
    helper.handle_line("SHOW")
    helper.handle_line("UPDATE 1.00  Add")

    assert window.is_visible() is True
    assert window.text == "1.00  Add"
