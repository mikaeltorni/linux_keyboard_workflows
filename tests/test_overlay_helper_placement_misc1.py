"""Tests for test_overlay_helper_placement: misc1 scenarios (moved from tests/test_overlay_helper_placement.py)."""

from tests.test_overlay_helper_placement_support import *  # noqa: F401,F403
from tests.test_overlay_helper_placement_support import _assert_all_moves_keep_monitor_center, _assert_final_placement_matches_window, _assert_top_center_placement, _expected_centered_move, _load_overlay_helper, _make_reusable_overlay, _set_gdk_monitor_at_point, _window_center_at_move  # noqa: F401



def test_consecutive_pipe_updates_coalesce_to_latest_frame():
    """GTK must not render stale large frames already buffered in its pipe."""
    lines = [
        "SHOW CENTER",
        "UPDATE frame 1",
        "UPDATE frame 2",
        "UPDATE frame 3",
        "COLOR rgba(1,2,3,0.9)",
        "UPDATE toast 1",
        "UPDATE toast 2",
        "HIDE",
    ]
    assert OverlayHelperModule._coalesce_consecutive_updates(lines) == [
        "SHOW CENTER",
        "UPDATE frame 3",
        "COLOR rgba(1,2,3,0.9)",
        "UPDATE toast 2",
        "HIDE",
    ]




def test_stdin_watch_coalesces_complete_updates_and_keeps_partial_line(monkeypatch):
    """The pipe boundary must skip stale frames without losing split commands."""
    chunks = iter(
        [
            b"UPDATE frame 1\nUPDATE frame 2\nPOSI",
            b"TION center\nUPDATE frame 3\nHIDE\n",
        ]
    )
    handled: list[str] = []

    class RecordingHelper:
        def handle_line(self, line: str) -> bool:
            handled.append(line)
            return True

    monkeypatch.setattr(
        OverlayHelperModule.os,
        "read",
        lambda _fd, _size: next(chunks),
    )
    monkeypatch.setattr(OverlayHelperModule.GLib, "IO_HUP", 2, raising=False)
    monkeypatch.setattr(OverlayHelperModule.GLib, "IO_ERR", 4, raising=False)
    callback = OverlayHelperModule._make_stdin_watch(RecordingHelper(), 9)

    assert callback(None, 1) is True
    assert callback(None, 1) is True
    assert handled == [
        "UPDATE frame 2",
        "POSITION center",
        "UPDATE frame 3",
        "HIDE",
    ]




def test_centered_notes_overlay_does_not_start_hover_poll():
    """Centered notes UI stays fully opaque even while the pointer is over it."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")

    assert helper._hover_poll_id is None




def test_notification_hover_poll_requires_explicit_opt_in():
    """Corner notifications opt into hover polling through the protocol."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION top-center")
    helper.handle_line("SHOW")
    assert helper._hover_poll_id is None

    helper.handle_line("HOVER ON")
    assert helper._hover_poll_id == 1

    helper.handle_line("HOVER OFF")
    assert helper._hover_poll_id is None




def test_plain_show_keeps_corner_position_for_notifications():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION bottom-left")
    helper.handle_line("SHOW")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.moves[-1] == (100 + margin, 90 + 300 - 40 - margin)




def test_wrapped_overlay_width_runs_to_monitor_edge():
    margin = 2 * SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert SequenceOverlayWindow.width_for_monitor_geometry(
        (1920, 0, 3840, 2160),
    ) == 3840 - margin
    assert SequenceOverlayWindow.width_for_monitor_geometry((0, 0, 512, 288)) == 512 - margin




def test_overlay_monitor_bounds_set_window_wrap_width():
    window = FakeWindow(preferred_width=320, preferred_height=64)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    bounds = helper._overlay_monitor_bounds()

    assert bounds == (100, 90, 500, 300)
    assert window.max_width == SequenceOverlayWindow.width_for_monitor_geometry(
        (100, 90, 500, 300),
    )




