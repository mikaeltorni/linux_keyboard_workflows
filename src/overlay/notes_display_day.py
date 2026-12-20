"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): day.

The facade notes_display.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import colorsys
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from html import escape
from typing import Callable, Sequence
from ..command_usage_store import format_relative_age
from ..debug_logger import get_logger
from .review_button import REVIEW_FOOTER
from .history_code import CODE_ROW_START, split_history_code_row
from .token_meter import METER_HEX as WEEK_TOKEN_FILL_HEX, TIME_METER_HEX as WEEK_TIME_FILL_HEX
from .commit_graph import (
    COMMIT_GRID_CELL_GUTTER,
    COMMIT_GRID_CELL_STRIDE,
    COMMIT_GRID_CELL_WIDTH,
    COMMIT_GRID_LINES,
    COMMIT_GRID_TOKEN_WIDTH,
    commit_grid_week_fills,
    commit_grid_week_token_fills,
    commit_grid_week_totals,
    COMMIT_GRID_STAR_DIGITS,
    COMMIT_GRID_STAR_LEFT_PAD,
    COMMIT_GRID_FUTURE_GLYPH,
    COMMIT_GRID_LABEL_HEX,
    COMMIT_GRID_LABEL_STRIDE,
    COMMIT_GRID_LABEL_WIDTH,
    commit_grid_cells,
    commit_grid_week_labels,
    commit_grid_weekday_labels,
)

import importlib as _importlib


