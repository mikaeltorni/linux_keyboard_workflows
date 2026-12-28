"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): format.

The facade notes_display.py re-exports these names so existing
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
    if added is None or removed is None:
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    try:
        add_count = int(added)
        del_count = int(removed)
    except (TypeError, ValueError):
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    # Negative counts cannot come from --numstat; treat them as unusable input
    # rather than rendering a "+-3".
    if add_count < 0 or del_count < 0:
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    if add_count == 0 and del_count == 0:
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    result = (
        f" {_facade().DIFF_ADD_FG_MARKER}+{add_count}{_facade().DIFF_ADD_FG_END}"
        f"/{_facade().DIFF_DEL_FG_MARKER}-{del_count}{_facade().DIFF_DEL_FG_END}"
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
    if count is None:
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    try:
        total = int(count)
    except (TypeError, ValueError):
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    if total < 2:
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    result = f" {_facade().DIFF_ADD_FG_MARKER}[{total}]{_facade().DIFF_ADD_FG_END}"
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
    if monitor is None:
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    result = f"{_facade().RED_FG_MARKER}M{monitor}{_facade().RED_FG_END}"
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
    if visibility == "private":
        result = (
            f" {_facade().PRIVATE_VIS_FG_MARKER}[private]{_facade().PRIVATE_VIS_FG_END}"
        )
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    if visibility == "public":
        result = (
            f" {_facade().PUBLIC_VIS_FG_MARKER}[public]{_facade().PUBLIC_VIS_FG_END}"
        )
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    if visibility == "unknown":
        result = (
            f" {_facade().UNKNOWN_VIS_FG_MARKER}[unknown]{_facade().UNKNOWN_VIS_FG_END}"
        )
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    result = ""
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
    if not projects:
        result = []
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return result
    segments: list[str] = []
    for project in projects:
        label = ""
        commit_age = None
        diff_added = None
        diff_removed = None
        dirty_worktrees = None
        if len(project) >= 12:
            dirty_worktrees = project[11]
        if len(project) >= 11:
            diff_added, diff_removed = project[9], project[10]
        if len(project) >= 9:
            commit_age = project[8]
        if len(project) >= 8:
            slot, name, hex_color, percent, done, total, unpushed, label = project[:8]
        elif len(project) >= 7:
            slot, name, hex_color, percent, done, total, unpushed = project[:7]
        else:
            slot, name, hex_color, percent, done, total = project[:6]
            unpushed = None
        # Hollow 0/0 gauges used to ride on every empty project and pad the
        # packed strip with empty bars between real ones — reuse the bar helper
        # only when there is something to complete.
        try:
            done_count = int(done)
            total_count = int(total)
        except (TypeError, ValueError):
            done_count = total_count = 0
        has_progress = total_count > 0 or done_count > 0
        run = (
            _facade().format_completion_text(percent, done_count, total_count, width=width)
            if has_progress
            else ""
        )
        # Slots count 1-20 in the label even though the 0 key types slots
        # 10 and 20; the row number must match what the menus show.
        digit = _facade().slot_display_number(slot - 1, banks=2) or str(slot)
        suffix = _facade().format_unpushed_suffix(unpushed)
        age_suffix = _facade().format_commit_age_suffix(commit_age)
        diff_suffix = _facade().format_diff_stat_suffix(diff_added, diff_removed)
        worktree_suffix = _facade().format_dirty_worktree_tag(dirty_worktrees)
        gauge_gap = f"  {run}" if run else ""
        segments.append(
            f"{_facade().project_row_prefix(hex_color, label)}{digit} - {name}"
            f"{worktree_suffix}{diff_suffix}{gauge_gap}{suffix}{age_suffix}"
        )
    result = _facade()._pack_completion_footer_segments(segments, max_line_chars)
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
    if block_width < 1:
        result = None
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    # Each cluster is (rendered_with_markers, visible_len); markers are
    # non-printing so they never count toward the centered visible width.
    clusters: list[tuple[str, int]] = []
    if unpushed_total > 0 or public_unpushed_total > 0:
        counter = f"unpushed {unpushed_total} | {public_unpushed_total}"
        # Keep the independent off-main count beside the unpushed counts.
        if off_main_total > 0:
            counter = f"{counter} off main: {off_main_total}"
        clusters.append((f"{_facade().RED_FG_MARKER}{counter}{_facade().RED_FG_END}", len(counter)))
    elif off_main_total > 0:
        counter = f"OFF MAIN/MASTER: {off_main_total}"
        clusters.append((f"{_facade().RED_FG_MARKER}{counter}{_facade().RED_FG_END}", len(counter)))
    if total_total > 0:
        percent = round(100 * total_done / total_total)
        progress = _facade().format_completion_text(
            percent, total_done, total_total, width=width
        )
        total_run = f"TOTAL {progress}"
        clusters.append((total_run, len(total_run)))
    if not clusters:
        # No counters and no TOTAL progress (every project empty) — nothing to
        # center above the bars block.
        result = None
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    core = _facade()._HEADER_CLUSTER_SEP.join(rendered for rendered, _ in clusters)
    visible_len = sum(vis for _, vis in clusters) + len(_facade()._HEADER_CLUSTER_SEP) * (
        len(clusters) - 1
    )
    # Visible width excludes the non-printing color markers; the leading padding
    # centers the visible run within ``block_width`` so the header's midpoint
    # lands exactly on ``block_width // 2``. The ``+ 1`` before the floor
    # division corrects the off-by-one from double floor division so
    # ``pad + visible_len // 2 == block_width // 2`` for both even and odd
    # widths. When the header is wider than the block it starts at the left
    # edge (no padding).
    result = _facade()._position_completion_header(core, block_width, visible_len, auto_push_disabled)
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
    lines = ["★ daily"]
    for index, (text, done) in enumerate(items[:_facade().MAX_DAILY_SLOTS]):
        row = f"{_facade().DAILY_SLOT_DIGITS[index]} {text}"
        lines.append(_facade().DONE_ROW_MARKER + row if done else row)
    result = "\n".join(lines)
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
    if not items and not show_empty:
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return result
    frame_width = max(
        int(width) if width is not None else _facade().TIMELINE_DEFAULT_WIDTH,
        _facade().TIMELINE_MIN_WIDTH,
    )
    duration = max(int(hours), 1)
    event_count = sum(1 for item in items if item.kind == "event")
    summary = _facade()._timeline_summary(event_count, len(items) - event_count)
    # One lane (a three-row box) per item, in axis order, so the block height
    # is deterministic (see :func:`timeline_line_count`) and the notes list can
    # reserve exactly the right number of rows before the helper renders.
    shown = items[:_facade().TIMELINE_MAX_LANES]
    overflow = len(items) - len(shown)
    lines = [
        _facade()._timeline_top_border(
            summary, frame_width, direction=direction, hours=duration
        ),
        _facade()._timeline_hour_labels(frame_width, duration),
        _facade()._timeline_ruler(frame_width, duration),
    ]
    for item in shown:
        box = _facade()._build_event_box(item, frame_width, duration)
        lines.extend(_facade()._timeline_lane_rows([box], frame_width))
    if overflow:
        note = f" … +{overflow} more not shown "
        inner = [" "] * (frame_width - 2)
        _facade()._timeline_write(inner, note, 1)
        lines.append(_facade()._timeline_frame_row("".join(inner), left=_facade()._BOX_V, right=_facade()._BOX_V))
    lines.append(_facade()._BOX_BL + _facade()._BOX_H * (frame_width - 2) + _facade()._BOX_BR)
    result = "\n".join(lines)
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
    if extra_lines <= 0:
        result = ""
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    suffix = "line" if extra_lines == 1 else "lines"
    result = f"+{extra_lines} {suffix}"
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
    if not raw or wrap_char_count < 1:
        result = raw
        if _FORMAT_DEBUG and not threading.current_thread().daemon:
            print("result=<private>", file=sys.stderr)
        return result

    lines: list[str] = []
    # Pending right-aligned suffixes: index of the row's last line ->
    # (text, row prefix for a spill line, history timestamp flag). Attached once
    # the widest suffix-bearing row is known (see :func:`_apply_age_column`).
    acc_labels = {}
    ages: dict[int, tuple[str, str, bool]] = {}
    selected_needs_expand = False
    # Commit-graph payload seen on the line before a footer block, consumed by
    # whichever footer branch runs next (see
    # :func:`_compose_completion_footer_with_graph`).
    pending_commit_graph: _facade().ActivityCountMaps | None = None
    pending_runtime: dict[str, _facade().ActivityRuntimeCell] = {}
    paragraphs = raw.split("\n")
    index = 0
    while index < len(paragraphs):
        paragraph = paragraphs[index]
        # A bare rule marker expands to a rule exactly the window width, which
        # pins the popup open at the full monitor width for submenus that would
        # otherwise shrink to their longest row (see :func:`full_width_rule`).
        if paragraph == _facade().FULL_WIDTH_RULE_MARKER:
            lines.append(_facade()._FULL_WIDTH_RULE_GLYPH * wrap_char_count)
            index += 1
            continue
        # The workspace separator is the same width-measured expansion, kept as
        # a dashed rule and re-prefixed with its own marker so the markup pass
        # paints the whole row light blue (see :data:`WORKSPACE_TOP_RULE_MARKER`).
        if paragraph == _facade().WORKSPACE_TOP_RULE_MARKER:
            lines.append(
                _facade().WORKSPACE_TOP_RULE_MARKER
                + _facade()._workspace_top_rule_text(wrap_char_count)
            )
            index += 1
            continue
        # The pinned event calendar ships as a one-line JSON payload (only
        # this process knows the real monospace width); expand it into the
        # full-width framed box here, at ``wrap_char_count``, so its lines are
        # exactly the window width and never wrapped or truncated below. The
        # payload carries the active past/next window so title and scale match.
        # The compose project/model catalogs ship as a one-line cell payload for
        # the same reason as the timeline: only this process knows the window's
        # real character budget, so the grid is packed here, at
        # ``wrap_char_count``, and fills the width the hint line already claims.
        # The commit-activity graph ships as a one-line payload immediately
        # before the footer block, for the same reason as the catalog: only this
        # process knows the real ``wrap_char_count``, so only here can the grid
        # be measured against the width left over beside the bars. Buffer it and
        # emit nothing -- the footer branches below draw it alongside the bars.
        graph_activity = (_facade()._decode_commit_graph_payload(paragraph)
                          if paragraph.startswith(_facade().COMMIT_GRAPH_PAYLOAD_MARKER) else None)
        if graph_activity is not None:
            pending_commit_graph, pending_runtime = graph_activity
            index += 1
            following = paragraphs[index] if index < len(paragraphs) else ""
            if ((pending_runtime or pending_commit_graph[3]) and not following.startswith(_facade().COMPLETION_FOOTER_HEADER_MARKER)
                    and not _facade()._is_completion_footer_line(following)):
                commits, stars, tokens, losses = pending_commit_graph
                lines.extend(_facade()._compose_completion_footer_with_graph(
                    [], commits, star_counts=stars, token_counts=tokens, loss_counts=losses,
                    runtime_cells=pending_runtime, block_width=0, wrap_char_count=wrap_char_count,
                ))
                pending_commit_graph, pending_runtime = None, {}
            continue
        # The projects submenu's per-project graph is the free-standing variant:
        # it has no footer block to lean against, so it expands right here into
        # its own indented rows under the project entry it belongs to. Measuring
        # is still the helper's job -- a grid that does not fit the real width
        # yields no lines, leaving that project's row untouched.
        graph_row = (_facade()._decode_commit_graph_row(paragraph)
                     if paragraph.startswith(_facade().COMMIT_GRAPH_ROW_PAYLOAD_MARKER) else None)
        if graph_row is not None:
            row_indent, (row_counts, row_stars, row_tokens, row_losses) = graph_row
            lines.extend(
                _facade().expand_commit_graph_row_lines(
                    row_counts,
                    star_counts=row_stars,
                    token_counts=row_tokens,
                    loss_counts=row_losses,
                    indent=row_indent,
                    wrap_char_count=wrap_char_count,
                )
            )
            index += 1
            continue
        catalog_cells = _facade()._cells_from_catalog_payload(paragraph)
        if catalog_cells is not None:
            lines.extend(_facade().pack_display_columns(catalog_cells, width=wrap_char_count))
            index += 1
            continue
        timeline_frame = _facade()._frame_from_timeline_payload(paragraph)
        if timeline_frame is not None:
            rendered = _facade().format_event_timeline(
                timeline_frame.items,
                wrap_char_count,
                direction=timeline_frame.direction,
                hours=timeline_frame.hours,
                show_empty=not timeline_frame.items,
            )
            if rendered:
                lines.extend(rendered.split("\n"))
            index += 1
            continue
        # The centered completion-footer header must stay on its own row (never
        # re-packed with the bar rows, which would drag projects onto it) and be
        # centered across the full overlay *as this overlay actually renders it*.
        # The header arrives pre-centered against the main app's loose budget
        # estimate, but only here is the real Pango-measured ``wrap_char_count``
        # known — so look ahead to the immediately-following bar block, repack it
        # at that true budget, and re-center the header within the whole overlay.
        # Emitting both together keeps the header on its own line above the bars.
        if paragraph.startswith(_facade().COMPLETION_FOOTER_HEADER_MARKER):
            header_line = paragraph
            index += 1
            footer_block: list[str] = []
            while index < len(paragraphs) and _facade()._is_completion_footer_line(
                paragraphs[index]
            ):
                footer_block.append(paragraphs[index])
                index += 1
            status_budget = _facade().completion_footer_status_budget(
                wrap_char_count,
                graph_present=pending_commit_graph is not None,
                runtime_width=_facade()._runtime_lane_width(pending_runtime),
                loss_width=_facade()._STAR_LOSS_LANE_WIDTH if pending_commit_graph and pending_commit_graph[3] else 0,
            )
            repacked = _facade()._repack_completion_footer_lines(footer_block, status_budget)
            block_width = _facade().completion_footer_block_width(
                footer_block, budget=status_budget
            )
            lines.append(
                _facade()._recenter_completion_footer_header(header_line, wrap_char_count)
            )
            lines.extend(
                _facade()._compose_completion_footer_with_graph(
                    repacked,
                    pending_commit_graph[0] if pending_commit_graph else None,
                    star_counts=(
                        pending_commit_graph[1] if pending_commit_graph else None
                    ),
                    token_counts=(
                        pending_commit_graph[2] if pending_commit_graph else None
                    ),
                    loss_counts=pending_commit_graph[3] if pending_commit_graph else None,
                    runtime_cells=pending_runtime,
                    block_width=block_width,
                    wrap_char_count=wrap_char_count,
                )
            )
            pending_commit_graph, pending_runtime = None, {}
            continue
        if _facade()._is_completion_footer_line(paragraph):
            footer_block: list[str] = []
            while index < len(paragraphs) and _facade()._is_completion_footer_line(
                paragraphs[index]
            ):
                footer_block.append(paragraphs[index])
                index += 1
            status_budget = _facade().completion_footer_status_budget(
                wrap_char_count,
                graph_present=pending_commit_graph is not None,
                runtime_width=_facade()._runtime_lane_width(pending_runtime),
                loss_width=_facade()._STAR_LOSS_LANE_WIDTH if pending_commit_graph and pending_commit_graph[3] else 0,
            )
            lines.extend(
                _facade()._compose_completion_footer_with_graph(
                    _facade()._repack_completion_footer_lines(footer_block, status_budget),
                    pending_commit_graph[0] if pending_commit_graph else None,
                    star_counts=(
                        pending_commit_graph[1] if pending_commit_graph else None
                    ),
                    token_counts=(
                        pending_commit_graph[2] if pending_commit_graph else None
                    ),
                    loss_counts=pending_commit_graph[3] if pending_commit_graph else None,
                    runtime_cells=pending_runtime,
                    block_width=_facade().completion_footer_block_width(
                        footer_block, budget=status_budget
                    ),
                    wrap_char_count=wrap_char_count,
                )
            )
            pending_commit_graph, pending_runtime = None, {}
            continue
        # Deadline wash is outermost on the wire (left of project square); strip
        # it first so project/row markers and ▶/▶⤷ detection see clean text.
        deadline_bg_hex, paragraph = _facade()._split_deadline_bg_marker(paragraph)
        project_hex, project_label, paragraph = _facade()._split_project_marker(paragraph)
        marker, paragraph = _facade()._split_row_marker(paragraph)
        # Grey ages and history times are placed by _apply_age_column below.
        # Strip them before wrapping and reserve their actual visible width.
        acc_label = ""
        if paragraph.endswith("\ue091") and "\ue090" in paragraph:
            paragraph, acc_label = paragraph.rsplit("\ue090", 1)
            acc_label = acc_label[:-1]
            paragraph, _ = _facade().split_age_suffix(paragraph)
        paragraph, history_time = _facade().split_history_timestamp_suffix(paragraph)
        paragraph, age_text = _facade().split_age_suffix(paragraph)
        suffix_text = history_time or age_text
        row_budget = wrap_char_count
        if suffix_text:
            row_budget = max(
                wrap_char_count - max(_facade().AGE_FIELD_WIDTH, len(suffix_text)) - _facade().AGE_COLUMN_GAP, 1
            )
        if acc_label:
            acc_label = acc_label[:max(wrap_char_count - 4, 1)]
            row_budget = max(wrap_char_count - len(acc_label) - _facade().AGE_COLUMN_GAP, 1)
        formatted: list[str]
        if paragraph.startswith("▶⤷ "):
            formatted = _facade()._wrap_expanded_selected_row(paragraph, wrap_char_count)
        elif paragraph.startswith("▶ "):
            paragraph, had_multiline_pending = _facade().resolve_collapsed_multiline_suffix(
                paragraph, row_budget
            )
            truncated = _facade()._truncate_row(paragraph, row_budget)
            selected_needs_expand = (
                truncated != paragraph
                or _facade().collapsed_multiline_row_needs_expand(paragraph)
                or had_multiline_pending
            )
            formatted = [truncated]
        elif paragraph.startswith("  "):
            formatted = [_facade()._truncate_row(paragraph, row_budget)]
        elif "x-expand" in paragraph and not selected_needs_expand:
            formatted = _facade()._wrap_plain_paragraph(
                _facade()._strip_expand_hint(paragraph), wrap_char_count
            )
        else:
            formatted = _facade()._wrap_plain_paragraph(paragraph, wrap_char_count)
        if marker:
            formatted = [marker + line for line in formatted]
        if project_hex and formatted:
            # The square (and optional label) mark only the note's first line.
            formatted[0] = (
                _facade().project_row_prefix(project_hex, project_label) + formatted[0]
            )
        if deadline_bg_hex:
            # Re-prefix every wrapped line so notes_overlay_markup paints the
            # green→red wash on continuations, not only the first line.
            prefix = _facade().DEADLINE_BG_ROW_MARKER + deadline_bg_hex
            formatted = [prefix + line for line in formatted]
        if suffix_text and formatted:
            spill_prefix = marker
            if deadline_bg_hex:
                spill_prefix = _facade().DEADLINE_BG_ROW_MARKER + deadline_bg_hex + spill_prefix
            ages[len(lines) + len(formatted) - 1] = (suffix_text, spill_prefix, bool(history_time))
        if acc_label and formatted:
            acc_labels[len(lines)] = acc_label
        lines.extend(formatted)
        index += 1
    for row_index, label in acc_labels.items():
        padding = max(wrap_char_count - _facade().row_display_width(lines[row_index]) - len(label), _facade().AGE_COLUMN_GAP)
        lines[row_index] += " " * padding + "\ue092" + label + "\ue093"
    result = "\n".join(_facade()._apply_age_column(lines, ages, wrap_char_count, measure))
    if _FORMAT_DEBUG and not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result
