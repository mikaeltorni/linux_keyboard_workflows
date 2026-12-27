"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display_selected.py (SRP split): part1.

The facade notes_display_selected.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import sys
import threading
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
    COMMIT_GRID_STAR_DIGITS,
    COMMIT_GRID_STAR_LEFT_PAD,
    COMMIT_GRID_LABEL_STRIDE,
)
from functools import cache
import importlib as _importlib


_DISPLAY_DEBUG = os.environ.get("KBW_DEBUG") == "1"

@cache
def _facade():
    """Return the facade module overlay.notes_display (lazy import avoids a cycle).

    Parameters: none.
    Returns: the overlay.notes_display module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_display')

from .notes_display_selected_part0 import AGE_SUFFIX_END, AGE_SUFFIX_MARKER, AGE_TEXT_COLOR, COMMIT_AGE_FG_END, COMMIT_AGE_FG_MARKER, COMMIT_AGE_TEXT_COLOR, DIFF_ADD_FG_END, DIFF_ADD_FG_MARKER, DIFF_ADD_TEXT_COLOR, DIFF_DEL_FG_END, DIFF_DEL_FG_MARKER, DIFF_DEL_TEXT_COLOR, FORK_FG_END, FORK_FG_MARKER, FORK_TEXT_COLOR, HISTORY_TIMESTAMP_FG_END, HISTORY_TIMESTAMP_FG_MARKER, HISTORY_TIMESTAMP_TEXT_COLOR, PRIVATE_VIS_FG_END, PRIVATE_VIS_FG_MARKER, PRIVATE_VIS_TEXT_COLOR, PUBLIC_VIS_FG_END, PUBLIC_VIS_FG_MARKER, PUBLIC_VIS_TEXT_COLOR, RED_FG_END, RED_FG_MARKER, REVIEW_PENDING_FG_END, REVIEW_PENDING_FG_MARKER, REVIEW_PENDING_TEXT_COLOR, REVIEW_REVIEWED_FG_END, REVIEW_REVIEWED_FG_MARKER, REVIEW_REVIEWED_TEXT_COLOR, STAR_FG_END, STAR_FG_MARKER, STAR_TEXT_COLOR, UNKNOWN_VIS_FG_END, UNKNOWN_VIS_FG_MARKER, UNKNOWN_VIS_TEXT_COLOR, UNPUSHED_TEXT_COLOR, WINDOW_FOCUS_FG_END, WINDOW_FOCUS_FG_MARKER, WINDOW_FOCUS_TEXT_COLOR


def _split_tag_segments(line: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Replace inline ``TAG_ROW_MARKER`` segments with placeholders.

    A tag is ``TAG_ROW_MARKER`` + six ``RRGGBB`` hex digits + name +
    :data:`TAG_NAME_TERMINATOR`, and may appear anywhere in the row (between the
    project square and the bell, or trailing). Walk the line left to right,
    copying ordinary text and swapping each tag segment for a unique placeholder
    so the rest of the markup pipeline can treat tags as opaque units.

    Parameters: line - One overlay row containing zero or more inline tag segments.

    Returns: ``(body, tags)`` where ``body`` is ``line`` with each segment replaced
        by a distinct placeholder, and ``tags`` is the ordered list of
        ``(placeholder, hex_color, name, is_badge)`` tuples — ``is_badge`` is
        True for :data:`AGENT_BADGE_MARKER` segments (rendered bold) and False
        for plain tags (rendered cursive). A marker with fewer than six
        following hex digits (or missing terminator) is treated as a stray glyph
        and copied through as text rather than producing a malformed token.
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"line=<private>", file=sys.stderr)
    # Most browse rows have no tags. Skip the Python scan entirely there.
    display = _facade()
    if display.TAG_ROW_MARKER not in line and display.AGENT_BADGE_MARKER not in line:
        result = line, []
        if _DISPLAY_DEBUG and not threading.current_thread().daemon:
            print("result=<private display>", file=sys.stderr)
        return result
    markers = (display.TAG_ROW_MARKER, display.AGENT_BADGE_MARKER)
    tags: list[tuple[str, str, str, bool]] = []
    parts: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] in markers:
            body = line[i + 1 :]
            if len(body) >= 6 and display._HEX_RE.match(body[:6]):
                hex_color = body[:6]
                rest = body[6:]
                term = rest.find(display.TAG_NAME_TERMINATOR)
                if term != -1:
                    name = rest[:term]
                    placeholder = f"\x00TAG{len(tags)}\x00"
                    is_badge = line[i] == display.AGENT_BADGE_MARKER
                    tags.append((placeholder, hex_color, name, is_badge))
                    parts.append(placeholder)
                    i += 1 + 6 + len(name) + 1
                    continue
        parts.append(line[i])
        i += 1
    result = "".join(parts), tags
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print("result=<private display>", file=sys.stderr)
    return result

# Inline colored-foreground runs carried on completion-footer rows. Each run is
# ``start`` + content + ``end``; the GTK boundary strips the markers and wraps
# the content in a Pango span using the mapped color. Red marks unpushed-commit
# counts (the per-project ``(N)`` suffix and the ``UNPUSHED COMMITS: N`` header).
# Extend this map to add another colored run rather than forking a second walker.
_FG_RUN_COLORS: dict[str, tuple[str, str]] = {
    REVIEW_PENDING_FG_MARKER: (REVIEW_PENDING_FG_END, REVIEW_PENDING_TEXT_COLOR),
    REVIEW_REVIEWED_FG_MARKER: (REVIEW_REVIEWED_FG_END, REVIEW_REVIEWED_TEXT_COLOR),
    RED_FG_MARKER: (RED_FG_END, UNPUSHED_TEXT_COLOR),
    PRIVATE_VIS_FG_MARKER: (PRIVATE_VIS_FG_END, PRIVATE_VIS_TEXT_COLOR),
    PUBLIC_VIS_FG_MARKER: (PUBLIC_VIS_FG_END, PUBLIC_VIS_TEXT_COLOR),
    UNKNOWN_VIS_FG_MARKER: (UNKNOWN_VIS_FG_END, UNKNOWN_VIS_TEXT_COLOR),
    COMMIT_AGE_FG_MARKER: (COMMIT_AGE_FG_END, COMMIT_AGE_TEXT_COLOR),
    AGE_SUFFIX_MARKER: (AGE_SUFFIX_END, AGE_TEXT_COLOR),
    HISTORY_TIMESTAMP_FG_MARKER: (HISTORY_TIMESTAMP_FG_END, HISTORY_TIMESTAMP_TEXT_COLOR),
    WINDOW_FOCUS_FG_MARKER: (WINDOW_FOCUS_FG_END, WINDOW_FOCUS_TEXT_COLOR),
    DIFF_ADD_FG_MARKER: (DIFF_ADD_FG_END, DIFF_ADD_TEXT_COLOR),
    DIFF_DEL_FG_MARKER: (DIFF_DEL_FG_END, DIFF_DEL_TEXT_COLOR),
    STAR_FG_MARKER: (STAR_FG_END, STAR_TEXT_COLOR),
    FORK_FG_MARKER: (FORK_FG_END, FORK_TEXT_COLOR),
}

# Most text between foreground spans is ordinary prose. Locate only the
# start markers, keeping the paired end and color in the existing map.
_FG_START = re.compile("[" + re.escape("".join(_FG_RUN_COLORS)) + "]")


def _split_fg_segments(line: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Replace inline colored-foreground runs with placeholders, keeping color.

    A colored run is one of the :data:`_FG_RUN_COLORS` start markers + content +
    its paired end marker, and may appear anywhere in a row (the per-project
    ``(N)`` unpushed suffix and the centered ``UNPUSHED COMMITS: N`` counter).
    Walk the line left to right, copying
    ordinary text and swapping each colored run for a unique placeholder so the
    rest of the markup pipeline can treat the run as an opaque unit. The markers
    are non-printing, so the placeholder replaces only the markers; the visible
    ``content`` is re-inserted into the plain text unchanged and wrapped in a
    Pango span of the run's color for the markup.

    Parameters: line - One overlay row containing zero or more inline colored runs.

    Returns: ``(body, runs)`` where ``body`` is ``line`` with each colored run
        replaced by a distinct placeholder, and ``runs`` is the ordered list of
        ``(placeholder, content, color)`` tuples. A start marker without its
        matching end marker is treated as a stray glyph and copied through as
        text rather than producing a malformed token.
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"line=<private>", file=sys.stderr)
    colors = _facade()._FG_RUN_COLORS
    runs: list[tuple[str, str, str]] = []
    parts: list[str] = []
    offset = 0
    for match in _FG_START.finditer(line):
        if match.start() < offset:
            continue
        end_marker, color = colors[match.group()]
        end = line.find(end_marker, match.end())
        if end == -1:
            continue
        placeholder = f"\x00FG{len(runs)}\x00"
        runs.append((placeholder, line[match.end():end], color))
        parts.extend((line[offset:match.start()], placeholder))
        offset = end + 1
    if not runs:
        result = line, []
        if _DISPLAY_DEBUG and not threading.current_thread().daemon:
            print("result=<private display>", file=sys.stderr)
        return result
    parts.append(line[offset:])
    result = "".join(parts), runs
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print("result=<private display>", file=sys.stderr)
    return result

_HEX_RE = re.compile(r"^[0-9a-fA-F]{6}$")

# Horizontal padding inside the overlay box (matches CSS padding 4px + 8px each side).
_OVERLAY_HORIZONTAL_PADDING_PX = 16

# Emoji planes whose glyphs the monospace fallback font draws two cells wide
# even when Unicode still classifies them as narrow (e.g. U+1F5BC 🖼).
_EMOJI_WIDE_RANGE = (0x1F300, 0x1FAFF)

# Variation selector 16 requests the emoji (double-width) presentation of the
# character it follows.
_EMOJI_PRESENTATION_SELECTOR = "️"

# Gutter between two packed catalog columns, wide enough that a checkmark at
# the end of one cell never touches the next cell's color square.
_CATALOG_COLUMN_GUTTER = 3

def _split_deadline_bg_marker(line: str) -> tuple[str, str]:
    """Split a leading deadline-background prefix off an overlay row.

    Parameters: line - One overlay row that may start with
            :data:`DEADLINE_BG_ROW_MARKER` followed by six ``RRGGBB`` hex digits.

    Returns: A ``(hex_color, remainder)`` pair; ``hex_color`` is empty for rows
        without a deadline-background prefix. A marker with fewer than six
        following hex digits is treated as stray text and left in place.
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"line=<private>", file=sys.stderr)
    if line.startswith(_facade().DEADLINE_BG_ROW_MARKER) and len(line) >= 1 + _facade()._DEADLINE_HEX_LEN:
        candidate = line[1 : 1 + _facade()._DEADLINE_HEX_LEN]
        if _facade()._HEX_RE.match(candidate):
            result = candidate, line[1 + _facade()._DEADLINE_HEX_LEN :]
            if _DISPLAY_DEBUG and not threading.current_thread().daemon:
                print("result=<private display>", file=sys.stderr)
            return result
    result = "", line
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print("result=<private display>", file=sys.stderr)
    return result

