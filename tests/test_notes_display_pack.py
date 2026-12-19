"""Tests for test_notes_display: pack scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_pack_display_columns_fills_row_by_row():
    """Cells read left to right across a row before wrapping to the next row."""
    cells = [f"{index}" for index in range(1, 8)]
    lines = pack_display_columns(cells, columns=3)

    # 7 cells over 3 columns = 3 rows: 1-3, 4-6, 7.
    assert len(lines) == 3
    assert lines[0].split() == ["1", "2", "3"]
    assert lines[1].split() == ["4", "5", "6"]
    assert lines[2].split() == ["7"]




def test_pack_display_columns_aligns_on_marker_free_width():
    """Padding ignores inline color markers, so squares line up."""
    marked = f"{PROJECT_ROW_MARKER}ff0000 short"
    lines = pack_display_columns([marked, "x", "a much longer cell", "y"], columns=2)

    assert lines[0].startswith(marked)
    # Both rows put the second column at the same visible offset, even though
    # the first row's leading cell carries an invisible color marker.
    assert row_display_width(lines[0].split("x")[0]) == row_display_width(
        lines[1].split("y")[0]
    )




def test_pack_display_columns_handles_empty_input():
    """No cells means no lines — callers append nothing."""
    assert pack_display_columns([], columns=3) == []




def test_pack_display_columns_aligns_labelled_and_bare_project_cells():
    """Mixed label/no-label cells still start their next column together."""
    from src.overlay.notes_display import notes_overlay_markup, project_row_prefix

    cells = [
        project_row_prefix("ff0000", "ACC") + " 1 alpha",
        project_row_prefix("00ff00") + " 2 beta",
        project_row_prefix("0000ff") + " 3 gamma",
        project_row_prefix("00ffff", "PP") + " 4 delta",
    ]
    lines = pack_display_columns(cells, columns=2)

    # The second column must begin on one column in the rendered text, whether
    # its row's first cell carried a label (wider prefix) or not.
    starts = []
    for line, second in zip(lines, (cells[1], cells[3])):
        plain, _markup = notes_overlay_markup(line)
        second_plain, _second_markup = notes_overlay_markup(second)
        starts.append(plain.index(second_plain))
    assert starts[0] == starts[1]
