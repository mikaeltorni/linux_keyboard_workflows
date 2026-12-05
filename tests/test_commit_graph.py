"""Tests for the commit-activity graph colour scale."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.overlay.commit_graph import (
    COMMIT_GRAPH_BASE_HEX,
    COMMIT_GRAPH_LEVELS,
    COMMIT_GRID_CELL_GUTTER,
    COMMIT_GRID_CELL_STRIDE,
    COMMIT_GRID_CELL_WIDTH,
    COMMIT_GRID_FUTURE_GLYPH,
    COMMIT_GRID_GLYPH,
    COMMIT_GRID_LABEL_WIDTH,
    COMMIT_GRID_OVERFLOW_GLYPH,
    COMMIT_GRID_ROWS,
    commit_cell_label,
    commit_cell_level,
    commit_cell_style,
    commit_grid_cells,
    commit_grid_week_labels,
    commit_grid_weekday_labels,
    render_commit_grid,
)

_ALPHA_MAX = 65535


def test_no_commits_is_level_zero():
    assert commit_cell_level(0, 10) == 0


def test_any_commit_never_renders_as_empty():
    # A single commit against a very busy peak must still be visible, or a
    # productive day disappears into the background.
    assert commit_cell_level(1, 1000) >= 1


def test_best_day_reaches_top_level():
    assert commit_cell_level(7, 7) == COMMIT_GRAPH_LEVELS


def test_level_is_monotonic_across_the_window():
    levels = [commit_cell_level(count, 12) for count in range(0, 13)]
    assert levels == sorted(levels)
    assert levels[0] == 0
    assert levels[-1] == COMMIT_GRAPH_LEVELS


def test_scale_is_relative_to_the_windows_peak():
    # The same raw count means different things in a quiet vs busy window.
    quiet = commit_cell_level(2, 2)
    busy = commit_cell_level(2, 40)
    assert quiet == COMMIT_GRAPH_LEVELS
    assert busy < quiet


def test_commits_with_no_peak_are_treated_as_the_peak():
    # Defensive: a caller passing max_count=0 alongside real commits must not
    # blank the cell out.
    assert commit_cell_level(3, 0) == COMMIT_GRAPH_LEVELS


def test_negative_counts_are_clamped_to_empty():
    assert commit_cell_level(-5, 10) == 0


def test_best_day_is_light_blue_and_fully_opaque():
    hex_color, alpha = commit_cell_style(9, 9)
    assert hex_color == COMMIT_GRAPH_BASE_HEX
    assert alpha == _ALPHA_MAX


def test_empty_day_is_faint_but_not_invisible():
    _, alpha = commit_cell_style(0, 9)
    assert 0 < alpha < _ALPHA_MAX


def test_gradient_is_carried_by_opacity_not_hue():
    styles = [commit_cell_style(count, 8) for count in range(0, 9)]
    assert {hex_color for hex_color, _ in styles} == {COMMIT_GRAPH_BASE_HEX}
    alphas = [alpha for _, alpha in styles]
    assert alphas == sorted(alphas)


def test_active_fill_starts_visible_and_scales_linearly_to_peak():
    _, empty_alpha = commit_cell_style(0, 10)
    _, low_alpha = commit_cell_style(1, 10)
    _, middle_alpha = commit_cell_style(5, 10)
    _, high_alpha = commit_cell_style(9, 10)
    _, peak_alpha = commit_cell_style(10, 10)

    assert low_alpha - empty_alpha > 7_000
    assert abs((middle_alpha - low_alpha) - (high_alpha - middle_alpha)) <= 1
    assert peak_alpha == _ALPHA_MAX


def test_non_commit_labels_do_not_change_commit_cell_coloring():
    day_counts = {"2026-09-07": 2, "2026-09-08": 10}
    without_labels = commit_grid_cells(
        day_counts, weeks=1, end_date=date(2026, 9, 9)
    )
    with_labels = commit_grid_cells(
        day_counts,
        star_counts={"2026-09-07": 100, "2026-09-09": 25},
        token_counts={"2026-09-07": 8_000_000, "2026-09-09": 50_000},
        weeks=1,
        end_date=date(2026, 9, 9),
    )

    # Monday's star/token labels must not make its commit tint look busier, and
    # a labels-only Wednesday must keep the empty-day fill.
    assert with_labels[1][0].alpha == without_labels[1][0].alpha
    assert with_labels[3][0].alpha == without_labels[3][0].alpha


def test_one_commit_is_clearly_distinct_from_no_commits():
    _, empty_alpha = commit_cell_style(0, 8)
    _, one_alpha = commit_cell_style(1, 8)
    # A visible step, not a hairline difference.
    assert one_alpha - empty_alpha > 5000


@pytest.mark.parametrize("alpha_input", [0, 1, 5, 50, 500])
def test_alpha_always_within_pango_range(alpha_input):
    _, alpha = commit_cell_style(alpha_input, 500)
    assert 0 <= alpha <= _ALPHA_MAX


def test_grid_is_seven_equal_width_rows():
    """One row per weekday, one stride per week, with gutters between days."""
    grid = render_commit_grid({}, weeks=13, end_date=date(2026, 9, 9))
    assert len(grid) == 7
    expected = 13 * COMMIT_GRID_CELL_STRIDE - COMMIT_GRID_CELL_GUTTER
    assert {len(line) for line in grid} == {expected}


def test_grid_separates_neighbouring_days_with_a_gutter():
    """Without the blank column the counts run together into a wall of digits."""
    counts = {"2026-09-06": 6, "2026-08-30": 13}
    line = render_commit_grid(counts, weeks=3, end_date=date(2026, 9, 9))[0]
    # Sunday row: this week's 6, last week's 13, then an idle painted square.
    assert line == commit_cell_label(6) + " " * COMMIT_GRID_CELL_GUTTER + commit_cell_label(13) + (
        " " * COMMIT_GRID_CELL_GUTTER + COMMIT_GRID_GLYPH * COMMIT_GRID_CELL_WIDTH
    )
    # The digits of two neighbouring days never touch.
    assert "613" not in line


def test_grid_newest_column_is_the_week_containing_end_date():
    """The leftmost column is "this week"; the rightmost is 12 weeks earlier."""
    rows = commit_grid_cells({}, weeks=13, end_date=date(2026, 9, 9))
    # Row 0 is Sunday: the newest Sunday is 2026-09-06, the oldest is 12 weeks
    # earlier, and the columns run newest to oldest.
    assert rows[0][0].day == "2026-09-06"
    assert rows[0][-1].day == "2026-06-14"
    # Row 6 is Saturday of the same week columns.
    assert rows[6][0].day == "2026-09-12"


def test_grid_columns_run_newest_first():
    """Reading right is reading backwards in time, one week per column."""
    rows = commit_grid_cells({}, weeks=4, end_date=date(2026, 9, 9))
    assert [cell.day for cell in rows[0]] == [
        "2026-09-06",
        "2026-08-30",
        "2026-08-23",
        "2026-08-16",
    ]
    # Every row steps back a week in the same direction.
    for row in rows:
        days = [date.fromisoformat(cell.day) for cell in row]
        assert all(
            newer - older == timedelta(weeks=1)
            for newer, older in zip(days, days[1:])
        )


def test_grid_places_a_day_on_its_weekday_row():
    """A commit lands on the row for its weekday, not somewhere nearby."""
    rows = commit_grid_cells(
        {"2026-09-08": 4}, weeks=2, end_date=date(2026, 9, 9)
    )
    # 2026-09-08 is a Tuesday, which is row 2 in a Sunday-first week, and it
    # falls in the newest week: the leftmost column.
    assert rows[2][0].count == 4
    assert rows[2][0].day == "2026-09-08"
    assert sum(cell.count for row in rows for cell in row) == 4


def test_grid_future_days_are_blank_and_ignored_by_the_scale():
    """Days after the window end draw nothing and do not dim real activity."""
    rows = commit_grid_cells(
        {"2026-09-09": 3}, weeks=1, end_date=date(2026, 9, 9)
    )
    # Wednesday is the last real day and sits on row 3 of a Sunday-first
    # week; Thursday..Saturday are still ahead.
    assert rows[3][0].glyph == commit_cell_label(3)
    blank = COMMIT_GRID_FUTURE_GLYPH * COMMIT_GRID_CELL_WIDTH
    assert [cell.glyph for cell in (rows[4][0], rows[6][0])] == [blank, blank]
    assert rows[4][0].count == 0


def test_cell_label_spells_out_the_day_count():
    """A day with commits shows how many, so the colour needs no legend."""
    # The square is the cell's painted background, so the label is the digits
    # alone, centred in the cell -- never a block glyph beside them. Every cell
    # reserves one blank column on its right, so a short count is centred on
    # the same axis a three-digit one fills instead of shifting under it.
    assert commit_cell_label(1) == "     1       "
    assert commit_cell_label(9) == "     9       "
    assert commit_cell_label(12) == "     12      "
    # A three-digit day keeps its blank: the digits never touch the edge of
    # their own painted square.
    assert commit_cell_label(120) == "    120      "


def test_cell_label_puts_positive_stars_before_regular_commits():
    """The daily cell reads as star gain first, then the commit amount."""
    assert commit_cell_label(4, stars=1) == " ★1  4       "
    assert commit_cell_label(0, stars=1) == " ★1          "


def test_cell_label_supports_at_least_a_dozen_stars():
    assert commit_cell_label(4, stars=12) == " ★12 4       "


def test_cell_label_keeps_idle_and_future_days_wordless():
    """Zeros would drown the grid; a future day shows nothing at all."""
    assert commit_cell_label(0) == " " * COMMIT_GRID_CELL_WIDTH
    assert commit_cell_label(-4) == " " * COMMIT_GRID_CELL_WIDTH
    assert (
        commit_cell_label(7, future=True)
        == COMMIT_GRID_FUTURE_GLYPH * COMMIT_GRID_CELL_WIDTH
    )


def test_cell_label_marks_counts_too_wide_for_the_cell():
    """A count that cannot fit reads as a floor, never as truncated digits."""
    assert commit_cell_label(1000) == f"    99{COMMIT_GRID_OVERFLOW_GLYPH}      "


def test_grid_cells_carry_positive_star_counts():
    rows = commit_grid_cells(
        {"2026-09-07": 4},
        star_counts={"2026-09-07": 1},
        weeks=1,
        end_date=date(2026, 9, 9),
    )

    monday = rows[1][0]
    assert monday.stars == 1
    assert monday.glyph == " ★1  4       "


def test_token_total_sits_next_to_commits_and_has_stable_width():
    from src.overlay.commit_graph import format_daily_tokens

    assert format_daily_tokens(6_700_000) == " 6.7M"
    assert commit_cell_label(4, tokens=6_700_000) == "     4   6.7M"
    assert len(commit_cell_label(0, tokens=1_200)) == COMMIT_GRID_CELL_WIDTH
    rows = commit_grid_cells(
        {}, token_counts={"2026-09-07": 6_700_000}, weeks=1,
        end_date=date(2026, 9, 9),
    )
    assert rows[1][0].glyph.strip() == "6.7M"


def test_token_label_never_overflows_its_painted_cell():
    from src.overlay.commit_graph import format_daily_tokens

    for amount in (1, 999, 9_999, 999_500, 999_999_999, 999_999_999_999, 10**22):
        assert len(format_daily_tokens(amount)) == COMMIT_GRID_CELL_WIDTH - 8
    assert format_daily_tokens(999_500) == " 1.0M"


def test_every_cell_label_is_exactly_one_cell_wide():
    """The grid stays a rectangle whatever the counts are."""
    counts = {
        "2026-09-07": 1,
        "2026-09-08": 12,
        "2026-09-09": 0,
        "2026-09-05": 4000,
    }
    rows = commit_grid_cells(counts, weeks=3, end_date=date(2026, 9, 9))
    widths = {len(cell.glyph) for row in rows for cell in row}
    assert widths == {COMMIT_GRID_CELL_WIDTH}


def test_grid_cells_carry_their_count_as_the_glyph():
    """The drawn text comes from the cell's own count, not a shared glyph."""
    rows = commit_grid_cells(
        {"2026-09-07": 5}, weeks=1, end_date=date(2026, 9, 9)
    )
    monday = rows[1][0]
    assert (monday.count, monday.glyph) == (5, commit_cell_label(5))


