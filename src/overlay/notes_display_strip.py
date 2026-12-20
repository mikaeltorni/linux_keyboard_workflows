"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): strip.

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

from .notes_display_EventBox import _EventBox
from .notes_display_TimelineItem import TimelineItem
from .notes_display_selected import TIMELINE_DEFAULT_DIRECTION, TIMELINE_DEFAULT_HOURS


def workspace_top_rule() -> str:
    """Return the payload line that renders as the workspace dashed separator.

    Returns:
        A one-line string the overlay helper replaces with a light blue dashed
        rule spanning the measured window width (see
        :data:`WORKSPACE_TOP_RULE_MARKER`).
    """
    return _facade().WORKSPACE_TOP_RULE_MARKER

def _workspace_top_rule_text(width: int) -> str:
    """Build the dashed rule body for a measured character width.

    Args:
        width: Character budget of the overlay window.

    Returns:
        ``"- - - ..."`` repeated to fill ``width`` and trimmed to it, never empty.
    """
    budget = max(int(width), 1)
    repeats = budget // len(_facade()._WORKSPACE_TOP_RULE_UNIT) + 1
    return (_facade()._WORKSPACE_TOP_RULE_UNIT * repeats)[:budget].rstrip() or "-"

def strip_age_pad(line: str) -> str:
    """Return a row with its age padding run replaced by plain spaces.

    Plain-text consumers (width math, trimming, tests) see the padding as the
    whole blank cells it stands for; only the markup pass applies the residual
    pixel correction.

    Args:
        line: One overlay row that may contain an age padding run.

    Returns:
        The row with any padding run flattened to spaces.
    """
    head, tail, spaces, _extra = _facade()._split_age_pad(line)
    if spaces < 0:
        return head
    return head + " " * spaces + tail

def _weekly_runtime_label(seconds: int, estimated: bool) -> str:
    """Format total agent time in the same units as the ACC activity grid.

    Parameters: seconds - nonnegative weekly agent-seconds; estimated - whether
        the total includes a token-based estimate.
    Returns: seconds, minutes and seconds, or total hours and minutes.
    """
    print(f"seconds={seconds} estimated={estimated}")
    minutes, seconds = divmod(seconds, 60)
    hours, remaining_minutes = divmod(minutes, 60)
    if hours:
        label = f"{hours}h{remaining_minutes:02d}m"
    elif minutes:
        label = f"{minutes}:{seconds:02d}"
    else:
        label = f"{seconds}s"
    result = f"~{label}" if estimated else label
    print(result)
    return result

def timeline_window_title(direction: str, hours: int) -> str:
    """Return the framed calendar heading for a past/next window.

    Args:
        direction: ``"past"`` or ``"next"`` (anything else is treated as next).
        hours: Window length in hours (e.g. 24, 48).

    Returns:
        A short title such as ``"Next 24 hours"`` or ``"Past 48 hours"``.
    """
    side = "Past" if direction == "past" else "Next"
    return f"{side} {int(hours)} hours"

def _timeline_label(text: str) -> str:
    """Return the note's first line, ellipsised to :data:`TIMELINE_LABEL_MAX`."""
    label = _facade().note_first_line(text)
    if len(label) > _facade().TIMELINE_LABEL_MAX:
        label = label[: _facade().TIMELINE_LABEL_MAX - 1].rstrip() + "…"
    return label

def _timeline_write(row: list[str], text: str, start: int) -> None:
    """Overlay ``text`` onto ``row`` at ``start``, clipping to the row bounds."""
    for offset, char in enumerate(text):
        column = start + offset
        if 0 <= column < len(row):
            row[column] = char