def _facade():
    """Return the facade module overlay.notes_display (lazy import avoids a cycle).

    Parameters: none.
    Returns: the overlay.notes_display module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_display')

from .notes_display_ActivityRuntimeCell import ActivityRuntimeCell
from .notes_display_selected import ActivityCountMaps, _CATALOG_COLUMN_GUTTER, _PROGRESS_BAR_WIDTH


def _decode_activity_count_maps(raw_counts) -> ActivityCountMaps | None:
    """Convert all four activity fields from decoded graph data.

    Parameters: raw_counts - raw commit, gain, token and loss mappings.
    Returns: the converted mappings in that order, or None for malformed data.
    """
    print(f"raw_counts={raw_counts}")
    if not all(isinstance(raw, dict) for raw in raw_counts):
        print(None)
        return None
    try:
        commits, stars, tokens, losses = (
            {day: int(count) for day, count in raw.items()} for raw in raw_counts
        )
    except (TypeError, ValueError, OverflowError):
        print(None)
        return None
    result = commits, stars, tokens, losses
    print(result)
    return result

def _decode_commit_graph_payload(
    line: str,
) -> tuple[ActivityCountMaps, dict[str, ActivityRuntimeCell]] | None:
    """Parse legacy and current workspace activity payloads once.

    Parameters: line - one raw overlay payload line.
    Returns: commit, gain, token and loss mappings with runtime cells, or None.
    """
    print(f"line={line}")
    if not line.startswith(_facade().COMMIT_GRAPH_PAYLOAD_MARKER):
        print(None)
        return None
    try:
        data = _facade().json.loads(line[len(_facade().COMMIT_GRAPH_PAYLOAD_MARKER):])
    except ValueError:
        print(None)
        return None
    if not isinstance(data, dict):
        print(None)
        return None
    keys = ("d", "s", "t", "l")
    wrapped = any(key in data for key in (*keys, "r"))
    counts = _facade()._decode_activity_count_maps(
        tuple(data.get(key, {}) for key in keys) if wrapped else (data, {}, {}, {})
    )
    result = (counts, _facade()._runtime_graph_cells(data.get("r"))) if counts is not None else None
    print(result)
    return result

def _day_counts_from_commit_graph_payload(line: str) -> dict[str, int] | None:
    """Decode a :func:`commit_graph_payload` line, or ``None``.

    Args:
        line: A single overlay line, possibly a commit-graph payload.

    Returns:
        The per-day counts, or ``None`` when the line is not a payload or its
        JSON is malformed / not an object of integers (in which case the caller
        renders the line verbatim rather than crashing the repaint).
    """
    activity = _facade()._activity_counts_from_commit_graph_payload(line)
    return activity[0] if activity is not None else None

def _decode_commit_graph_row(line: str) -> tuple[int, ActivityCountMaps] | None:
    """Parse one project calendar payload.

    Parameters: line - raw overlay payload line.
    Returns: visible indent and the converted activity counts, or None.
    """
    print(f"line={line}")
    if not line.startswith(_facade().COMMIT_GRAPH_ROW_PAYLOAD_MARKER):
        print(None)
        return None
    try:
        data = _facade().json.loads(line[len(_facade().COMMIT_GRAPH_ROW_PAYLOAD_MARKER):])
        if not isinstance(data, dict):
            print(None)
            return None
        indent = max(int(data.get(_facade()._COMMIT_GRAPH_ROW_INDENT_KEY, 0)), 0)
    except (ValueError, TypeError, OverflowError):
        print(None)
        return None
    counts = _facade()._decode_activity_count_maps((
        data.get(_facade()._COMMIT_GRAPH_ROW_COUNTS_KEY), data.get("s", {}),
        data.get("t", {}), data.get("l", {}),
    ))
    result = (indent, counts) if counts is not None else None
    print(result)
    return result

def format_age_pad(spaces: int, extra_px: int) -> str:
    """Return a pixel-exact padding run for the age column.

    Args:
        spaces: Whole blank cells the padding occupies in plain text.
        extra_px: Residual pixels added to (or removed from, when negative)
            the last blank so the age token starts on the exact column.

    Returns:
        A marker-delimited padding run, or plain spaces when no pixel
        correction is needed.
    """
    spaces = max(int(spaces), 0)
    extra_px = int(extra_px)
    if spaces <= 0:
        return ""
    if extra_px == 0:
        return " " * spaces
    return f"{_facade().AGE_PAD_MARKER}{spaces},{extra_px}{_facade().AGE_PAD_END}"

def format_age_suffix(age_text: str) -> str:
    """Return the marker-delimited grey age run appended to a browse row.

    Args:
        age_text: Compact age token such as ``5m`` or ``3d``; empty text yields
            no suffix so callers can pass an unknown age unconditionally.

    Returns:
        ``AGE_SUFFIX_MARKER + age_text + AGE_SUFFIX_END``, or ``""``.
    """
    if not age_text:
        return ""
    return f"{_facade().AGE_SUFFIX_MARKER}{age_text}{_facade().AGE_SUFFIX_END}"

def format_history_timestamp_suffix(timestamp: str) -> str:
    """Carry a recorded local time to the history overlay's right column."""
    return (
        f"{_facade().HISTORY_TIMESTAMP_FG_MARKER}{timestamp}{_facade().HISTORY_TIMESTAMP_FG_END}"
        if timestamp else ""
    )

def deadline_background_hex(seconds_remaining: float | None) -> str | None:
    """Return a deadline-proximity background ``RRGGBB``, or ``None`` when far off.

    The color ramps from green a full day (or more) before the deadline through
    yellow/orange to red at the deadline, and stays red for any overdue note.

    Args:
        seconds_remaining: Seconds until the deadline (negative when overdue),
            or ``None`` for a note without a deadline.

    Returns:
        Six lowercase ``RRGGBB`` hex digits when the deadline is within
        :data:`DEADLINE_GRADIENT_WINDOW_SECONDS`, otherwise ``None`` (no wash).
    """
    if seconds_remaining is None:
        return None
    window = _facade().DEADLINE_GRADIENT_WINDOW_SECONDS
    if seconds_remaining >= window:
        return None
    # 1.0 at the far edge of the window, 0.0 at the deadline and once overdue.
    fraction = min(1.0, max(0.0, seconds_remaining) / window)
    hue = _facade()._DEADLINE_HUE_RED + fraction * (_facade()._DEADLINE_HUE_GREEN - _facade()._DEADLINE_HUE_RED)
    red, green, blue = _facade().colorsys.hsv_to_rgb(
        hue / 360.0, _facade()._DEADLINE_BG_SATURATION, _facade()._DEADLINE_BG_VALUE
    )
    return f"{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"

