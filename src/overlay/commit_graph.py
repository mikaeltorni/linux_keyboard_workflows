"""Colour scale for the GitHub-style commit-activity graph.

The overlay draws commit activity as a grid of day cells (seven rows of
weekdays, Sunday first, one column per week). Each cell needs a fill that
answers "how busy was this day?" at a glance, without a legend and without
hover text — the overlay is a passive popup, so a cell can never be clicked
or pointed at. For the same reason a day with commits also *spells its count
out* inside its cell: the exact number has nowhere else to appear.

GitHub answers that with five discrete greens, darkest for the busiest day.
That reads badly here: the notes overlay paints onto a dark, semi-transparent
popup, so a *dark* "best day" sinks into the background exactly when it should
stand out. This module inverts the idea — one light-blue hue, with **opacity**
carrying the intensity. The busiest day in the visible window ("the best day")
is fully opaque light blue and therefore the brightest thing in the graph;
quieter days fade toward the popup background; a day with no commits is a
barely-there ghost of the same hue rather than a different colour entirely.

Using a single hue with an alpha ramp (instead of five hand-picked colours)
keeps the gradient perceptually even, guarantees the scale stays monotonic, and
composites correctly over whatever sits behind the popup.

The scale is *relative*: intensity is always measured against the busiest day
in the window being drawn, so a quiet week still shows contrast instead of
flatlining at the dimmest step. Callers therefore pass both the day's count and
the window maximum.

Components:
    - COMMIT_GRAPH_BASE_HEX: The single light-blue hue every cell is tinted in.
    - COMMIT_GRAPH_LEVELS: Number of non-empty buckets for discrete consumers.
    - commit_cell_level: Bucket one day's count for discrete consumers.
    - commit_cell_style: Pango ``(hex, background_alpha)`` for one day cell.
    - commit_cell_label: The count text drawn inside one day cell.
    - CommitGridCell: One drawn cell (glyph plus its resolved colour).
    - commit_grid_cells: The 7 x N weekday/week grid as styled cells.
    - commit_grid_weekday_labels: The ``Sun``..``Sat`` captions for the rows.
    - commit_grid_week_labels: The ISO week number over each column.
    - render_commit_grid: The same grid as seven plain-text lines.

This module is pure presentation arithmetic with no I/O and no dependencies on
the rest of the app, so it carries no logging of its own; the callers that
render grids log at their own boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# The one hue the whole graph is drawn in. A light blue reads as "activity"
# against the overlay's dark popup and, unlike GitHub's dark green, gets
# *brighter* as it gets busier so the peak day is the most visible cell.
COMMIT_GRAPH_BASE_HEX = "7fd4ff"

# Coarse buckets retained for callers that need a discrete level. The rendered
# graph uses continuous opacity for days with commits.
COMMIT_GRAPH_LEVELS = 4

# Pango's background_alpha is a 16-bit opacity (0 = fully transparent,
# 65535 = fully opaque).
_ALPHA_MAX = 65535

# Opacity for a day with no commits at all. Deliberately non-zero: an empty day
# still needs to show *where* it is so the grid keeps its shape and gaps stay
# countable, but it must not compete with real activity.
_EMPTY_ALPHA = 4600

# Give any day with commits a visible starting tint. From this base, opacity
# increases linearly with the day's share of the busiest day's commits.
_ACTIVE_ALPHA_BASE = 12000


def commit_cell_level(count: int, max_count: int) -> int:
    """Return the coarse intensity bucket for one day, ``0`` (empty) to four.

    The bucketing is relative to ``max_count`` — the busiest day currently on
    screen — so the scale re-normalises as the window pans instead of being
    pinned to an absolute commits-per-day number that would look flat during a
    quiet stretch and saturated during a busy one.

    Any day with at least one commit lands on level 1 or higher. The graph's
    actual fill uses continuous opacity from :func:`commit_cell_style`; this
    helper remains available to consumers that need coarse buckets.

    Args:
        count: Commits recorded on this day. Negative values are treated as
            zero so a bad caller cannot produce a negative level.
        max_count: Commits on the busiest day in the visible window. Zero or
            negative (a window with no commits at all) makes every day empty.

    Returns:
        An integer in ``0..COMMIT_GRAPH_LEVELS``; ``0`` means "no commits".
    """
    commits = max(int(count), 0)
    if commits <= 0:
        return 0
    peak = max(int(max_count), 0)
    if peak <= 0:
        # No busiest day to scale against, yet this day has commits; treat it
        # as the peak rather than silently dropping it to an empty cell.
        return COMMIT_GRAPH_LEVELS
    # Ceiling division spreads 1..peak evenly across the levels and puts the
    # peak itself exactly on the top step.
    level = -(-commits * COMMIT_GRAPH_LEVELS // peak)
    return max(1, min(level, COMMIT_GRAPH_LEVELS))


def commit_cell_style(count: int, max_count: int) -> tuple[str, int]:
    """Return the Pango fill for one day cell as ``(hex, background_alpha)``.

    Every cell shares :data:`COMMIT_GRAPH_BASE_HEX`; only the opacity changes,
    which is what produces the gradient. A day with commits starts above the
    faint empty-cell fill, then its opacity rises linearly with its share of
    the window peak. The returned alpha is ready to drop into a
    ``<span background="#RRGGBB" background_alpha="N">`` attribute.

    Args:
        count: Commits recorded on this day.
        max_count: Commits on the busiest day in the visible window.

    Returns:
        A ``(hex_without_hash, alpha)`` pair. ``alpha`` is
        :data:`_EMPTY_ALPHA` for a day with no commits. Active days rise
        linearly from their visible base to fully opaque (65535) at the peak.
    """
    commits = max(int(count), 0)
    if commits <= 0:
        return COMMIT_GRAPH_BASE_HEX, _EMPTY_ALPHA
    peak = max(int(max_count), commits)
    alpha_range = _ALPHA_MAX - _ACTIVE_ALPHA_BASE
    alpha = _ACTIVE_ALPHA_BASE + (commits * alpha_range + peak // 2) // peak
    return COMMIT_GRAPH_BASE_HEX, alpha


# The glyph an idle cell is drawn with in the *plain-text* view
# (:func:`render_commit_grid`), which has no colour to paint a square with. A
# full block fills its entire character cell, so a day with no commits still
# reads as a solid square that keeps the grid's shape countable. The painted
# overlay does not use it: there every cell is a filled background rectangle
# and the cell text is the count alone (see :func:`commit_cell_label`).
COMMIT_GRID_GLYPH = "\u2588"

# Ink the day's count is written in. The cell itself is painted in the day's
# own (light blue) intensity, so the number on top of it needs a dark ink to
# stay readable -- white digits would disappear into the brightest cells, which
# are exactly the days whose counts matter most.
COMMIT_GRID_LABEL_HEX = "0a1626"


# Drawn for a date that has not happened yet (the tail of the newest week
# column). A blank keeps every line the same character width -- so the grid
# stays a rectangle the caller can pad and place -- while showing nothing where
# there is nothing to show, exactly like GitHub's future cells.
COMMIT_GRID_FUTURE_GLYPH = " "

# Rows in the grid: one per weekday, Sunday (top) through Saturday (bottom).
COMMIT_GRID_ROWS = 7

# Character columns of a cell that can carry digits. Three rather than one or
# two: the footer graph sums every project's commits, so three-digit days are
# ordinary there, and a narrower field spent most of the grid on the overflow
# marker instead of the count the user asked to see.
COMMIT_GRID_CELL_DIGITS = 3

# The star icon precedes two digits of daily net stars, leaving explicit room
# for at least a dozen gains without collapsing them into an overflow marker.
COMMIT_GRID_STAR_DIGITS = 2

# Keep the yellow star away from the left edge of its painted day cell.
COMMIT_GRID_STAR_LEFT_PAD = 1

# Blank columns kept *inside* the painted square, to the right of the digits.
# The gutter that follows the square is unpainted, so without this pad a
# three-digit count runs flush into the edge of its own fill and reads as if it
# were touching the next day. Every label reserves it, so the squares all stay
# one size and a one- or two-digit count is centred in the same digit field a
# three-digit one fills.
COMMIT_GRID_CELL_PAD = 1

COMMIT_GRID_TOKEN_WIDTH = 5

# Character columns the painted square of one day occupies. Every cell label is
# padded to exactly this width so the grid stays a rectangle and callers can
# budget its size as ``weeks * COMMIT_GRID_CELL_STRIDE``.
COMMIT_GRID_CELL_WIDTH = (
    COMMIT_GRID_STAR_LEFT_PAD
    + 1
    + COMMIT_GRID_STAR_DIGITS
    + COMMIT_GRID_CELL_DIGITS
    + COMMIT_GRID_CELL_PAD
    + COMMIT_GRID_TOKEN_WIDTH
)

# Unpainted columns after each day's square. Without a gutter the painted cells
# butt against each other and the counts run together into one wall of digits
# ("6131419+"), which is unreadable as a grid: the blank column is what makes
# each day read as its own square with its own number.
COMMIT_GRID_CELL_GUTTER = 1

# Character columns one day advances the row: its square plus its gutter.
COMMIT_GRID_CELL_STRIDE = COMMIT_GRID_CELL_WIDTH + COMMIT_GRID_CELL_GUTTER

# Written instead of the count when the day is busier than the cell width can
# spell out (for example 12 commits in a one-column cell): the exact number is
# lost, but "more than the cell can show" is still the honest reading, and the
# opacity ramp keeps carrying the magnitude.
COMMIT_GRID_OVERFLOW_GLYPH = "+"

# Captions for the grid's rows, top (Sunday) to bottom (Saturday), in the same
# order :func:`commit_grid_cells` returns them. A bare square block leaves the
# reader counting rows to tell whether a streak lands on weekdays or weekends;
# the caption column answers that at a glance. Three letters wide, matching
# :data:`COMMIT_GRID_CELL_WIDTH`, so the axis column and the day cells share
# one column rhythm.
COMMIT_GRID_WEEKDAY_LABELS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")

# Character columns the weekday caption occupies at the start of every line.
COMMIT_GRID_LABEL_WIDTH = max(len(label) for label in COMMIT_GRID_WEEKDAY_LABELS)

# Columns the caption column plus its gutter adds to the left of the cells.
COMMIT_GRID_LABEL_STRIDE = COMMIT_GRID_LABEL_WIDTH + COMMIT_GRID_CELL_GUTTER

# Lines a fully labelled graph occupies: the week-number header above one line
# per weekday. Callers budget vertical space with this, not with
# :data:`COMMIT_GRID_ROWS`, which counts the day rows alone.
COMMIT_GRID_LINES = COMMIT_GRID_ROWS + 1


def commit_grid_weekday_labels() -> list[str]:
    """Return the row captions, each padded to the caption column's width.

    Returns:
        :data:`COMMIT_GRID_ROWS` strings of :data:`COMMIT_GRID_LABEL_WIDTH`
        characters, Sunday first, aligned with the grid's rows.
    """
    return [
        label.ljust(COMMIT_GRID_LABEL_WIDTH)
        for label in COMMIT_GRID_WEEKDAY_LABELS
    ]


def commit_grid_week_labels(
    *, weeks: int, end_date: date, token_counts: dict[str, int] | None = None
) -> list[str]:
    """Return the ISO week number over each column, newest week first.

    The columns are otherwise anonymous: the grid says *how busy* a week was
    but not *which* week, so a number over each column ties the shape back to
    the calendar. The number is the ISO week of the Monday inside that
    Sunday-first column, which is the week number the user's calendar shows for
    those weekdays.

    Parameters: weeks - visible column count; end_date - last included date;
        token_counts - optional daily token counts.
    Returns: one padded label per week, or an empty list when weeks is not positive.
    """
    print(f"weeks={weeks} end_date={end_date} token_counts={token_counts}")
    if weeks <= 0:
        print([])
        return []
    grid = _grid_days(weeks, end_date)
    totals = commit_grid_week_totals(token_counts, weeks=weeks, end_date=end_date) if token_counts is not None else None
    labels: list[str] = []
    for column, sunday in enumerate(grid[0]):
        # The ISO week of a Sunday belongs to the week that is ending, while
        # this column's other six days belong to the week that starts the next
        # day -- so the Monday, not the Sunday, names the column.
        week_number = (sunday + timedelta(days=1)).isocalendar()[1]
        label = center_in_cell(str(week_number))
        if totals is not None:
            total = totals[column]
            label = label[:-COMMIT_GRID_TOKEN_WIDTH] + (
                format_daily_tokens(total) if total else "   0K"
            )
        labels.append(label)
    print(labels)
    return labels


def commit_grid_week_token_fills(
    token_counts: dict[str, int], *, weeks: int, end_date: date
) -> list[list[float]]:
    """Return bottom-up row fill fractions, scaled by the best visible week.

    Zero is an absolute baseline: the weakest positive week retains its share
    rather than disappearing through min/max normalization. Future days never
    contribute tokens, but the meter always spans all seven weekday rows.

    Parameters: token_counts - tokens by date; weeks - visible column count;
        end_date - last date that contributes to the totals.
    Returns: weekday rows of fractions from zero to one, newest column first.
    """
    print(f"token_counts={token_counts} weeks={weeks} end_date={end_date}")
    totals = commit_grid_week_totals(token_counts, weeks=weeks, end_date=end_date)
    result = commit_grid_week_fills(totals)
    print(result)
    return result


def commit_grid_week_totals(day_counts: dict[str, int], *, weeks: int, end_date: date) -> list[int]:
    """Sum each visible Sunday-first column through the last included date.

    Parameters: day_counts - quantities by ISO date; weeks - visible columns;
        end_date - last included date.
    Returns: nonnegative column totals, newest first.
    """
    print(f"day_counts={day_counts} weeks={weeks} end_date={end_date}")
    grid = _grid_days(weeks, end_date)
    result = [
        sum(max(int(day_counts.get(row[column].isoformat(), 0)), 0)
            for row in grid if row[column] <= end_date)
        for column in range(weeks)
    ]
    print(result)
    return result


def commit_grid_week_fills(totals: list[int]) -> list[list[float]]:
    """Scale a metric against its peak visible week and split it into rows.

    Parameters: totals - nonnegative week totals, newest first.
    Returns: rows of fractions from zero to one, or no rows without columns.
    """
    print(f"totals={totals}")
    if not totals:
        print([])
        return []
    peak = max(totals, default=0)
    result = [
        [max(0.0, min(1.0, total / peak * COMMIT_GRID_ROWS - (COMMIT_GRID_ROWS - 1 - row)))
         if peak else 0.0 for total in totals]
        for row in range(COMMIT_GRID_ROWS)
    ]
    print(result)
    return result


def center_in_cell(text: str) -> str:
    """Return ``text`` placed in one cell of the grid, padded to its width.

    Every cell reserves :data:`COMMIT_GRID_CELL_PAD` blank columns on its right
    inside the painted square, so a full three-digit count keeps a space
    between its last digit and the edge of its own fill. Shorter text is
    centred in the digit field those three digits would occupy, which puts a
    one- or two-digit count on the same axis as a three-digit one and keeps
    every square the same size. Counts and week-number captions share this so
    the header sits over the column it names.

    Args:
        text: Cell content, at most :data:`COMMIT_GRID_CELL_DIGITS` characters
            (longer text is returned padded but not truncated, which only
            widens that one cell -- callers shorten it themselves).

    Returns:
        Exactly :data:`COMMIT_GRID_CELL_WIDTH` characters for text that fits.
    """
    # Odd padding goes on the left: a short count then leans towards the pad
    # and gutter that follow it rather than towards the next day's square.
    star_field_width = COMMIT_GRID_STAR_LEFT_PAD + 1 + COMMIT_GRID_STAR_DIGITS
    return " " * star_field_width + _center_commit_count(text) + " " * COMMIT_GRID_TOKEN_WIDTH


def _center_commit_count(text: str) -> str:
    """Center the regular commit amount inside its portion of a cell."""
    pad = max(COMMIT_GRID_CELL_DIGITS - len(text), 0)
    centred = " " * (pad - pad // 2) + text + " " * (pad // 2)
    return centred + " " * COMMIT_GRID_CELL_PAD


def format_daily_tokens(count: int) -> str:
    """Return a fixed-width compact token total, such as ``6.7M``."""
    amount = max(int(count), 0)
    if not amount:
        return " " * COMMIT_GRID_TOKEN_WIDTH
    scaled = float(amount)
    suffixes = ("", "K", "M", "B", "T", "P")
    index = 0
    while scaled >= 999.5 and index < len(suffixes) - 1:
        scaled /= 1000
        index += 1
    if index == len(suffixes) - 1 and scaled >= 999.5:
        return ">999P"
    value = f"{scaled:.1f}" if index and scaled < 9.95 else f"{scaled:.0f}"
    return f" {value}{suffixes[index]}".rjust(COMMIT_GRID_TOKEN_WIDTH)


def commit_cell_label(
    count: int, *, stars: int = 0, tokens: int = 0, future: bool = False
) -> str:
    """Return the text drawn inside one day cell, padded to the cell width.

    A colour ramp alone answers "was this day busy?" but not "how many?" -- so
    a day with commits spells its count out *inside* its cell. The square the
    number sits in is the cell's painted background, not a glyph, so the label
    carries the digits only and pads with blanks: a block glyph beside the
    digits would draw the count next to the day rather than in it. Idle days
    are therefore blank (the painted square alone) instead of a ``0``: zeros
    would fill the grid with noise and hide the days that carry activity.

    Args:
        count: Commits recorded on the day (negative values count as zero).
        stars: Positive net stars received on the day.
        tokens: Reported CLI tokens used on the day.
        future: Whether the day is after the window's end date.

    Returns:
        Exactly :data:`COMMIT_GRID_CELL_WIDTH` characters: blanks for a future
        or idle day, else the count laid out by :func:`center_in_cell`, or the
        largest count that fits marked with
        :data:`COMMIT_GRID_OVERFLOW_GLYPH`.
    """
    if future:
        return COMMIT_GRID_FUTURE_GLYPH * COMMIT_GRID_CELL_WIDTH
    star_count = max(int(stars), 0)
    if count <= 0 and star_count <= 0 and tokens <= 0:
        return " " * COMMIT_GRID_CELL_WIDTH
    text = str(int(count))
    if count <= 0:
        text = ""
    elif len(text) > COMMIT_GRID_CELL_DIGITS:
        # "99+" in a three-digit field: the largest count that still fits,
        # marked as a floor, rather than truncated digits that would read as a
        # smaller number than the day really had.
        text = "9" * (COMMIT_GRID_CELL_DIGITS - 1) + COMMIT_GRID_OVERFLOW_GLYPH
    star_text = ""
    if star_count:
        star_text = (
            str(star_count)
            if len(str(star_count)) <= COMMIT_GRID_STAR_DIGITS
            else COMMIT_GRID_OVERFLOW_GLYPH
        )
    star_field = (
        " " * COMMIT_GRID_STAR_LEFT_PAD
        + "★"
        + star_text.ljust(COMMIT_GRID_STAR_DIGITS)
        if star_text
        else " " * (COMMIT_GRID_STAR_LEFT_PAD + 1 + COMMIT_GRID_STAR_DIGITS)
    )
    return star_field + _center_commit_count(text) + format_daily_tokens(tokens)


def _sunday_index(value: date) -> int:
    """Return ``value``'s row index in a Sunday-first week.

    ``date.weekday()`` is Monday-based (Monday 0 … Sunday 6), but the graph
    starts its weeks on Sunday, so the index is rotated by one.

    Args:
        value: The date to place.

    Returns:
        ``0`` for Sunday through ``6`` for Saturday.
    """
    return (value.weekday() + 1) % COMMIT_GRID_ROWS


@dataclass(frozen=True)
class CommitGridCell:
    """One day cell of the activity grid, ready to be drawn.

    Args:
        day: ISO ``YYYY-MM-DD`` date this cell stands for.
        count: Commits recorded on that day (``0`` when idle or in the future).
        glyph: The text to draw inside the cell, exactly
            :data:`COMMIT_GRID_CELL_WIDTH` characters wide -- the day's count,
            or blanks when the day is idle or still in the future (see
            :func:`commit_cell_label`).
        hex_color: Fill colour without a leading ``#``; the cell is painted
            with it as a background rectangle, so the count reads on top of
            the day's own colour.
        alpha: Pango 16-bit opacity for that fill. ``0`` for a future day,
            which is not painted at all.
    """

    day: str
    count: int
    stars: int
    glyph: str
    hex_color: str
    alpha: int


def _grid_days(weeks: int, end_date: date) -> list[list[date]]:
    """Return the grid's dates as ``COMMIT_GRID_ROWS`` rows of ``weeks`` dates.

    Columns run **newest to oldest**: the leftmost column is the (Sunday-based)
    week containing ``end_date``, normally the current week, and each column
    further right steps one week further into the past. GitHub puts "now" on
    the right, but the overlay's rows all start at the left edge and the graph
    can be truncated on the right when the window is narrow -- so the week that
    matters most sits where the eye lands first and is the last thing to be cut
    off. With Sunday on the top row, the top-left cell is therefore the newest
    week's first day.

    Weeks begin on Sunday, so a date's row is its :func:`_sunday_index` and the
    leftmost column's first day is the Sunday on or before ``end_date``.

    Args:
        weeks: Number of week columns.
        end_date: Last day the graph covers; its week is the leftmost column.

    Returns:
        Row-major dates, row 0 Sunday through row 6 Saturday, newest week
        first.
    """
    newest_sunday = end_date - timedelta(days=_sunday_index(end_date))
    return [
        [
            newest_sunday - timedelta(weeks=column) + timedelta(days=row)
            for column in range(weeks)
        ]
        for row in range(COMMIT_GRID_ROWS)
    ]


def commit_grid_cells(
    day_counts: dict[str, int],
    *,
    star_counts: dict[str, int] | None = None,
    token_counts: dict[str, int] | None = None,
    weeks: int,
    end_date: date,
) -> list[list[CommitGridCell]]:
    """Return the activity grid as ``COMMIT_GRID_ROWS`` rows of styled cells.

    This is the primary renderer: it resolves both *what* each cell is (its
    date and count) and *how* it looks (glyph, colour, opacity), because a
    caller that can paint per-cell colour -- the overlay's Pango markup pass --
    needs the two together, and re-deriving the dates in a second pass would
    risk the two views drifting apart.

    Fill intensity is relative to the busiest commit day *inside this grid*
    (see :func:`commit_cell_style`), with opacity interpolated continuously.
    Star and token totals are labels only and do not affect cell color.

    Args:
        day_counts: ``{"YYYY-MM-DD": commit_count}``; days outside the grid are
            ignored and days missing from the mapping count as zero.
        star_counts: ``{"YYYY-MM-DD": positive_net_stars}``; labels only, not
            part of the color scale.
        token_counts: Reported tokens by local-calendar day; labels only, not
            part of the color scale.
        weeks: Number of week columns to draw.
        end_date: Last day the graph covers (its week is the leftmost column).

    Returns:
        Row-major cells, Sunday through Saturday, newest week first. Empty when
        ``weeks`` is not positive.
    """
    if weeks <= 0:
        return []
    grid = _grid_days(weeks, end_date)
    counts = [
        [max(int(day_counts.get(day.isoformat(), 0)), 0) for day in row]
        for row in grid
    ]
    stars = [
        [
            max(int((star_counts or {}).get(day.isoformat(), 0)), 0)
            for day in row
        ]
        for row in grid
    ]
    tokens = [
        [max(int((token_counts or {}).get(day.isoformat(), 0)), 0) for day in row]
        for row in grid
    ]
    peak = max((count for row in counts for count in row), default=0)
    rows: list[list[CommitGridCell]] = []
    for row_days, row_counts, row_stars, row_tokens in zip(grid, counts, stars, tokens):
        cells: list[CommitGridCell] = []
        for day, count, star_count, token_count in zip(row_days, row_counts, row_stars, row_tokens):
            future = day > end_date
            # A future day has no activity to report, so it is drawn blank and
            # kept out of the colour scale rather than shown as an idle day.
            # Zero opacity means "paint nothing here": an idle day still gets a
            # faint square, a day that has not happened yet gets none.
            hex_color, alpha = commit_cell_style(0 if future else count, peak)
            if future:
                alpha = 0
            cells.append(
                CommitGridCell(
                    day=day.isoformat(),
                    count=0 if future else count,
                    stars=0 if future else star_count,
                    glyph=commit_cell_label(
                        count, stars=star_count, tokens=token_count, future=future
                    ),
                    hex_color=hex_color,
                    alpha=alpha,
                )
            )
        rows.append(cells)
    return rows


def render_commit_grid(
    day_counts: dict[str, int],
    *,
    star_counts: dict[str, int] | None = None,
    token_counts: dict[str, int] | None = None,
    weeks: int,
    end_date: date,
) -> list[str]:
    """Return the activity grid as ``COMMIT_GRID_ROWS`` plain-text lines.

    The colourless view of :func:`commit_grid_cells`: exactly seven lines
    (Sunday first), each one padded square per day wide, with a blank gutter
    between squares (``weeks`` strides less the trailing gutter).
    It exists for callers that only need the grid's shape and size -- width
    budgeting, plain-text measurement, and tests -- while the overlay uses
    :func:`commit_grid_cells` to paint each cell in its own colour.

    Because this view has no colour, a painted-but-blank cell (an idle day,
    whose square is a background rectangle in the overlay) is spelled out with
    :data:`COMMIT_GRID_GLYPH` here so the grid's shape stays visible; a future
    day (opacity ``0``, painted with nothing) stays blank.

    Args:
        day_counts: ``{"YYYY-MM-DD": commit_count}``.
        star_counts: Optional positive daily net star gains.
        token_counts: Optional positive daily CLI token totals.
        weeks: Number of week columns to draw.
        end_date: Last day the graph covers (its week is the leftmost column).

    Returns:
        Seven equal-length lines, or an empty list when ``weeks`` is not
        positive.
    """
    return [
        (" " * COMMIT_GRID_CELL_GUTTER).join(
            COMMIT_GRID_GLYPH * len(cell.glyph)
            if cell.alpha > 0 and not cell.glyph.strip()
            else cell.glyph
            for cell in row
        )
        for row in commit_grid_cells(
            day_counts, star_counts=star_counts, token_counts=token_counts,
            weeks=weeks, end_date=end_date
        )
    ]
