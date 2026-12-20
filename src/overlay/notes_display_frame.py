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

from .notes_display_TimelineFrame import TimelineFrame
from .notes_display_TimelineItem import TimelineItem


def full_width_rule() -> str:
    """Return the payload line that renders as a screen-wide horizontal rule.

    Returns:
        A one-line string the overlay helper replaces with a rule spanning the
        measured window width (see :data:`FULL_WIDTH_RULE_MARKER`).
    """
    return _facade().FULL_WIDTH_RULE_MARKER

def lighten_hex_color(hex_color: str, amount: float) -> str:
    """Lighten an ``RRGGBB`` color toward white by ``amount``.

    Used for selected deadline-washed rows so the proximity color stays visible
    while the caret selection still reads as a slightly brighter wash. Pango
    cannot composite nested background spans (the innermost fully replaces the
    outer), so selection must adjust the deadline color itself rather than
    nesting the flat blue selection span over it.

    Args:
        hex_color: Six ``RRGGBB`` hex digits (case-insensitive).
        amount: Fraction in ``[0, 1]`` to blend toward white (0 leaves the
            color unchanged; 1 yields pure white).

    Returns:
        Six lowercase ``RRGGBB`` hex digits. Non-hex or wrong-length input is
        returned lowercased unchanged so a bad token never raises in the markup
        path.
    """
    if len(hex_color) != 6 or not _facade()._HEX_RE.match(hex_color):
        return hex_color.lower()
    blend = min(1.0, max(0.0, float(amount)))
    channels = [int(hex_color[i : i + 2], 16) for i in (0, 2, 4)]
    lightened = [round(channel + (255 - channel) * blend) for channel in channels]
    return f"{lightened[0]:02x}{lightened[1]:02x}{lightened[2]:02x}"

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

def _leading_selection_width(text: str) -> int:
    """Return the character length of a row's leading caret/indent, or ``0``."""
    for prefix in _facade()._SELECTION_PREFIXES:
        if text.startswith(prefix):
            return len(prefix)
    return 0

