"""Tests for test_notes_display: project scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_project_metric_indicators_have_distinct_readable_colors():
    """Star and fork runs keep their own foreground colors on a dark row."""
    from src.overlay.notes_display import (
        FORK_FG_END,
        FORK_FG_MARKER,
        FORK_TEXT_COLOR,
        STAR_FG_END,
        STAR_FG_MARKER,
        STAR_TEXT_COLOR,
    )

    plain, markup = notes_overlay_markup(
        f"CAT {STAR_FG_MARKER}★12{STAR_FG_END} "
        f"{FORK_FG_MARKER}⑂3{FORK_FG_END}"
    )
    assert plain == "CAT ★12 ⑂3"
    assert f'foreground="{STAR_TEXT_COLOR}"' in markup
    assert f'foreground="{FORK_TEXT_COLOR}"' in markup




def test_project_prefix_directly_followed_by_priority_marker_colors_both():
    # Regression: the mode layer must emit the priority/overdue marker
    # directly after the six hex digits — a space in between would stop
    # the display layer from recognizing it and leak the raw glyph.
    high_marker = PRIORITY_ROW_MARKERS["high"]
    marked = f"{PROJECT_ROW_MARKER}ff8800{high_marker}▶ ship it"

    plain, markup = notes_overlay_markup(format_notes_overlay_text(marked, 80))

    # The caret stays leftmost and the square sits before the note text.
    assert plain == "▶ ■ ship it"
    assert PROJECT_ROW_MARKER not in markup
    assert high_marker not in markup
    assert '<span foreground="#ff8800">■</span>' in markup
    assert f'<span foreground="{PRIORITY_TEXT_COLORS["high"]}">' in markup




def test_project_label_renders_left_of_square_in_project_color():
    row = f"{project_row_prefix('ff8800', 'ACC')}▶ 1 - alpha"

    plain, markup = notes_overlay_markup(format_notes_overlay_text(row, 80))

    # The label sits between the caret and the square, both in the project color.
    assert plain == "▶ ACC ■ 1 - alpha"
    assert PROJECT_ROW_MARKER not in markup
    assert '<span foreground="#ff8800">ACC </span>' in markup
    assert '<span foreground="#ff8800">■</span>' in markup




def test_project_prefix_without_label_is_square_only():
    row = f"{project_row_prefix('00ff00')}▶ do the thing"

    plain, _ = notes_overlay_markup(format_notes_overlay_text(row, 80))

    assert plain == "▶ ■ do the thing"




def test_project_label_is_escaped_for_markup():
    row = f"{project_row_prefix('112233', 'a&b')}  note"

    _plain, markup = notes_overlay_markup(format_notes_overlay_text(row, 80))

    assert "a&amp;b" in markup
    assert "a&b" not in markup




def test_project_square_sits_after_caret_and_indent():
    marker = PROJECT_ROW_MARKER
    selected = f"{marker}00ff00▶ do the thing"
    unselected = f"{marker}0000ff  other thing"

    sel_plain, _ = notes_overlay_markup(format_notes_overlay_text(selected, 80))
    uns_plain, _ = notes_overlay_markup(format_notes_overlay_text(unselected, 80))

    # Caret / indent occupies the leftmost column; the square precedes the text.
    assert sel_plain == "▶ ■ do the thing"
    assert uns_plain == "  ■ other thing"




def test_project_rows_keep_left_edge_with_different_name_lengths():
    """Different project names do not shift the left edge of wrapped rows."""
    from datetime import date

    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    wrap_width = 474
    names = [
        "CAT", "ProgrammingPrompts", "LinuxConfProjects",
        "Web", "Scripts", "AgentCommandCenter",
    ]
    footer = format_completion_footer(
        [(index + 1, name, "0a141e", 50, 1, 2, 0) for index, name in enumerate(names)],
        max_line_chars=wrap_width,
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    wrapped = format_notes_overlay_text("\n".join([payload, *footer]), wrap_width)
    graph_start = wrap_width - COMMIT_GRAPH_GRID_CHARS
    statuses = [
        notes_overlay_markup(line)[0][:graph_start]
        for line in wrapped.splitlines()
    ]
    _assert_project_rows_are_left_aligned_in_order(statuses, names)




def test_project_status_gauge_uses_compact_width():
    footer = format_completion_footer(
        [(1, "alpha", "0a141e", 50, 1, 2, 0)], max_line_chars=100
    )
    plain, _markup = notes_overlay_markup(footer[0])

    assert "████░░░░ 50% 1/2" in plain
