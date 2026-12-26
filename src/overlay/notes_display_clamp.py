"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): clamp.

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
from .. import native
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
    COMMIT_GRID_STAR_DIGITS,
    COMMIT_GRID_STAR_LEFT_PAD,
    COMMIT_GRID_LABEL_HEX,
    COMMIT_GRID_LABEL_STRIDE,
)

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_display")

from .notes_display_ActivityRuntimeCell import ActivityRuntimeCell
from .notes_display_selected import COMMIT_GRAPH_WEEKS


def commit_graph_payload(
    day_counts: dict[str, int], *, star_counts: dict[str, int] | None = None,
    token_counts: dict[str, int] | None = None, runtime_cells: dict | None = None,
    loss_counts: dict[str, int] | None = None, trace: bool = False,
) -> str:
    """Encode workspace activity for the Notes overlay helper.

    Parameters: day_counts - commits by date; star_counts - positive stars by
        date; token_counts - processed tokens by date; runtime_cells - ACC
        duration and color records by date; loss_counts - star removals by date.
        trace - enable synchronous diagnostics.
    Returns: one encoded payload line, or an empty string for empty activity.
    """
    if trace:
        print(f"day_counts={day_counts} star_counts={star_counts} token_counts={token_counts} runtime_cells={runtime_cells} loss_counts={loss_counts} trace={trace}")
    items = _facade()._positive_day_counts(day_counts)
    stars = _facade()._positive_day_counts(star_counts)
    tokens = _facade()._positive_day_counts(token_counts)
    losses = _facade()._positive_day_counts(loss_counts)
    if not (items or stars or tokens or runtime_cells or losses):
        if trace:
            print("")
        return ""
    body: object = items
    if stars or tokens or runtime_cells or losses:
        body = {"d": items, "s": stars, "t": tokens}
    if losses:
        body["l"] = losses
    if runtime_cells:
        body["r"] = runtime_cells
    result = _facade().COMMIT_GRAPH_PAYLOAD_MARKER + _facade().json.dumps(body, separators=(",", ":"))
    if trace:
        print(result)
    return result


def commit_graph_row_payload(
    day_counts: dict[str, int],
    *,
    indent: int,
    star_counts: dict[str, int] | None = None,
    token_counts: dict[str, int] | None = None,
    loss_counts: dict[str, int] | None = None,
    trace: bool = False,
) -> str:
    """Return a one-line payload for a free-standing, indented activity grid.

    Parameters: day_counts - project commits by date; indent - left padding
        in visible columns; star_counts - project gains by date; token_counts -
        tokens by date; loss_counts - project removals by date; trace - enable
        synchronous diagnostics.
    Returns: encoded project graph line, or an empty string when there is no activity.
    """
    if trace:
        print(f"day_counts={day_counts} indent={indent} star_counts={star_counts} token_counts={token_counts} loss_counts={loss_counts} trace={trace}")
    items = _facade()._positive_day_counts(day_counts)
    stars = _facade()._positive_day_counts(star_counts)
    tokens = _facade()._positive_day_counts(token_counts)
    losses = _facade()._positive_day_counts(loss_counts)
    if not (items or stars or tokens or losses):
        if trace:
            print("")
        return ""
    body = {
        _facade()._COMMIT_GRAPH_ROW_INDENT_KEY: max(int(indent), 0),
        _facade()._COMMIT_GRAPH_ROW_COUNTS_KEY: items,
    }
    if stars:
        body["s"] = stars
    if tokens:
        body["t"] = tokens
    if losses:
        body["l"] = losses
    result = _facade().COMMIT_GRAPH_ROW_PAYLOAD_MARKER + _facade().json.dumps(
        body, separators=(",", ":")
    )
    if trace:
        print(result)
    return result

