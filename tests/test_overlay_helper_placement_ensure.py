"""Tests for test_overlay_helper_placement: ensure scenarios (moved from tests/test_overlay_helper_placement.py)."""

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401



def test_ensure_selected_note_visible_with_wrapped_wide_note():
    """Expanded wide rows wrap below the marker and stay fully in the viewport."""
    huge_note = "z" * 400
    huge = f"▶⤷ {huge_note}"
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    overlay._viewport_width_px = 500
    shipped = overlay._wrapped_display_text(huge)
    overlay._label.set_text(shipped)
    overlay._content_width_px = overlay._measure_content_width(shipped)
    overlay._scrolled._h_value = 999.0
    overlay._scrolled.set_max_content_width(overlay.preferred_width())

    overlay.ensure_selected_note_visible()

    assert overlay._scrolled._h_value == 0.0
    assert huge_note in "".join(
        line[2:] for line in shipped.splitlines() if line[:2] in ("▶ ", "  ")
    )
    assert overlay.preferred_width() <= 500
    assert selected_line_start_visible_in_viewport(int(overlay._scrolled._h_value))
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=overlay._pixels_per_char,
        base_max_width_px=overlay._max_width,
        monitor_width_px=overlay._viewport_width_px,
        horizontal_scroll_offset=int(overlay._scrolled._h_value),
    )




def test_ensure_selected_note_resets_scroll_when_line_fits():
    long = "sel-" + "a" * 30
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    overlay._viewport_width_px = 1920
    shipped = overlay._wrapped_display_text(f"▶ {long}")
    overlay._label.set_text(shipped)
    overlay._scrolled._h_value = 99.0

    overlay.ensure_selected_note_visible()

    assert overlay._scrolled._h_value == 0.0
