"""Tests for test_notes_display: row scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_row_display_width_counts_the_rendered_project_square():
    """A project prefix renders a square and a space — measure them."""
    from src.overlay.notes_display import (
        notes_overlay_markup,
        project_row_prefix,
        text_display_width,
    )

    row = project_row_prefix("ff0000") + " 1 alpha"
    plain, _markup = notes_overlay_markup(row)

    assert row_display_width(row) == text_display_width(plain)




def test_row_display_width_counts_a_labelled_project_prefix():
    """The optional external label renders too, so it costs cells."""
    from src.overlay.notes_display import (
        notes_overlay_markup,
        project_row_prefix,
        text_display_width,
    )

    row = project_row_prefix("ff0000", "ACC") + " 1 alpha"
    bare = project_row_prefix("ff0000") + " 1 alpha"
    plain, _markup = notes_overlay_markup(row)

    assert row_display_width(row) == text_display_width(plain)
    # The label and its separating space are the whole difference.
    assert row_display_width(row) == row_display_width(bare) + 4




def test_row_display_width_counts_every_inline_project_square():
    """The completion footer packs several squares onto one row."""
    from src.overlay.notes_display import (
        notes_overlay_markup,
        project_row_prefix,
        text_display_width,
    )

    row = (
        "head "
        + project_row_prefix("00ff00", "AB")
        + "beta "
        + project_row_prefix("0000ff")
        + "gamma"
    )
    plain, _markup = notes_overlay_markup(row)

    assert row_display_width(row) == text_display_width(plain)
