"""Tests for test_overlay_helper_placement: update scenarios (moved from tests/test_overlay_helper_placement.py)."""

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401



def test_update_repositions_after_hidden_window_realizes():
    window = PostShowResizeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("UPDATE §git")

    assert window._visible is True
    _assert_final_placement_matches_window(window)




def test_update_after_hide_does_not_resurrect_overlay():
    """A stray UPDATE after HIDE must not remap the popup on screen."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")
    helper.handle_line("HIDE")
    assert window._visible is False

    helper.handle_line("UPDATE stale notes list")
    assert window._visible is False
    assert window.text == "stale notes list"




def test_update_width_and_height_changes_keep_monitor_center():
    """Every move_to after SHOW CENTER and growing UPDATEs keeps window centre fixed."""
    window = ResizingFakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE §")
    helper.handle_line(
        "UPDATE § git\n  gcm — commit message\n  gpush — push branch",
    )
    helper.handle_line(
        "UPDATE § git\n  gcm — commit message\n  gpush — push branch\n  gst — status",
    )

    assert window.preferred_width() > 120
    assert window.preferred_height() > 40
    _assert_all_moves_keep_monitor_center(window)




def test_update_recenters_when_content_grows():
    window = ResizingFakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")
    assert window.moves[-1] == _expected_centered_move(window)
    moves_after_show = len(window.moves)

    helper.handle_line("UPDATE w\n  wa — Window left\n  wb — Window right")

    assert window.preferred_height() > 40
    assert len(window.moves) > moves_after_show
    assert window.moves[-1] == _expected_centered_move(window)




def test_update_clamps_wrapped_overlay_inside_current_monitor():
    window = FakeWindow(preferred_width=700, preferred_height=400)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("UPDATE abcdefghijklmnopqrstuvwxyz")

    assert window.max_width == 500 - 2 * SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.text == "abcdefghijklmnopqrstuvwxyz"
    assert window.moves[-1] == (100, 90)




def test_update_after_hide_stays_hidden_without_explicit_show():
    """A bare UPDATE must never resurrect a popup dismissed by HIDE.

    This latch is why presenters have to queue an explicit ``SHOW`` before the
    ``UPDATE`` that carries a toast body (see
    ``OverlayController.present_corner_toast``).
    """
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW")
    helper.handle_line("HIDE")
    helper.handle_line("UPDATE 1.00  Add")

    assert window.is_visible() is False