def _split_project_marker(line: str) -> tuple[str, str, str]:
    """Split a leading project color prefix off an overlay row.

    Parameters: line - One overlay row that may start with :data:`PROJECT_ROW_MARKER`
            followed by six ``RRGGBB`` hex digits.

    Returns: A ``(hex_color, label, remainder)`` triple; ``hex_color`` and ``label``
        are empty for rows without a project prefix, and ``label`` is empty when
        the prefix carries a color square but no external tag.
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"line=<private>", file=sys.stderr)
    if line.startswith(_facade().PROJECT_ROW_MARKER) and len(line) >= 1 + _facade()._PROJECT_HEX_LEN:
        hex_color = line[1 : 1 + _facade()._PROJECT_HEX_LEN]
        rest = line[1 + _facade()._PROJECT_HEX_LEN :]
        if rest.startswith(_facade().PROJECT_LABEL_MARKER):
            end = rest.find(_facade().PROJECT_LABEL_MARKER, len(_facade().PROJECT_LABEL_MARKER))
            if end != -1:
                result = (
                    hex_color,
                    rest[len(_facade().PROJECT_LABEL_MARKER) : end],
                    rest[end + len(_facade().PROJECT_LABEL_MARKER) :],
                )
                if _DISPLAY_DEBUG and not threading.current_thread().daemon:
                    print("result=<private display>", file=sys.stderr)
                return result
        result = hex_color, "", rest
        if _DISPLAY_DEBUG and not threading.current_thread().daemon:
            print("result=<private display>", file=sys.stderr)
        return result
    result = "", "", line
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print("result=<private display>", file=sys.stderr)
    return result

def _split_row_marker(line: str) -> tuple[str, str]:
    """Split a leading color marker (overdue or priority) off an overlay row.

    Parameters: line - One overlay row that may start with a private-use marker.

    Returns: A ``(marker, remainder)`` pair; ``marker`` is empty for plain rows.
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"line=<private>", file=sys.stderr)
    if line and line[0] in _facade()._MARKER_COLORS:
        result = line[0], line[1:]
        if _DISPLAY_DEBUG and not threading.current_thread().daemon:
            print("result=<private display>", file=sys.stderr)
        return result
    result = "", line
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print("result=<private display>", file=sys.stderr)
    return result