def format_review_map_text(text: str, *, reviewed: bool = False) -> str:
    """Give a review-map cell its own foreground, independent of the diff row.

    Args:
        text: Plain map text, already fitted to its column's visible width.
        reviewed: Whether the file was explicitly marked reviewed; lavender
            distinguishes it from neutral pending files and red/green edits.

    Empty cells remain empty so padding does not change the overlay layout.
    """
    if not text:
        return ""
    if reviewed:
        return f"{_facade().REVIEW_REVIEWED_FG_MARKER}{text}{_facade().REVIEW_REVIEWED_FG_END}"
    return f"{_facade().REVIEW_PENDING_FG_MARKER}{text}{_facade().REVIEW_PENDING_FG_END}"

def extract_image_manager_payload(text: str) -> tuple[list[str], str]:
    """Return thumbnail paths and visible body from an image-manager payload."""
    if not text.startswith(_facade().IMAGE_MANAGER_PAYLOAD_MARKER):
        return [], text
    metadata, separator, body = text.partition("\n")
    if not separator:
        return [], text
    try:
        values = _facade().json.loads(metadata[len(_facade().IMAGE_MANAGER_PAYLOAD_MARKER) :])
    except _facade().json.JSONDecodeError:
        return [], body
    return ([value for value in values if isinstance(value, str)], body)

def format_progress_bar(percent: int, *, width: int = _PROGRESS_BAR_WIDTH) -> str:
    """Return a block-character completion gauge for a 0-100 percentage.

    Args:
        percent: Completion percentage, clamped to ``0..100``.
        width: Gauge width in cells (defaults to :data:`_PROGRESS_BAR_WIDTH`).

    Returns:
        A string of ``width`` block characters filled to ``percent`` of the
        way with :data:`_PROGRESS_FULL` and the remainder with
        :data:`_PROGRESS_PARTIAL`.
    """
    value = max(0, min(int(percent), 100))
    filled = round(value / 100 * width)
    filled = max(0, min(filled, width))
    return _facade()._PROGRESS_FULL * filled + _facade()._PROGRESS_PARTIAL * (width - filled)

def format_completion_text(
    percent: int, done: int, total: int, *, width: int = _PROGRESS_BAR_WIDTH
) -> str:
    """Return the gauge + ``NN%`` + ``done/total`` portion of a completion row.

    The project name and colored square are prepended by the caller; this
    helper only formats the right-hand ``bar NN% done/total`` run so it can be
    reused by both the footer packer and the project submenu.

    Args:
        percent: Completion percentage (0-100).
        done: Number of done tasks.
        total: Total number of tasks (done + todo).
        width: Gauge width in cells.

    Returns:
        A compact run like ``█░░░░░░░░░░ 33% 1/3``.
    """
    bar = _facade().format_progress_bar(percent, width=width)
    return f"{bar} {percent}% {done}/{total}"

def format_unpushed_suffix(count: int | None) -> str:
    """Return a trailing `` (N)`` marker for local unpushed commits, in red.

    Used at the end of each project completion-footer segment. Only a positive
    count produces brackets; zero, negative, and ``None`` (unavailable path,
    non-git checkout, detached HEAD, or missing upstream) omit the marker so
    the footer matches the historical shape when nothing is ahead. The ``(N)``
    run is wrapped in :data:`RED_FG_MARKER` / :data:`RED_FG_END` so the count
    always renders red, independent of the project's square color (so it stands
    out even when the project color itself is already red).

    Args:
        count: Number of local commits not yet on the tracked remote, or
            ``None`` when the count could not be determined.

    Returns:
        `` {RED_FG_MARKER}(N){RED_FG_END}`` when ``count > 0``, otherwise an
        empty string. The leading space stays outside the red run so the gap
        before the brackets is preserved in the marker-free plain text.
    """
    if count is None:
        return ""
    try:
        value = int(count)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    return f" {_facade().RED_FG_MARKER}({value}){_facade().RED_FG_END}"

