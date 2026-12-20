"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): notes.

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

from functools import cache
import importlib as _importlib


@cache
def _facade():
    """Return the facade module overlay.notes_display (lazy import avoids a cycle).

    Parameters: none.
    Returns: the overlay.notes_display module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_display')

from .notes_display_ActivityRuntimeCell import ActivityRuntimeCell
from .notes_display_selected import _CATALOG_COLUMN_GUTTER, _OVERLAY_HORIZONTAL_PADDING_PX


def _positive_day_counts(day_counts: dict[str, int] | None) -> dict[str, int]:
    """Normalize one per-day count mapping for graph payloads."""
    return {
        str(day): int(count)
        for day, count in (day_counts or {}).items()
        if int(count) > 0
    }

def _runtime_graph_cells(raw: object) -> dict[str, ActivityRuntimeCell]:
    """Preserve daily labels and normalize seconds for weekly aggregation.

    Parameters: raw - decoded date-to-cell records from the graph payload.
    Returns: renderable daily labels or positive durations keyed by date.
    """
    print(f"raw={raw}")
    result = {}
    for day, cell in raw.items() if isinstance(raw, dict) else ():
        if not isinstance(cell, dict):
            continue
        label, color = cell.get("label"), cell.get("color")
        if not (isinstance(label, str) and _facade().re.fullmatch(
                r"~?(?:[1-9][0-9]*h[0-5][0-9]m(?:in)?|[0-9]{1,7}:[0-5][0-9]|[0-5]?[0-9]s)", label)
                and isinstance(color, str) and color.startswith("#") and _facade()._HEX_RE.fullmatch(color[1:])):
            label, color = "", "#f5f5f5"
        seconds = cell.get("seconds")
        seconds = max(1, round(seconds)) if type(seconds) in (int, float) and _facade().math.isfinite(seconds) and seconds > 0 else 0
        if label or seconds:
            result[day] = _facade().ActivityRuntimeCell(label, color[1:], seconds, cell.get("estimated") is True)
    print(result)
    return result

def project_row_prefix(hex_color: str, label: str = "") -> str:
    """Return the leading project prefix for one overlay row.

    Args:
        hex_color: Six ``RRGGBB`` hex digits naming the project color.
        label: Optional short external tag rendered left of the square in the
            same color; empty produces the historical square-only prefix.

    Returns:
        ``PROJECT_ROW_MARKER + RRGGBB`` with the label wrapped in
        :data:`PROJECT_LABEL_MARKER` delimiters appended when non-empty.
    """
    if label:
        return (
            f"{_facade().PROJECT_ROW_MARKER}{hex_color}"
            f"{_facade().PROJECT_LABEL_MARKER}{label}{_facade().PROJECT_LABEL_MARKER}"
        )
    return f"{_facade().PROJECT_ROW_MARKER}{hex_color}"

def project_prefix_display_width(label: str = "") -> int:
    """Return how many monospace cells a rendered project prefix occupies.

    The markup pass renders a project marker as ``[label ]■ `` — the optional
    label and a space, then the square and one separating space. The marker and
    its six hex digits are consumed, so a raw character count is wrong in both
    directions; measurement code must add this width back after stripping the
    marker.

    Args:
        label: The prefix's optional short external tag; empty means the
            historical square-only prefix.

    Returns:
        The rendered cell count: 2 for a bare square, plus the label and its
        trailing space when a label is present.
    """
    width = 2  # the square glyph plus the space that separates it from the body
    if label:
        width += _facade().text_display_width(label) + 1
    return width

def overlay_wrap_char_count(
    max_width_px: int,
    *,
    pixels_per_char: float = 8.0,
) -> int:
    """Return the overlay wrap budget for a pixel width cap.

    Mirrors :meth:`SequenceOverlayWindow.set_max_width` so footer packing and
    list-row wrapping share the same character budget derivation.

    Args:
        max_width_px: Maximum wrapped content width in pixels.
        pixels_per_char: Measured or estimated monospace cell width.

    Returns:
        Maximum characters per wrapped overlay line.
    """
    width = max(int(max_width_px), 1)
    ppc = max(float(pixels_per_char), 1.0)
    safety_margin = max(8, int(width * 0.03))
    return max(1, int((width - safety_margin) // ppc))

def _repack_completion_footer_lines(
    footer_lines: list[str], wrap_char_count: int
) -> list[str]:
    """Re-pack every footer segment together for one wrap budget.

    Pre-packed rows from :func:`format_completion_footer` may have been built
    with a wider character budget than the GTK overlay's measured
    ``wrap_char_count``. Re-splitting each row on its own leaves unused space
    at the end of earlier rows and can push tail projects (e.g. slot 9) onto an
    extra footer line.
    """
    segments: list[str] = []
    for line in footer_lines:
        segments.extend(_facade()._split_completion_footer_segments(line))
    if not segments:
        return []
    return _facade()._pack_completion_footer_segments(segments, wrap_char_count)

def _pack_completion_footer_segments(
    segments: list[str], max_line_chars: int
) -> list[str]:
    """Pack whole project segments onto footer rows without truncating names.

    Each segment is atomic: when the next one would overrun ``max_line_chars``
    the current row is flushed and the segment starts a new row. A single
    segment longer than the budget still ships intact on its own row.
    """
    lines: list[str] = []
    current = ""
    for segment in segments:
        if current and len(current) + 2 + len(segment) > max_line_chars:
            lines.append(current)
            current = segment
        elif current:
            current = f"{current}  {segment}"
        else:
            current = segment
    if current:
        lines.append(current)
    return lines

def _position_completion_header(
    core: str, target_width: int, visible_len: int, auto_push_disabled: bool
) -> str:
    """Fill existing header padding with a badge while retaining status anchors.

    Parameters: core - original status runs; target_width - centering budget;
        visible_len - width of original runs; auto_push_disabled - badge visibility.
    Returns: header with unchanged original status columns and transport metadata.
    """
    pad = max(0, (target_width - visible_len + 1)) // 2
    leading = " " * pad
    marker = _facade().AUTO_PUSH_DISABLED_MARKER if auto_push_disabled else ""
    # Consume existing blank cells, never include the badge in centering math.
    badge_width = len(_facade()._AUTO_PUSH_OFF_TEXT) + 2
    if auto_push_disabled and pad >= badge_width:
        leading = " " * (pad - badge_width) + _facade()._AUTO_PUSH_OFF_RUN + "  "
    result = f"{_facade().COMPLETION_FOOTER_HEADER_MARKER}{marker}{leading}{core}"
    return result

def _recenter_completion_footer_header(header_line: str, target_width: int) -> str:
    """Re-center a pre-built header line within ``target_width`` cells.

    The header is produced pre-centered by :func:`format_completion_footer_header`
    against the main app's *estimated* bars width, but the app process cannot see
    the overlay's real Pango wrap budget (the budget cache lives in the overlay
    helper process). This strips the existing leading pad and re-pads the header
    to center its visible content within ``target_width``. The overlay passes
    its full measured wrap width so aggregate status remains centered across
    the notes UI even when a graph reserves space beside the project bars.

    Parameters: header_line - marked header with optional disabled badge;
        target_width - measured overlay width in cells.
    Returns: recentered header retaining the original status anchors.
    """
    print(f"header_line={header_line}, target_width={target_width}")
    if not header_line.startswith(_facade().COMPLETION_FOOTER_HEADER_MARKER):
        print(header_line)
        return header_line
    body = header_line[len(_facade().COMPLETION_FOOTER_HEADER_MARKER):]
    disabled = body.startswith(_facade().AUTO_PUSH_DISABLED_MARKER)
    core = body.removeprefix(_facade().AUTO_PUSH_DISABLED_MARKER).lstrip(" ")
    if disabled:
        core = core.removeprefix(_facade()._AUTO_PUSH_OFF_RUN + "  ")
    # Visible width excludes the non-printing color markers; measure it the same
    # way the bars are measured so both share one cell metric.
    plain, _markup = _facade().notes_overlay_markup(core)
    visible_len = len(plain)
    result = _facade()._position_completion_header(core, target_width, visible_len, disabled)
    print(result)
    return result

def _runtime_lane_width(runtime_cells: dict[str, ActivityRuntimeCell] | None) -> int:
    """Reserve equal timer space in each weekday cell.

    Parameters: runtime_cells - normalized ACC runtime records by date.
    Returns: room for the wider of the meter and daily labels, plus a gap, or zero without runtime.
    """
    print(f"runtime_cells={runtime_cells}")
    width = 0
    if runtime_cells:
        width = 1 + max(_facade().COMMIT_GRID_TOKEN_WIDTH, max(len(cell.label) for cell in runtime_cells.values()))
    print(width)
    return width

def _runtime_lane(cell: ActivityRuntimeCell | None, width: int, fraction: float) -> str:
    """Encode the trailing time meter and the daily timer text.

    Parameters: cell - validated timer record, when available; width - reserved
        lane width; fraction - this row's weekly meter fill.
    Returns: fixed-width runtime lane with optional meter and label styling.
    """
    print(f"cell={cell} width={width} fraction={fraction}")
    label, color = (cell.label, cell.color) if cell else ("", "f5f5f5")
    if fraction > 0:
        meter_text = label[:_facade().COMMIT_GRID_TOKEN_WIDTH]
        label = label[_facade().COMMIT_GRID_TOKEN_WIDTH:]
        leading = _facade().RUNTIME_CELL_MARKER + _facade().commit_cell_token(color, 0, meter_text, week_fill=fraction)
        width -= _facade().COMMIT_GRID_TOKEN_WIDTH
    else:
        leading = ""
    badge = f"{_facade().AGENT_BADGE_MARKER}{color}{label}{_facade().TAG_NAME_TERMINATOR}" if label else ""
    result = " " + leading + badge + " " * (width - len(label) - 1)
    print(result)
    return result

def resolve_collapsed_multiline_suffix(
    paragraph: str, wrap_char_count: int
) -> tuple[str, bool]:
    """Replace a pending multiline marker with ``...`` when the row has room.

    Returns:
        ``(paragraph, had_pending)`` where ``had_pending`` is true when the
        raw row carried hidden lines below the first line.
    """
    if _facade().COLLAPSED_MULTILINE_PENDING not in paragraph:
        return paragraph, False
    base = paragraph.replace(_facade().COLLAPSED_MULTILINE_PENDING, "")
    had_pending = True
    if len(base) + len(_facade().COLLAPSED_MULTILINE_SUFFIX) <= wrap_char_count:
        return base + _facade().COLLAPSED_MULTILINE_SUFFIX, had_pending
    return base, had_pending

def row_display_width(line: str) -> int:
    """Return the visible width of a formatted overlay row in monospace cells.

    Every non-printing prefix (deadline wash, row color marker) and inline run
    (tags, agent badges, colored foreground runs) is removed via the same
    splitters the markup pipeline uses, so the result counts only glyphs the
    user actually sees, each weighted by :func:`text_display_width`.

    A project marker is *not* invisible: the markup pass turns it into a real
    square (plus its optional label), so its rendered width is added back via
    :func:`project_prefix_display_width`. Dropping it made every project-tagged
    row measure 2 cells (or 2 + label) narrower than it renders, which showed up
    as ragged column starts in :func:`pack_display_columns` — labelled rows
    pushed their neighbour right while bare rows left a gap.

    Args:
        line: One formatted overlay row, markers included.

    Returns:
        The number of monospace cells the visible text occupies.
    """
    _, rest = _facade()._split_deadline_bg_marker(_facade().strip_age_pad(line))
    project_hex, project_label, rest = _facade()._split_project_marker(rest)
    prefix_width = (
        _facade().project_prefix_display_width(project_label) if project_hex else 0
    )
    rest, inline_projects = _facade()._split_inline_project_segments(rest)
    for placeholder, _hex_color, label in inline_projects:
        rest = rest.replace(placeholder, "")
        prefix_width += _facade().project_prefix_display_width(label)
    _, rest = _facade()._split_row_marker(rest)
    rest, tags = _facade()._split_tag_segments(rest)
    for placeholder, _hex_color, name, _is_badge in tags:
        rest = rest.replace(placeholder, name)
    rest, runs = _facade()._split_fg_segments(rest)
    for placeholder, content, _color in runs:
        rest = rest.replace(placeholder, content)
    return _facade().text_display_width(rest) + prefix_width

def _packed_column_widths(
    items: Sequence[str],
    column_count: int,
) -> list[int]:
    """Return the rendered width of every column of a row-major grid.

    Args:
        items: Rendered row cells in catalog order, markers included.
        column_count: How many columns the cells are dealt across (at least 1).

    Returns:
        One width per column, each the widest cell that column holds. A short
        final row leaves trailing columns empty, so the per-column maximum
        carries a zero default rather than raising.
    """
    return [
        max(
            (
                _facade().row_display_width(items[position])
                for position in range(index, len(items), column_count)
            ),
            default=0,
        )
        for index in range(column_count)
    ]

def _packed_row_width(
    items: Sequence[str],
    column_count: int,
    gutter: int,
) -> int:
    """Return the width one packed grid row occupies, gutters included.

    Args:
        items: Rendered row cells in catalog order, markers included.
        column_count: How many columns the cells are dealt across.
        gutter: Blank cells inserted between two rendered columns.

    Returns:
        The sum of the per-column widths plus one gutter between each pair of
        columns (the last column carries no trailing gutter, matching
        :func:`pack_display_columns`, which rstrips it).
    """
    widths = _facade()._packed_column_widths(items, column_count)
    used = [width for width in widths if width > 0]
    if not used:
        return 0
    return sum(used) + gutter * (len(used) - 1)

def pack_display_columns(
    cells: Sequence[str],
    columns: int | None = None,
    gutter: int = _CATALOG_COLUMN_GUTTER,
    width: int | None = None,
) -> list[str]:
    """Pack marker-bearing catalog cells into a row-major grid.

    Menus that list twenty short rows (compose project and model catalogs) waste
    the overlay's width when stacked one per line and push the note text off the
    fixed-height overlay. Cells are laid out in **reading order**: left to right
    across a row, then wrapping to the next row — so slot 1, 2, 3 sit side by
    side and slot 4 starts the second row. Every column is padded to its own
    widest cell, measured with :func:`row_display_width`, so the inline color
    markers each cell carries cost no columns and the squares stay aligned.

    Args:
        cells: Rendered row cells in catalog order, markers included.
        columns: How many columns to spread the cells over (at least 1). When
            ``None``, the count comes from ``width`` via :func:`fit_column_count`.
        gutter: Blank cells inserted between two rendered columns.
        width: Display-cell budget for one packed row; used only when
            ``columns`` is ``None``. Falls back to a single column when neither
            is given.

    Returns:
        One line per grid row, ready to append to an overlay body. Empty when
        ``cells`` is empty.
    """
    items = list(cells)
    if not items:
        return []
    if columns is None:
        column_count = _facade().fit_column_count(items, width, gutter) if width else 1
    else:
        column_count = max(int(columns), 1)
    rows = [
        items[start:start + column_count]
        for start in range(0, len(items), column_count)
    ]
    # Shared with :func:`fit_column_count` so the width it approved is exactly
    # the width this pass lays out.
    widths = _facade()._packed_column_widths(items, column_count)
    lines: list[str] = []
    for row in rows:
        line = ""
        for index, width in enumerate(widths):
            cell = row[index] if index < len(row) else ""
            line += cell + " " * (width - _facade().row_display_width(cell) + gutter)
        lines.append(line.rstrip())
    return lines

def required_content_width_px(
    display_text: str,
    *,
    pixels_per_char: float,
    base_max_width_px: int,
    horizontal_padding_px: int = _OVERLAY_HORIZONTAL_PADDING_PX,
) -> int:
    """Return the label width in pixels needed to show the full selected ``▶`` row.

    Uses the measured monospace character width from the overlay probe rather
    than the wrap-character budget, because selected rows are not width-wrapped.

    Args:
        display_text: Overlay label text after :func:`format_notes_overlay_text`.
        pixels_per_char: Measured average character width from the GTK probe.
        base_max_width_px: Default monitor-derived overlay width cap.
        horizontal_padding_px: Extra horizontal space for box padding.

    Returns:
        Content width in pixels for the unwrapped label.
    """
    if pixels_per_char <= 0 or base_max_width_px < 1:
        return max(base_max_width_px, 1)
    selected = _facade().longest_selected_line(display_text)
    if selected is None:
        return base_max_width_px
    needed = int(len(selected) * pixels_per_char) + horizontal_padding_px
    return max(base_max_width_px, needed)

def overlay_window_width_px(content_width_px: int, monitor_width_px: int) -> int:
    """Return the on-screen popup width, capped to the monitor when content overflows."""
    content = max(int(content_width_px), 1)
    monitor = max(int(monitor_width_px), 1)
    return min(content, monitor)

def selected_line_width_px(
    display_text: str,
    *,
    pixels_per_char: float,
    horizontal_padding_px: int = _OVERLAY_HORIZONTAL_PADDING_PX,
) -> int | None:
    """Return the pixel width of the longest selected ``▶`` row, if any."""
    selected = _facade().longest_selected_line(display_text)
    if selected is None or pixels_per_char <= 0:
        return None
    return int(len(selected) * pixels_per_char) + horizontal_padding_px

def notes_overlay_window_width_px(
    display_text: str,
    content_width_px: int,
    monitor_width_px: int,
    *,
    pixels_per_char: float,
) -> int:
    """Return on-screen popup width for notes browse overlays.

    The popup is always capped at the monitor width, even when the selected
    ``▶`` row is wider. Expanding the toplevel per-selection made the window
    re-size (and visibly flash) on every arrow press while browsing; wide rows
    are instead truncated with an ellipsis and revealed via X-expand, which
    wraps the full text below the marker without widening the popup.

    Args:
        display_text: Formatted overlay label text.
        content_width_px: Measured label content width in pixels.
        monitor_width_px: Active monitor width in pixels.
        pixels_per_char: Measured average character width from the GTK probe.

    Returns:
        The popup width in pixels, never wider than the monitor.
    """
    del display_text, pixels_per_char  # Kept for call-site compatibility.
    return _facade().overlay_window_width_px(content_width_px, monitor_width_px)