def test_quiet_day_opacity_tracks_the_gradient_without_a_floor():
    """A quiet day keeps its proportional fill instead of a fixed minimum."""
    rows = commit_grid_cells(
        {"2026-09-07": 1, "2026-09-08": 99}, weeks=1, end_date=date(2026, 9, 9)
    )
    monday, tuesday = rows[1][0], rows[2][0]
    idle = rows[3][0]
    _, expected_alpha = commit_cell_style(1, 99)
    assert monday.alpha == expected_alpha
    assert monday.alpha < tuesday.alpha
    assert idle.alpha < monday.alpha


def test_grid_intensity_is_relative_to_the_busiest_visible_day():
    """The best day in the window is fully opaque; a quiet day is dimmer."""
    rows = commit_grid_cells(
        {"2026-09-07": 1, "2026-09-08": 9}, weeks=2, end_date=date(2026, 9, 9)
    )
    # Sunday-first rows: Monday is row 1, Tuesday row 2, both in the newest
    # (leftmost) column.
    monday, tuesday = rows[1][0], rows[2][0]
    assert tuesday.alpha == 65535
    assert monday.alpha < tuesday.alpha
    assert {monday.hex_color, tuesday.hex_color} == {COMMIT_GRAPH_BASE_HEX}


def test_grid_ignores_days_outside_the_window_and_unknown_keys():
    """Counts for dates off the grid never leak into a visible cell."""
    rows = commit_grid_cells(
        {"2020-01-01": 50, "not-a-date": 9}, weeks=2, end_date=date(2026, 9, 9)
    )
    assert all(cell.count == 0 for row in rows for cell in row)