def test_position_command_places_notification_in_primary_monitor_corner():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION bottom-left")
    helper.handle_line("UPDATE due note")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.moves[-1] == (100 + margin, 90 + 300 - 40 - margin)




def test_bottom_center_position_centers_status_at_bottom_of_primary_monitor():
    """The devbuild status uses a bottom-center placement rather than a corner."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION bottom-center")
    helper.handle_line("UPDATE Loaded commit: abc123")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.moves[-1] == (100 + (500 - 120) // 2, 90 + 300 - 40 - margin)




def test_centered_update_keeps_full_primary_monitor_wrap_width():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE wide notes list row")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.max_width == 500 - 2 * margin




def test_text_update_after_hide_does_not_remap_window():
    """A stray UPDATE after HIDE must not resurrect a stale popup."""
    overlay = _make_reusable_overlay()

    overlay.show()
    assert overlay._window.show_all_calls == 1

    overlay.set_text("cd /home")
    assert overlay._window.show_all_calls == 2

    overlay.hide()
    assert overlay._window.hide_calls == 1
    assert overlay._visible is False

    overlay.set_text("stray late update")
    assert overlay._window.show_all_calls == 2
    assert overlay._label.text == "stray late update"




def test_selected_row_update_uses_markup_for_unchanged_plain_text():
    """Selected-row styling must reach GTK when only markup changes."""
    overlay = _make_reusable_overlay()

    overlay.set_text("▶ selected note")

    assert overlay._label.markup is not None
    assert 'background_alpha="16384"' in overlay._label.markup




def test_text_update_preserves_unchanged_background_provider(monkeypatch):
    """Text-only review frames must not expose the default background mid-paint."""
    overlay = _make_reusable_overlay()
    provider = object()
    overlay._color_provider = provider
    overlay._last_color = "rgba(66, 45, 92, 0.96)"
    reapplied_colors: list[str | None] = []
    monkeypatch.setattr(overlay, "set_color", reapplied_colors.append)

    overlay.set_text("next review frame")

    context = overlay._label.style_context
    assert context.removed_providers == []
    assert context.added_providers == []
    assert overlay._color_provider is provider
    assert reapplied_colors == []




def test_wrap_request_keeps_window_natural_width():
    class FakeRequestedWindow:
        def __init__(self):
            self.requests: list[tuple[int, int]] = []

        def set_size_request(self, width: int, height: int) -> None:
            self.requests.append((width, height))

    window = FakeRequestedWindow()
    overlay = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    overlay._window = window
    overlay._max_width = 640

    overlay._apply_wrap_request()

    assert window.requests == [(-1, -1)]




def test_wrapped_text_keeps_fitting_words_on_one_line():
    """Text within the wrap width must not break the trailing word onto row 2."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 40

    assert overlay._wrapped_display_text("hello world") == "hello world"
    assert overlay._wrapped_display_text("one two three") == "one two three"




def test_wrapped_text_breaks_only_on_overflow():
    """Overflowing text still wraps at the last whitespace within the width."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 8

    assert overlay._wrapped_display_text("one two three") == "one two \nthree"
    assert overlay._wrapped_display_text("abcdefghijklmnop") == "abcdefgh\nijklmnop"




def test_collapsed_selected_note_row_truncates_at_width():
    """Collapsed ▶ rows are single lines cut with an ellipsis at the width."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    long = "sel-" + "a" * 30
    long_other = "oth-" + "b" * 30
    raw = f"📝 notes 1/2\n▶ {long}\n  {long_other}\nhint"
    wrapped = overlay._wrapped_display_text(raw)
    selected = next(line for line in wrapped.splitlines() if line.startswith("▶ "))
    assert selected == ("▶ " + long)[:11] + "…"
    unselected = next(line for line in wrapped.splitlines() if line.startswith("  "))
    assert unselected == ("  " + long_other)[:11] + "…"
    assert all(len(line) <= 12 for line in wrapped.splitlines())




