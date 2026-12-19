"""Tests for test_notes_display: wide scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_wide_first_line_multiline_ships_full_line_not_truncated_ellipsis():
    first = "x" * 38
    raw = (
        f"📝 notes 1/1\n▶ {first}{COLLAPSED_MULTILINE_PENDING}\n"
        "↑↓-move x-expand esc-close"
    )
    shipped = format_notes_overlay_text(raw, 40)
    selected = next(line for line in shipped.splitlines() if line.startswith("▶ "))
    assert selected == f"▶ {first}"
    assert not selected.endswith("…")
    assert not selected.endswith(" ...")
    assert "x-expand" in shipped




def test_wide_expanded_row_wraps_below_and_never_expands_past_monitor():
    huge_note = "z" * 400
    shipped = format_notes_overlay_text(f"▶⤷ {huge_note}", WRAP)
    # Full note preserved across the marker line and its continuation rows.
    assert huge_note in "".join(
        line[2:] for line in shipped.splitlines() if line[:2] in ("▶ ", "  ")
    )
    assert all(len(line) <= WRAP + 2 for line in shipped.splitlines())
    content = required_content_width_px(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
    )
    assert content == BASE_WIDTH
    window = notes_overlay_window_width_px(
        shipped,
        content,
        MONITOR_WIDTH,
        pixels_per_char=PIXELS_PER_CHAR,
    )
    assert window <= MONITOR_WIDTH
    offset = horizontal_scroll_offset_for_selected_line(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
        monitor_width_px=MONITOR_WIDTH,
    )
    assert offset == 0
    assert selected_line_start_visible_in_viewport(offset)
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=PIXELS_PER_CHAR,
        base_max_width_px=BASE_WIDTH,
        monitor_width_px=MONITOR_WIDTH,
        horizontal_scroll_offset=offset,
    )




def test_wide_project_footer_keeps_wrapped_rows_left_aligned_before_the_graph():
    """Wrapped project rows share a left edge and preserve project order."""
    from datetime import date

    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    wrap_width = 474
    names = [f"project_with_a_long_name_{index}" for index in range(9)]
    projects = [
        (index + 1, name, "0a141e", 50, 1, 2, 0)
        for index, name in enumerate(names)
    ]
    footer = format_completion_footer(projects, max_line_chars=wrap_width)
    payload = commit_graph_payload(_commit_graph_counts(date.today()))

    wrapped = format_notes_overlay_text(
        "\n".join([payload, *footer]), wrap_width
    )
    graph_start = wrap_width - COMMIT_GRAPH_GRID_CHARS
    statuses = [
        notes_overlay_markup(line)[0][:graph_start]
        for line in wrapped.splitlines()
    ]
    populated = _assert_project_rows_are_left_aligned_in_order(
        statuses, names
    )

    assert len(populated) > 1