def test_grid_without_columns_renders_nothing():
    """A non-positive week count is a no-op rather than an error."""
    assert render_commit_grid({}, weeks=0, end_date=date(2026, 9, 9)) == []
    assert commit_grid_cells({}, weeks=-3, end_date=date(2026, 9, 9)) == []


def test_grid_weeks_begin_on_sunday():
    """Every column starts on a Sunday and ends on the following Saturday."""
    rows = commit_grid_cells({}, weeks=4, end_date=date(2026, 9, 9))
    for column in range(4):
        first = date.fromisoformat(rows[0][column].day)
        last = date.fromisoformat(rows[6][column].day)
        # weekday(): Monday is 0, so Sunday is 6 and Saturday is 5.
        assert first.weekday() == 6
        assert last.weekday() == 5
        assert (last - first).days == 6


def test_grid_column_stays_put_when_end_date_is_a_sunday():
    """A Sunday end_date opens a new column instead of closing the old one."""
    rows = commit_grid_cells({}, weeks=2, end_date=date(2026, 9, 6))
    assert rows[0][0].day == "2026-09-06"
    # The rest of that week is still in the future.
    assert rows[1][0].glyph == COMMIT_GRID_FUTURE_GLYPH * COMMIT_GRID_CELL_WIDTH


def test_weekday_captions_match_the_grid_rows():
    """The captions name the rows commit_grid_cells actually returns."""
    labels = commit_grid_weekday_labels()
    assert len(labels) == COMMIT_GRID_ROWS
    assert all(len(label) == COMMIT_GRID_LABEL_WIDTH for label in labels)
    rows = commit_grid_cells({}, weeks=1, end_date=date(2026, 9, 12))
    for label, row in zip(labels, rows):
        day = date.fromisoformat(row[0].day)
        assert day.strftime("%a") == label.strip()


