"""Tests for test_overlay_helper_placement: center scenarios (moved from tests/test_overlay_helper_placement.py)."""

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401



def test_center_at_clamps_history_inside_focused_monitor_near_screen_edges(monkeypatch):
    """A history page must stay inside the monitor when its window is edge-anchored."""
    bounds = (1000, 400, 500, 500)
    _set_gdk_monitor_at_point(monkeypatch, bounds)
    window = FakeWindow(preferred_width=420, preferred_height=320)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("CENTER_AT 1490 890")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE " + "history row\n" * 30)

    x, y = window.moves[-1]
    assert x >= bounds[0]
    assert y >= bounds[1]
    assert x + window.preferred_width() <= bounds[0] + bounds[2]
    assert y + window.preferred_height() <= bounds[1] + bounds[3]
    assert window.max_width == SequenceOverlayWindow.width_for_monitor_geometry(bounds)




def test_center_at_places_overlay_on_focused_window_center_not_primary(monkeypatch):
    """CENTER_AT (focused kitty) must win over the primary-monitor centre."""
    _set_gdk_monitor_at_point(monkeypatch, (600, 400, 500, 500))
    window = FakeWindow(preferred_width=100, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("CENTER_AT 900 700")
    helper.handle_line("SHOW CENTER")

    # FakeLocator primary centre is (350, 240); focused window centre is (900, 700).
    assert helper._center_anchor is not None
    assert (helper._center_anchor.x, helper._center_anchor.y) == (900, 700)
    last = window.moves[-1]
    assert last[0] == 900 - 100 // 2
    assert last[1] == 700 - 40 // 2




def test_center_at_does_not_leak_into_later_primary_show_center(monkeypatch):
    """After a focused-window confirm, plain SHOW CENTER must use primary again.

    Regression: §+0 vibe confirm issues CENTER_AT for the focused kitty (often
    on a second monitor). That absolute anchor used to stick forever, so the
    next notes browse SHOW CENTER stayed pinned off-primary and skipped clamp.
    """
    _set_gdk_monitor_at_point(monkeypatch, (600, 400, 500, 500))
    window = FakeWindow(preferred_width=100, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    # Vibe-style confirm on a secondary-monitor kitty.
    helper.handle_line("CENTER_AT 900 700")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE Send to done?")
    vibe_last = window.moves[-1]
    assert vibe_last[0] == 900 - 100 // 2
    assert vibe_last[1] == 700 - 40 // 2

    # Close path used after confirm / Esc.
    helper.handle_line("HIDE")

    # Notes browse (and other primary-centered consumers) open with plain SHOW CENTER.
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE notes list body")

    assert helper._center_anchor_absolute is False
    assert window.moves[-1] == _expected_centered_move(window)
    # Must clamp inside primary bounds (FakeLocator rect 100,90,500x300).
    x, y = window.moves[-1]
    assert x >= 100
    assert y >= 90
    assert x + window.preferred_width() <= 100 + 500
    assert y + window.preferred_height() <= 90 + 300




def test_center_at_does_not_leak_when_notes_show_center_without_hide():
    """A later primary SHOW CENTER without HIDE must still drop absolute stickiness.

    Notes can take over the shared overlay while a confirm frame is still up;
    that second SHOW CENTER must not keep the kitty-window anchor.
    """
    window = FakeWindow(preferred_width=100, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("CENTER_AT 900 700")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE Send to done?")

    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE notes list body")

    assert helper._center_anchor_absolute is False
    assert window.moves[-1] == _expected_centered_move(window)




def test_center_at_same_session_updates_keep_absolute_until_next_show(monkeypatch):
    """UPDATEs after CENTER_AT+SHOW must stay on the focused-window centre."""
    _set_gdk_monitor_at_point(monkeypatch, (600, 400, 500, 500))
    window = FakeWindow(preferred_width=100, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("CENTER_AT 900 700")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE Send to done?")
    helper.handle_line("UPDATE Moved to Done.")

    last = window.moves[-1]
    assert last[0] == 900 - 100 // 2
    assert last[1] == 700 - 40 // 2
    assert helper._center_anchor_absolute is True