def _commit_graph_row_payload_fields(
    line: str,
) -> tuple[int, dict[str, int]] | None:
    """Decode a :func:`commit_graph_row_payload` line, or ``None``.

    Args:
        line: A single overlay line, possibly a per-row commit-graph payload.

    Returns:
        ``(indent, day_counts)``, or ``None`` when the line is not this payload
        or its JSON is malformed. A malformed payload decodes to ``None`` rather
        than raising so a corrupt line renders verbatim instead of killing the
        repaint of the whole submenu.
    """
    activity = _facade()._commit_graph_row_activity_fields(line)
    if activity is None:
        return None
    indent, counts, _stars, _tokens = activity
    return indent, counts

def _commit_graph_row_activity_fields(
    line: str,
) -> tuple[int, dict[str, int], dict[str, int], dict[str, int]] | None:
    """Read legacy project activity fields without the optional loss map.

    Parameters: line - raw overlay payload line.
    Returns: indent, commit, star and token maps, or None for other or malformed lines.
    """
    print(f"line={line}")
    decoded = _facade()._decode_commit_graph_row(line)
    result = (decoded[0], *decoded[1][:3]) if decoded is not None else None
    print(result)
    return result

def completion_footer_max_line_chars(
    monitor_width_px: int,
    *,
    pixels_per_char: float = 8.0,
) -> int:
    """Return the character budget for packed completion-footer rows.

    Uses the same monitor margin, safety margin, and monospace cell estimate as
    :meth:`SequenceOverlayWindow.set_max_width` so packing matches the overlay
    wrap budget instead of wrapping a project early and leaving unused space at
    the end of the previous row.

    Args:
        monitor_width_px: Overlay monitor width in pixels.
        pixels_per_char: Estimated monospace cell width for packing.

    Returns:
        Maximum characters per packed completion-footer row.
    """
    wrap_px = max(int(monitor_width_px) - 2 * _facade().MONITOR_EDGE_MARGIN_PX, 1)
    return _facade().overlay_wrap_char_count(wrap_px, pixels_per_char=pixels_per_char)

def completion_footer_block_width(
    footer_lines: list[str], *, budget: int
) -> int:
    """Return the on-screen visible width of the per-project bars block.

    This helper repacks the pre-built bar rows to the same ``budget`` the
    overlay uses and measures the widest resulting row's *visible* width
    (markers stripped via :func:`notes_overlay_markup`). The width positions
    the activity graph beside the bars and provides the app process with an
    initial header width before the overlay applies its measured full width.

    Parameters: footer_lines - pre-packed bars without a header; budget - wrap
        budget from the overlay probe or pre-pack fallback.
    Returns: the widest repacked row's visible width, or 0 for an empty footer.
    """
    if not footer_lines:
        return 0
    packed = _facade()._repack_completion_footer_lines(footer_lines, max(int(budget), 1))
    if not packed:
        return 0
    # notes_overlay_markup reconstructs the exact visible plain text (project
    # squares, labels, tags, and the red (N) suffix all restored, private-use
    # markers removed), so the plain line length is the rendered cell width.
    # The input thread measures this footer while repainting after a keypress.
    plain, _markup = _facade().notes_overlay_markup("\n".join(packed), trace=False)
    return max((len(line) for line in plain.split("\n")), default=0)

