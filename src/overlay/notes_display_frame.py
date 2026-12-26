"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): frame.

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
    COMMIT_GRID_LABEL_STRIDE,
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

from .notes_display_TimelineFrame import TimelineFrame
from .notes_display_TimelineItem import TimelineItem


def full_width_rule() -> str:
    """Return the payload line that renders as a screen-wide horizontal rule.

    Returns:
        A one-line string the overlay helper replaces with a rule spanning the
        measured window width (see :data:`FULL_WIDTH_RULE_MARKER`).
    """
    return _facade().FULL_WIDTH_RULE_MARKER


def image_manager_payload(paths: list[str], body: str) -> str:
    """Prefix an image-manager overlay body with absolute thumbnail paths."""
    return f"{_facade().IMAGE_MANAGER_PAYLOAD_MARKER}{_facade().json.dumps(paths)}\n{body}"

def _left_align_completion_footer_lines(
    footer_lines: list[str], target_width: int
) -> list[str]:
    """Keep packed project rows left-aligned beside the completion graph.

    Rows are already packed to the status area's measured width. Padding each
    row to that width keeps the graph at a fixed position while project names
    continue from the same left edge whenever the row wraps.
    """
    return [
        line
        + " " * max(target_width - len(_facade().notes_overlay_markup(line)[0]), 0)
        for line in footer_lines
    ]

def _is_completion_footer_line(line: str) -> bool:
    """Return whether ``line`` is a pre-packed completion-footer bar row.

    Footer bar rows are built by :func:`format_completion_footer` and carry one
    or more ``PROJECT_ROW_MARKER`` + ``RRGGBB`` project segments, each ending
    with the block gauge and ``NN% done/total`` run. The centered header line
    from :func:`format_completion_footer_header` is NOT recognized here — it is
    a single pre-centered line that must stay on its own row and pass through
    the formatter without being re-packed with the bar rows (see
    :data:`COMPLETION_FOOTER_HEADER_MARKER`).
    """
    if _facade().PROJECT_ROW_MARKER not in line:
        return False
    return _facade()._COMPLETION_GAUGE_RE.search(line) is not None

def note_first_line(text: str) -> str:
    """Return the first line of note text for browse-list rendering."""
    if not text:
        return ""
    return text.splitlines()[0]

def _hour_column(hour: float, width: int, duration: float = 24.0) -> int:
    """Return the absolute column of ``hour`` on a ``duration``-long axis.

    The plottable interior is columns ``1 .. width-2`` (the frame borders own
    column 0 and ``width-1``), so 0 h lands just inside the left border and
    ``duration`` h just inside the right.

    Args:
        hour: Axis position in hours, clamped to ``[0, duration]``.
        width: Full frame width including borders.
        duration: Active window length in hours.
    """
    span = max(float(duration), 1.0)
    inner = width - 2
    fraction = min(max(hour / span, 0.0), 1.0)
    return 1 + round(fraction * (inner - 1))

def _items_from_timeline_payload(line: str) -> list[TimelineItem] | None:
    """Decode a :func:`timeline_payload` line back into items, or ``None``.

    Accepts both the current object form (``{"d","h","i"}``) and the legacy
    bare list of items (treated as next-24h) so an in-flight overlay from an
    older checkout still expands.
    """
    frame = _facade()._frame_from_timeline_payload(line)
    if frame is None:
        return None
    return frame.items

def _frame_from_timeline_payload(line: str) -> TimelineFrame | None:
    """Decode a timeline payload into items plus window metadata, or ``None``.

    Args:
        line: A single overlay line, optionally prefixed by
            :data:`TIMELINE_PAYLOAD_MARKER`.

    Returns:
        A :class:`TimelineFrame`, or ``None`` when the line is not a payload
        or the JSON is malformed.
    """
    if not line.startswith(_facade().TIMELINE_PAYLOAD_MARKER):
        return None
    try:
        data = _facade().json.loads(line[len(_facade().TIMELINE_PAYLOAD_MARKER):])
        if isinstance(data, list):
            # Legacy payload: bare item list implied next 24h.
            items_data = data
            direction = _facade().TIMELINE_DEFAULT_DIRECTION
            hours = _facade().TIMELINE_DEFAULT_HOURS
        elif isinstance(data, dict):
            items_data = data.get("i", [])
            direction = str(data.get("d", _facade().TIMELINE_DEFAULT_DIRECTION))
            hours = int(data.get("h", _facade().TIMELINE_DEFAULT_HOURS))
        else:
            return None
        items = [
            _facade().TimelineItem(
                kind=entry["k"],
                start_hours=entry["s"],
                end_hours=entry["e"],
                start_label=entry["sl"],
                end_label=entry["el"],
                text=entry["t"],
            )
            for entry in items_data
        ]
        return _facade().TimelineFrame(items=items, direction=direction, hours=hours)
    except (ValueError, TypeError, KeyError):
        return None