def notes_overlay_markup(display_text: str, *, trace: bool = True) -> tuple[str, str]:
    """Return marker-free text and safe Pango markup for an overlay payload.

    Rows prefixed with :data:`OVERDUE_ROW_MARKER` are colored red and rows
    prefixed with a :data:`PRIORITY_ROW_MARKERS` marker take that priority's
    color (high yellow-orange, medium greenish-yellow, low green). Rows prefixed
    with :data:`DEADLINE_BG_ROW_MARKER` (a note whose deadline is within the next
    day or already past) are wrapped in a low-opacity background wash whose color
    ramps green→red with the remaining time. Selected ``▶`` rows without a
    deadline wash receive a subtle blue background span; selected deadline
    rows keep the proximity wash and lighten it slightly (see
    :data:`SELECTED_DEADLINE_LIGHTEN`) so the caret selection is visible without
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
    markup_lines, plain_lines = _notes_overlay_markup_0(display_text, trace)
    for line in display_text.replace(_facade().REVIEW_FOOTER, "\n").split("\n"):
        markup_lines, plain_lines = _notes_overlay_markup_line(line, markup_lines, plain_lines, trace)
    result = _notes_overlay_markup_1(display_text, trace, markup_lines, plain_lines)
    return result


def _notes_overlay_markup_0(display_text, trace):
    """Chunk 0 of notes_overlay_markup (extracted per SRP).

    Parameters: display_text, trace.
    Returns: markup_lines, plain_lines.
    """
    if trace:
        print(f"display_text_chars={len(display_text)}, trace={trace}")
    plain_lines: list[str] = []
    markup_lines: list[str] = []
    return markup_lines, plain_lines



def _notes_overlay_markup_1(display_text, trace, markup_lines, plain_lines):
    """Chunk 1 of notes_overlay_markup (extracted per SRP).

    Parameters: display_text, trace, markup_lines, plain_lines.
    Returns: result.
    """
    result = "\n".join(plain_lines), "\n".join(markup_lines)
    if trace:
        print(f"plain_chars={len(result[0])} markup_chars={len(result[1])}")
    return result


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



def _notes_overlay_markup_line(line, markup_lines, plain_lines, trace):
    """Process one overlay line into plain and Pango markup accumulators.

    Parameters: line - raw overlay line; markup_lines - markup accumulator; plain_lines - plain accumulator; trace - trace flag.
    Returns: tuple of the updated (markup_lines, plain_lines).
    """
    line = line.removeprefix(_facade().AUTO_PUSH_DISABLED_MARKER)
    acc_label = ""
    if line.endswith("\ue093") and "\ue092" in line:
        line, acc_label = line.rsplit("\ue092", 1)
        acc_label = acc_label[:-1]
        line += "\ue094"
    if line.startswith(_facade().CODE_ROW_START):
        visible, contents = _facade().split_history_code_row(line)
        if contents is not None:
            plain_lines.append(visible)
            markup_lines.append('<span foreground="#b9e4f4">' + _facade().escape(visible) + '</span>')
            return markup_lines, plain_lines
    # The centered completion-footer header carries a leading marker so the
    # overlay formatter passes it through unwrapped; strip it here before
    # the rest of the pipeline treats it as row text.
    if line.startswith(_facade().COMPLETION_FOOTER_HEADER_MARKER):
        line = line[len(_facade().COMPLETION_FOOTER_HEADER_MARKER) :].removeprefix(_facade().AUTO_PUSH_DISABLED_MARKER)
    # Pull the pixel-exact age padding out first and carry it as a single
    # placeholder char through the rest of the pipeline; it is restored as
    # plain spaces (plain text) and a stretched blank (markup) at the end.
    head, tail, pad_spaces, pad_extra_px = _facade()._split_age_pad(line)
    if pad_spaces >= 0:
        line = f"{head}{_facade()._AGE_PAD_PLACEHOLDER}{tail}"
    deadline_bg_hex, line = _facade()._split_deadline_bg_marker(line)
    project_hex, project_label, line = _facade()._split_project_marker(line)
    marker, plain = _facade()._split_row_marker(line)
    # The completion footer packs several PROJECT_ROW_MARKER+RRGGBB runs
    # onto one line; only the leading one was split above, so replace
    # every additional inline project run with a placeholder and re-insert
    # each as a colored ■ below (otherwise the 2nd/3rd/4th projects render
    # as the raw hex glued onto the project name, since the leading-marker
    # strip above only handles the first one).
    plain, _inline_projects = _facade()._split_inline_project_segments(plain)
    # Tags may sit inline (between the project square and the bell) rather
    # than at the tail, so replace each segment with a placeholder and
    # re-insert the colored, cursive name span at its original position.
    plain, _tag_tokens = _facade()._split_tag_segments(plain)
    # Commit-activity grid cells: one placeholder per drawn day, each with
    # its own colour *and* opacity, re-inserted as a one-glyph span below.
    plain, _commit_cells = _facade()._split_commit_cell_segments(plain, trace=trace)
    # Colored-foreground runs (the (N) unpushed suffix and the UNPUSHED
    # COMMITS counter) ride as opaque placeholders so the visible text is
    # preserved in plain and wrapped in a Pango span of the run's own color
    # in markup below.
    plain, _fg_tokens = _facade()._split_fg_segments(plain)
    # Keep the map outside the code selection. The two cursors move independently.
    map_text = map_markup = ""
    if marker in _facade().REVIEW_ROW_TEXT_COLORS and _fg_tokens:
        token, cell, tint = _fg_tokens[-1]
        suffix = " │ " + token
        if plain.endswith(suffix) and tint in (_facade().REVIEW_PENDING_TEXT_COLOR, _facade().REVIEW_REVIEWED_TEXT_COLOR):
            _fg_tokens.pop()
            plain = plain.removesuffix(suffix)
            map_text = " │ " + cell
            map_markup = " │ " + _facade()._colored(_facade().escape(cell), tint)
    color = _facade()._MARKER_COLORS.get(marker) if marker else None
    struck = marker == _facade().DONE_ROW_MARKER
    if project_hex:
        # Split the leading caret/indent off so the square lands between it
        # and the note text: "▶ ■ text" rather than "■ ▶ text". A leading
        # pin (leftmost status glyph) stays between caret and square:
        # "▶ 📌 ■ text".
        width = _facade()._leading_selection_width(plain)
        head, body = plain[:width], plain[width:]
        pin_plain, body = _facade()._split_leading_pin(body)
        label_plain = f"{project_label} " if project_label else ""
        plain = f"{head}{pin_plain}{label_plain}■ {body}"
        head_markup = _facade()._colored(_facade().escape(head), color)
        pin_markup = _facade()._colored(_facade().escape(pin_plain), color) if pin_plain else ""
        body_markup = _facade()._colored(_facade().escape(body), color)
        label_markup = (
            f'<span foreground="#{project_hex}">{_facade().escape(project_label)} </span>'
            if project_label
            else ""
        )
        square_markup = f'<span foreground="#{project_hex}">■</span> '
        markup = (
            f"{head_markup}{pin_markup}{label_markup}{square_markup}{body_markup}"
        )
    else:
        markup = _facade()._colored(_facade().escape(plain), color)
    # Re-insert each inline completion-bar project as a colored ■ in
    # place, with its optional external label just left of the square in the
    # same color; the leading project (note-row square) was handled above.
    for placeholder, hex_color, inline_label in _inline_projects:
        label_plain = f"{inline_label} " if inline_label else ""
        plain = plain.replace(placeholder, f"{label_plain}■ ")
        label_markup = (
            f'<span foreground="#{hex_color}">{_facade().escape(inline_label)} </span>'
            if inline_label
            else ""
        )
        markup = markup.replace(
            placeholder,
            f'{label_markup}<span foreground="#{hex_color}">■</span> ',
        )
    # Re-insert each tag as a colored, cursive name (no brackets) in
    # place; agent badges render bold instead of cursive so a live run
    # reads as a status light rather than a user label.
    for placeholder, hex_color, name, is_badge in _tag_tokens:
        plain = plain.replace(placeholder, name)
        inner = f"<b>{_facade().escape(name)}</b>" if is_badge else f"<i>{_facade().escape(name)}</i>"
        markup = markup.replace(
            placeholder,
            f'<span foreground="#{hex_color}">{inner}</span>',
        )
    # Re-insert each colored-foreground run: the visible content is restored
    # in the plain text and wrapped in a Pango span of the run's own color in
    # markup, so the unpushed (N) suffix and UNPUSHED COMMITS counter read
    # red.
    # Re-insert each commit-graph cell as a *painted square*: the day's
    # colour and opacity ride as the span's background, and the label (the
    # day's commit count, blank when idle) is written on top of it in a
    # dark ink. A star and its count use yellow inside that same cell.
    # Painting the fill rather than drawing a block glyph is what
    # puts the number inside the day instead of beside it -- a block plus a
    # digit would need two character cells and read as two things. A cell
    # with zero opacity is a future day: it stays unpainted text.
    for placeholder, hex_color, alpha, label, week_fill, is_runtime in _commit_cells:
        plain = plain.replace(placeholder, label)
        if is_runtime:
            label_markup = (
                f'<span background="#{_facade().WEEK_TIME_FILL_HEX}" background_alpha="{week_fill or 0}">'
                f'<span foreground="#{hex_color}"><b>{_facade().escape(label)}</b></span></span>'
            )
            markup = markup.replace(placeholder, label_markup)
            continue
        label_markup = _facade().escape(label)
        star_start = _facade().COMMIT_GRID_STAR_LEFT_PAD
        star_end = star_start + 1 + _facade().COMMIT_GRID_STAR_DIGITS
        if alpha > 0 and label[star_start:star_start + 1] == "★":
            star_run = label[star_start:star_end].rstrip()
            label_markup = (
                f'{_facade().escape(label[:star_start])}'
                f'<span foreground="{_facade().STAR_TEXT_COLOR}">'
                f'{_facade().escape(star_run)}</span>'
                f'{_facade().escape(label[star_start + len(star_run):])}'
            )
        ink = _facade().COMMIT_GRID_LABEL_HEX
        if week_fill is not None:
            # Keep daily commit tint confined to its label area. The token
            # lane exposes the continuous weekly background with light ink.
            commit_label = label[:-_facade().COMMIT_GRID_TOKEN_WIDTH]
            label_markup = _facade().escape(commit_label)
            if "★" in commit_label:
                star_run = commit_label[star_start:star_end].rstrip()
                label_markup = (
                    _facade().escape(commit_label[:star_start])
                    + f'<span foreground="{_facade().STAR_TEXT_COLOR}">{_facade().escape(star_run)}</span>'
                    + _facade().escape(commit_label[star_start + len(star_run):])
                )
            if alpha > 0:
                label_markup = (
                    f'<span background="#{hex_color}" background_alpha="{alpha}" '
                    f'foreground="#{ink}">{label_markup}</span>'
                )
            token_markup = (
                f'<span foreground="#f5f5f5">{_facade().escape(label[-_facade().COMMIT_GRID_TOKEN_WIDTH:])}</span>'
            )
            if week_fill > 0:
                # Paint only the right-hand token lane; daily commit and
                # star styling remain separate from the weekly meter.
                token_markup = (
                    f'<span background="#{_facade().WEEK_TOKEN_FILL_HEX}" '
                    f'background_alpha="{week_fill}">{token_markup}</span>'
                )
            label_markup += token_markup
        elif alpha > 0:
            label_markup = (
                f'<span background="#{hex_color}" background_alpha="{alpha}" '
                f'foreground="#{ink}">{label_markup}</span>'
            )
        markup = markup.replace(placeholder, label_markup)
    for placeholder, content, color in _fg_tokens:
        plain = plain.replace(placeholder, content)
        markup = markup.replace(
            placeholder,
            f'<span foreground="{color}">{_facade().escape(content)}</span>',
        )
    if font_scale := _facade()._MARKER_FONT_SCALES.get(marker):
        markup = f'<span size="{font_scale:.0%}">{markup}</span>'
    if pad_spaces >= 0:
        # letter_spacing stretches the trailing blank by the residual
        # pixels, so the age token starts on the exact measured column even
        # when the row carries emoji or CJK glyphs that are not a whole
        # number of monospace cells wide.
        spacing = int(pad_extra_px) * _facade()._PANGO_SCALE
        stretched = f'<span letter_spacing="{spacing}"> </span>'
        plain = plain.replace(_facade()._AGE_PAD_PLACEHOLDER, " " * pad_spaces)
        markup = markup.replace(
            _facade()._AGE_PAD_PLACEHOLDER,
            " " * max(pad_spaces - 1, 0) + stretched,
        )
    if acc_label:
        plain = plain.replace("\ue094", acc_label)
        markup = markup.replace("\ue094", '<span background="#3e203d" foreground="#ffffff">' + _facade().escape(acc_label) + '</span>')
    if struck:
        markup = f"<s>{markup}</s>"
    is_selected = plain.startswith(("▶ ", "▶⤷ "))
    # Skip the flat blue selection span when a deadline wash is present:
    # nested Pango backgrounds do not blend (innermost fully replaces the
    # outer), so nesting blue over the wash would hide the proximity color
    # under the caret. Selected deadline rows lighten the wash instead.
    if is_selected and not deadline_bg_hex:
        markup = (
            f'<span background="{_facade().SELECTED_ROW_BACKGROUND_COLOR}" '
            f'background_alpha="{_facade().SELECTED_ROW_BACKGROUND_ALPHA}">'
            f"{markup}</span>"
        )
    if deadline_bg_hex:
        wash_hex = (
            _facade().lighten_hex_color(deadline_bg_hex, _facade().SELECTED_DEADLINE_LIGHTEN)
            if is_selected
            else deadline_bg_hex
        )
        markup = (
            f'<span background="#{wash_hex}" '
            f'background_alpha="{_facade().DEADLINE_BG_ALPHA}">'
            f"{markup}</span>"
        )
    plain_lines.append(plain + map_text)
    markup_lines.append(markup + map_markup)
    return markup_lines, plain_lines
