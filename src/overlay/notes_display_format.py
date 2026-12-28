"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): format.

The facade notes_display.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import sys
import threading
from ..native import review_module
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


_FORMAT_DEBUG = os.environ.get("KBW_DEBUG") == "1"


@cache
def _facade():
    """Return the facade module overlay.notes_display (lazy import avoids a cycle).

    Parameters: none.
    Returns: the overlay.notes_display module, which re-exports every name moved out of it.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"parameters=none", file=sys.stderr)
    result = _importlib.import_module(__package__ + "." + 'notes_display')
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

from .notes_display_TimelineItem import TimelineItem
from .notes_display_selected import TIMELINE_DEFAULT_DIRECTION, TIMELINE_DEFAULT_HOURS, _PROGRESS_BAR_WIDTH


def format_diff_stat_suffix(added: int | None, removed: int | None) -> str:
    """Return a trailing `` +60/-24`` marker for the uncommitted diff size.

    Shown on projects-menu rows and in each project's completion-footer segment
    so a repo-tagged project carries "how much uncommitted work is sitting
    here" at a glance. The added half renders green
    (:data:`DIFF_ADD_TEXT_COLOR`) and the removed half red
    (:data:`DIFF_DEL_TEXT_COLOR`), matching how every diff tool colors them; the
    ``/`` separator stays uncolored so the two runs read as one token without
    either color bleeding into the other.

    A clean checkout (``0`` added and ``0`` removed) renders nothing rather than
    a noisy ``+0/-0``, so the marker's presence alone means "there is pending
    work here". A zero on only one side is kept (``+60/-0``) because dropping it
    would make an addition-only diff ambiguous.

    Parameters: added - Added lines in the checkout's uncommitted diff, or ``None`` when
            the project has no repo tag / the path is not a readable checkout.
        removed: Removed lines in that same diff, or ``None``.

    Returns: `` {DIFF_ADD}+A{END}/{DIFF_DEL}-R{END}`` when either count is positive,
        otherwise an empty string so untagged and clean projects keep their
        historical row shape. The leading space stays outside the colored runs
        so the gap survives in the marker-free plain text.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"added={added} removed={removed}", file=sys.stderr)
    result = review_module().format_diff_stat_suffix(
        _facade(), added, removed,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

def format_dirty_worktree_tag(count: int | None) -> str:
    """Return a green `` [N]`` marker for how many checkouts hold pending edits.

    A project is rarely one checkout: its uncommitted work is spread over the
    task worktrees under the shared ``.worktrees`` store. The ``+A/-R`` marker
    beside this one is the *sum* across all of them, so this bracketed count
    says how many separate checkouts that sum came from — ``[5] +395/-49``
    reads as "five checkouts are being written in, 395 added lines between
    them". It renders green (:data:`DIFF_ADD_TEXT_COLOR`) to stay clear of the
    red unpushed-commit count it sits beside, and is placed immediately left of
    the diff marker it qualifies.

    Only counts of two or more render: a single dirty checkout is the ordinary
    case and a ``[1]`` on every row would be pure noise.

    Parameters: count - How many of the project's checkouts have uncommitted changes, or
            ``None`` when the project has no repo tag / is unreadable.

    Returns: `` {GREEN}[N]{END}`` when ``count >= 2``, otherwise an empty string. The
        leading space stays outside the colored run so the gap survives in the
        marker-free plain text.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"count={count}", file=sys.stderr)
    result = review_module().format_dirty_worktree_tag(
        _facade(), count,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

def format_default_monitor_label(monitor: int | None) -> str:
    """Return the red ``M#`` label for an auto-detected default monitor.

    Projects that never picked a monitor still open their agent terminals on
    the desktop's main monitor, and the projects menu says so on every row. The
    red run separates that automatic value from a monitor the user assigned,
    which stays in the normal row color.

    Parameters: monitor - 1-based main monitor number, or ``None`` when the desktop
            could not be probed.

    Returns: ``M#`` wrapped in the red FG markers, or ``""`` when ``monitor`` is
        ``None``. Markers are stripped by :func:`notes_overlay_markup`, so the
        plain-text rendering still reads ``M#``.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"monitor={monitor}", file=sys.stderr)
    result = review_module().format_default_monitor_label(
        _facade(), monitor,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

def format_visibility_indicator(visibility: str | None) -> str:
    """Return a colored ``[private]`` / ``[public]`` / ``[unknown]`` fragment.

    Shared by the Ctrl+Shift+P push preview, the post-push result body, and
    projects-menu rows so private vs public always use the same labels and
    distinct foreground colors. Unknown stays fail-closed (never styled as
    private). Untagged / unclassified callers pass ``None`` and get no marker.

    Parameters: visibility - ``"private"``, ``"public"``, or ``"unknown"``; any other
            value (including ``None``) yields an empty string.

    Returns: A leading-space-prefixed run wrapping ``[private]``, ``[public]``, or
        ``[unknown]`` in the matching FG markers, or ``""`` when visibility is
        missing / unrecognized. Markers are stripped by
        :func:`notes_overlay_markup` so plain text still shows the brackets.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"visibility={visibility}", file=sys.stderr)
    result = review_module().format_visibility_indicator(
        _facade(), visibility,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

def format_completion_footer(
    projects: list[tuple],
    *,
    width: int = _PROGRESS_BAR_WIDTH,
    max_line_chars: int = 200,
) -> list[str]:
    """Return footer lines with one completion bar per project, wrapped to width.

    Each project becomes one segment ``■ D - name  bar NN% done/total`` where
    ``D`` is the project's 1-10 quick-assign slot digit (10 shows as ``0``,
    matching the project submenu and the S/order-editor numbering), so the
    footer advertises the digit the user presses to filter (S+digit) or
    quick-tag (Ctrl+digit) that project. The square is the existing
    project-marker glyph, so it renders in the project color. The green/red
    `` +60/-24`` uncommitted-diff marker sits between the name and the gauge —
    itself preceded by a green `` [N]`` when those changes are spread over N
    checkouts — so the pending work reads next to the project it belongs to
    instead of trailing the whole segment. When the project tuple carries a
    positive unpushed-commit count, the segment then ends with `` (N)`` after
    the gauge run, followed by a muted `` ◷2h`` age marker when the tuple
    carries the seconds since that project's last commit. Projects with no
    tagged notes (``done == total == 0``) omit the hollow gauge entirely so
    empty bars do not pad space between real completion strips; name and any
    unpushed/diff/age markers still ship. Segments are packed onto a single
    row until the next one would overrun ``max_line_chars``; anything that
    does not fit spills onto the next row as a whole bar (names are never
    shortened), so a wide monitor shows every project on one line and a
    narrow one wraps.

    Parameters: projects - ``(slot, name, hex_color, percent, done, total)`` tuples in
            display order, optionally with a 7th ``unpushed`` element
            (``int | None``), an 8th ``label`` element (short external tag
            rendered left of the square in the project color; ``""`` for none),
            and a 9th ``commit_age`` element (``float | None`` seconds since
            the project's last commit; ``None`` renders no age marker), plus
            10th/11th ``diff_added``/``diff_removed`` elements (``int | None``
            lines in the project's uncommitted diff, summed across its
            worktrees; a clean or unavailable pair renders no ``+A/-R``
            marker), and a 12th ``dirty_worktrees`` element (``int | None``
            checkouts holding those changes; ``>= 2`` renders a green ``[N]``
            left of the diff marker).
            ``slot`` is the 1-based quick-assign position (1-10) and
            ``hex_color`` is ``RRGGBB``. The name travels as ordinary text after
            the colored square. ``unpushed`` is local commits ahead of the
            remote-tracking branch; only ``N > 0`` appends `` (N)``.
        width: Gauge width in cells.
        max_line_chars: Soft cap on characters per footer row before wrapping.

    Returns: A list of footer lines (empty when there are no projects).
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"projects=<private> width={width} max_line_chars={max_line_chars}", file=sys.stderr)
    result = review_module().format_completion_footer(
        _facade(), projects, width, max_line_chars,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result

def format_completion_footer_header(
    unpushed_total: int,
    *,
    total_done: int,
    total_total: int,
    block_width: int,
    public_unpushed_total: int = 0,
    off_main_total: int = 0,
    width: int = _PROGRESS_BAR_WIDTH,
    auto_push_disabled: bool = False,
) -> str | None:
    """Return the centered top completion-footer header line, or ``None``.

    The header carries the aggregate projects progress
    (``TOTAL bar NN% done/total``) when any visible project has tagged notes
    (``total_total > 0``); a hollow ``TOTAL … 0% 0/0`` bar is omitted so empty
    progress does not pad the strip. A red ``unpushed N | P``
    counter sits to its left when local commits are ahead of their
    remote-tracking branch. The first count excludes known public repositories;
    ``off main`` independently reports commits outside local ``main``/``master``.
    The header is omitted only when there are no projects at all
    (``block_width < 1``).

    The header is centered against ``block_width`` — the visible width of the
    per-project bars block below it (the longest packed bar row, not the full
    monitor wrap budget) — so the midpoint of the header line lands on the
    midpoint of the bars block rather than drifting toward the monitor's right
    edge when only a few projects are shown.

    Parameters: unpushed_total - nonpublic ahead commits; total_done - done tasks;
        total_total - all tasks; block_width - existing header width;
        public_unpushed_total - public ahead commits; off_main_total - branch commits;
        width - gauge cells; auto_push_disabled - show disabled badge in left padding.
    Returns: marked centered header, or None when there is no header content.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"unpushed_total={unpushed_total} total_done={total_done} total_total={total_total} block_width={block_width} public_unpushed_total={public_unpushed_total} off_main_total={off_main_total} width={width} auto_push_disabled={auto_push_disabled}", file=sys.stderr)
    result = review_module().format_completion_footer_header(
        _facade(), unpushed_total, total_done, total_total, block_width, public_unpushed_total, off_main_total, width, auto_push_disabled,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

def format_daily_box(items: list[tuple[str, bool]]) -> str:
    """Return the right-side daily-task box text.

    Each task is prefixed with its 1-9/0 numpad slot digit; tasks already done
    for the day carry :data:`DONE_ROW_MARKER` so they render struck through in
    place. The word ``DAILY`` never appears — only the task text.

    Parameters: items - ``(text, done)`` pairs in stable slot order (max ten shown).

    Returns: A newline-joined overlay payload for the daily box.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"items=<private>", file=sys.stderr)
    result = review_module().format_daily_box(
        _facade(), items,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result

def format_event_timeline(
    items: list[TimelineItem],
    width: int | None = None,
    *,
    direction: str = TIMELINE_DEFAULT_DIRECTION,
    hours: int = TIMELINE_DEFAULT_HOURS,
    show_empty: bool = False,
) -> str:
    """Return the rolling event calendar as a framed, full-width overlay block.

    The block is one box: a titled top border (with the event/deadline counts
    and the active window name), an hour-number row and a ``┬`` ruler scaled to
    the window duration (0 h left, mid middle, duration h right), then each item
    as its own little box — marker + time on the border and the note title
    inside — placed on the 0..duration axis and packed into non-overlapping
    lanes, and a closing border. It is exactly ``width`` characters wide so it
    matches the notes window.

    Parameters: items - :class:`TimelineItem` values already filtered to the active
            window and sorted oldest-or-soonest first on the placement axis.
        width: Character width to render at (the notes-window budget). Falls
            back to :data:`TIMELINE_DEFAULT_WIDTH` and is floored at
            :data:`TIMELINE_MIN_WIDTH`.
        direction: ``"next"`` or ``"past"`` — selects the frame title.
        hours: Window length in hours — selects the ruler scale and title.
        show_empty: When True and ``items`` is empty, still draw a titled empty
            frame (used when the user has cycled to an empty window).

    Returns: A newline-joined overlay payload, or ``""`` when there are no items and
        ``show_empty`` is False.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"items=<private> width={width} direction={direction} hours={hours} show_empty={show_empty}", file=sys.stderr)
    result = review_module().format_event_timeline(
        _facade(), items, width, direction, hours, show_empty,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result

def format_extra_lines_hint(extra_lines: int) -> str:
    """Return a compact ``+N lines`` hint for multiline notes.
    Parameters: extra_lines - hidden line count.
    Returns: hint text or an empty string.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"extra_lines={extra_lines}", file=sys.stderr)
    result = review_module().format_extra_lines_hint(
        extra_lines,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result

def format_notes_overlay_text(
    raw: str,
    wrap_char_count: int,
    measure: Callable[[str], float] | None = None,
) -> str:
    """Format browse-list overlay text for display.

    List rows (``▶`` and two-space-indented) are shown as single lines that run
    until the width budget — roughly the end of the monitor — and are then cut
    with an ellipsis. An expanded selected row (``▶⤷``, toggled with X) instead
    continues its full text on wrapped lines below the marker. Headers and
    hints wrap like other overlay text, and the ``x-expand`` hint token is
    removed when the selected row already fits, so the expand action is only
    offered when there is hidden text to reveal.

    Leading private-use prefixes are stripped before wrap classification so
    ``▶`` / ``▶⤷`` / indent detection still works, then re-applied to the
    produced lines: overdue/priority markers and the deadline-background
    wash (marker + six hex digits) ride on every wrapped line so color and
    wash span every continuation; the project square stays first-line-only.

    Parameters: raw - Multi-line overlay payload from :meth:`NotesModeController._render_view`.
        wrap_char_count: Maximum characters per line.
        measure: Optional callable returning the pixel width of a Pango markup
            string (the GTK helper owns the only real Pango context). When
            given, the right-aligned age column is aligned on exact pixels
            instead of whole monospace cells.

    Returns: The display string shown in the GTK overlay label.
    """
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print(f"raw=<private> wrap_char_count={wrap_char_count} measure=<private>", file=sys.stderr)
    result = review_module().format_notes_overlay_text(
        _facade(), raw, wrap_char_count, measure,
    )
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result