def format_commit_age_suffix(age_seconds: float | None) -> str:
    """Return a trailing `` ◷Nh`` marker for the age of the last commit.

    Shown on projects-menu rows and in each project's completion-footer segment
    so a repo-tagged project carries "how long since anyone committed here" at a
    glance. The age text reuses :func:`format_relative_age` — the same compact
    ``45s`` / ``3m`` / ``2h`` / ``5d`` vocabulary the command palette already
    uses for recency — instead of inventing a second age vocabulary. The run is
    wrapped in :data:`COMMIT_AGE_FG_MARKER` / :data:`COMMIT_AGE_FG_END` so it
    stays muted next to the red unpushed count, independent of the project's
    square color.

    Args:
        age_seconds: Seconds since the newest commit on the project's checkout,
            or ``None`` when the project has no repo tag, the path is not a
            readable checkout, or the repository has no commits yet.

    Returns:
        `` {COMMIT_AGE_FG_MARKER}◷{age}{COMMIT_AGE_FG_END}`` for a usable age,
        otherwise an empty string so untagged projects keep their historical
        row shape. The leading space stays outside the colored run.
    """
    if age_seconds is None:
        return ""
    try:
        seconds = float(age_seconds)
    except (TypeError, ValueError):
        return ""
    if seconds < 0:
        # Clock skew between machines sharing a repo; treat as "just now".
        seconds = 0.0
    age_text = _facade().format_relative_age(seconds)
    if not age_text:
        return ""
    return f" {_facade().COMMIT_AGE_FG_MARKER}{_facade().COMMIT_AGE_GLYPH}{age_text}{_facade().COMMIT_AGE_FG_END}"

def expand_commit_graph_row_lines(
    day_counts: dict[str, int],
    *,
    star_counts: dict[str, int] | None = None,
    token_counts: dict[str, int] | None = None,
    loss_counts: dict[str, int] | None = None,
    indent: int,
    wrap_char_count: int,
    end_date: date | None = None,
) -> list[str]:
    """Return an indented, free-standing activity grid, or no lines at all.

    Unlike :func:`_compose_completion_footer_with_graph`, which folds the grid
    into the empty gutter *beside* an existing block, this draws the grid on its
    own :data:`~src.overlay.commit_graph.COMMIT_GRID_LINES` rows underneath the
    row that owns it -- the projects submenu has no wide gutter to borrow,
    because its rows already run the width of the longest project name plus all
    its git decorations.

    Both variants build their cells through the same :func:`_commit_graph_lines`
    helper, so a per-project grid and the footer's aggregate grid are guaranteed
    to use one colour scale implementation and one wire encoding.

    The fit test lives here for the same reason it lives in the footer composer:
    the app process cannot measure the font, so only the helper knows the real
    ``wrap_char_count``. When the indent plus a full-history grid would not fit,
    :func:`commit_graph_weeks_for` reduces the grid to the newest weeks that
    fit without wrapping or splitting cells. The graph is omitted only when
    the remaining width cannot hold :data:`COMMIT_GRAPH_MIN_WEEKS` weeks and
    the weekday labels.

    Args:
        day_counts: ``{"YYYY-MM-DD": commit_count}`` for one repository.
        star_counts: Positive net stars per day for this repository.
        indent: Left padding in monospace cells, so the grid lines up under the
            owning row's text column.
        wrap_char_count: The overlay's real character budget.
        end_date: Last day the graph covers; defaults to today.

    Returns:
        :data:`~src.overlay.commit_graph.COMMIT_GRID_LINES` wire lines (the
        week-number header and the labelled weekday rows), or ``[]`` when there
        is nothing to draw or no room to draw it.

    Parameters: day_counts - project commits by date; star_counts - gains by date; token_counts - tokens by date; loss_counts - star removals; indent - left padding; wrap_char_count - available width; end_date - final date.
    Returns: indented graph lines, or an empty list.
    """
    print(f"day_counts={day_counts} star_counts={star_counts} token_counts={token_counts} loss_counts={loss_counts} indent={indent} wrap_char_count={wrap_char_count} end_date={end_date}")
    if not (day_counts or star_counts or token_counts or loss_counts):
        print([])
        return []
    pad = max(int(indent), 0)
    weeks = _facade().commit_graph_weeks_for(
        max(int(wrap_char_count), 0) - pad,
        loss_width=_facade()._STAR_LOSS_LANE_WIDTH if loss_counts else 0,
    )
    if not weeks:
        print([])
        return []
    grid = _facade()._commit_graph_lines(
        day_counts or {},
        star_counts=star_counts,
        loss_counts=loss_counts,
        token_counts=token_counts,
        end_date=_facade().date.today() if end_date is None else end_date,
        weeks=weeks,
    )
    if not grid:
        print([])
        return []
    result = [f"{' ' * pad}{row}" for row in grid]
    print(result)
    return result

