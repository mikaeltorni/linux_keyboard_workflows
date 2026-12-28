"""Public display checks for mixed Unicode text and geometry callbacks."""
from src.overlay import notes_display as display


def test_mixed_marker_text():
    """Preserve Unicode text around valid and malformed inline markers.
    Parameters: none
    Returns: None.
    """
    print("parameters=none")
    prefix = "漢🧭e\u0301<&"
    for marker, badge in ((display.TAG_ROW_MARKER, False), (display.AGENT_BADGE_MARKER, True)):
        stray = marker + "🚀12345"
        token = marker + "12ABef" + prefix + display.TAG_NAME_TERMINATOR
        assert display._split_tag_segments(prefix + stray + token + prefix) == (
            prefix + stray + "\0TAG0\0" + prefix, [("\0TAG0\0", "12ABef", prefix, badge)]
        ), marker
    label = display.PROJECT_LABEL_MARKER
    project = display.PROJECT_ROW_MARKER + "123456" + label + prefix + label
    assert display._split_inline_project_segments(prefix + project + prefix) == (
        prefix + "\0PROJ0\0" + prefix, [("\0PROJ0\0", "123456", prefix)]
    )
    age = display.AGE_PAD_MARKER + " １２,-3" + display.AGE_PAD_END
    assert display._split_age_pad(prefix + age + prefix) == (prefix, prefix, 12, -3)
    broken = prefix + display.AGE_PAD_MARKER + "1,x" + display.AGE_PAD_END
    assert display._split_age_pad(broken) == (broken, "", -1, 0)
    print(None)


def test_selected_viewport_callbacks(monkeypatch):
    """Use measured facade widths and keep the full selected row visible.
    Parameters: monkeypatch - temporary display measurements.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.setattr(display, "selected_line_width_px", lambda text, *, pixels_per_char: 9 * pixels_per_char)
    monkeypatch.setattr(display, "required_content_width_px", lambda text, *, pixels_per_char, base_max_width_px: base_max_width_px)
    monkeypatch.setattr(display, "notes_overlay_window_width_px", lambda text, content, monitor, *, pixels_per_char: min(content, monitor))
    for width, offset, expected in ((90, 0, True), (89, 0, False), (100, 1, False)):
        assert display.selected_line_visible_in_viewport(
            "▶ 🧭", pixels_per_char=10, base_max_width_px=100,
            monitor_width_px=width, horizontal_scroll_offset=offset,
        ) is expected, (width, offset)
    print(None)