def test_week_labels_number_each_column_newest_first():
    """Each column is captioned with the ISO week its weekdays belong to."""
    labels = commit_grid_week_labels(weeks=3, end_date=date(2026, 9, 9))
    assert [label.strip() for label in labels] == ["37", "36", "35"]
    assert all(len(label) == COMMIT_GRID_CELL_WIDTH for label in labels)
    # 2026-09-09 is a Wednesday in ISO week 37, and the columns walk backwards.
    assert date(2026, 9, 9).isocalendar()[1] == 37


def test_week_label_of_a_sunday_column_names_the_week_it_opens():
    """A Sunday-first column takes its number from the Monday inside it."""
    # 2026-09-06 is a Sunday: ISO calls it week 36 (the week it closes), while
    # the six days drawn beside it in that column are week 37.
    assert date(2026, 9, 6).isocalendar()[1] == 36
    assert commit_grid_week_labels(
        weeks=1, end_date=date(2026, 9, 6)
    )[0].strip() == "37"


def test_no_week_labels_without_columns():
    assert commit_grid_week_labels(weeks=0, end_date=date(2026, 9, 9)) == []


def test_commit_graph_weeks_for_shrinks_with_the_available_width():
    """The week count follows the budget instead of collapsing to nothing."""
    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        COMMIT_GRAPH_MIN_WEEKS,
        COMMIT_GRAPH_WEEKS,
        COMMIT_GRID_CELL_STRIDE,
        commit_graph_weeks_for,
    )

    assert COMMIT_GRAPH_WEEKS == 12

    # The advertised width buys the whole window, and no more.
    assert commit_graph_weeks_for(COMMIT_GRAPH_GRID_CHARS) == COMMIT_GRAPH_WEEKS
    assert commit_graph_weeks_for(COMMIT_GRAPH_GRID_CHARS + 50) == COMMIT_GRAPH_WEEKS
    # One cell less of room costs exactly one week column.
    assert (
        commit_graph_weeks_for(COMMIT_GRAPH_GRID_CHARS - COMMIT_GRID_CELL_STRIDE)
        == COMMIT_GRAPH_WEEKS - 1
    )
    # Monotonic on the way down, never wider than asked for.
    counts = [commit_graph_weeks_for(w) for w in range(COMMIT_GRAPH_GRID_CHARS + 1)]
    assert counts == sorted(counts)
    # A stub narrower than the floor is not worth the room it steals.
    assert commit_graph_weeks_for(0) == 0
    assert commit_graph_weeks_for(-20) == 0
    smallest = min(w for w, n in enumerate(counts) if n)
    assert counts[smallest] >= COMMIT_GRAPH_MIN_WEEKS