def test_expanded_selected_note_row_continues_below_marker_line():
    """Expanded ▶⤷ rows continue the note below without repeating any text."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    long = "sel-" + "a" * 30
    raw = f"📝 notes 1/1\n▶⤷ {long}\nhint"
    wrapped = overlay._wrapped_display_text(raw)
    rows = [line for line in wrapped.splitlines() if line[:2] in ("▶ ", "  ")]
    assert rows[0].startswith("▶ sel-")
    # Concatenating the marker line and its continuations reproduces the note
    # exactly once — the expansion continues the text, never duplicates it.
    assert "".join(line[2:] for line in rows) == long




def test_format_notes_overlay_text_matches_overlay_window():
    long = "sel-" + "a" * 34
    raw = f"▶ {long}\n  short"
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    assert overlay._wrapped_display_text(raw) == format_notes_overlay_text(raw, 12)




def test_preferred_width_fits_short_selected_note_inside_monitor():
    long = "sel-" + "a" * 40
    raw = f"▶ {long}"
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    overlay._viewport_width_px = 500
    shipped = overlay._wrapped_display_text(raw)
    overlay._label.set_text(shipped)
    overlay._content_width_px = overlay._measure_content_width(shipped)
    assert overlay.preferred_width() == notes_overlay_window_width_px(
        shipped,
        overlay._content_width_px,
        500,
        pixels_per_char=overlay._pixels_per_char,
    )
    assert overlay.preferred_width() <= 500




def test_preferred_width_stays_inside_monitor_for_wide_selected_note():
    """Wide notes truncate or wrap below, so the popup never outgrows the monitor."""
    huge_note = "z" * 400
    raw = f"▶ {huge_note}"
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    overlay._viewport_width_px = 500
    shipped = overlay._wrapped_display_text(raw)
    overlay._label.set_text(shipped)
    overlay._content_width_px = overlay._measure_content_width(shipped)
    assert all(len(line) <= 12 for line in shipped.splitlines())
    assert overlay.preferred_width() <= 500




def test_helper_clamp_uses_monitor_width_not_max_with_window():
    window = FakeWindow(preferred_width=500, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())
    helper.handle_line("UPDATE notes")
    assert window.moves[-1][0] == clamp_overlay_x(
        center_x=350,
        window_width=500,
        monitor_min_x=100,
        monitor_width=500,
    )




def test_long_selected_note_visible_on_realistic_monitor():
    long = "sel-" + "a" * 72
    shipped = format_notes_overlay_text(f"▶ {long}", 12)
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=8.0,
        base_max_width_px=640,
        monitor_width_px=1920,
        horizontal_scroll_offset=0,
    )




def test_wrapped_unselected_note_row_truncates_to_single_line():
    """Unselected rows stay single lines, cut with an ellipsis at the width."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 10
    long = "oth-" + "b" * 24
    wrapped = overlay._wrapped_display_text(f"  {long}")
    assert wrapped == ("  " + long)[:9] + "…"




def test_week_token_draw_paints_background_before_layout_and_keeps_default_path(monkeypatch):
    from types import SimpleNamespace
    import src.overlay.overlay_window as module
    from src.overlay.token_meter import TokenMeterRegion
    overlay = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    assert overlay._draw_week_token_meters(None, None) is False
    events = []
    for name in ("render_background", "render_frame", "render_layout"):
        monkeypatch.setattr(module.Gtk, name,
                            lambda *args, name=name: events.append(name), raising=False)
    monkeypatch.setattr(module, "paint_token_meter_regions",
                        lambda *args: events.append("meter"))
    label = SimpleNamespace(get_style_context=lambda: object(),
                            get_allocation=lambda: SimpleNamespace(width=100, height=50),
                            get_layout=lambda: object(), get_layout_offsets=lambda: (8, 4))
    overlay._token_meter_regions = [TokenMeterRegion(0, 13, .1)]
    assert overlay._draw_week_token_meters(label, object()) is True
    assert events == ["render_background", "render_frame", "meter", "render_layout"]
    overlay._token_meter_regions = []
    assert overlay._draw_week_token_meters(label, object()) is False