def _split_inline_project_segments(
    line: str,
) -> tuple[str, list[tuple[str, str, str]]]:
    """Replace every inline ``PROJECT_ROW_MARKER`` + ``RRGGBB`` run with a placeholder.

    Unlike :func:`_split_project_marker`, which strips the single leading
    project prefix on a note row, this pass replaces *every* remaining
    ``PROJECT_ROW_MARKER`` + six-hex-digit group with a unique placeholder so
    several colored squares can land on one overlay row. The completion footer
    packs one bar per project onto the same line (``■ alpha  …  ■ beta  …``),
    and without this pass only the first project square renders; the 2nd/3rd/4th
    leak through as the raw ``RRGGBB`` hex digits glued onto the project name
    (a "numberletter" blob), because the markup pass's leading-marker strip
    only handles the first one.

    Parameters: line - One overlay row that may carry zero or more inline
            ``PROJECT_ROW_MARKER`` + ``RRGGBB`` runs (after any leading
            project marker has already been split off by
            :func:`_split_project_marker`).

    Returns: ``(body, projects)`` where ``body`` is ``line`` with each project
        run replaced by a distinct placeholder, and ``projects`` is the ordered
        list of ``(placeholder, hex_color, label)`` triples (``label`` is the
        optional external tag carried in :data:`PROJECT_LABEL_MARKER`
        delimiters, or ``""``). A marker with fewer than six following hex
        digits is treated as a stray glyph and copied through as text rather
        than producing a malformed token.
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"line=<private>", file=sys.stderr)
    display = _facade()
    if display.PROJECT_ROW_MARKER not in line:
        result = line, []
        if _DISPLAY_DEBUG and not threading.current_thread().daemon:
            print("result=<private display>", file=sys.stderr)
        return result
    projects: list[tuple[str, str, str]] = []
    parts: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == display.PROJECT_ROW_MARKER and i + 1 + display._PROJECT_HEX_LEN <= n:
            body = line[i + 1 :]
            if display._HEX_RE.match(body[:display._PROJECT_HEX_LEN]):
                hex_color = body[:display._PROJECT_HEX_LEN]
                rest = body[display._PROJECT_HEX_LEN:]
                label = ""
                consumed = 1 + display._PROJECT_HEX_LEN
                if rest.startswith(display.PROJECT_LABEL_MARKER):
                    end = rest.find(
                        display.PROJECT_LABEL_MARKER, len(display.PROJECT_LABEL_MARKER)
                    )
                    if end != -1:
                        label = rest[len(display.PROJECT_LABEL_MARKER) : end]
                        consumed += end + len(display.PROJECT_LABEL_MARKER)
                placeholder = f"\x00PROJ{len(projects)}\x00"
                projects.append((placeholder, hex_color, label))
                parts.append(placeholder)
                i += consumed
                continue
        parts.append(line[i])
        i += 1
    result = "".join(parts), projects
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print("result=<private display>", file=sys.stderr)
    return result


def sticky_popup_size(
    previous_size: tuple[int, int] | None,
    natural_size: tuple[int, int],
) -> tuple[int, int]:
    """Return the popup size to hold while the browse popup stays visible.

    While the popup is on screen it may grow to fit new content but never
    shrinks: arrowing through notes re-renders the label per note, and
    snapping the toplevel to each note's natural size made the window
    shrink/grow (and re-centre) on every key press. Holding the largest size
    seen keeps the window still for the whole browse session.

    Parameters: previous_size - Size held so far, or None when the popup was just
            (re)shown — which snaps it to the fresh content's natural size.
        natural_size: Natural ``(width, height)`` of the current content.

    Returns: The ``(width, height)`` to enforce as the window's minimum size.
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"previous_size={previous_size} natural_size={natural_size}", file=sys.stderr)
    natural_w = max(int(natural_size[0]), 1)
    natural_h = max(int(natural_size[1]), 1)
    if previous_size is None:
        result = (natural_w, natural_h)
        if _DISPLAY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    result = (
        max(int(previous_size[0]), natural_w),
        max(int(previous_size[1]), natural_h),
    )
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

