"""Tests for test_overlay_helper_placement: review scenarios (moved from tests/test_overlay_helper_placement.py)."""

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401



def test_review_insets_and_reset():
    """Limit centered review on an offset odd monitor, then restore other overlays.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.code_review.controller import CODE_REVIEW_OVERLAY_COLOR

    locator = FakeLocator()
    locator.overlay_monitor_rect = lambda: (-1921, 200, 1921, 1081)
    locator.locate_overlay_monitor_center = lambda: CaretPosition(-961, 740, centered=True)
    window = FakeWindow(preferred_width=1845, preferred_height=1037)
    limits = []
    window.set_review_limits = limits.append
    helper = OverlayHelper(window=window, locator=locator)
    helper.handle_line(f"COLOR {CODE_REVIEW_OVERLAY_COLOR}")
    helper.handle_line("SHOW CENTER")
    for title in ("Single review", "Queued review 2/35"):
        helper.handle_line(f"UPDATE {title}")
        assert limits[-1] == (1845, 1037)
        assert window.moves[-1] == (-1883, 222)
    helper.handle_line("HIDE")
    helper.handle_line("COLOR default")
    helper.handle_line("SHOW CENTER")
    assert limits[-1] is None
    print(None)




def test_review_fills_inset_viewport(monkeypatch):
    """Keep the viewport fixed for short and oversized review content.
    Parameters: monkeypatch - restore headless policy stubs.
    Returns: None.
    """
    print(f"{monkeypatch=}")
    from unittest.mock import Mock
    from types import SimpleNamespace
    monkeypatch.setattr(OverlayHelperModule.Gtk, "PolicyType", SimpleNamespace(AUTOMATIC=1, NEVER=0), raising=False)
    window = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    window._window = Mock()
    window._scrolled = Mock()
    for size in ((3686, 2074), (1845, 1037)):
        window._window.get_preferred_size.return_value = (None, SimpleNamespace(width=480, height=240))
        window.set_review_limits(size)
        helper = OverlayHelper(window=window, locator=FakeLocator())
        helper.handle_line("CENTER_AT 4920 3464")
        window.set_review_limits(size)
        window._apply_sticky_size()
        window._window.set_size_request.assert_called_with(*size)
        assert (window.preferred_width(), window.preferred_height()) == size
    window.set_review_limits(None)
    window._window.set_size_request.assert_called_with(-1, -1)
    print(None)




def test_review_text_never_gets_a_font_size_override():
    """Preserve default typography even for an oversized incoming frame.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from types import SimpleNamespace
    from src.overlay.notes_display import REVIEW_CONTEXT_ROW_MARKER

    overlay = _make_reusable_overlay()
    overlay._review_limits = (1092, 614)
    overlay._label.get_layout = lambda: SimpleNamespace(get_pixel_size=lambda: (2100, 1800))
    overlay.set_text(REVIEW_CONTEXT_ROW_MARKER + "review content")
    assert "review content" in overlay._label.markup
    assert "size=" not in overlay._label.markup
    print(None)




@pytest.mark.parametrize("anchored", [True, False])
def test_review_uses_full_screen_with_panel(monkeypatch, anchored):
    """Measure all four margins against display pixels including the desktop panel.
    Parameters: monkeypatch - restore GDK display; anchored - explicitly target portrait or use primary.
    Returns: None.
    """
    print(f"{monkeypatch=} {anchored=}")
    from types import SimpleNamespace
    from src.overlay.review_button import CODE_REVIEW_OVERLAY_COLOR

    screen = SimpleNamespace(x=3840, y=1544, width=2160, height=3840)
    area = SimpleNamespace(x=3840, y=1594, width=2160, height=3790)
    monitor = SimpleNamespace(get_geometry=lambda: screen, get_workarea=lambda: area)
    display = SimpleNamespace(get_monitor_at_point=lambda x, y: monitor)
    monkeypatch.setattr(OverlayHelperModule.Gdk, "Display",
                        SimpleNamespace(get_default=lambda: display), raising=False)
    locator = FakeLocator()
    locator.overlay_monitor_rect = lambda: (3840, 1594, 2160, 3790)
    locator.locate_overlay_monitor_center = lambda: CaretPosition(4920, 3489, centered=True)
    window = FakeWindow(preferred_width=2074, preferred_height=3686)
    limits = []
    window.set_review_limits = limits.append
    helper = OverlayHelper(window, locator)
    if anchored:
        helper.handle_line("CENTER_AT 4920 3464")
    helper.handle_line(f"COLOR {CODE_REVIEW_OVERLAY_COLOR}")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE Review")
    assert limits[-1] == (2074, 3686)
    assert window.moves[-1] == (3883, 1621)
    helper.handle_line("HIDE")
    helper.handle_line("COLOR default")
    helper.handle_line("CENTER_AT 4920 1594")
    helper.handle_line("SHOW CENTER")
    assert limits[-1] is None
    assert window.moves[-1][1] == 1594
    print(None)