def commit_graph_weeks_for(available_chars: int, *, runtime_width: int = 0, loss_width: int = 0) -> int:
    """Fit whole activity weeks within the overlay's available columns.

    Parameters: available_chars - total width; runtime_width - added timer
        field width within each day; loss_width - red star field width.
    Returns: visible week count, or zero when the graph does not fit.
    """
    print(f"available_chars={available_chars} runtime_width={runtime_width} loss_width={loss_width}")
    cells = int(available_chars) - _facade().COMMIT_GRID_LABEL_STRIDE + _facade().COMMIT_GRID_CELL_GUTTER
    weeks = min(cells // (_facade().COMMIT_GRID_CELL_STRIDE + runtime_width + loss_width), _facade().COMMIT_GRAPH_WEEKS)
    result = weeks if weeks >= _facade().COMMIT_GRAPH_MIN_WEEKS else 0
    print(result)
    return result

def completion_footer_status_budget(
    wrap_char_count: int, *, graph_present: bool, runtime_width: int = 0, loss_width: int = 0,
    trace: bool = False,
) -> int:
    """Reserve space for project status next to the activity graph.

    Parameters: wrap_char_count - total columns; graph_present - activity graph
        visibility; runtime_width - added timer field width in each week; loss_width - red star field width.
        trace - enable synchronous diagnostics.
    Returns: columns available for project statuses.
    """
    if trace:
        print(f"wrap_char_count={wrap_char_count} graph_present={graph_present} runtime_width={runtime_width} loss_width={loss_width} trace={trace}")
    budget = max(int(wrap_char_count), 1)
    if graph_present:
        graph_width = _facade().COMMIT_GRAPH_GRID_CHARS + _facade().COMMIT_GRAPH_WEEKS * (runtime_width + loss_width)
        budget = max(budget - _facade().COMMIT_GRAPH_GAP - graph_width, 1)
    if trace:
        print(budget)
    return budget

def _commit_graph_lines(
    day_counts: dict[str, int],
    *,
    star_counts: dict[str, int] | None = None,
    token_counts: dict[str, int] | None = None,
    loss_counts: dict[str, int] | None = None,
    runtime_cells: dict[str, ActivityRuntimeCell] | None = None,
    end_date: date,
    weeks: int = COMMIT_GRAPH_WEEKS,
) -> list[str]:
    """Return the labelled grid as lines with paint marks, drawn by the native library.

    The first line is the week-number header and the rest are the weekday rows,
    each opening with its ``Sun``..``Sat`` caption -- so a rendered graph is
    :data:`~src.overlay.commit_graph.COMMIT_GRID_LINES` lines tall, one more
    than it has day rows. Both axes ship as plain text rather than painted
    tokens: they label the grid, they are not part of it, and a painted caption
    would read as an eighth day.

    Future days have no daily labels or commit tint. Weekly meters span the
    full Sunday-to-Saturday height, including those rows.

    Parameters: day_counts - commits by date; star_counts - positive stars;
        token_counts - processed tokens; loss_counts - star removals; runtime_cells - normalized duration,
        label and color records; end_date - final date; weeks - visible week columns.
    Returns: header and weekday grid lines with styled day cells ordered by losses, gains, commits, tokens and agent time.
    """
    print(f"day_counts={day_counts} star_counts={star_counts} token_counts={token_counts} loss_counts={loss_counts} runtime_cells={runtime_cells} end_date={end_date} weeks={weeks}")
    timers = {
        day: {"label": cell.label, "color": cell.color, "seconds": cell.seconds, "estimated": cell.estimated}
        for day, cell in (runtime_cells or {}).items()
    }
    result = native.call(
        "activity_graph", days=day_counts, stars=star_counts or {}, tokens=token_counts,
        losses=loss_counts or {}, timers=timers, weeks=weeks, end=end_date.isoformat(),
    )
    print(result)
    return result

def _compose_completion_footer_with_graph(
    repacked: list[str],
    day_counts: dict[str, int] | None,
    *,
    star_counts: dict[str, int] | None = None,
    token_counts: dict[str, int] | None = None,
    loss_counts: dict[str, int] | None = None,
    runtime_cells: dict[str, ActivityRuntimeCell] | None = None,
    block_width: int,
    wrap_char_count: int,
    end_date: date | None = None,
) -> list[str]:
    """Return the footer bar rows with the activity graph placed to their right.

    The grid stays at the overlay's right edge. Project entries keep their
    packed order and start from the same left edge on every row. The result is
    as tall as the taller of the two, so a one-row footer still gets all seven
    grid rows and a nine-row footer keeps its bars.

    Whether the graph fits at all can only be decided here, in the overlay
    helper, because the app process cannot measure the font and therefore does
    not know ``wrap_char_count``. When the leftover width is short of a full
    grid, the graph shows only the newest weeks that fit, preserving whole
    cells and rows. It is omitted only when the space cannot hold
    :data:`COMMIT_GRAPH_MIN_WEEKS` weeks and the weekday labels.

    Parameters: repacked - already packed project status lines; day_counts -
        commits by day; star_counts - positive stars; token_counts - processed
        tokens; loss_counts - star removals; runtime_cells - published durations and colors; block_width -
        measured status width; wrap_char_count - available columns; end_date -
        final display date, defaulting to today.
    Returns: project rows and the activity calendar laid out side by side.
    """
    print(f"repacked={repacked} day_counts={day_counts} star_counts={star_counts} token_counts={token_counts} loss_counts={loss_counts} runtime_cells={runtime_cells} block_width={block_width} wrap_char_count={wrap_char_count} end_date={end_date}")
    if not (runtime_cells or loss_counts) and ((not day_counts and not star_counts and not token_counts) or not repacked):
        print(repacked)
        return repacked
    leftover = wrap_char_count - block_width - _facade().COMMIT_GRAPH_GAP
    weeks = _facade().commit_graph_weeks_for(
        leftover, runtime_width=_facade()._runtime_lane_width(runtime_cells),
        loss_width=_facade()._STAR_LOSS_LANE_WIDTH if loss_counts else 0,
    )
    if not weeks:
        print(repacked)
        return repacked
    grid = _facade()._commit_graph_lines(
        day_counts or {},
        star_counts=star_counts,
        loss_counts=loss_counts,
        token_counts=token_counts,
        runtime_cells=runtime_cells,
        end_date=_facade().date.today() if end_date is None else end_date,
        weeks=weeks,
    )
    if not grid:
        print(repacked)
        return repacked
    grid_width = max(
        (len(_facade().notes_overlay_markup(row)[0]) for row in grid),
        default=0,
    )
    graph_start = max(
        block_width + _facade().COMMIT_GRAPH_GAP,
        wrap_char_count - grid_width,
    )
    status_width = graph_start - _facade().COMMIT_GRAPH_GAP
    project_rows = _facade()._left_align_completion_footer_lines(repacked, status_width)
    composed: list[str] = []
    for row_index in range(max(len(project_rows), len(grid))):
        row = (
            project_rows[row_index]
            if row_index < len(project_rows)
            else " " * status_width
        )
        if row_index < len(grid):
            composed.append(f"{row}{' ' * _facade().COMMIT_GRAPH_GAP}{grid[row_index]}")
        else:
            composed.append(row.rstrip())
    print(composed)
    return composed

def collapsed_multiline_row_needs_expand(row: str) -> bool:
    """Return whether a collapsed ``▶`` row signals hidden multiline content."""
    _, body = _facade()._split_row_marker(row)
    return body.endswith(_facade().COLLAPSED_MULTILINE_SUFFIX)

def _colored(escaped: str, color: str | None) -> str:
    """Wrap already-escaped text in a Pango color span, or return it unchanged."""
    if not color:
        return escaped
    return f'<span foreground="{color}">{escaped}</span>'

def content_needs_horizontal_scroll(content_width_px: int, monitor_width_px: int) -> bool:
    """Return whether the label is wider than the monitor viewport."""
    return int(content_width_px) > int(monitor_width_px)

def clamp_overlay_x(
    *,
    center_x: int,
    window_width: int,
    monitor_min_x: int,
    monitor_width: int,
) -> int:
    """Clamp a centred overlay's left edge so the window stays on the monitor.

    Args:
        center_x: Desired horizontal centre of the overlay.
        window_width: Allocated popup width (already capped to the monitor).
        monitor_min_x: Left edge of the monitor in screen coordinates.
        monitor_width: Monitor width in pixels.

    Returns:
        The clamped left edge ``x`` coordinate.
    """
    width = max(int(window_width), 1)
    min_x = int(monitor_min_x)
    monitor_w = max(int(monitor_width), 1)
    x = int(center_x) - width // 2
    max_x = min_x + monitor_w - width
    return max(min_x, min(x, max_x))