def selected_line_start_visible_in_viewport(horizontal_scroll_offset: int) -> bool:
    """Return whether the ``▶`` marker at the label's left edge is in view.

    Parameters: horizontal_scroll_offset - Current horizontal scroll offset in pixels.

    Returns: True when the viewport includes column zero (the marker column).
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"horizontal_scroll_offset={horizontal_scroll_offset}", file=sys.stderr)
    result = int(horizontal_scroll_offset) <= 0
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

def selected_line_visible_in_viewport(
    display_text: str,
    *,
    pixels_per_char: float,
    base_max_width_px: int,
    monitor_width_px: int,
    horizontal_scroll_offset: int = 0,
) -> bool:
    """Return whether the full selected ``▶`` row fits in the visible viewport.

    Both the ``▶`` marker at the left edge and the note tail must lie inside
    ``[offset, offset + window]``. When the line is wider than the viewport
    this is impossible at any single offset.

    Parameters: display_text - Overlay label text after formatting.
        pixels_per_char: Measured average character width from the GTK probe.
        base_max_width_px: Default monitor-derived overlay width cap.
        monitor_width_px: On-screen popup width cap (monitor width).
        horizontal_scroll_offset: Current horizontal scroll offset in pixels.

    Returns: True when the entire selected row is visible without horizontal scroll.
    """
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(f"display_text=<private> pixels_per_char={pixels_per_char} base_max_width_px={base_max_width_px} monitor_width_px={monitor_width_px} horizontal_scroll_offset={horizontal_scroll_offset}", file=sys.stderr)
    line_width = _facade().selected_line_width_px(
        display_text,
        pixels_per_char=pixels_per_char,
    )
    if line_width is None:
        result = True
        if _DISPLAY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    content = _facade().required_content_width_px(
        display_text,
        pixels_per_char=pixels_per_char,
        base_max_width_px=base_max_width_px,
    )
    window = _facade().notes_overlay_window_width_px(
        display_text,
        content,
        monitor_width_px,
        pixels_per_char=pixels_per_char,
    )
    offset = int(horizontal_scroll_offset)
    result = offset <= 0 and offset + window >= line_width
    if _DISPLAY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result
