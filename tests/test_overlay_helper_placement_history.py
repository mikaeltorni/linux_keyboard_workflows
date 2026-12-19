"""Tests for test_overlay_helper_placement: history scenarios (moved from tests/test_overlay_helper_placement.py)."""

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401



def test_history_viewport_protocol_size_is_scoped_to_one_presentation(monkeypatch):
    """Apply fixed history dimensions until hide or a fresh ordinary show.

    Parameters: monkeypatch - fixture restoring focused monitor lookup.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from unittest.mock import Mock
    window = FakeWindow(preferred_width=900, preferred_height=540)
    window.set_viewport_size = Mock()
    helper = OverlayHelper(window, FakeLocator())
    monkeypatch.setattr(helper, "_monitor_rect_at_point", lambda center, **kwargs: (0, 0, 2400, 1600))
    assert helper.handle_line("CENTER_AT 700 400 900 540") is True
    assert helper.handle_line("SHOW CENTER") is True
    assert helper.handle_line("UPDATE short history") is True
    window.set_viewport_size.assert_called_with((900, 540))
    assert window.max_width == 884
    assert window.moves[-1] == (250, 130)
    for rejected in ("", "700", "700 400 900", "700 400 900 540 extra",
                     "invalid 400 900 540", "700 400 bad 540", "700 400 0 540",
                     "700 400 -1 540", "700 400 900 0", "700 400 900 -1"):
        assert helper.handle_line("CENTER_AT " + rejected) is True
        helper.handle_line("UPDATE unchanged viewport")
        window.set_viewport_size.assert_called_with((900, 540))
        assert window.moves[-1] == (250, 130)
    assert helper.handle_line("HIDE") is True
    window.set_viewport_size.assert_called_with(None)
    helper.handle_line("CENTER_AT 700 400 900 540")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("SHOW CENTER")
    window.set_viewport_size.assert_called_with(None)
    print(None)




def test_history_window_fixed_size_survives_content_updates(monkeypatch):
    """Constrain the GTK viewport independently of text's natural size.

    Parameters: monkeypatch - fixture restoring the headless GTK policy stub.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from unittest.mock import Mock
    from types import SimpleNamespace
    monkeypatch.setattr(OverlayHelperModule.Gtk, "PolicyType", SimpleNamespace(AUTOMATIC=1, NEVER=0), raising=False)
    window = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    window._window = Mock()
    window._scrolled = Mock()
    window.set_viewport_size((900, 540))
    window._apply_sticky_size()
    assert window.preferred_width() == 900
    assert window.preferred_height() == 540
    window._window.set_size_request.assert_called_with(900, 540)
    window._scrolled.set_propagate_natural_height.assert_called_with(False)
    window.set_viewport_size(None)
    window._scrolled.set_propagate_natural_height.assert_called_with(True)
    window._window.set_size_request.assert_called_with(-1, -1)
    print(None)




def test_history_background_fills_the_fixed_viewport(monkeypatch):
    """Apply the history color to the scroll viewport as well as its text.

    Parameters: monkeypatch - fixture restoring GTK CSS stubs.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from unittest.mock import Mock
    provider = Mock()
    monkeypatch.setattr(OverlayHelperModule.Gtk, "CssProvider", lambda: provider, raising=False)
    monkeypatch.setattr(OverlayHelperModule.Gtk, "STYLE_PROVIDER_PRIORITY_USER", 1, raising=False)
    window = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    window._label = Mock()
    window._scrolled = Mock()
    window._color_provider = None
    window.set_color("rgba(24, 62, 126, 0.94)")
    window._label.get_style_context().add_provider.assert_called_with(provider, 1)
    window._scrolled.get_style_context().add_provider.assert_called_with(provider, 1)
    window.set_color(None)
    window._scrolled.get_style_context().remove_provider.assert_called_with(provider)
    print(None)