def note_extra_line_count(text: str) -> int:
    """Return how many lines follow the first line in ``text``."""
    if not text:
        return 0
    return max(len(text.splitlines()) - 1, 0)

def note_extra_lines(text: str) -> list[str]:
    """Return every line after the first, trimmed for display expansion."""
    lines = text.splitlines()
    if len(lines) <= 1:
        return []
    return lines[1:]

def _measured_row_widths(
    lines: list[str],
    ages: dict[int, tuple[str, str, bool]],
    measure: Callable[[str], float],
) -> tuple[dict[int, float], float] | None:
    """Measure age-bearing rows in pixels with the helper's Pango context.

    Args:
        lines: Formatted overlay rows, in order.
        ages: Map of ``lines`` index to ``(text, row_prefix, is_history_time)``.
        measure: Callable returning the pixel width of a Pango markup string.

    Returns:
        ``(row pixel widths by index, pixel width of one space)``, or ``None``
        when measurement fails or returns a nonsense space width, so the caller
        can fall back to whole-cell padding.
    """
    try:
        space_px = float(measure(" " * _facade()._AGE_SPACE_PROBE_CELLS)) / _facade()._AGE_SPACE_PROBE_CELLS
        if space_px <= 0:
            return None
        widths = {
            index: float(measure(_facade().notes_overlay_markup(lines[index])[1]))
            for index in ages
        }
    except Exception:  # pragma: no cover - defensive: any Pango/markup failure
        _facade()._logger.warning("notes_display: age column measurement failed", exc_info=True)
        return None
    return widths, space_px


def notes_overlay_markup(display_text: str, *, trace: bool = True) -> tuple[str, str]:
    """Return marker-free text and safe Pango markup for an overlay payload.

    Rows prefixed with :data:`OVERDUE_ROW_MARKER` are colored red and rows
    prefixed with a :data:`PRIORITY_ROW_MARKERS` marker take that priority's
    color (high yellow-orange, medium greenish-yellow, low green). Rows prefixed
    with :data:`DEADLINE_BG_ROW_MARKER` (a note whose deadline is within the next
    day or already past) are wrapped in a low-opacity background wash whose color
    ramps green→red with the remaining time. Selected ``▶`` rows without a
    deadline wash receive a subtle blue background span; selected deadline
    rows keep the proximity wash and lighten it slightly so the caret selection is visible without
    replacing red/green urgency with flat blue. A project-tagged row's colored
    square is placed after the leading selection caret/indent (and after a
    leading pin glyph when present), so the ``▶`` caret stays in the leftmost
    column, a pin sits immediately right of the caret, and the square follows
    before the note text. Every row is HTML-escaped before being passed to
    ``Gtk.Label.set_markup``, preventing note content from being interpreted as
    markup.

    Parameters: display_text - formatted rows with optional private markers;
        trace - whether to write diagnostics to stdout.
    Returns: marker-free plain text and safe Pango markup.
    """
    if trace:
        print(f"display_text_chars={len(display_text)} trace={trace}")
    plain, markup = native.call("overlay_markup", quiet=not trace, text=display_text)
    if trace:
        print(f"plain_chars={len(plain)} markup_chars={len(markup)}")
    return plain, markup


def longest_selected_line(display_text: str) -> str | None:
    """Return the longest ``▶`` row in formatted overlay text, if any.

    Leading color markers are stripped so a selected overdue or prioritized row
    measures the same width as an unmarked one.
    """
    selected = [
        stripped
        for line in display_text.splitlines()
        for after_bg in (_facade()._split_deadline_bg_marker(line)[1],)
        for stripped in (_facade()._split_row_marker(after_bg)[1],)
        if stripped.startswith("▶ ")
    ]
    if not selected:
        return None
    return max(selected, key=len)

def horizontal_scroll_offset_for_selected_line(
    display_text: str,
    *,
    pixels_per_char: float,
    base_max_width_px: int,
    monitor_width_px: int,
) -> int:
    """Return the horizontal scroll offset for the selected ``▶`` row.

    The offset is always ``0`` so the ``▶`` marker stays at the left edge.
    Wide selected rows are truncated with an ellipsis (revealed via X-expand)
    instead of relying on horizontal scroll or widening the popup.

    Args:
        display_text: Overlay label text after :func:`format_notes_overlay_text`.
        pixels_per_char: Measured average character width from the GTK probe.
        base_max_width_px: Default monitor-derived overlay width cap.
        monitor_width_px: On-screen popup width cap (monitor width).

    Returns:
        Pixel offset for the horizontal :class:`Gtk.Adjustment` (always ``0``).
    """
    return 0

def _last_whitespace(text: str) -> int | None:
    for index in range(len(text) - 1, -1, -1):
        if text[index].isspace():
            return index + 1
    return None