def display_width_cut(text: str, limit: int) -> int:
    """Return the character count of the longest prefix of ``text`` fitting ``limit`` cells.

    Uses the same per-glyph widths as :func:`text_display_width`, so a prefix
    accepted here never renders wider than ``limit`` monospace cells.

    Args:
        text: Visible text with all overlay markers already stripped.
        limit: Maximum monospace cells the returned prefix may occupy.

    Returns:
        Number of leading characters whose display width is at most ``limit``.
    """
    width = 0
    previous = 0
    count = 0
    for char in text:
        if char == _facade()._EMOJI_PRESENTATION_SELECTOR:
            # Promote the preceding narrow glyph to its emoji presentation.
            added = 1 if previous == 1 else 0
        elif _facade().unicodedata.category(char) in {"Mn", "Me", "Cf"}:
            previous = 0
            added = 0
        else:
            code = ord(char)
            if (
                _facade().unicodedata.east_asian_width(char) in {"W", "F"}
                or _facade()._EMOJI_WIDE_RANGE[0] <= code <= _facade()._EMOJI_WIDE_RANGE[1]
            ):
                previous = 2
            else:
                previous = 1
            added = previous
        if width + added > limit:
            break
        width += added
        count += 1
    return count

def fit_column_count(
    cells: Sequence[str],
    width: int,
    gutter: int = _CATALOG_COLUMN_GUTTER,
) -> int:
    """Return how many catalog columns fit inside ``width`` cells.

    The overlay auto-sizes to its widest line, so a catalog packed into a fixed
    column count leaves the rest of that width empty while the (much longer)
    hint line already spans it. Callers therefore pass the width of a line that
    is known to span the overlay and let the grid grow to match it.

    Sizing packs for real rather than assuming every column is as wide as the
    widest cell: catalogs are ragged (one long project name next to a dozen
    short ones), so the widest-cell estimate reserved that long name's width in
    *every* column, dropped whole columns that would have fit, and left an
    obvious gap in the middle of each row. The largest count whose actually
    packed row still fits the budget wins, and :func:`pack_display_columns`
    then produces exactly that layout.

    Args:
        cells: Rendered row cells, markers included.
        width: Display-cell budget one packed row may occupy.
        gutter: Blank cells inserted between two rendered columns.

    Returns:
        The column count, at least 1 even when a single cell is wider than the
        budget (one cell per row is the narrowest a grid can get).
    """
    items = list(cells)
    if not items or max(_facade().row_display_width(cell) for cell in items) <= 0:
        return 1
    budget = int(width)
    for column_count in range(len(items), 1, -1):
        if _facade()._packed_row_width(items, column_count, gutter) <= budget:
            return column_count
    return 1