def test_week_token_counters_sum_only_visible_elapsed_days():
    labels = commit_grid_week_labels(
        weeks=2, end_date=date(2026, 9, 9),
        token_counts={"2026-09-06": 400_000, "2026-09-09": 600_000,
                      "2026-09-10": 9_000_000, "2026-08-30": 100_000,
                      "2026-08-23": 99_000_000, "bad": 10**9},
    )
    assert [label.split() for label in labels] == [["37", "1.0M"], ["36", "100K"]]
    assert all(len(label) == COMMIT_GRID_CELL_WIDTH for label in labels)
    assert commit_grid_week_labels(
        weeks=1, end_date=date(2026, 9, 9), token_counts={}
    )[0].split() == ["37", "0K"]


def test_week_token_fills_use_visible_peak_without_subtracting_minimum():
    from src.overlay.commit_graph import commit_grid_week_token_fills
    fills = commit_grid_week_token_fills(
        {"2026-09-06": 400_000, "2026-09-09": 600_000,
         "2026-08-30": 100_000, "2026-09-10": 99_000_000,
         "2026-08-16": 99_000_000}, weeks=3, end_date=date(2026, 9, 9))
    assert [sum(row[col] for row in fills) / 7 for col in range(3)] == pytest.approx([1, .1, 0])
    assert [row[0] for row in fills] == [1] * 7
    assert fills[6][1] == pytest.approx(.7)
    assert all(row[1] == 0 for row in fills[:6])


def test_week_token_fills_rescale_when_the_peak_leaves_the_visible_window():
    from src.overlay.commit_graph import commit_grid_week_token_fills
    tokens = {"2026-09-06": 100_000, "2026-08-30": 1_000_000}
    assert commit_grid_week_token_fills(tokens, weeks=1, end_date=date(2026, 9, 9)) == [[1.0]] * 7
    assert commit_grid_week_token_fills({}, weeks=2, end_date=date(2026, 9, 9)) == [[0.0, 0.0]] * 7
    assert commit_grid_week_token_fills(tokens, weeks=0, end_date=date(2026, 9, 9)) == []


def test_week_token_fills_keep_tiny_positive_totals():
    from src.overlay.commit_graph import commit_grid_week_token_fills
    fills = commit_grid_week_token_fills(
        {"2026-09-06": 1, "2026-08-30": 10**12},
        weeks=2, end_date=date(2026, 9, 9))
    assert 0 < fills[6][0] < .001


def test_week_token_fill_starts_at_saturday_and_rises_upward():
    from src.overlay.commit_graph import commit_grid_week_token_fills
    fills = commit_grid_week_token_fills(
        {"2026-09-06": 1_000_000, "2026-08-30": 100_000},
        weeks=3, end_date=date(2026, 9, 9))
    assert [row[1] for row in fills[:6]] == [0] * 6
    assert fills[6][1] == pytest.approx(.7)
    assert [row[0] for row in fills] == [1] * 7
    assert [row[2] for row in fills] == [0] * 7
