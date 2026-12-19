"""Tests for test_notes_display: age scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_age_tokens_share_one_right_aligned_column():
    """Ages line up a fixed gap past the widest age-bearing row, not per row."""
    raw = "\n".join(
        [
            "▶ short" + format_age_suffix("5m"),
            "  a considerably longer note row" + format_age_suffix("3d"),
        ]
    )
    lines = format_notes_overlay_text(raw, 80).split("\n")
    columns = {_age_column(line) for line in lines}
    assert len(columns) == 1
    # The column sits a fixed gap past the longest row, not at the screen edge.
    widest = len("  a considerably longer note row")
    assert columns.pop() == widest + AGE_COLUMN_GAP
    # Tokens are right-aligned inside the field, so they also *end* together.
    assert len({len(line) for line in lines}) == 1




def test_age_column_accounts_for_double_wide_emoji_in_the_row():
    """An emoji row pads by cells, not characters, so the ages still line up."""
    emoji_row = "  🔔 note"  # 9 cells, 8 characters
    plain_row = "  xx note"  # 9 cells, 9 characters
    raw = "\n".join(
        [
            emoji_row + format_age_suffix("5m"),
            plain_row + format_age_suffix("3d"),
        ]
    )
    lines = format_notes_overlay_text(raw, 80).split("\n")
    assert len({_age_column(line) for line in lines}) == 1
    # Both rows are the same visible width, so they get the same padding: the
    # emoji line is exactly one *character* shorter. Counting the emoji as one
    # cell (the old behaviour) would have padded it one space further right.
    assert len(lines[0]) == len(lines[1]) - 1




def test_age_column_is_pixel_exact_when_a_measure_callable_is_available():
    """Rows whose glyphs are not whole cells still start the age on one column."""
    raw = "\n".join(
        [
            "  🔔 bell note" + format_age_suffix("5m"),
            "  plain ascii note" + format_age_suffix("3d"),
            "  中文 note" + format_age_suffix("2h"),
        ]
    )
    lines = format_notes_overlay_text(raw, 80, measure=_measure_stub).split("\n")
    assert len(lines) == 3
    starts = [_age_start_px(line) for line in lines]
    # Within one pixel: the residual correction absorbs the rounding.
    assert max(starts) - min(starts) <= 1.0
    # Whole-cell padding alone would have missed by whole glyph widths.
    plain = format_notes_overlay_text(raw, 80).split("\n")
    plain_starts = [_age_start_px(line) for line in plain]
    assert max(plain_starts) - min(plain_starts) > 1.0




def test_age_column_falls_back_to_cells_when_measurement_fails():
    """A raising measure callable degrades to the whole-cell layout."""

    def broken(_markup: str) -> float:
        raise RuntimeError("no pango context")

    raw = "\n".join(
        [
            "▶ short" + format_age_suffix("5m"),
            "  a considerably longer note row" + format_age_suffix("3d"),
        ]
    )
    lines = format_notes_overlay_text(raw, 80, measure=broken).split("\n")
    assert lines == format_notes_overlay_text(raw, 80).split("\n")
    assert AGE_PAD_MARKER not in "".join(lines)




def test_age_stays_on_the_note_row_when_the_row_overruns_the_width():
    """An over-wide row is ellipsised so its age still rides the same line."""
    wide = "  " + "x" * 40
    raw = "\n".join([wide + format_age_suffix("9d"), "  tiny" + format_age_suffix("1m")])
    lines = format_notes_overlay_text(raw, 30).split("\n")
    # No extra rows are introduced: the age never spills onto its own line.
    assert len(lines) == 2
    assert split_age_suffix(lines[0])[1] == "9d"
    assert "…" in lines[0]
    # The trimmed row and the short row still share the one age column.
    assert _age_column(lines[0]) == _age_column(lines[1])




def test_age_token_is_not_wrapped_or_truncated_into_the_row_text():
    """The age never eats row text: the row is trimmed to leave room for it."""
    raw = "  " + "y" * 60 + format_age_suffix("7h")
    line = format_notes_overlay_text(raw, 30).split("\n")[0]
    body, _age = split_age_suffix(line)
    assert row_display_width(body) <= 30
    assert AGE_SUFFIX_MARKER not in body




def test_age_run_renders_in_grey_markup():
    """The age token is painted with the muted grey age color."""
    rendered = format_notes_overlay_text("  note" + format_age_suffix("2h"), 40)
    plain, markup = notes_overlay_markup(rendered)
    assert AGE_SUFFIX_MARKER not in plain and AGE_SUFFIX_END not in plain
    assert plain.rstrip().endswith("2h")
    assert AGE_TEXT_COLOR.lstrip("#") in markup.replace("#", "")