def _timeline_hour_step(inner_width: int, duration: int = 24) -> int:
    """Return how many hours to skip between ruler labels so they never collide.

    Args:
        inner_width: Plottable interior character width of the frame.
        duration: Active window length in hours (scales label density).
    """
    span = max(int(duration), 1)
    per_hour = (inner_width - 1) / float(span)
    for step in (1, 2, 3, 4, 6, 8, 12, 24, 48):
        if per_hour * step >= 4:  # room for a two-digit label plus a gap
            return step
    return max(span // 2, 1)

def timeline_line_count(item_count: int, *, show_empty: bool = False) -> int:
    """Return how many rendered rows the framed calendar occupies for N items.

    Deterministic — one lane (three rows) per shown item — so the notes-mode
    controller can reserve the right number of list rows *before* the overlay
    helper renders the box at its true monospace width. Layout:
    ``frame header (3) + shown*3 + overflow?1:0 + bottom border (1)``.

    Args:
        item_count: Number of items the payload carries.
        show_empty: When True and ``item_count`` is 0, reserve the titled empty
            frame height so a cycled empty window still occupies rows.

    Returns:
        Row count, or 0 when there is no frame to draw.
    """
    if item_count <= 0:
        return _facade().TIMELINE_EMPTY_FRAME_LINES if show_empty else 0
    shown = min(item_count, _facade().TIMELINE_MAX_LANES)
    overflow = 1 if item_count > _facade().TIMELINE_MAX_LANES else 0
    return 3 + shown * 3 + overflow + 1

def timeline_payload(
    items: list[TimelineItem],
    *,
    direction: str = TIMELINE_DEFAULT_DIRECTION,
    hours: int = TIMELINE_DEFAULT_HOURS,
    force_empty: bool = False,
) -> str:
    """Return a single hidden-marker line encoding the timeline as JSON.

    Only the GTK overlay helper process knows the real monospace character
    budget of the notes window (the app's process cannot measure the font), so
    the app emits this compact payload line instead of a pre-rendered box and
    :func:`format_notes_overlay_text` expands it into the framed calendar at that
    exact width helper-side. The payload carries the active window (direction +
    hours) so the helper can title and scale the frame without a second channel.

    Args:
        items: Timeline items already mapped onto the window axis.
        direction: ``"next"`` or ``"past"`` for the frame title.
        hours: Window length in hours for the ruler scale.
        force_empty: When True, emit a payload even with no items so a cycled
            empty window still draws a titled empty frame.

    Returns:
        A one-line payload, or ``""`` when there are no items and
        ``force_empty`` is False.
    """
    if not items and not force_empty:
        return ""
    data = {
        "d": direction,
        "h": int(hours),
        "i": [
            {
                "k": item.kind,
                "s": item.start_hours,
                "e": item.end_hours,
                "sl": item.start_label,
                "el": item.end_label,
                "t": item.text,
            }
            for item in items
        ],
    }
    return _facade().TIMELINE_PAYLOAD_MARKER + _facade().json.dumps(data, separators=(",", ":"))

def _timeline_frame_row(interior: str, *, left: str, right: str) -> str:
    """Wrap an interior string of frame-inner width between two border glyphs."""
    return f"{left}{interior}{right}"

def _timeline_top_border(
    summary: str,
    width: int,
    *,
    direction: str = TIMELINE_DEFAULT_DIRECTION,
    hours: int = TIMELINE_DEFAULT_HOURS,
) -> str:
    """Return the framed calendar's title border: heading left, summary right.

    Args:
        summary: Right-side event/deadline counts (or "nothing scheduled").
        width: Full frame character width.
        direction: Active window side for the heading.
        hours: Active window length for the heading.
    """
    inner = [_facade()._BOX_H] * (width - 2)
    heading = f" {_facade().timeline_window_title(direction, hours)} "
    _facade()._timeline_write(inner, heading, 1)
    right = f" {summary} "
    _facade()._timeline_write(inner, right, (width - 2) - len(right) - 1)
    return _facade()._BOX_TL + "".join(inner) + _facade()._BOX_TR

def _timeline_hour_labels(width: int, duration: int = 24) -> str:
    """Return the hour-number row: 0 left, mid-span middle, ``duration`` right.

    Args:
        width: Full frame character width.
        duration: Active window length in hours.
    """
    span = max(int(duration), 1)
    row = [" "] * width
    row[0] = row[-1] = _facade()._BOX_V
    step = _facade()._timeline_hour_step(width - 2, span)
    mid = span // 2
    hours = sorted(set(list(range(0, span + 1, step)) + [0, mid, span]))
    for hour in hours:
        label = str(hour)
        column = _facade()._hour_column(hour, width, span)
        start = min(max(column - len(label) // 2, 1), width - 1 - len(label))
        if all(row[start + i] == " " for i in range(len(label))):
            _facade()._timeline_write(row, label, start)
    return "".join(row)

def _timeline_ruler(width: int, duration: int = 24) -> str:
    """Return the hour-ruler divider with a ``┬`` tick per hour step.

    Args:
        width: Full frame character width.
        duration: Active window length in hours. Longer spans use coarser
            ticks so the ruler stays legible on a fixed character width.
    """
    span = max(int(duration), 1)
    step = _facade()._timeline_hour_step(width - 2, span)
    # Tick at least every step; for short windows also tick every hour.
    tick_step = 1 if span <= 24 else step
    inner = [_facade()._BOX_H] * (width - 2)
    for hour in range(0, span + 1, tick_step):
        column = _facade()._hour_column(hour, width, span)
        idx = column - 1
        if 0 <= idx < len(inner):
            inner[idx] = _facade()._BOX_TT
    return _facade()._timeline_frame_row("".join(inner), left=_facade()._BOX_LT, right=_facade()._BOX_RT)

def _timeline_lane_rows(lane: list[_EventBox], width: int) -> list[str]:
    """Render one lane's boxes into its three framed rows (top/body/bottom)."""
    rows = [[" "] * width for _ in range(3)]
    for grid in rows:
        grid[0] = grid[-1] = _facade()._BOX_V
    for box in lane:
        _facade()._timeline_write(rows[0], box.top, box.left)
        _facade()._timeline_write(rows[1], box.middle, box.left)
        _facade()._timeline_write(rows[2], box.bottom, box.left)
    return ["".join(grid) for grid in rows]

def _timeline_summary(event_count: int, deadline_count: int) -> str:
    """Return the ``N events · M deadlines`` header summary, omitting zero parts."""
    parts: list[str] = []
    if event_count:
        parts.append(f"{event_count} event{'s' if event_count != 1 else ''}")
    if deadline_count:
        parts.append(
            f"{deadline_count} deadline{'s' if deadline_count != 1 else ''}"
        )
    return " · ".join(parts) if parts else "nothing scheduled"

def text_display_width(text: str) -> int:
    """Return the monospace cell width of ``text``.

    Plain characters occupy one cell, but the glyphs the notes overlay mixes in
    do not: East Asian wide/fullwidth characters and emoji (🔔 🖼 📌 …) are drawn
    two cells wide by the monospace fallback font, while combining marks and
    format characters take none. Counting them as one character each is what
    left the age column visually scattered, since every emoji in a row shifted
    its real pixel width by a full cell.

    Parameters: text - Visible text with all overlay markers already stripped.

    Returns: The number of monospace cells the text occupies.
    """
    if text.isascii():
        return len(text)
    display = _facade()
    width = 0
    previous = 0
    for char in text:
        if char == display._EMOJI_PRESENTATION_SELECTOR:
            # Promote the preceding narrow glyph to its emoji presentation.
            if previous == 1:
                width += 1
                previous = 2
            continue
        if display.unicodedata.category(char) in {"Mn", "Me", "Cf"}:
            previous = 0
            continue
        code = ord(char)
        if (
            display.unicodedata.east_asian_width(char) in {"W", "F"}
            or display._EMOJI_WIDE_RANGE[0] <= code <= display._EMOJI_WIDE_RANGE[1]
        ):
            previous = 2
        else:
            previous = 1
        width += previous
    return width

def _trim_row_tail(line: str, drop_cells: int) -> str | None:
    """Shorten a formatted row's trailing plain text and end it with an ellipsis.

    Only the tail that follows the row's last marker is cut, so inline runs
    (tags, agent badges, colored foreground spans) are never sliced open and the
    markup stays balanced. An ellipsis already present is reused instead of
    stacked.

    Args:
        line: One formatted overlay row, markers included.
        drop_cells: Monospace cells that must disappear from the row.

    Returns:
        The shortened row, or ``None`` when the tail cannot give up that many
        cells without cutting into a marker run.
    """
    if drop_cells <= 0:
        return line
    head = line
    needed = drop_cells
    if head.endswith(_facade()._ROW_ELLIPSIS):
        head = head[: -len(_facade()._ROW_ELLIPSIS)]
    else:
        # The ellipsis we append occupies a cell of its own.
        needed += _facade().text_display_width(_facade()._ROW_ELLIPSIS)
    removed = 0
    while removed < needed and head:
        char = head[-1]
        if _facade()._MARKER_RANGE[0] <= ord(char) <= _facade()._MARKER_RANGE[1]:
            return None
        head = head[:-1]
        removed += _facade().text_display_width(char)
    if removed < needed or not head:
        return None
    return head.rstrip() + _facade()._ROW_ELLIPSIS

def _trim_row_to_px(
    line: str,
    target_px: float,
    space_px: float,
    measure: Callable[[str], float],
) -> str | None:
    """Re-cut a row until its measured width fits ``target_px``.

    The cell-based width budget cannot see that emoji, CJK and badge glyphs
    render wider than the cells they were charged for, so a row can overrun its
    reserved age field in pixels while looking legal in cells. Trimming here
    keeps the age on the row instead of spilling it onto a line of its own.

    Args:
        line: One formatted overlay row, markers included.
        target_px: Largest measured width the row may occupy.
        space_px: Measured pixel width of one space, used to convert the pixel
            overrun into a number of cells to drop.
        measure: Callable returning the pixel width of a Pango markup string.

    Returns:
        The trimmed row, or ``None`` when it cannot be trimmed that far (the
        caller then falls back to the spill line).
    """
    row = line
    for _attempt in range(_facade()._AGE_TRIM_MAX_PASSES):
        try:
            width_px = float(measure(_facade().notes_overlay_markup(row)[1]))
        except Exception:  # pragma: no cover - defensive: any Pango failure
            _facade()._logger.warning("notes_display: age trim measurement failed", exc_info=True)
            return None
        if width_px <= target_px:
            return row
        overrun = width_px - target_px
        trimmed = _facade()._trim_row_tail(row, max(1, _facade().math.ceil(overrun / space_px)))
        if trimmed is None or trimmed == row:
            return None
        row = trimmed
    _facade()._logger.debug("notes_display: age trim did not converge for a row")
    return None

def _truncate_row(row: str, wrap_char_count: int) -> str:
    """Cut a list row to the width budget with a trailing ellipsis."""
    if len(row) <= wrap_char_count:
        return row
    return row[: max(wrap_char_count - 1, 1)] + "…"

def _strip_expand_hint(hint: str) -> str:
    """Remove the x-expand token from a hint row when expanding is pointless."""
    cleaned = " ".join(
        token for token in hint.split(" ") if token not in ("x-expand", "")
    )
    return " ".join(cleaned.split())

def _wrap_expanded_selected_row(paragraph: str, wrap_char_count: int) -> list[str]:
    """Continue an expanded ``▶⤷`` row's full text on wrapped lines below the marker."""
    body = paragraph[3:]
    budget = max(wrap_char_count - 2, 1)
    chunks = _facade()._wrap_body_to_chunks(body, budget)
    if not chunks:
        return ["▶ "]
    lines = ["▶ " + chunks[0]]
    lines.extend("  " + chunk for chunk in chunks[1:])
    return lines

def _wrap_plain_paragraph(paragraph: str, wrap_char_count: int) -> list[str]:
    if not paragraph:
        return [""]
    return _facade()._wrap_body_to_chunks(paragraph, wrap_char_count)

def _wrap_body_to_chunks(body: str, wrap_char_count: int) -> list[str]:
    if not body:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(body):
        end = start + wrap_char_count
        if end >= len(body):
            chunks.append(body[start:])
            break
        segment = body[start:end]
        cut = _facade()._last_whitespace(segment)
        if cut is None or cut <= 0:
            cut = len(segment)
        chunks.append(body[start : start + cut])
        start += cut
    return chunks

