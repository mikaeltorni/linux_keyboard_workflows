"""Pure helpers for notes-list overlay text and layout (no GTK dependency)."""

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

_logger = get_logger("notes_display", "notes_display.log")

# Private-use markers carried through the text protocol to identify colored note
# rows.  The GTK boundary removes them and applies Pango markup, so they are
# never visible to the user and arbitrary note text remains plain text.
OVERDUE_ROW_MARKER = "\ue000"
OVERDUE_TEXT_COLOR = "#ff4d4d"
HISTORY_USER_ROW_MARKER = "\ue032"
HISTORY_USER_TEXT_COLOR = "#e0b8ff"
HISTORY_FINISH_ROW_MARKER = "\ue033"
HISTORY_FINISH_TEXT_COLOR = "#ffd28a"
HISTORY_TIMESTAMP_FG_MARKER = "\ue034"
HISTORY_TIMESTAMP_FG_END = "\ue035"
HISTORY_TIMESTAMP_TEXT_COLOR = "#c6ced8"
PROMPT_HISTORY_COUNTER_ROW_MARKER = "\ue03d"
PROMPT_HISTORY_COUNTER_TEXT_COLOR = "#a5b0bd"

# A line-only rail marks the In Progress note linked to the active Kitty window.
# The color matches linux_window_selection_indicator's teal focus outline.
WINDOW_FOCUS_TEXT_COLOR = "#00ffe6"
WINDOW_FOCUS_FG_MARKER = "\ue036"
WINDOW_FOCUS_FG_END = "\ue037"

# An inline red-foreground run wraps text that must render red regardless of the
# surrounding row color. It is used by the per-project unpushed-commit ``(N)``
# suffix on the completion footer and by the centered ``UNPUSHED COMMITS: N``
# header so the count always reads red (never the project color). The GTK
# boundary strips the start/end markers and wraps the enclosed text in a Pango
# span using :data:`UNPUSHED_TEXT_COLOR` (matching the overdue red). 0xE011 and
# 0xE012 are the next free private-use codepoints after the existing row markers
# (0xE000–0xE010); they never appear in note text or other markup.
UNPUSHED_TEXT_COLOR = OVERDUE_TEXT_COLOR
RED_FG_MARKER = "\ue011"
RED_FG_END = "\ue012"

# The centered completion-footer header line (UNPUSHED COMMITS / TOTAL progress)
# is prefixed with this marker so :func:`_is_completion_footer_line` recognizes
# it and the overlay formatter passes it through unwrapped (it is already
# pre-centered and must not be re-wrapped or truncated like a note row). The
# GTK markup pass strips it; it carries no color. \ue013 is the next free
# private-use codepoint after the red-foreground pair.
COMPLETION_FOOTER_HEADER_MARKER = "\ue013"
# Keep disabled state through recentering even if the initial width has no room.
AUTO_PUSH_DISABLED_MARKER = "\ue03e"
_AUTO_PUSH_OFF_TEXT = "AUTO-PUSH OFF"
_AUTO_PUSH_OFF_RUN = f"{RED_FG_MARKER}{_AUTO_PUSH_OFF_TEXT}{RED_FG_END}"

# Inline private/public/unknown visibility runs for Ctrl+Shift+P push preview
# and result bodies, and for projects-menu rows that have a tagged git repo.
# Private is a soft lavender (reads as "locked"), public is amber (caution —
# anyone can see the remote), and unknown is muted gray (fail-closed, not
# private). Each pair occupies the next free private-use codepoints after the
# red foreground run so they ride the same FG-run map as the other inline
# completion metadata.
PRIVATE_VIS_TEXT_COLOR = "#c49bff"
PRIVATE_VIS_FG_MARKER = "\ue018"
PRIVATE_VIS_FG_END = "\ue019"
PUBLIC_VIS_TEXT_COLOR = "#ff9f43"
PUBLIC_VIS_FG_MARKER = "\ue01a"
PUBLIC_VIS_FG_END = "\ue01b"
UNKNOWN_VIS_TEXT_COLOR = "#b0b0b0"
UNKNOWN_VIS_FG_MARKER = "\ue01c"
UNKNOWN_VIS_FG_END = "\ue01d"

# Inline run for the per-project "time since last commit" indicator shown on
# projects-menu rows and completion-footer segments. Muted slate keeps a purely
# informational age from competing with the actionable red status counter beside
# it. 0xE01E/0xE01F are the next free
# private-use codepoints after the visibility pairs (0xE020 is already the
# timeline payload marker), and they ride the same FG-run map as every other
# colored run. The clock glyph is present in DejaVu Sans Mono.
COMMIT_AGE_TEXT_COLOR = "#8fa3b8"
COMMIT_AGE_FG_MARKER = "\ue01e"
COMMIT_AGE_FG_END = "\ue01f"
COMMIT_AGE_GLYPH = "\u25f7"

# Trailing age token on browse rows, painted grey so it reads as metadata
# beside the note text. In Progress rows may use later linked-agent work time;
# other rows use the note's last text edit. The main app cannot right-align it
# itself (only this process measures the real monospace width), so it ships the
# age as a marker-delimited run at the very end of the row and this module
# places it in a shared right-hand column. 0xE021/0xE022 continue the FG-run
# pair sequence after the commit-age pair (0xE020 is the timeline payload
# marker).
AGE_TEXT_COLOR = "#7d828c"
AGE_SUFFIX_MARKER = "\ue021"
AGE_SUFFIX_END = "\ue022"

# Inline runs for the per-project uncommitted-diff size (``+60/-24``) shown on
# projects-menu rows and completion-footer segments. Added and removed lines get
# their own pairs so each half keeps the color the user already associates with
# a diff \u2014 green for additions, red for deletions \u2014 inside one suffix. The green
# matches the merged-counter green and the red is the brighter diff red rather
# than the unpushed red, so a pending diff never reads as an unpushed count.
# 0xE024-0xE027 are the next free private-use codepoints after the bench-footer
# marker (0xE023), and both pairs ride the shared FG-run map.
DIFF_ADD_TEXT_COLOR = "#6bd968"
DIFF_ADD_FG_MARKER = "\ue024"
DIFF_ADD_FG_END = "\ue025"
DIFF_DEL_TEXT_COLOR = "#ff6b6b"
DIFF_DEL_FG_MARKER = "\ue026"
DIFF_DEL_FG_END = "\ue027"

# GitHub project metrics use warm yellow for stars and cool cyan for forks.
# Separate foreground runs keep both readable against every dark overlay row.
STAR_TEXT_COLOR = "#f6cf53"
STAR_FG_MARKER = "\ue02e"
STAR_FG_END = "\ue02f"
FORK_TEXT_COLOR = "#68d9d0"
FORK_FG_MARKER = "\ue030"
FORK_FG_END = "\ue031"

# A line holding this marker alone expands, helper-side, into a horizontal rule
# exactly as wide as the overlay's real monospace budget (0xE028 is the next
# free private-use codepoint). Only this process measures that width, so a
# screen-wide separator cannot be pre-rendered app-side without coming out ~3x
# too wide; emitting the marker lets a submenu (the Alt+W worktree breakdown)
# claim the full monitor width instead of shrink-wrapping to its longest row.
FULL_WIDTH_RULE_MARKER = "\ue028"
_FULL_WIDTH_RULE_GLYPH = "\u2500"

# A line holding this marker alone expands, helper-side, into a light blue
# dashed rule as wide as the overlay's real monospace budget (0xE02A is the next
# free private-use codepoint). It closes the run of In Progress tasks that belong
# to the desktop the user is on right now, so the workspace's own work reads as
# one block at the top of the list. It is dashed rather than solid so it never
# reads as the hard section break the Alt+W breakdown draws with
# :data:`FULL_WIDTH_RULE_MARKER`, and light blue so it sits off both the
# green-to-red deadline ramp and the parked purple. Width is measured only in this
# process (an app-side estimate comes out ~3x too wide), so the app ships the
# bare marker and the expansion happens here.
WORKSPACE_TOP_RULE_MARKER = "\ue02a"
WORKSPACE_TOP_RULE_TEXT_COLOR = "#7fc7ff"
_WORKSPACE_TOP_RULE_UNIT = "- "


def workspace_top_rule() -> str:
    """Return the payload line that renders as the workspace dashed separator.

    Returns:
        A one-line string the overlay helper replaces with a light blue dashed
        rule spanning the measured window width (see
        :data:`WORKSPACE_TOP_RULE_MARKER`).
    """
    return WORKSPACE_TOP_RULE_MARKER


def _workspace_top_rule_text(width: int) -> str:
    """Build the dashed rule body for a measured character width.

    Args:
        width: Character budget of the overlay window.

    Returns:
        ``"- - - ..."`` repeated to fill ``width`` and trimmed to it, never empty.
    """
    budget = max(int(width), 1)
    repeats = budget // len(_WORKSPACE_TOP_RULE_UNIT) + 1
    return (_WORKSPACE_TOP_RULE_UNIT * repeats)[:budget].rstrip() or "-"


def full_width_rule() -> str:
    """Return the payload line that renders as a screen-wide horizontal rule.

    Returns:
        A one-line string the overlay helper replaces with a rule spanning the
        measured window width (see :data:`FULL_WIDTH_RULE_MARKER`).
    """
    return FULL_WIDTH_RULE_MARKER


# A line holding this marker plus a JSON list of catalog cells expands,
# helper-side, into a row-major grid packed to the real window width (0xE029 is
# the next free private-use codepoint). Same reason as the rule above: the app
# process cannot measure the font, so a pre-packed grid either wastes two thirds
# of the width or overflows it (see :func:`catalog_columns_payload`).
CATALOG_PAYLOAD_MARKER = "\ue029"


def catalog_columns_payload(cells: Sequence[str]) -> str:
    """Return a one-line payload encoding catalog cells for helper-side packing.

    Args:
        cells: Rendered catalog cells in slot order, inline markers included.

    Returns:
        A single payload line, or ``""`` when there are no cells.
    """
    items = [str(cell) for cell in cells]
    if not items:
        return ""
    return CATALOG_PAYLOAD_MARKER + json.dumps(items, separators=(",", ":"))


def _cells_from_catalog_payload(line: str) -> list[str] | None:
    """Decode a :func:`catalog_columns_payload` line, or ``None``.

    Args:
        line: A single overlay line, possibly a catalog payload.

    Returns:
        The catalog cells, or ``None`` when the line is not a payload or its
        JSON is malformed (in which case the caller renders it verbatim).
    """
    if not line.startswith(CATALOG_PAYLOAD_MARKER):
        return None
    try:
        data = json.loads(line[len(CATALOG_PAYLOAD_MARKER):])
    except (ValueError, TypeError):
        return None
    if not isinstance(data, list):
        return None
    return [str(cell) for cell in data]


# A line holding this marker plus a JSON object of ``{"YYYY-MM-DD": count}``
# expands, helper-side, into the GitHub-style commit-activity grid drawn to the
# right of the completion-footer bars (0xE02B is the next free private-use
# codepoint). Same reason as the catalog payload: only the helper knows the real
# ``wrap_char_count``, so only the helper can tell whether the leftover width
# beside the bars fits the grid at all (see :func:`commit_graph_payload`).
COMMIT_GRAPH_PAYLOAD_MARKER = "\ue02b"

# One drawn grid cell on the wire: this marker + ``RRGGBB`` + a five-digit
# zero-padded Pango alpha. Each cell carries its own colour *and* opacity, which
# no existing marker can express (the _FG_RUN_COLORS runs are fixed colours with
# no alpha), so the grid ships as a run of these tokens and the markup pass
# turns each into a one-glyph span (see :func:`_split_commit_cell_segments`).
COMMIT_CELL_MARKER = "\ue02c"
WEEK_TOKEN_FILL_MARKER = "\ue03c"
RUNTIME_CELL_MARKER = "\ue095"

# Widths of the fixed-length fields inside a COMMIT_CELL_MARKER token. The
# label field carries the cell's own text (a commit count, or the idle block),
# so the grid can print numbers instead of one shared glyph.
_COMMIT_CELL_HEX_LEN = 6
_COMMIT_CELL_ALPHA_LEN = 5
_COMMIT_CELL_LABEL_LEN = COMMIT_GRID_CELL_WIDTH


def _positive_day_counts(day_counts: dict[str, int] | None) -> dict[str, int]:
    """Normalize one per-day count mapping for graph payloads."""
    return {
        str(day): int(count)
        for day, count in (day_counts or {}).items()
        if int(count) > 0
    }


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
    items = _positive_day_counts(day_counts)
    stars = _positive_day_counts(star_counts)
    tokens = _positive_day_counts(token_counts)
    losses = _positive_day_counts(loss_counts)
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
    result = COMMIT_GRAPH_PAYLOAD_MARKER + json.dumps(body, separators=(",", ":"))
    if trace:
        print(result)
    return result


@dataclass(frozen=True)
class ActivityRuntimeCell:
    """Normalized ACC duration data and an optional display label."""

    label: str
    color: str
    seconds: int
    estimated: bool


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
        if not (isinstance(label, str) and re.fullmatch(
                r"~?(?:[1-9][0-9]*h[0-5][0-9]m(?:in)?|[0-9]{1,7}:[0-5][0-9]|[0-5]?[0-9]s)", label)
                and isinstance(color, str) and color.startswith("#") and _HEX_RE.fullmatch(color[1:])):
            label, color = "", "#f5f5f5"
        seconds = cell.get("seconds")
        seconds = max(1, round(seconds)) if type(seconds) in (int, float) and math.isfinite(seconds) and seconds > 0 else 0
        if label or seconds:
            result[day] = ActivityRuntimeCell(label, color[1:], seconds, cell.get("estimated") is True)
    print(result)
    return result


ActivityCountMaps = tuple[dict[str, int], dict[str, int], dict[str, int], dict[str, int]]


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
    if not line.startswith(COMMIT_GRAPH_PAYLOAD_MARKER):
        print(None)
        return None
    try:
        data = json.loads(line[len(COMMIT_GRAPH_PAYLOAD_MARKER):])
    except ValueError:
        print(None)
        return None
    if not isinstance(data, dict):
        print(None)
        return None
    keys = ("d", "s", "t", "l")
    wrapped = any(key in data for key in (*keys, "r"))
    counts = _decode_activity_count_maps(
        tuple(data.get(key, {}) for key in keys) if wrapped else (data, {}, {}, {})
    )
    result = (counts, _runtime_graph_cells(data.get("r"))) if counts is not None else None
    print(result)
    return result


def _activity_counts_from_commit_graph_payload(
    line: str,
) -> tuple[dict[str, int], dict[str, int], dict[str, int]] | None:
    """Read the count fields for legacy activity consumers.

    Parameters: line - one raw overlay payload line.
    Returns: commit, star and token maps, or None for other lines.
    """
    print(f"line={line}")
    decoded = _decode_commit_graph_payload(line)
    result = decoded[0][:3] if decoded is not None else None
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
    activity = _activity_counts_from_commit_graph_payload(line)
    return activity[0] if activity is not None else None


def commit_cell_token(
    hex_color: str, alpha: int, label: str, *, week_fill: float | None = None
) -> str:
    """Return the wire token for one coloured grid cell.

    Args:
        hex_color: Six-digit fill colour without a leading ``#``.
        alpha: Pango 16-bit opacity (clamped to ``0..65535``).
        week_fill: Optional vertical fraction of the weekly meter for this row.
        label: The cell's own text (its commit count, or the idle block),
            padded or trimmed to :data:`COMMIT_GRID_CELL_WIDTH` so the token
            stays fixed-width.

    Returns:
        ``COMMIT_CELL_MARKER + RRGGBB + AAAAA + label`` -- a fixed-width token
        the markup pass swaps for one coloured cell.
    """
    opacity = max(0, min(int(alpha), 65535))
    text = label[:_COMMIT_CELL_LABEL_LEN].ljust(_COMMIT_CELL_LABEL_LEN)
    token = f"{COMMIT_CELL_MARKER}{hex_color}{opacity:0{_COMMIT_CELL_ALPHA_LEN}d}{text}"
    if week_fill is not None:
        # Preserve tiny positive values across the fixed-width wire protocol.
        fill = max(1, round(week_fill * 65535)) if week_fill > 0 else 0
        token = f"{WEEK_TOKEN_FILL_MARKER}{min(fill, 65535):05d}" + token
    return token


# A line holding this marker plus a JSON object expands, helper-side, into a
# free-standing commit-activity grid drawn on its own rows (0xE02D is the next
# free private-use codepoint). This is the projects-submenu variant of
# :data:`COMMIT_GRAPH_PAYLOAD_MARKER`: that one is *composed beside* a
# completion-footer block and therefore needs the block to exist, while this one
# stands alone under one project's row and carries its own left indent so the
# grid lines up with that row's name column. Both ship as payloads for the same
# reason -- only the helper knows the real ``wrap_char_count`` and can decide
# whether the grid fits at all (see :func:`commit_graph_row_payload`).
COMMIT_GRAPH_ROW_PAYLOAD_MARKER = "\ue02d"

# JSON keys inside a COMMIT_GRAPH_ROW_PAYLOAD_MARKER line. Kept to one letter
# because the payload repeats once per project row and the whole submenu travels
# as a single overlay string.
_COMMIT_GRAPH_ROW_INDENT_KEY = "i"
_COMMIT_GRAPH_ROW_COUNTS_KEY = "d"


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
    items = _positive_day_counts(day_counts)
    stars = _positive_day_counts(star_counts)
    tokens = _positive_day_counts(token_counts)
    losses = _positive_day_counts(loss_counts)
    if not (items or stars or tokens or losses):
        if trace:
            print("")
        return ""
    body = {
        _COMMIT_GRAPH_ROW_INDENT_KEY: max(int(indent), 0),
        _COMMIT_GRAPH_ROW_COUNTS_KEY: items,
    }
    if stars:
        body["s"] = stars
    if tokens:
        body["t"] = tokens
    if losses:
        body["l"] = losses
    result = COMMIT_GRAPH_ROW_PAYLOAD_MARKER + json.dumps(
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
    activity = _commit_graph_row_activity_fields(line)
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
    decoded = _decode_commit_graph_row(line)
    result = (decoded[0], *decoded[1][:3]) if decoded is not None else None
    print(result)
    return result


def _decode_commit_graph_row(line: str) -> tuple[int, ActivityCountMaps] | None:
    """Parse one project calendar payload.

    Parameters: line - raw overlay payload line.
    Returns: visible indent and the converted activity counts, or None.
    """
    print(f"line={line}")
    if not line.startswith(COMMIT_GRAPH_ROW_PAYLOAD_MARKER):
        print(None)
        return None
    try:
        data = json.loads(line[len(COMMIT_GRAPH_ROW_PAYLOAD_MARKER):])
        if not isinstance(data, dict):
            print(None)
            return None
        indent = max(int(data.get(_COMMIT_GRAPH_ROW_INDENT_KEY, 0)), 0)
    except (ValueError, TypeError, OverflowError):
        print(None)
        return None
    counts = _decode_activity_count_maps((
        data.get(_COMMIT_GRAPH_ROW_COUNTS_KEY), data.get("s", {}),
        data.get("t", {}), data.get("l", {}),
    ))
    result = (indent, counts) if counts is not None else None
    print(result)
    return result


# Minimum blank columns between the longest note row and the age column, and the
# width reserved for the age token when trimming a row to the screen edge (four
# characters covers the widest token this formatter emits, e.g. ``59s``/``11m``
# and a rare three-digit year count).
AGE_COLUMN_GAP = 2
AGE_FIELD_WIDTH = 4

# Pixel-exact padding run placed before an age token. Space padding alone cannot
# align the column because emoji, CJK and badge glyphs are not an integer number
# of monospace cells wide in the real font, so rows carrying them drift by a
# fraction of a cell. When the GTK helper can measure text (it owns the only
# real Pango context), the padding is emitted as
# ``AGE_PAD_MARKER + "<spaces>,<extra_px>" + AGE_PAD_END``: the row is padded
# with ``spaces`` blanks and the last blank is stretched by ``extra_px`` pixels
# through a Pango ``letter_spacing`` span, landing every age token on one exact
# pixel column. ``spaces`` alone is used for plain text and width math.
AGE_PAD_MARKER = ""
AGE_PAD_END = ""
# Stand-in for a padding run while a row travels through the markup pipeline.
_AGE_PAD_PLACEHOLDER = ""
# Pango expresses letter spacing in 1024ths of a pixel (``Pango.SCALE``).
_PANGO_SCALE = 1024
# Spaces measured in one probe to derive a sub-pixel-accurate cell advance.
_AGE_SPACE_PROBE_CELLS = 20
# Tail cut appended when a row is shortened to make room for its age token.
_ROW_ELLIPSIS = "…"
# Private-use block holding every overlay marker; a row's trailing text may only
# be cut while it stays outside this range, so marker runs are never sliced.
_MARKER_RANGE = (0xE000, 0xF8FF)
# Re-measure/re-cut attempts before giving up and letting the age spill.
_AGE_TRIM_MAX_PASSES = 6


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
    return f"{AGE_PAD_MARKER}{spaces},{extra_px}{AGE_PAD_END}"


def _split_age_pad(line: str) -> tuple[str, str, int, int]:
    """Split a pixel-exact age padding run out of a row.

    Args:
        line: One overlay row that may contain an age padding run.

    Returns:
        ``(head, tail, spaces, extra_px)`` with the run removed between ``head``
        and ``tail``; ``spaces`` is ``-1`` when the row carries no (well-formed)
        padding run, in which case ``head`` holds the untouched line.
    """
    start = line.find(AGE_PAD_MARKER)
    if start == -1:
        return line, "", -1, 0
    end = line.find(AGE_PAD_END, start)
    if end == -1:
        return line, "", -1, 0
    payload = line[start + 1 : end]
    spaces_text, _, extra_text = payload.partition(",")
    try:
        spaces = int(spaces_text)
        extra_px = int(extra_text)
    except ValueError:
        return line, "", -1, 0
    return line[:start], line[end + 1 :], max(spaces, 0), extra_px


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
    head, tail, spaces, _extra = _split_age_pad(line)
    if spaces < 0:
        return head
    return head + " " * spaces + tail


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
    return f"{AGE_SUFFIX_MARKER}{age_text}{AGE_SUFFIX_END}"


def split_age_suffix(line: str) -> tuple[str, str]:
    """Split a trailing age run off an overlay row.

    Args:
        line: One overlay row that may end with an age run.

    Returns:
        ``(body, age_text)``; ``age_text`` is ``""`` when the row carries no
        (well-formed) trailing age run, leaving ``body`` untouched.
    """
    if not line.endswith(AGE_SUFFIX_END):
        return line, ""
    start = line.rfind(AGE_SUFFIX_MARKER)
    if start == -1:
        return line, ""
    return line[:start], line[start + 1 : -1]


def format_history_timestamp_suffix(timestamp: str) -> str:
    """Carry a recorded local time to the history overlay's right column."""
    return (
        f"{HISTORY_TIMESTAMP_FG_MARKER}{timestamp}{HISTORY_TIMESTAMP_FG_END}"
        if timestamp else ""
    )


def split_history_timestamp_suffix(line: str) -> tuple[str, str]:
    """Extract a history timestamp without treating arbitrary row text as one."""
    if not line.endswith(HISTORY_TIMESTAMP_FG_END):
        return line, ""
    start = line.rfind(HISTORY_TIMESTAMP_FG_MARKER)
    if start == -1:
        return line, ""
    return line[:start], line[start + 1 : -1]

# Project rows are prefixed with this marker followed by six hex digits
# (``RRGGBB``); the row is rendered with a square in that color at its left
# edge. The color travels inside the marker sequence, so arbitrary per-project
# RGB values need no shared palette state.
PROJECT_ROW_MARKER = ""
_PROJECT_HEX_LEN = 6

# A project row may carry an optional short external label (e.g. "ACC") that
# renders immediately left of the color square in the same project color. It
# rides in the leading project prefix after the six hex digits, wrapped in
# PROJECT_LABEL_MARKER delimiters, so a label-less row keeps the historical
# PROJECT_ROW_MARKER + RRGGBB shape. \ue00f is reserved for this delimiter and
# never appears in note text or other markup.
PROJECT_LABEL_MARKER = "\ue00f"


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
            f"{PROJECT_ROW_MARKER}{hex_color}"
            f"{PROJECT_LABEL_MARKER}{label}{PROJECT_LABEL_MARKER}"
        )
    return f"{PROJECT_ROW_MARKER}{hex_color}"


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
        width += text_display_width(label) + 1
    return width


# Two number-row banks address quick slots: Left Ctrl (or a bare digit) covers
# slots 1-10 and Right Ctrl covers 11-20, ten keys per bank.
SLOT_BANK_SIZE = 10


def slot_display_number(index: int, *, banks: int = 1) -> str:
    """Return the slot label shown for a zero-based row position.

    The *key* for the tenth slot is ``0`` and the eleventh slot restarts the
    number row, but the label must still read what the user counts: ``10`` for
    the tenth row and ``11``-``20`` for the Right Ctrl bank. Every menu that
    numbers its rows shares this function so the numbering never disagrees
    between two views of the same list.

    Args:
        index: Zero-based position of the row within its addressable range
            (for paged menus, the offset inside the visible page).
        banks: How many ten-key banks the menu can address; rows past
            ``banks * SLOT_BANK_SIZE`` have no chord.

    Returns:
        The 1-based label (``"1"``-``"20"``), or ``""`` when the row is out of
        reach of any hotkey so the UI never advertises a dead chord.
    """
    if index < 0 or index >= banks * SLOT_BANK_SIZE:
        return ""
    return str(index + 1)


# One marker per note priority; the overdue marker outranks these when both apply.
PRIORITY_ROW_MARKERS = {
    "high": "\ue001",
    "medium": "\ue002",
    "low": "\ue003",
}
PRIORITY_TEXT_COLORS = {
    "high": "#f5a742",
    "medium": "#c8d94a",
    "low": "#5cd65c",
}

# A deadline-proximity background wash. A note in the active list whose deadline
# is within the next 24 hours (or already past) is prefixed with this marker
# followed by six ``RRGGBB`` hex digits carrying a color that ramps from green
# (a full day out) through yellow/orange to red (at or past the deadline). The
# GTK boundary strips the marker and wraps the whole row in a low-opacity Pango
# background span (see :data:`DEADLINE_BG_ALPHA`), so the row text stays light
# and readable over the wash. The color travels inside the marker like the
# project square, so no shared palette state is needed and the value is computed
# per render from the live time-to-deadline. Unlike the overdue *text* marker it
# supersedes on the active list, a red foreground is never combined with the red
# background (that would be unreadable) \u2014 the row text keeps the default light
# color instead. (0xE000\u20130xE00F are taken by the other row markers and the
# project square, so this reserves the next free private-use codepoint.)
DEADLINE_BG_ROW_MARKER = "\ue010"
_DEADLINE_HEX_LEN = 6
# Pango alpha (0\u201365535) for the deadline background wash; ~32768 is roughly 50%
# opacity, keeping light overlay text readable over the dark popup background.
DEADLINE_BG_ALPHA = "32768"
# The gradient only colors notes whose deadline is inside this look-ahead window;
# further-out deadlines get no wash (and keep their ordinary priority color).
DEADLINE_GRADIENT_WINDOW_SECONDS = 24 * 60 * 60
# HSV endpoints and fixed saturation/value for the ramp. Green (hue 120\u00b0) marks
# the far edge of the window, red (hue 0\u00b0) marks the deadline itself and beyond;
# the hue sweeps linearly between them so the wash passes through yellow/orange.
# The saturation/value are tuned so every point on the ramp stays legible under
# light text at :data:`DEADLINE_BG_ALPHA` over the dark overlay.
_DEADLINE_HUE_GREEN = 120.0
_DEADLINE_HUE_RED = 0.0
_DEADLINE_BG_SATURATION = 0.70
_DEADLINE_BG_VALUE = 0.80

# A note whose text was rewritten by an AI pass (F8 goal refinement, i.e. any
# note still carrying its pre-rewrite ``original_text``) rides the same row
# background transport as the deadline wash — :data:`DEADLINE_BG_ROW_MARKER`
# plus six ``RRGGBB`` hex digits — but with this one fixed purple instead of a
# computed ramp: the color says "AI wrote this wording", so it must never drift
# with time, priority, or list. A real deadline wash still wins the row (urgency
# outranks provenance), and selecting the row lightens this purple by
# :data:`SELECTED_DEADLINE_LIGHTEN` exactly like a deadline-washed row rather
# than replacing it with the flat blue selection span.
AI_REWRITTEN_BACKGROUND_HEX = "8b6bc4"

# A benched note that F7 pulled back into view rides the same row background
# transport with this one flat purple, so a revealed sidelined task reads as
# "parked" at a glance and never gets mistaken for live work. The purple sits
# off the green→red deadline ramp entirely, so it never reads as urgency, and
# because it travels through :data:`DEADLINE_BG_ROW_MARKER` it lightens on
# selection like any other washed row. It is kept dark enough for light overlay
# text to stay readable at :data:`DEADLINE_BG_ALPHA`. A real deadline wash still
# wins the row — a benched task with an imminent deadline must keep showing its
# urgency — and this purple outranks the lighter AI-rewrite purple
# (:data:`AI_REWRITTEN_BACKGROUND_HEX`), since "this is off to the side" matters
# more for reading the list than who wrote the wording.
BENCHED_BACKGROUND_HEX = "5b3f8f"

# A note whose notification toast is on screen right now (its bell is on, its
# notify instant has passed, and nobody acknowledged it yet) rides the same row
# background transport with this one dark blue, so the note behind a visible
# alert can be found in the list at a glance. Dark enough that light overlay
# text stays readable at :data:`DEADLINE_BG_ALPHA`, but blue enough to be
# unmistakable next to the green→red deadline ramp. This wash outranks every
# other one — including the deadline ramp, whose red would otherwise swallow it
# on exactly the overdue rows that are alerting, and the AI-rewrite purple —
# because "this is shouting at you right now" is the most urgent thing a row can
# say. It only recolors: notifying rows are never pinned or reordered.
NOTIFYING_BACKGROUND_HEX = "1e3a8a"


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
    window = DEADLINE_GRADIENT_WINDOW_SECONDS
    if seconds_remaining >= window:
        return None
    # 1.0 at the far edge of the window, 0.0 at the deadline and once overdue.
    fraction = min(1.0, max(0.0, seconds_remaining) / window)
    hue = _DEADLINE_HUE_RED + fraction * (_DEADLINE_HUE_GREEN - _DEADLINE_HUE_RED)
    red, green, blue = colorsys.hsv_to_rgb(
        hue / 360.0, _DEADLINE_BG_SATURATION, _DEADLINE_BG_VALUE
    )
    return f"{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"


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
    if len(hex_color) != 6 or not _HEX_RE.match(hex_color):
        return hex_color.lower()
    blend = min(1.0, max(0.0, float(amount)))
    channels = [int(hex_color[i : i + 2], 16) for i in (0, 2, 4)]
    lightened = [round(channel + (255 - channel) * blend) for channel in channels]
    return f"{lightened[0]:02x}{lightened[1]:02x}{lightened[2]:02x}"


# A daily task that is done for the day: the row is struck through and dimmed
# rather than removed, so it stays in place until the 6 AM reset restores it.
DONE_ROW_MARKER = "\ue004"
DONE_TEXT_COLOR = "#9aa0aa"

# Selected rows get a restrained blue wash behind their text so the current
# note is easy to scan without relying on the leading caret alone. Pango alpha
# values use a 0–65535 range; 16384 is approximately 25% opacity and keeps the
# light overlay text readable over the dark popup background.
SELECTED_ROW_BACKGROUND_COLOR = "#5e81ac"
SELECTED_ROW_BACKGROUND_ALPHA = "16384"

# When a deadline-washed row is also selected, Pango's innermost background
# would fully replace the green→red proximity wash with the flat blue selection
# span and the urgency color would disappear under the caret. Instead of nesting
# that blue span, the wash itself is lightened by this fraction toward white so
# the proximity color stays dominant and the selection still reads as a little
# brighter. 0.0 leaves the wash unchanged; 1.0 would be pure white.
SELECTED_DEADLINE_LIGHTEN = 0.28

# A hidden project row in the project submenu: the row body is rendered in a
# dim grey so the project reads as hidden while its colored square keeps the
# project identity. Used only by the project submenu (P); the completion
# footer drops hidden projects entirely instead of dimming them.
HIDDEN_PROJECT_ROW_MARKER = "\ue007"
HIDDEN_PROJECT_TEXT_COLOR = "#6b7180"

# A tag block rides in a note row as a run of these markers. Each tag is
# ``\ue005RRGGBBname\ue004``: six ``RRGGBB`` hex digits, then the
# (user-defined) tag name, terminated by :data:`TAG_NAME_TERMINATOR` so a tag
# can sit inline (between the project square and the bell) rather than only at
# the line tail. The markup pass turns every token into a colored, cursive
# ``name`` span (no brackets), so tags are short, colored, user-named labels
# rather than a project color square.
TAG_ROW_MARKER = "\ue005"
# Non-printing terminator after a tag name. It MUST be a private-use codepoint
# distinct from every other row marker (it was previously aliased to the
# done-row marker \ue004, which made a struck-through row prematurely end a
# tag name). \ue006 is reserved for this purpose and never appears in note
# text or other markup, so the parser can reliably find where a tag name ends
# when the tag is followed by more row text instead of another tag or EOL.
TAG_NAME_TERMINATOR = "\ue006"

# A temporary Ctrl+F search input row carries this marker. The GTK boundary
# strips it (it is never visible) and colours the whole row as the search
# box, keeping its light text on a dark, high-contrast fill per the overlay
# readability rule (the warm yellow/amber fills are never used behind text).
SEARCH_QUERY_MARKER = "\ue008"
SEARCH_QUERY_TEXT_COLOR = "#eceff4"

# The bench indicator under the active list ("N benched tasks — F7 shows them")
# is status text, not a task, so it renders in a muted purple that ties it to
# the benched row wash (:data:`BENCHED_BACKGROUND_HEX`) it describes while
# staying clearly below the note rows above it. It is a light tint rather than
# the row's dark fill because this one is *text* on the dark overlay, so it must
# keep the overlay's light-on-dark readability rule. 0xE023 continues the private-use sequence after the age-suffix
# pair (0xE021/0xE022) and rides the shared whole-row color map.
BENCH_FOOTER_MARKER = "\ue023"
BENCH_FOOTER_TEXT_COLOR = "#c0a6e8"

# A leading image-manager metadata line is removed by the GTK window and used
# to render a thumbnail grid below the ordinary textual controls.  JSON keeps
# paths unambiguous without making the line-oriented overlay protocol grow a
# second transport format. \ue009 is reserved for live-agent badges.
IMAGE_MANAGER_PAYLOAD_MARKER = "\ue00a"

# Worktree review rows use distinct private markers so the shared GTK boundary
# can color added, removed, context, and hunk lines without exposing markup.
REVIEW_ADDED_ROW_MARKER = "\ue00b"
REVIEW_REMOVED_ROW_MARKER = "\ue00c"
REVIEW_CONTEXT_ROW_MARKER = "\ue00d"
REVIEW_HUNK_ROW_MARKER = "\ue00e"
REVIEW_ROW_TEXT_COLORS = {
    REVIEW_ADDED_ROW_MARKER: "#63e68b",
    REVIEW_REMOVED_ROW_MARKER: "#ff6b78",
    REVIEW_CONTEXT_ROW_MARKER: "#b8bdc9",
    REVIEW_HUNK_ROW_MARKER: "#73c7ec",
}
REVIEW_PENDING_FG_MARKER = "\ue038"
REVIEW_PENDING_FG_END = "\ue039"
REVIEW_PENDING_TEXT_COLOR = "#b8bdc9"
REVIEW_REVIEWED_FG_MARKER = "\ue03a"
REVIEW_REVIEWED_FG_END = "\ue03b"
REVIEW_REVIEWED_TEXT_COLOR = "#e0b8ff"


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
        return f"{REVIEW_REVIEWED_FG_MARKER}{text}{REVIEW_REVIEWED_FG_END}"
    return f"{REVIEW_PENDING_FG_MARKER}{text}{REVIEW_PENDING_FG_END}"


def image_manager_payload(paths: list[str], body: str) -> str:
    """Prefix an image-manager overlay body with absolute thumbnail paths."""
    return f"{IMAGE_MANAGER_PAYLOAD_MARKER}{json.dumps(paths)}\n{body}"


def extract_image_manager_payload(text: str) -> tuple[list[str], str]:
    """Return thumbnail paths and visible body from an image-manager payload."""
    if not text.startswith(IMAGE_MANAGER_PAYLOAD_MARKER):
        return [], text
    metadata, separator, body = text.partition("\n")
    if not separator:
        return [], text
    try:
        values = json.loads(metadata[len(IMAGE_MANAGER_PAYLOAD_MARKER) :])
    except json.JSONDecodeError:
        return [], body
    return ([value for value in values if isinstance(value, str)], body)

# An agent-status badge rides in a row exactly like a tag segment
# (``\ue009RRGGBBtext\ue006``) but is rendered as a bold pill-style span
# instead of a cursive tag name, so a live agent run reads as a status light
# rather than a user label. One badge is drawn per linked run, colored by
# phase below.
AGENT_BADGE_MARKER = "\ue009"
# Night-mode marker: a moon glyph rendered in a soft periwinkle so a row flagged
# for autonomous night mode reads at a glance, sitting right of the project
# color square. It is an ordinary text glyph (the overlay is a single Pango
# label, so an inline SVG cannot be embedded here); the matching scalable
# artwork is ``assets/moon.svg``. The glyph carries no private-use marker, so
# it is treated as normal note text by the markup pass and never collides with
# row/tag markers.
NIGHT_MODE_MARKER = "\U0001F319"
# "Cannot be done with one agent" mark: robot face + stop/no-entry sign shown
# as adjacent glyphs (the monospaced overlay cannot true-stack emoji). Same
# plain-text treatment as the night-mode moon — no private-use marker.
CANNOT_ONE_AGENT_ROBOT = "\U0001F916"  # robot face
CANNOT_ONE_AGENT_STOP = "\U0001F6D1"  # stop sign
CANNOT_ONE_AGENT_MARKER = f"{CANNOT_ONE_AGENT_ROBOT}{CANNOT_ONE_AGENT_STOP}"
# Pushpin glyph for a note pinned to the top of its active collection. Same
# plain-text treatment as the night-mode moon: no private-use marker, so the
# markup pass never confuses it with a row/tag color token.
PIN_MARKER = "\U0001F4CC"
# Chronotype band → row glyph. The three bands read as a moon-phase ramp from
# lit to dark: a full (yellow) disc for ``morning``, a half yellow/black disc
# for the ``midday`` in-between, and a dark disc for ``night``. Like the
# night-mode moon and the pushpin these are ordinary text glyphs with no
# private-use marker, so the markup pass never mistakes them for row/tag color
# tokens and no palette plumbing is needed to color them. Keys must stay in
# step with ``notes_store.CHRONOTYPES``; a note with no band shows no glyph.
CHRONOTYPE_BAND_MARKERS = {
    "morning": "\U0001F315",  # full moon (fully lit / yellow)
    "midday": "\U0001F317",   # last-quarter moon (split yellow and black)
    "night": "\U0001F311",    # new moon (dark)
}
# Phase \u2192 badge color. Yellow while the pane is actively writing, green
# when the run is idle or finished, yellow-green ``DRAFT`` when the live text
# box holds typed draft text on an otherwise idle run (midpoint blend of
# RUNNING yellow and DONE green), warm orange when waiting on input, and red
# when Agent Command Center reports a STOPPED or INTERRUPTED stall. Unknown future
# phases use a muted grey.
AGENT_PHASE_BADGE_COLORS = {
    "RUNNING": "e6c200",
    "ATTN": "ffb454",
    "DONE": "22c55e",
    # Midpoint of RUNNING (e6c200) and DONE (22c55e) on the yellow→green axis.
    "DRAFT": "84c32f",
    "STOPPED": "ef4444",
    "RATE": "f472b6",
    "INTERRUPTED": "ef4444",
    # Light red for worktree-transfer source chats (readable with light text).
    "TRANSFERRED": "c45c5c",
    # Run timer of a goal-driven run (see status_prefix.GOAL_TIMER_PHASE_KEY):
    # a saturated purple, distinct from the blocked red statuses, worn by
    # the timer token only while the phase word keeps its own phase color.
    "GOAL": "a855f7",
    "QUEUED_RESET": "b5d747",
    "UNKNOWN": "7f8ea3",
}
# Whole-row background wash for notes marked transferred (light red, darkened
# enough that white/light overlay text stays readable — see AGENTS.md overlay
# color readability).
TRANSFERRED_BACKGROUND_HEX = "6b2e2e"

# Per-launcher brand identity for the agent-config badge: a vector-style logo
# glyph (the closest Pango can get to the company mark — the overlay is a
# single Pango label, so real inline SVGs are not renderable there) plus the
# company's brand color used for both the glyph and the ALL-CAPS model name.
AGENT_BRANDS = {
    # Codex / OpenAI — six-petal knot mark, OpenAI teal.  The matching
    # scalable artwork is ``assets/openai-knot.svg``; this text-safe florette
    # is used because a Pango label cannot embed an inline SVG.
    "ca": ("✾", "10a37f"),
    # NVIDIA-hosted Codex catalog — NVIDIA eye-green.
    "na": ("◉", "76b900"),
    # Claude Code / Anthropic — starburst mark, Anthropic clay.
    "cca": ("✳", "d97757"),
    # Grok / xAI — double-struck X mark.  The matching scalable artwork is
    # ``assets/grok-x.svg``; this text-safe glyph is used because a Pango label
    # cannot embed an inline SVG.
    "ga": ("𝕏", "e6e6e6"),
    # Cline — angle-bracket mark, Cline purple.
    "cla": ("⌥", "9d7cd8"),
    # OpenRouter — compass mark, OpenRouter periwinkle.
    "oa": ("⊙", "8b9dff"),
    # Local Qwen via LM Studio — Alibaba/Qwen violet.
    "qa": ("◆", "615ced"),
}
# Fallback brand for unknown launchers: neutral robot-grey.
DEFAULT_AGENT_BRAND = ("⬡", "7f8ea3")

# Human-readable vendor name per launcher, kept beside :data:`AGENT_BRANDS` so
# the brand identity (glyph, color, name) has a single owner. Used where a
# label is needed instead of a glyph — currently the generated window-icon
# desktop entries (:mod:`src.agent_window_icons`) that give each agent terminal
# its provider icon in the dock/task switcher.
AGENT_BRAND_NAMES = {
    "ca": "Codex",
    "na": "NVIDIA Codex",
    "cca": "Claude Code",
    "ga": "Grok",
    "cla": "Cline",
    "oa": "OpenRouter",
    "qa": "Qwen",
}
DEFAULT_AGENT_BRAND_NAME = "Agent"

# Reasoning effort → color, a green→red ramp from low to max (ultra darkens
# past max) so the effort reads as heat at a glance.
AGENT_EFFORT_COLORS = {
    "low": "a3be8c",
    "medium": "d8c97a",
    "high": "ffb454",
    "xhigh": "e0876c",
    "max": "bf616a",
    "ultra": "d64550",
}
DEFAULT_AGENT_EFFORT_COLOR = "7f8ea3"
# Per-note ACC Codex account overrides use one vivid purple foreground run.
# It is intentionally distinct from the OpenAI teal model and the effort heat
# ramp, so ``CX2 MODEL HIGH`` remains scannable as three separate attributes.
CODEX_INSTANCE_BADGE_COLOR = "c084fc"


# Every row marker mapped to the color its row is rendered with.
_MARKER_COLORS = {
    OVERDUE_ROW_MARKER: OVERDUE_TEXT_COLOR,
    HISTORY_USER_ROW_MARKER: HISTORY_USER_TEXT_COLOR,
    HISTORY_FINISH_ROW_MARKER: HISTORY_FINISH_TEXT_COLOR,
    PROMPT_HISTORY_COUNTER_ROW_MARKER: PROMPT_HISTORY_COUNTER_TEXT_COLOR,
    DONE_ROW_MARKER: DONE_TEXT_COLOR,
    HIDDEN_PROJECT_ROW_MARKER: HIDDEN_PROJECT_TEXT_COLOR,
    SEARCH_QUERY_MARKER: SEARCH_QUERY_TEXT_COLOR,
    BENCH_FOOTER_MARKER: BENCH_FOOTER_TEXT_COLOR,
    WORKSPACE_TOP_RULE_MARKER: WORKSPACE_TOP_RULE_TEXT_COLOR,
    **{
        marker: PRIORITY_TEXT_COLORS[priority]
        for priority, marker in PRIORITY_ROW_MARKERS.items()
    },
    **REVIEW_ROW_TEXT_COLORS,
}
_MARKER_FONT_SCALES = {PROMPT_HISTORY_COUNTER_ROW_MARKER: 0.67}

# Digits labelling daily-box rows, matching the numpad keys that mark them done:
# 1-9 then 0 for the tenth task.
DAILY_SLOT_DIGITS = "1234567890"
MAX_DAILY_SLOTS = len(DAILY_SLOT_DIGITS)


# Project completion bars shown at the bottom of the notes screen. Each bar is a
# block-character gauge followed by ``NN%  done/total``; the gauge uses the same
# unicode block ramp as the daily/done indicators so the look stays consistent.
_PROGRESS_FULL = "█"   # full block
_PROGRESS_PARTIAL = "░"  # light shade (empty portion)
# Width of the block gauge itself, in characters (kept short so several bars
# fit a single footer row on a wide monitor; the percentage + counts follow).
_PROGRESS_BAR_WIDTH = 8
# Number of eighth-cell steps in the compact gauge. Eight cells still provide
# 64 visual steps while leaving the daily activity graph its full-width panel.
_PROGRESS_STEPS_PER_CELL = 8
_PROGRESS_MAX_STEP = _PROGRESS_BAR_WIDTH * _PROGRESS_STEPS_PER_CELL
# Completion footer rows end each project segment with a fixed-width gauge run.
_COMPLETION_GAUGE_RE = re.compile(
    rf"[{_PROGRESS_FULL}{_PROGRESS_PARTIAL}]{{{_PROGRESS_BAR_WIDTH}}} \d+% \d+/\d+"
)
# Keep in sync with :data:`SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX`.
MONITOR_EDGE_MARGIN_PX = 24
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
    wrap_px = max(int(monitor_width_px) - 2 * MONITOR_EDGE_MARGIN_PX, 1)
    return overlay_wrap_char_count(wrap_px, pixels_per_char=pixels_per_char)


def _split_completion_footer_segments(line: str) -> list[str]:
    """Split a packed footer row into per-project segments."""
    parts = line.split(f"  {PROJECT_ROW_MARKER}")
    if not parts:
        return [line]
    segments = [parts[0]]
    segments.extend(f"{PROJECT_ROW_MARKER}{part}" for part in parts[1:])
    return segments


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
        segments.extend(_split_completion_footer_segments(line))
    if not segments:
        return []
    return _pack_completion_footer_segments(segments, wrap_char_count)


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
        + " " * max(target_width - len(notes_overlay_markup(line)[0]), 0)
        for line in footer_lines
    ]


# Character wrap budget measured by :meth:`SequenceOverlayWindow.set_max_width`.
_COMPLETION_FOOTER_WRAP_BUDGET: int | None = None


def set_completion_footer_wrap_char_count(budget: int) -> None:
    """Cache the overlay wrap budget for completion-footer packing.

    Args:
        budget: Character budget from the GTK monospace probe
            (:func:`overlay_wrap_char_count`).
    """
    global _COMPLETION_FOOTER_WRAP_BUDGET
    _COMPLETION_FOOTER_WRAP_BUDGET = max(int(budget), 1)


def cached_completion_footer_wrap_budget() -> int | None:
    """Return the footer wrap budget configured by the overlay probe, if any."""
    return _COMPLETION_FOOTER_WRAP_BUDGET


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
    if PROJECT_ROW_MARKER not in line:
        return False
    return _COMPLETION_GAUGE_RE.search(line) is not None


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
    return _PROGRESS_FULL * filled + _PROGRESS_PARTIAL * (width - filled)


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
    bar = format_progress_bar(percent, width=width)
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
    return f" {RED_FG_MARKER}({value}){RED_FG_END}"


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
    age_text = format_relative_age(seconds)
    if not age_text:
        return ""
    return f" {COMMIT_AGE_FG_MARKER}{COMMIT_AGE_GLYPH}{age_text}{COMMIT_AGE_FG_END}"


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

    Args:
        added: Added lines in the checkout's uncommitted diff, or ``None`` when
            the project has no repo tag / the path is not a readable checkout.
        removed: Removed lines in that same diff, or ``None``.

    Returns:
        `` {DIFF_ADD}+A{END}/{DIFF_DEL}-R{END}`` when either count is positive,
        otherwise an empty string so untagged and clean projects keep their
        historical row shape. The leading space stays outside the colored runs
        so the gap survives in the marker-free plain text.
    """
    if added is None or removed is None:
        return ""
    try:
        add_count = int(added)
        del_count = int(removed)
    except (TypeError, ValueError):
        return ""
    # Negative counts cannot come from --numstat; treat them as unusable input
    # rather than rendering a "+-3".
    if add_count < 0 or del_count < 0:
        return ""
    if add_count == 0 and del_count == 0:
        return ""
    return (
        f" {DIFF_ADD_FG_MARKER}+{add_count}{DIFF_ADD_FG_END}"
        f"/{DIFF_DEL_FG_MARKER}-{del_count}{DIFF_DEL_FG_END}"
    )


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

    Args:
        count: How many of the project's checkouts have uncommitted changes, or
            ``None`` when the project has no repo tag / is unreadable.

    Returns:
        `` {GREEN}[N]{END}`` when ``count >= 2``, otherwise an empty string. The
        leading space stays outside the colored run so the gap survives in the
        marker-free plain text.
    """
    if count is None:
        return ""
    try:
        total = int(count)
    except (TypeError, ValueError):
        return ""
    if total < 2:
        return ""
    return f" {DIFF_ADD_FG_MARKER}[{total}]{DIFF_ADD_FG_END}"


def format_default_monitor_label(monitor: int | None) -> str:
    """Return the red ``M#`` label for an auto-detected default monitor.

    Projects that never picked a monitor still open their agent terminals on
    the desktop's main monitor, and the projects menu says so on every row. The
    red run separates that automatic value from a monitor the user assigned,
    which stays in the normal row color.

    Args:
        monitor: 1-based main monitor number, or ``None`` when the desktop
            could not be probed.

    Returns:
        ``M#`` wrapped in the red FG markers, or ``""`` when ``monitor`` is
        ``None``. Markers are stripped by :func:`notes_overlay_markup`, so the
        plain-text rendering still reads ``M#``.
    """
    if monitor is None:
        return ""
    return f"{RED_FG_MARKER}M{monitor}{RED_FG_END}"


def format_visibility_indicator(visibility: str | None) -> str:
    """Return a colored ``[private]`` / ``[public]`` / ``[unknown]`` fragment.

    Shared by the Ctrl+Shift+P push preview, the post-push result body, and
    projects-menu rows so private vs public always use the same labels and
    distinct foreground colors. Unknown stays fail-closed (never styled as
    private). Untagged / unclassified callers pass ``None`` and get no marker.

    Args:
        visibility: ``"private"``, ``"public"``, or ``"unknown"``; any other
            value (including ``None``) yields an empty string.

    Returns:
        A leading-space-prefixed run wrapping ``[private]``, ``[public]``, or
        ``[unknown]`` in the matching FG markers, or ``""`` when visibility is
        missing / unrecognized. Markers are stripped by
        :func:`notes_overlay_markup` so plain text still shows the brackets.
    """
    if visibility == "private":
        return (
            f" {PRIVATE_VIS_FG_MARKER}[private]{PRIVATE_VIS_FG_END}"
        )
    if visibility == "public":
        return (
            f" {PUBLIC_VIS_FG_MARKER}[public]{PUBLIC_VIS_FG_END}"
        )
    if visibility == "unknown":
        return (
            f" {UNKNOWN_VIS_FG_MARKER}[unknown]{UNKNOWN_VIS_FG_END}"
        )
    return ""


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

    Args:
        projects: ``(slot, name, hex_color, percent, done, total)`` tuples in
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

    Returns:
        A list of footer lines (empty when there are no projects).
    """
    if not projects:
        return []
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
            format_completion_text(percent, done_count, total_count, width=width)
            if has_progress
            else ""
        )
        # Slots count 1-20 in the label even though the 0 key types slots
        # 10 and 20; the row number must match what the menus show.
        digit = slot_display_number(slot - 1, banks=2) or str(slot)
        suffix = format_unpushed_suffix(unpushed)
        age_suffix = format_commit_age_suffix(commit_age)
        diff_suffix = format_diff_stat_suffix(diff_added, diff_removed)
        worktree_suffix = format_dirty_worktree_tag(dirty_worktrees)
        gauge_gap = f"  {run}" if run else ""
        segments.append(
            f"{project_row_prefix(hex_color, label)}{digit} - {name}"
            f"{worktree_suffix}{diff_suffix}{gauge_gap}{suffix}{age_suffix}"
        )
    return _pack_completion_footer_segments(segments, max_line_chars)


# Gap between the header's status clusters (UNPUSHED COMMITS and TOTAL).
# A single fixed separator keeps the two runs a visually grouped cluster and
# keeps the centering math a simple ``len(sep) * (count - 1)`` correction.
_HEADER_CLUSTER_SEP = "    "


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
    if block_width < 1:
        return None
    # Each cluster is (rendered_with_markers, visible_len); markers are
    # non-printing so they never count toward the centered visible width.
    clusters: list[tuple[str, int]] = []
    if unpushed_total > 0 or public_unpushed_total > 0:
        counter = f"unpushed {unpushed_total} | {public_unpushed_total}"
        # Keep the independent off-main count beside the unpushed counts.
        if off_main_total > 0:
            counter = f"{counter} off main: {off_main_total}"
        clusters.append((f"{RED_FG_MARKER}{counter}{RED_FG_END}", len(counter)))
    elif off_main_total > 0:
        counter = f"OFF MAIN/MASTER: {off_main_total}"
        clusters.append((f"{RED_FG_MARKER}{counter}{RED_FG_END}", len(counter)))
    if total_total > 0:
        percent = round(100 * total_done / total_total)
        progress = format_completion_text(
            percent, total_done, total_total, width=width
        )
        total_run = f"TOTAL {progress}"
        clusters.append((total_run, len(total_run)))
    if not clusters:
        # No counters and no TOTAL progress (every project empty) — nothing to
        # center above the bars block.
        return None
    core = _HEADER_CLUSTER_SEP.join(rendered for rendered, _ in clusters)
    visible_len = sum(vis for _, vis in clusters) + len(_HEADER_CLUSTER_SEP) * (
        len(clusters) - 1
    )
    # Visible width excludes the non-printing color markers; the leading padding
    # centers the visible run within ``block_width`` so the header's midpoint
    # lands exactly on ``block_width // 2``. The ``+ 1`` before the floor
    # division corrects the off-by-one from double floor division so
    # ``pad + visible_len // 2 == block_width // 2`` for both even and odd
    # widths. When the header is wider than the block it starts at the left
    # edge (no padding).
    result = _position_completion_header(core, block_width, visible_len, auto_push_disabled)
    return result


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
    marker = AUTO_PUSH_DISABLED_MARKER if auto_push_disabled else ""
    # Consume existing blank cells, never include the badge in centering math.
    badge_width = len(_AUTO_PUSH_OFF_TEXT) + 2
    if auto_push_disabled and pad >= badge_width:
        leading = " " * (pad - badge_width) + _AUTO_PUSH_OFF_RUN + "  "
    result = f"{COMPLETION_FOOTER_HEADER_MARKER}{marker}{leading}{core}"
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
    if not header_line.startswith(COMPLETION_FOOTER_HEADER_MARKER):
        print(header_line)
        return header_line
    body = header_line[len(COMPLETION_FOOTER_HEADER_MARKER):]
    disabled = body.startswith(AUTO_PUSH_DISABLED_MARKER)
    core = body.removeprefix(AUTO_PUSH_DISABLED_MARKER).lstrip(" ")
    if disabled:
        core = core.removeprefix(_AUTO_PUSH_OFF_RUN + "  ")
    # Visible width excludes the non-printing color markers; measure it the same
    # way the bars are measured so both share one cell metric.
    plain, _markup = notes_overlay_markup(core)
    visible_len = len(plain)
    result = _position_completion_header(core, target_width, visible_len, disabled)
    print(result)
    return result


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
    packed = _repack_completion_footer_lines(footer_lines, max(int(budget), 1))
    if not packed:
        return 0
    # notes_overlay_markup reconstructs the exact visible plain text (project
    # squares, labels, tags, and the red (N) suffix all restored, private-use
    # markers removed), so the plain line length is the rendered cell width.
    # The input thread measures this footer while repainting after a keypress.
    plain, _markup = notes_overlay_markup("\n".join(packed), trace=False)
    return max((len(line) for line in plain.split("\n")), default=0)


# Week columns in the completion-footer activity graph: 12 weeks is 84 days,
# the same window :func:`project_commits.commit_day_counts` collects.
COMMIT_GRAPH_WEEKS = 12

# Character columns a whole grid row occupies once its cells are rendered. Room
# is budgeted in characters, not week columns, so a wider cell reserves the
# space it actually draws in. Each week takes one stride (square + gutter); the
# last week's trailing gutter is not drawn, so it is not reserved either. The
# weekday caption column and its gutter sit to the left of the first week.
COMMIT_GRAPH_GRID_CHARS = (
    COMMIT_GRID_LABEL_STRIDE
    + COMMIT_GRAPH_WEEKS * COMMIT_GRID_CELL_STRIDE
    - COMMIT_GRID_CELL_GUTTER
)

# Fewest week columns worth drawing. Below this the grid is a stub that says
# less than the bars it steals room from, so a screen that narrow gets no graph
# at all rather than a two-column sliver.
COMMIT_GRAPH_MIN_WEEKS = 4

# Each red star field fits the glyph, two digits and its separating space.
_STAR_LOSS_LANE_WIDTH = 1 + COMMIT_GRID_STAR_DIGITS + 1


def commit_graph_weeks_for(available_chars: int, *, runtime_width: int = 0, loss_width: int = 0) -> int:
    """Fit whole activity weeks within the overlay's available columns.

    Parameters: available_chars - total width; runtime_width - added timer
        field width within each day; loss_width - red star field width.
    Returns: visible week count, or zero when the graph does not fit.
    """
    print(f"available_chars={available_chars} runtime_width={runtime_width} loss_width={loss_width}")
    cells = int(available_chars) - COMMIT_GRID_LABEL_STRIDE + COMMIT_GRID_CELL_GUTTER
    weeks = min(cells // (COMMIT_GRID_CELL_STRIDE + runtime_width + loss_width), COMMIT_GRAPH_WEEKS)
    result = weeks if weeks >= COMMIT_GRAPH_MIN_WEEKS else 0
    print(result)
    return result

# Blank columns between the bars block and the graph, so the graph reads as a
# separate panel instead of running into the widest bar row.
COMMIT_GRAPH_GAP = 2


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
        graph_width = COMMIT_GRAPH_GRID_CHARS + COMMIT_GRAPH_WEEKS * (runtime_width + loss_width)
        budget = max(budget - COMMIT_GRAPH_GAP - graph_width, 1)
    if trace:
        print(budget)
    return budget


def _runtime_lane_width(runtime_cells: dict[str, ActivityRuntimeCell] | None) -> int:
    """Reserve equal timer space in each weekday cell.

    Parameters: runtime_cells - normalized ACC runtime records by date.
    Returns: room for the wider of the meter and daily labels, plus a gap, or zero without runtime.
    """
    print(f"runtime_cells={runtime_cells}")
    width = 0
    if runtime_cells:
        width = 1 + max(COMMIT_GRID_TOKEN_WIDTH, max(len(cell.label) for cell in runtime_cells.values()))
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
        meter_text = label[:COMMIT_GRID_TOKEN_WIDTH]
        label = label[COMMIT_GRID_TOKEN_WIDTH:]
        leading = RUNTIME_CELL_MARKER + commit_cell_token(color, 0, meter_text, week_fill=fraction)
        width -= COMMIT_GRID_TOKEN_WIDTH
    else:
        leading = ""
    badge = f"{AGENT_BADGE_MARKER}{color}{label}{TAG_NAME_TERMINATOR}" if label else ""
    result = " " + leading + badge + " " * (width - len(label) - 1)
    print(result)
    return result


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


def _star_loss_lane(count: int) -> str:
    """Draw an unsigned red star field before the day's regular activity cell.

    Parameters: count - published number of removals for the local day.
    Returns: the colored field padded to the graph's reserved visible width.
    """
    print(f"count={count}")
    label = ""
    if count > 0:
        amount = str(count) if count < 10 ** COMMIT_GRID_STAR_DIGITS else "+"
        label = f"★{amount}"
    result = (
        f"{DIFF_DEL_FG_MARKER}{label}{DIFF_DEL_FG_END}" if label else ""
    ) + " " * (_STAR_LOSS_LANE_WIDTH - len(label))
    print(result)
    return result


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
    """Return the labelled grid as wire lines of :func:`commit_cell_token` cells.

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
    runtime_cells = runtime_cells or {}
    timer_width = _runtime_lane_width(runtime_cells)
    loss_width = _STAR_LOSS_LANE_WIDTH if loss_counts else 0
    rows = commit_grid_cells(
        day_counts, star_counts=star_counts, token_counts=token_counts,
        weeks=weeks, end_date=end_date
    )
    if not rows:
        print([])
        return []
    gutter = " " * COMMIT_GRID_CELL_GUTTER
    captions = commit_grid_weekday_labels()
    week_captions = commit_grid_week_labels(
        weeks=weeks, end_date=end_date, token_counts=token_counts
    )
    week_seconds = commit_grid_week_totals(
        {day: cell.seconds for day, cell in runtime_cells.items() if cell.seconds},
        weeks=weeks, end_date=end_date,
    )
    if any(week_seconds):
        estimates = commit_grid_week_totals(
            {day: 1 for day, cell in runtime_cells.items() if cell.seconds and cell.estimated},
            weeks=weeks, end_date=end_date,
        )
        week_captions = [
            f"{'  '.join(caption.split())}  {_weekly_runtime_label(seconds, bool(estimated))}"
            for caption, seconds, estimated in zip(week_captions, week_seconds, estimates)
        ]
    time_fills = commit_grid_week_fills(week_seconds)
    # The header's own caption cell is blank: the column exists to keep the
    # week numbers over the cells they belong to, not to name the axis twice.
    lines: list[str] = [
        " " * COMMIT_GRID_LABEL_WIDTH + gutter + gutter.join(
            caption.ljust(COMMIT_GRID_CELL_WIDTH + timer_width + loss_width) for caption in week_captions
        )
    ]
    fills = commit_grid_week_token_fills(
        token_counts or {}, weeks=weeks, end_date=end_date
    )
    for row_index, (caption, row) in enumerate(zip(captions, rows)):
        lines.append(
            caption
            + gutter
            # The gutter ships as plain spaces between the tokens: painting it
            # would merge neighbouring squares back into one coloured band.
            + gutter.join(
                # Opacity, not the label, says whether a cell is painted: an
                # idle day's label is blank too, but its faint square is what
                # keeps the grid readable as a grid.
                (
                    _star_loss_lane(loss_counts.get(cell.day, 0) if cell.day <= end_date.isoformat() else 0)
                    if loss_counts else ""
                ) + (
                    cell.glyph
                    if cell.alpha <= 0 and not token_counts
                    else commit_cell_token(
                        cell.hex_color, cell.alpha, cell.glyph,
                        week_fill=fills[row_index][column] if token_counts else None,
                    )
                )
                + (_runtime_lane(
                    runtime_cells.get(cell.day) if cell.day <= end_date.isoformat() else None,
                    timer_width, time_fills[row_index][column],
                ) if runtime_cells else "")
                for column, cell in enumerate(row)
            )
        )
    print(lines)
    return lines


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
    leftover = wrap_char_count - block_width - COMMIT_GRAPH_GAP
    weeks = commit_graph_weeks_for(
        leftover, runtime_width=_runtime_lane_width(runtime_cells),
        loss_width=_STAR_LOSS_LANE_WIDTH if loss_counts else 0,
    )
    if not weeks:
        print(repacked)
        return repacked
    grid = _commit_graph_lines(
        day_counts or {},
        star_counts=star_counts,
        loss_counts=loss_counts,
        token_counts=token_counts,
        runtime_cells=runtime_cells,
        end_date=date.today() if end_date is None else end_date,
        weeks=weeks,
    )
    if not grid:
        print(repacked)
        return repacked
    grid_width = max(
        (len(notes_overlay_markup(row)[0]) for row in grid),
        default=0,
    )
    graph_start = max(
        block_width + COMMIT_GRAPH_GAP,
        wrap_char_count - grid_width,
    )
    status_width = graph_start - COMMIT_GRAPH_GAP
    project_rows = _left_align_completion_footer_lines(repacked, status_width)
    composed: list[str] = []
    for row_index in range(max(len(project_rows), len(grid))):
        row = (
            project_rows[row_index]
            if row_index < len(project_rows)
            else " " * status_width
        )
        if row_index < len(grid):
            composed.append(f"{row}{' ' * COMMIT_GRAPH_GAP}{grid[row_index]}")
        else:
            composed.append(row.rstrip())
    print(composed)
    return composed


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
    weeks = commit_graph_weeks_for(
        max(int(wrap_char_count), 0) - pad,
        loss_width=_STAR_LOSS_LANE_WIDTH if loss_counts else 0,
    )
    if not weeks:
        print([])
        return []
    grid = _commit_graph_lines(
        day_counts or {},
        star_counts=star_counts,
        loss_counts=loss_counts,
        token_counts=token_counts,
        end_date=date.today() if end_date is None else end_date,
        weeks=weeks,
    )
    if not grid:
        print([])
        return []
    result = [f"{' ' * pad}{row}" for row in grid]
    print(result)
    return result


def format_daily_box(items: list[tuple[str, bool]]) -> str:
    """Return the right-side daily-task box text.

    Each task is prefixed with its 1-9/0 numpad slot digit; tasks already done
    for the day carry :data:`DONE_ROW_MARKER` so they render struck through in
    place. The word ``DAILY`` never appears \u2014 only the task text.

    Args:
        items: ``(text, done)`` pairs in stable slot order (max ten shown).

    Returns:
        A newline-joined overlay payload for the daily box.
    """
    lines = ["★ daily"]
    for index, (text, done) in enumerate(items[:MAX_DAILY_SLOTS]):
        row = f"{DAILY_SLOT_DIGITS[index]} {text}"
        lines.append(DONE_ROW_MARKER + row if done else row)
    return "\n".join(lines)


def note_first_line(text: str) -> str:
    """Return the first line of note text for browse-list rendering."""
    if not text:
        return ""
    return text.splitlines()[0]


# The rolling event calendar drawn above the notes overlay. It is a single
# framed box spanning the full notes-window width, with an hour ruler across the
# top (0h at the left, mid-span in the middle, duration-h at the right) and each
# item rendered as its own little box placed on a 0..duration axis and packed
# into non-overlapping lanes. The active window is past or next N hours (24 by
# default; cycle hotkeys step in 24h increments). Every box carries its data
# inside: a title line (marker + time) and a body line (the note text). Events
# use ●, deadlines use ◆.
TIMELINE_EVENT_MARKER = "●"  # ● filled circle: an event box
TIMELINE_DEADLINE_MARKER = "◆"  # ◆ diamond: a deadline box
# Private-use marker for the one-line payload the app emits in place of the box;
# the overlay helper expands it at the real monospace width (see timeline_payload).
TIMELINE_PAYLOAD_MARKER = "\ue020"
# Box-drawing glyphs for the outer frame and the inner event boxes.
_BOX_TL, _BOX_TR, _BOX_BL, _BOX_BR = "┌", "┐", "└", "┘"
_BOX_H, _BOX_V = "─", "│"
_BOX_LT, _BOX_RT, _BOX_TT = "├", "┤", "┬"
# Width used when the caller cannot supply the live notes-window budget (tests,
# headless renders), and the floor below which the framed calendar is too cramped
# to read. The live renderer passes the overlay's measured character budget.
TIMELINE_DEFAULT_WIDTH = 96
TIMELINE_MIN_WIDTH = 44
# Cap on lanes (each lane is three rows tall) so a day packed with items cannot
# push the whole notes list off the monitor; the overflow is summarised inside
# the frame on a trailing "… +N more" line.
TIMELINE_MAX_LANES = 6
# Longest note title kept inside a box before it is ellipsised.
TIMELINE_LABEL_MAX = 40
# Default rolling window and empty-frame layout height (header 3 + bottom 1).
TIMELINE_DEFAULT_DIRECTION = "next"
TIMELINE_DEFAULT_HOURS = 24
TIMELINE_EMPTY_FRAME_LINES = 4


@dataclass(frozen=True)
class TimelineItem:
    """One dated thing placed on the rolling event calendar timeline.

    Attributes:
        kind: ``"event"`` or ``"deadline"`` — selects the marker/glyph.
        start_hours: Position on the active window's 0..duration axis. For a
            *next* window this is hours from *now*; for a *past* window it is
            hours from the window's left edge (furthest past), so left-to-right
            always runs from older toward newer.
        end_hours: Axis position of an event's end, or ``None`` for a point
            item (a deadline, or an event with no recorded end time).
        start_label: Pre-formatted ``HH:MM`` wall-clock start time.
        end_label: Pre-formatted ``HH:MM`` end time, or ``None`` for a point.
        text: The note body (its first line is shown on the lane).
    """

    kind: str
    start_hours: float
    end_hours: float | None
    start_label: str
    end_label: str | None
    text: str

    def marker(self) -> str:
        """Return the lane marker glyph for this item's kind."""
        return (
            TIMELINE_DEADLINE_MARKER
            if self.kind == "deadline"
            else TIMELINE_EVENT_MARKER
        )

    def span_label(self) -> str:
        """Return the ``HH:MM–HH:MM`` (or single ``HH:MM``) time label."""
        if self.end_label is not None:
            return f"{self.start_label}–{self.end_label}"
        return self.start_label


@dataclass(frozen=True)
class TimelineFrame:
    """Decoded timeline payload: items plus the active rolling window.

    Attributes:
        items: Dated items already mapped onto the window's 0..hours axis.
        direction: ``"next"`` or ``"past"`` — which side of *now* the window
            covers; drives the frame title.
        hours: Window length in hours (24, 48, …); drives the ruler scale.
    """

    items: list[TimelineItem]
    direction: str = TIMELINE_DEFAULT_DIRECTION
    hours: int = TIMELINE_DEFAULT_HOURS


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
    label = note_first_line(text)
    if len(label) > TIMELINE_LABEL_MAX:
        label = label[: TIMELINE_LABEL_MAX - 1].rstrip() + "…"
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


@dataclass(frozen=True)
class _EventBox:
    """A placed event/deadline box: its columns and its three rendered rows."""

    left: int
    width: int
    top: str
    middle: str
    bottom: str

    @property
    def right(self) -> int:
        return self.left + self.width - 1


def _build_event_box(
    item: TimelineItem, frame_width: int, duration: float = 24.0
) -> _EventBox:
    """Render one item as a three-row box sized to its duration and text.

    The box top border carries the marker and time (``┌─ ● 14:00–15:30 ─┐``) and
    the body line carries the note title (``│ Dentist appt        │``). Its width
    grows to cover the event's start→end span but never spills past the frame.

    Args:
        item: Timeline item whose ``start_hours``/``end_hours`` sit on the
            active window's 0..duration axis.
        frame_width: Full character width of the outer frame.
        duration: Active window length in hours (placement scale).
    """
    start_col = _hour_column(item.start_hours, frame_width, duration)
    end_col = (
        max(_hour_column(item.end_hours, frame_width, duration), start_col)
        if item.end_hours is not None
        else start_col
    )
    time_text = f"{item.marker()} {item.span_label()}"
    title = _timeline_label(item.text)
    # Interior fits the time label (one lead + one trail cell), the title (ditto),
    # and the event's on-axis duration — capped so the box still fits the frame
    # with a one-column gap on the right.
    max_interior = frame_width - 4
    interior = min(
        max(len(time_text) + 2, len(title) + 2, end_col - start_col + 1),
        max(max_interior, len(time_text) + 2),
    )
    if len(title) > interior - 2:
        title = title[: max(interior - 3, 0)] + "…"
    box_width = interior + 2
    left = start_col
    if left + box_width - 1 > frame_width - 2:
        left = frame_width - 1 - box_width  # shift in so the box fits the frame
    left = max(left, 1)
    top = _BOX_TL + (_BOX_H + time_text + " ").ljust(interior, _BOX_H)[:interior] + _BOX_TR
    middle = _BOX_V + (" " + title).ljust(interior)[:interior] + _BOX_V
    bottom = _BOX_BL + _BOX_H * interior + _BOX_BR
    return _EventBox(left=left, width=box_width, top=top, middle=middle, bottom=bottom)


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
        return TIMELINE_EMPTY_FRAME_LINES if show_empty else 0
    shown = min(item_count, TIMELINE_MAX_LANES)
    overflow = 1 if item_count > TIMELINE_MAX_LANES else 0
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
    return TIMELINE_PAYLOAD_MARKER + json.dumps(data, separators=(",", ":"))


def _items_from_timeline_payload(line: str) -> list[TimelineItem] | None:
    """Decode a :func:`timeline_payload` line back into items, or ``None``.

    Accepts both the current object form (``{"d","h","i"}``) and the legacy
    bare list of items (treated as next-24h) so an in-flight overlay from an
    older checkout still expands.
    """
    frame = _frame_from_timeline_payload(line)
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
    if not line.startswith(TIMELINE_PAYLOAD_MARKER):
        return None
    try:
        data = json.loads(line[len(TIMELINE_PAYLOAD_MARKER):])
        if isinstance(data, list):
            # Legacy payload: bare item list implied next 24h.
            items_data = data
            direction = TIMELINE_DEFAULT_DIRECTION
            hours = TIMELINE_DEFAULT_HOURS
        elif isinstance(data, dict):
            items_data = data.get("i", [])
            direction = str(data.get("d", TIMELINE_DEFAULT_DIRECTION))
            hours = int(data.get("h", TIMELINE_DEFAULT_HOURS))
        else:
            return None
        items = [
            TimelineItem(
                kind=entry["k"],
                start_hours=entry["s"],
                end_hours=entry["e"],
                start_label=entry["sl"],
                end_label=entry["el"],
                text=entry["t"],
            )
            for entry in items_data
        ]
        return TimelineFrame(items=items, direction=direction, hours=hours)
    except (ValueError, TypeError, KeyError):
        return None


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
    inner = [_BOX_H] * (width - 2)
    heading = f" {timeline_window_title(direction, hours)} "
    _timeline_write(inner, heading, 1)
    right = f" {summary} "
    _timeline_write(inner, right, (width - 2) - len(right) - 1)
    return _BOX_TL + "".join(inner) + _BOX_TR


def _timeline_hour_labels(width: int, duration: int = 24) -> str:
    """Return the hour-number row: 0 left, mid-span middle, ``duration`` right.

    Args:
        width: Full frame character width.
        duration: Active window length in hours.
    """
    span = max(int(duration), 1)
    row = [" "] * width
    row[0] = row[-1] = _BOX_V
    step = _timeline_hour_step(width - 2, span)
    mid = span // 2
    hours = sorted(set(list(range(0, span + 1, step)) + [0, mid, span]))
    for hour in hours:
        label = str(hour)
        column = _hour_column(hour, width, span)
        start = min(max(column - len(label) // 2, 1), width - 1 - len(label))
        if all(row[start + i] == " " for i in range(len(label))):
            _timeline_write(row, label, start)
    return "".join(row)


def _timeline_ruler(width: int, duration: int = 24) -> str:
    """Return the hour-ruler divider with a ``┬`` tick per hour step.

    Args:
        width: Full frame character width.
        duration: Active window length in hours. Longer spans use coarser
            ticks so the ruler stays legible on a fixed character width.
    """
    span = max(int(duration), 1)
    step = _timeline_hour_step(width - 2, span)
    # Tick at least every step; for short windows also tick every hour.
    tick_step = 1 if span <= 24 else step
    inner = [_BOX_H] * (width - 2)
    for hour in range(0, span + 1, tick_step):
        column = _hour_column(hour, width, span)
        idx = column - 1
        if 0 <= idx < len(inner):
            inner[idx] = _BOX_TT
    return _timeline_frame_row("".join(inner), left=_BOX_LT, right=_BOX_RT)


def _timeline_lane_rows(lane: list[_EventBox], width: int) -> list[str]:
    """Render one lane's boxes into its three framed rows (top/body/bottom)."""
    rows = [[" "] * width for _ in range(3)]
    for grid in rows:
        grid[0] = grid[-1] = _BOX_V
    for box in lane:
        _timeline_write(rows[0], box.top, box.left)
        _timeline_write(rows[1], box.middle, box.left)
        _timeline_write(rows[2], box.bottom, box.left)
    return ["".join(grid) for grid in rows]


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

    Args:
        items: :class:`TimelineItem` values already filtered to the active
            window and sorted oldest-or-soonest first on the placement axis.
        width: Character width to render at (the notes-window budget). Falls
            back to :data:`TIMELINE_DEFAULT_WIDTH` and is floored at
            :data:`TIMELINE_MIN_WIDTH`.
        direction: ``"next"`` or ``"past"`` — selects the frame title.
        hours: Window length in hours — selects the ruler scale and title.
        show_empty: When True and ``items`` is empty, still draw a titled empty
            frame (used when the user has cycled to an empty window).

    Returns:
        A newline-joined overlay payload, or ``""`` when there are no items and
        ``show_empty`` is False.
    """
    if not items and not show_empty:
        return ""
    frame_width = max(
        int(width) if width is not None else TIMELINE_DEFAULT_WIDTH,
        TIMELINE_MIN_WIDTH,
    )
    duration = max(int(hours), 1)
    event_count = sum(1 for item in items if item.kind == "event")
    summary = _timeline_summary(event_count, len(items) - event_count)
    # One lane (a three-row box) per item, in axis order, so the block height
    # is deterministic (see :func:`timeline_line_count`) and the notes list can
    # reserve exactly the right number of rows before the helper renders.
    shown = items[:TIMELINE_MAX_LANES]
    overflow = len(items) - len(shown)
    lines = [
        _timeline_top_border(
            summary, frame_width, direction=direction, hours=duration
        ),
        _timeline_hour_labels(frame_width, duration),
        _timeline_ruler(frame_width, duration),
    ]
    for item in shown:
        box = _build_event_box(item, frame_width, duration)
        lines.extend(_timeline_lane_rows([box], frame_width))
    if overflow:
        note = f" … +{overflow} more not shown "
        inner = [" "] * (frame_width - 2)
        _timeline_write(inner, note, 1)
        lines.append(_timeline_frame_row("".join(inner), left=_BOX_V, right=_BOX_V))
    lines.append(_BOX_BL + _BOX_H * (frame_width - 2) + _BOX_BR)
    return "\n".join(lines)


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


def note_extra_line_count(text: str) -> int:
    """Return how many lines follow the first line in ``text``."""
    if not text:
        return 0
    return max(len(text.splitlines()) - 1, 0)


# Appended to a collapsed selected row when a note has hidden lines below.
COLLAPSED_MULTILINE_SUFFIX = " ..."
# Shipped in raw overlay rows; resolved to :data:`COLLAPSED_MULTILINE_SUFFIX`
# only when the row still fits after appending it.
COLLAPSED_MULTILINE_PENDING = "\x00mlpending\x00"


def format_extra_lines_hint(extra_lines: int) -> str:
    """Return a compact ``+N lines`` hint for multiline notes."""
    if extra_lines <= 0:
        return ""
    suffix = "line" if extra_lines == 1 else "lines"
    return f"+{extra_lines} {suffix}"


def collapsed_multiline_row_needs_expand(row: str) -> bool:
    """Return whether a collapsed ``▶`` row signals hidden multiline content."""
    _, body = _split_row_marker(row)
    return body.endswith(COLLAPSED_MULTILINE_SUFFIX)


def resolve_collapsed_multiline_suffix(
    paragraph: str, wrap_char_count: int
) -> tuple[str, bool]:
    """Replace a pending multiline marker with ``...`` when the row has room.

    Returns:
        ``(paragraph, had_pending)`` where ``had_pending`` is true when the
        raw row carried hidden lines below the first line.
    """
    if COLLAPSED_MULTILINE_PENDING not in paragraph:
        return paragraph, False
    base = paragraph.replace(COLLAPSED_MULTILINE_PENDING, "")
    had_pending = True
    if len(base) + len(COLLAPSED_MULTILINE_SUFFIX) <= wrap_char_count:
        return base + COLLAPSED_MULTILINE_SUFFIX, had_pending
    return base, had_pending


def note_extra_lines(text: str) -> list[str]:
    """Return every line after the first, trimmed for display expansion."""
    lines = text.splitlines()
    if len(lines) <= 1:
        return []
    return lines[1:]


def build_tag_block(tags: list[tuple[str, str]]) -> str:
    """Return the marker-encoded tag block for a note row.

    Args:
        tags: ``(name, rrggbb_hex)`` pairs in assignment order.

    Returns:
        A run of ``TAG_ROW_MARKER`` + hex + name + :data:`TAG_NAME_TERMINATOR`
        segments, or ``""`` when a note carries no tags. The markup pass renders
        each segment as a colored, cursive ``name`` span (no brackets), so tags
        can appear inline between the project square and the rest of the row.
    """
    return "".join(
        f"{TAG_ROW_MARKER}{hex_color}{name}{TAG_NAME_TERMINATOR}"
        for name, hex_color in tags
    )


def build_agent_badge(text: str, phase: str) -> str:
    """Return the marker-encoded agent-status badge for a note row.

    Args:
        text: Human-readable status, e.g. ``"RUNNING — 5s ago"``.
        phase: Phase key into :data:`AGENT_PHASE_BADGE_COLORS`; unknown phases
            fall back to muted grey.

    Returns:
        ``AGENT_BADGE_MARKER`` + hex + text + :data:`TAG_NAME_TERMINATOR`. The
        markup pass renders it as a bold colored span, one per linked agent run.
    """
    hex_color = AGENT_PHASE_BADGE_COLORS.get(
        phase, AGENT_PHASE_BADGE_COLORS["UNKNOWN"]
    )
    return f"{AGENT_BADGE_MARKER}{hex_color}{text}{TAG_NAME_TERMINATOR}"


# Leading glyph for the "commits behind the primary branch" badge worn by In
# Progress rows that own a task worktree. A plain downward arrow reads as "this
# branch is below the line" and is present in DejaVu Sans Mono (the overlay's
# font), unlike the dashed/heavy arrow variants.
BEHIND_GLYPH = "↓"
# The badge ramps green -> yellow -> red across the *currently listed* rows, so
# the reddest badge on screen is always the worst offender you can actually see.
# Same hue span as the deadline wash, but this is a foreground run on a dark
# row, so it runs brighter and more saturated to stay legible at one glyph wide.
_BEHIND_HUE_GREEN = 120.0
_BEHIND_HUE_RED = 0.0
_BEHIND_FG_SATURATION = 0.85
_BEHIND_FG_VALUE = 0.95


def behind_badge_hex(behind: int, scale_max: int) -> str:
    """Return the ``RRGGBB`` ramp color for a behind-count on a relative scale.

    The scale is deliberately *relative*: ``behind == scale_max`` is always full
    red and the smallest lag is always green, so the palette re-normalizes as
    the list changes rather than reporting against some absolute idea of "too
    far behind", which differs per repository and per week.

    Args:
        behind: This row's commits-behind count (``>= 1``; smaller values are
            clamped to the green end).
        scale_max: The largest behind-count among the rows currently listed. A
            ``scale_max`` of ``1`` collapses the ramp to pure green (nothing on
            screen lags by more than one commit); a stale ``scale_max`` below
            ``behind`` is clamped up to it, so the row still reads as the worst
            on screen rather than overflowing the ramp.

    Returns:
        Six lowercase ``RRGGBB`` hex digits.
    """
    span = max(scale_max, behind) - 1
    # 0.0 at the least-behind end (green), 1.0 at the worst row on screen (red).
    fraction = 0.0 if span <= 0 else min(1.0, max(0.0, (behind - 1) / span))
    hue = _BEHIND_HUE_GREEN + fraction * (_BEHIND_HUE_RED - _BEHIND_HUE_GREEN)
    red, green, blue = colorsys.hsv_to_rgb(
        hue / 360.0, _BEHIND_FG_SATURATION, _BEHIND_FG_VALUE
    )
    return f"{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"


def build_behind_badge(behind: int | None, scale_max: int) -> str:
    """Return the marker-encoded "commits behind the primary branch" badge.

    Rides the existing arbitrary-RGB badge transport (:data:`AGENT_BADGE_MARKER`
    + hex + text + :data:`TAG_NAME_TERMINATOR`) rather than a fixed marker pair,
    because the color is computed per paint from the listed rows and so cannot
    live in :data:`_FG_RUN_COLORS`.

    Args:
        behind: Commits the row's worktree is missing from the primary branch,
            or ``None`` when the count is unknown or not yet computed.
        scale_max: The largest behind-count among the rows currently listed.

    Returns:
        A bold colored ``↓N`` run, or ``""`` when there is nothing to say —
        an unknown count, or a worktree that is level with the primary branch.
        Up-to-date rows stay unmarked so the badge means "attention", not
        "checked".
    """
    if not behind or behind <= 0:
        return ""
    hex_color = behind_badge_hex(behind, scale_max)
    return (
        f"{AGENT_BADGE_MARKER}{hex_color}{BEHIND_GLYPH}{behind}{TAG_NAME_TERMINATOR}"
    )


def build_agent_config_badge(
    cli: str,
    model: str | None,
    effort: str | None,
    codex_instance: int | None = None,
) -> str:
    """Return the marker-encoded, brand-styled agent-config badge.

    Renders the company logo glyph in its brand color, an optional purple
    ``CXn`` Codex account override, the model name ALL-CAPS in the same brand
    color, and the reasoning effort colored on the low→max green→red heat ramp.
    The CX segment sits immediately after the logo, before the model. The
    effort segment is suppressed when no model is set, so a cleared model never
    leaves an orphan reasoning indicator behind.

    Args:
        cli: Launcher executable name (``ca``/``cca``/…) keyed into
            :data:`AGENT_BRANDS`.
        model: Selected model id, or ``None`` when unset.
        effort: Reasoning-effort label keyed into
            :data:`AGENT_EFFORT_COLORS`, or ``None`` when unset. Ignored when
            ``model`` is unset.
        codex_instance: Positive ACC ``CXn`` registry id. Rendered only for
            the ``ca`` harness; dormant metadata on other providers is hidden.

    Returns:
        Concatenated badge segments (no trailing space), or ``""`` for a
        falsy ``cli``.
    """
    if not cli:
        return ""
    glyph, brand_hex = AGENT_BRANDS.get(cli, DEFAULT_AGENT_BRAND)
    segments = [
        f"{AGENT_BADGE_MARKER}{brand_hex}{glyph}{TAG_NAME_TERMINATOR}"
    ]
    if (
        cli == "ca"
        and isinstance(codex_instance, int)
        and not isinstance(codex_instance, bool)
        and codex_instance > 0
    ):
        segments.append(
            f"{AGENT_BADGE_MARKER}{CODEX_INSTANCE_BADGE_COLOR}"
            f"CX{codex_instance}{TAG_NAME_TERMINATOR}"
        )
    if model:
        segments.append(
            f"{AGENT_BADGE_MARKER}{brand_hex}"
            f"{model.upper()}{TAG_NAME_TERMINATOR}"
        )
    # The reasoning rung only makes sense next to a model: once the model is
    # cleared (Alt+Backspace) the effort no longer applies to anything, so a
    # leftover indicator would misreport the note's config.
    if effort and model:
        effort_hex = AGENT_EFFORT_COLORS.get(
            effort.lower(), DEFAULT_AGENT_EFFORT_COLOR
        )
        segments.append(
            f"{AGENT_BADGE_MARKER}{effort_hex}"
            f"{effort.upper()}{TAG_NAME_TERMINATOR}"
        )
    return " ".join(segments)


def build_night_mode_badge() -> str:
    """Return the moon glyph marking a note flagged for autonomous night mode.

    The glyph sits right of the project color square in a note row so a
    night-mode note is identifiable without opening the agent menu.

    Returns:
        A ``\U0001F319`` moon glyph (the literal emoji; the markup pass treats
        it as ordinary note text, never as a private-use row marker).
    """
    return f"{NIGHT_MODE_MARKER}"


def build_cannot_one_agent_badge() -> str:
    """Return the robot+stop glyphs for a note marked not doable with one agent.

    Sits with the other status glyphs (pin / night mode / chronotype) so a
    marked note is obvious before the user presses Enter to send it.

    Returns:
        Adjacent robot face + stop sign (``CANNOT_ONE_AGENT_MARKER``). Overlay
        is monospaced text, so glyphs are sequential rather than true-stacked.
    """
    return CANNOT_ONE_AGENT_MARKER


def build_chronotype_badge(chronotype: str | None) -> str:
    """Return the moon-phase glyph marking a note's chronotype band.

    The glyph rides beside the pin and night-mode markers so the band a note
    was filed under (F5) is readable at a glance, which is what makes the
    chronotype sort's ordering legible on screen.

    Args:
        chronotype: The note's band name, or ``None``/an unknown value for a
            note with no band ("anytime").

    Returns:
        The band's glyph from :data:`CHRONOTYPE_BAND_MARKERS`, or an empty
        string when the note carries no known band (so unbanded rows keep their
        exact current spacing).
    """
    return CHRONOTYPE_BAND_MARKERS.get(chronotype or "", "")


def build_pin_badge() -> str:
    """Return the pushpin glyph marking a note pinned to the top of its list.

    The glyph is the leftmost content marker after the selection caret/indent
    (and left of the project square when one is present) so a pinned note is
    obvious at a glance without shifting row spacing when unpinned.

    Returns:
        A ``\U0001F4CC`` pushpin glyph treated as ordinary note text by the
        markup pass (no private-use row marker).
    """
    return f"{PIN_MARKER}"


def _split_leading_pin(body: str) -> tuple[str, str]:
    """Peel a leading pin glyph (and its trailing space) off a row body.

    Used when re-inserting the project square after the selection caret so the
    pin stays left of the square: ``▶ 📌 ■ text`` rather than ``▶ ■ 📌 text``.

    Args:
        body: Row text after the leading caret/indent has been split off.

    Returns:
        ``(pin_with_trailing_space, remainder)``. When the body does not start
        with :data:`PIN_MARKER`, the pin part is empty and the remainder is
        ``body`` unchanged.
    """
    if not body.startswith(PIN_MARKER):
        return "", body
    rest = body[len(PIN_MARKER) :]
    if rest.startswith(" "):
        rest = rest[1:]
    return f"{PIN_MARKER} ", rest


def build_effort_badge(effort: str | None) -> str:
    """Return a marker-encoded badge for a note's reasoning effort alone.

    Renders only the reasoning-effort rung (no launcher logo or model), colored
    on the same low→max green→red heat ramp as :func:`build_agent_config_badge`.
    This is used when a note carries an effort but no agent harness, so the
    effort is still visible inline in the browse row without a full agent
    config. The label is prefixed with ``⚡`` so an effort-only badge reads
    distinctly from a harness/model/effort agent-config badge.

    Args:
        effort: Reasoning-effort label keyed into :data:`AGENT_EFFORT_COLORS`,
            or ``None``/empty when unset.

    Returns:
        A single bold badge segment, or ``""`` for an unset effort.
    """
    if not effort:
        return ""
    effort_hex = AGENT_EFFORT_COLORS.get(effort.lower(), DEFAULT_AGENT_EFFORT_COLOR)
    return (
        f"{AGENT_BADGE_MARKER}{effort_hex}"
        f"⚡{effort.upper()}{TAG_NAME_TERMINATOR}"
    )


def build_night_mode_badge() -> str:
    """Return the moon glyph marking a note flagged for autonomous night mode.

    The glyph sits right of the project color square in a note row so a
    night-mode note is identifiable without opening the agent menu.

    Returns:
        A ``\U0001F319`` moon glyph (the literal emoji; the markup pass treats
        it as ordinary note text, never as a private-use row marker).
    """
    return f"{NIGHT_MODE_MARKER}"



def _split_tag_segments(line: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Replace inline ``TAG_ROW_MARKER`` segments with placeholders.

    A tag is ``TAG_ROW_MARKER`` + six ``RRGGBB`` hex digits + name +
    :data:`TAG_NAME_TERMINATOR`, and may appear anywhere in the row (between the
    project square and the bell, or trailing). Walk the line left to right,
    copying ordinary text and swapping each tag segment for a unique placeholder
    so the rest of the markup pipeline can treat tags as opaque units.

    Args:
        line: One overlay row containing zero or more inline tag segments.

    Returns:
        ``(body, tags)`` where ``body`` is ``line`` with each segment replaced
        by a distinct placeholder, and ``tags`` is the ordered list of
        ``(placeholder, hex_color, name, is_badge)`` tuples — ``is_badge`` is
        True for :data:`AGENT_BADGE_MARKER` segments (rendered bold) and False
        for plain tags (rendered cursive). A marker with fewer than six
        following hex digits (or missing terminator) is treated as a stray glyph
        and copied through as text rather than producing a malformed token.
    """
    tags: list[tuple[str, str, str, bool]] = []
    parts: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] in (TAG_ROW_MARKER, AGENT_BADGE_MARKER):
            body = line[i + 1 :]
            if len(body) >= 6 and _HEX_RE.match(body[:6]):
                hex_color = body[:6]
                rest = body[6:]
                term = rest.find(TAG_NAME_TERMINATOR)
                if term != -1:
                    name = rest[:term]
                    placeholder = f"\x00TAG{len(tags)}\x00"
                    is_badge = line[i] == AGENT_BADGE_MARKER
                    tags.append((placeholder, hex_color, name, is_badge))
                    parts.append(placeholder)
                    i += 1 + 6 + len(name) + 1
                    continue
        parts.append(line[i])
        i += 1
    return "".join(parts), tags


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

    Args:
        line: One overlay row containing zero or more inline colored runs.

    Returns:
        ``(body, runs)`` where ``body`` is ``line`` with each colored run
        replaced by a distinct placeholder, and ``runs`` is the ordered list of
        ``(placeholder, content, color)`` tuples. A start marker without its
        matching end marker is treated as a stray glyph and copied through as
        text rather than producing a malformed token.
    """
    runs: list[tuple[str, str, str]] = []
    parts: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        run = _FG_RUN_COLORS.get(line[i])
        if run is not None:
            end_marker, color = run
            end = line.find(end_marker, i + 1)
            if end != -1:
                content = line[i + 1 : end]
                placeholder = f"\x00FG{len(runs)}\x00"
                runs.append((placeholder, content, color))
                parts.append(placeholder)
                i = end + 1
                continue
        parts.append(line[i])
        i += 1
    return "".join(parts), runs


_HEX_RE = re.compile(r"^[0-9a-fA-F]{6}$")

# Horizontal padding inside the overlay box (matches CSS padding 4px + 8px each side).
_OVERLAY_HORIZONTAL_PADDING_PX = 16


# Emoji planes whose glyphs the monospace fallback font draws two cells wide
# even when Unicode still classifies them as narrow (e.g. U+1F5BC 🖼).
_EMOJI_WIDE_RANGE = (0x1F300, 0x1FAFF)
# Variation selector 16 requests the emoji (double-width) presentation of the
# character it follows.
_EMOJI_PRESENTATION_SELECTOR = "️"


def text_display_width(text: str) -> int:
    """Return the monospace cell width of ``text``.

    Plain characters occupy one cell, but the glyphs the notes overlay mixes in
    do not: East Asian wide/fullwidth characters and emoji (🔔 🖼 📌 …) are drawn
    two cells wide by the monospace fallback font, while combining marks and
    format characters take none. Counting them as one character each is what
    left the age column visually scattered, since every emoji in a row shifted
    its real pixel width by a full cell.

    Args:
        text: Visible text with all overlay markers already stripped.

    Returns:
        The number of monospace cells the text occupies.
    """
    width = 0
    previous = 0
    for char in text:
        if char == _EMOJI_PRESENTATION_SELECTOR:
            # Promote the preceding narrow glyph to its emoji presentation.
            if previous == 1:
                width += 1
                previous = 2
            continue
        if unicodedata.category(char) in {"Mn", "Me", "Cf"}:
            previous = 0
            continue
        code = ord(char)
        if (
            unicodedata.east_asian_width(char) in {"W", "F"}
            or _EMOJI_WIDE_RANGE[0] <= code <= _EMOJI_WIDE_RANGE[1]
        ):
            previous = 2
        else:
            previous = 1
        width += previous
    return width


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
        if char == _EMOJI_PRESENTATION_SELECTOR:
            # Promote the preceding narrow glyph to its emoji presentation.
            added = 1 if previous == 1 else 0
        elif unicodedata.category(char) in {"Mn", "Me", "Cf"}:
            previous = 0
            added = 0
        else:
            code = ord(char)
            if (
                unicodedata.east_asian_width(char) in {"W", "F"}
                or _EMOJI_WIDE_RANGE[0] <= code <= _EMOJI_WIDE_RANGE[1]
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
    _, rest = _split_deadline_bg_marker(strip_age_pad(line))
    project_hex, project_label, rest = _split_project_marker(rest)
    prefix_width = (
        project_prefix_display_width(project_label) if project_hex else 0
    )
    rest, inline_projects = _split_inline_project_segments(rest)
    for placeholder, _hex_color, label in inline_projects:
        rest = rest.replace(placeholder, "")
        prefix_width += project_prefix_display_width(label)
    _, rest = _split_row_marker(rest)
    rest, tags = _split_tag_segments(rest)
    for placeholder, _hex_color, name, _is_badge in tags:
        rest = rest.replace(placeholder, name)
    rest, runs = _split_fg_segments(rest)
    for placeholder, content, _color in runs:
        rest = rest.replace(placeholder, content)
    return text_display_width(rest) + prefix_width


# Gutter between two packed catalog columns, wide enough that a checkmark at
# the end of one cell never touches the next cell's color square.
_CATALOG_COLUMN_GUTTER = 3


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
                row_display_width(items[position])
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
    widths = _packed_column_widths(items, column_count)
    used = [width for width in widths if width > 0]
    if not used:
        return 0
    return sum(used) + gutter * (len(used) - 1)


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
    if not items or max(row_display_width(cell) for cell in items) <= 0:
        return 1
    budget = int(width)
    for column_count in range(len(items), 1, -1):
        if _packed_row_width(items, column_count, gutter) <= budget:
            return column_count
    return 1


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
        column_count = fit_column_count(items, width, gutter) if width else 1
    else:
        column_count = max(int(columns), 1)
    rows = [
        items[start:start + column_count]
        for start in range(0, len(items), column_count)
    ]
    # Shared with :func:`fit_column_count` so the width it approved is exactly
    # the width this pass lays out.
    widths = _packed_column_widths(items, column_count)
    lines: list[str] = []
    for row in rows:
        line = ""
        for index, width in enumerate(widths):
            cell = row[index] if index < len(row) else ""
            line += cell + " " * (width - row_display_width(cell) + gutter)
        lines.append(line.rstrip())
    return lines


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
        space_px = float(measure(" " * _AGE_SPACE_PROBE_CELLS)) / _AGE_SPACE_PROBE_CELLS
        if space_px <= 0:
            return None
        widths = {
            index: float(measure(notes_overlay_markup(lines[index])[1]))
            for index in ages
        }
    except Exception:  # pragma: no cover - defensive: any Pango/markup failure
        _logger.warning("notes_display: age column measurement failed", exc_info=True)
        return None
    return widths, space_px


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
    if head.endswith(_ROW_ELLIPSIS):
        head = head[: -len(_ROW_ELLIPSIS)]
    else:
        # The ellipsis we append occupies a cell of its own.
        needed += text_display_width(_ROW_ELLIPSIS)
    removed = 0
    while removed < needed and head:
        char = head[-1]
        if _MARKER_RANGE[0] <= ord(char) <= _MARKER_RANGE[1]:
            return None
        head = head[:-1]
        removed += text_display_width(char)
    if removed < needed or not head:
        return None
    return head.rstrip() + _ROW_ELLIPSIS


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
    for _attempt in range(_AGE_TRIM_MAX_PASSES):
        try:
            width_px = float(measure(notes_overlay_markup(row)[1]))
        except Exception:  # pragma: no cover - defensive: any Pango failure
            _logger.warning("notes_display: age trim measurement failed", exc_info=True)
            return None
        if width_px <= target_px:
            return row
        overrun = width_px - target_px
        trimmed = _trim_row_tail(row, max(1, math.ceil(overrun / space_px)))
        if trimmed is None or trimmed == row:
            return None
        row = trimmed
    _logger.debug("notes_display: age trim did not converge for a row")
    return None


def _apply_age_column(
    lines: list[str],
    ages: dict[int, tuple[str, str, bool]],
    wrap_char_count: int,
    measure: Callable[[str], float] | None = None,
) -> list[str]:
    """Align note ages in a column and place history times beside their text.

    Age tokens sit :data:`AGE_COLUMN_GAP` characters past the widest bearing
    row. History timestamps follow each row after exactly that small gap.
    The age column is pulled left when the monitor budget cannot hold it. A row
    that is too wide for its own age gets the age on a following line, re-prefixed
    with the row's color/wash markers so the spill line keeps its styling.

    Whole-cell padding alone cannot align the column: emoji, CJK and badge
    glyphs are not an integer number of monospace cells wide in the real font.
    When ``measure`` is available (the GTK helper owns the only real Pango
    context) the rows are measured in pixels and the padding carries a residual
    pixel correction, so every age token starts on one exact column.

    Args:
        lines: Formatted overlay rows, in order.
        ages: Map of ``lines`` index (a row's last line) to
            ``(text, row_prefix, is_history_time)``.
        wrap_char_count: Real monospace width budget of the overlay.
        measure: Optional callable returning the pixel width of a Pango markup
            string; ``None`` keeps the whole-cell fallback.

    Returns:
        A new list of rows with the age tokens attached.
    """
    if not ages:
        return lines
    note_ages = {index: pending for index, pending in ages.items() if not pending[2]}
    widths = {index: row_display_width(lines[index]) for index in note_ages}
    age_width = max((len(text) for text, _prefix, _is_history in note_ages.values()), default=0)
    column = max(widths.values(), default=0) + AGE_COLUMN_GAP
    if column + age_width > wrap_char_count:
        column = max(wrap_char_count - age_width, 0)
    measured = _measured_row_widths(lines, note_ages, measure) if measure and note_ages else None
    if measured is not None:
        px_widths, space_px = measured
        column_px = max(px_widths.values()) + AGE_COLUMN_GAP * space_px
        budget_px = wrap_char_count * space_px
        if column_px + age_width * space_px > budget_px:
            column_px = max(budget_px - age_width * space_px, 0.0)
    out: list[str] = []
    for index, line in enumerate(lines):
        pending = ages.get(index)
        if pending is None:
            out.append(line)
            continue
        age_text, prefix, is_history = pending
        run = (
            format_history_timestamp_suffix(age_text)
            if is_history else format_age_suffix(age_text)
        )
        if is_history:
            out.append(line + " " * AGE_COLUMN_GAP + run)
            continue
        # Right-align inside the age field so the tokens end on one column.
        end_pad = age_width - len(age_text)
        pad = column + end_pad - widths[index]
        if measured is not None:
            # Same layout decision, taken on measured pixels: the padding ends
            # at the shared column plus this token's right-align offset.
            px_widths, space_px = measured
            pad_px = column_px + end_pad * space_px - px_widths[index]
            pad = int(round(pad_px / space_px))
            if pad < AGE_COLUMN_GAP and measure is not None:
                # The row overruns its reserved age field in pixels even though
                # it fits in cells: re-cut it so the age stays on this line.
                target_px = column_px + end_pad * space_px - AGE_COLUMN_GAP * space_px
                trimmed = _trim_row_to_px(line, target_px, space_px, measure)
                if trimmed is not None:
                    try:
                        trimmed_px = float(measure(notes_overlay_markup(trimmed)[1]))
                    except Exception:  # pragma: no cover - defensive
                        _logger.warning(
                            "notes_display: trimmed row measurement failed",
                            exc_info=True,
                        )
                        trimmed_px = None
                    if trimmed_px is not None:
                        _logger.debug(
                            "notes_display: trimmed an over-wide row for its age column"
                        )
                        line = trimmed
                        pad_px = column_px + end_pad * space_px - trimmed_px
                        pad = int(round(pad_px / space_px))
            if pad >= AGE_COLUMN_GAP:
                extra_px = int(round(pad_px - pad * space_px))
                out.append(line + format_age_pad(pad, extra_px) + run)
                continue
            spill_px = column_px + end_pad * space_px
            spill = int(round(spill_px / space_px))
            out.append(line)
            out.append(
                prefix
                + format_age_pad(spill, int(round(spill_px - spill * space_px)))
                + run
            )
            continue
        if pad >= AGE_COLUMN_GAP:
            out.append(line + " " * pad + run)
        else:
            out.append(line)
            out.append(prefix + " " * max(column + end_pad, 0) + run)
    return out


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

    Args:
        raw: Multi-line overlay payload from :meth:`NotesModeController._render_view`.
        wrap_char_count: Maximum characters per line.
        measure: Optional callable returning the pixel width of a Pango markup
            string (the GTK helper owns the only real Pango context). When
            given, the right-aligned age column is aligned on exact pixels
            instead of whole monospace cells.

    Returns:
        The display string shown in the GTK overlay label.
    Parameters: raw - overlay payload; wrap_char_count - row width; measure - optional text measurement.
    Returns: formatted overlay text.
    """
    print(f"raw={raw} wrap_char_count={wrap_char_count} measure={measure}")
    if not raw or wrap_char_count < 1:
        print(raw)
        return raw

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
    pending_commit_graph: ActivityCountMaps | None = None
    pending_runtime: dict[str, ActivityRuntimeCell] = {}
    paragraphs = raw.split("\n")
    index = 0
    while index < len(paragraphs):
        paragraph = paragraphs[index]
        # A bare rule marker expands to a rule exactly the window width, which
        # pins the popup open at the full monitor width for submenus that would
        # otherwise shrink to their longest row (see :func:`full_width_rule`).
        if paragraph == FULL_WIDTH_RULE_MARKER:
            lines.append(_FULL_WIDTH_RULE_GLYPH * wrap_char_count)
            index += 1
            continue
        # The workspace separator is the same width-measured expansion, kept as
        # a dashed rule and re-prefixed with its own marker so the markup pass
        # paints the whole row light blue (see :data:`WORKSPACE_TOP_RULE_MARKER`).
        if paragraph == WORKSPACE_TOP_RULE_MARKER:
            lines.append(
                WORKSPACE_TOP_RULE_MARKER
                + _workspace_top_rule_text(wrap_char_count)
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
        graph_activity = (_decode_commit_graph_payload(paragraph)
                          if paragraph.startswith(COMMIT_GRAPH_PAYLOAD_MARKER) else None)
        if graph_activity is not None:
            pending_commit_graph, pending_runtime = graph_activity
            index += 1
            following = paragraphs[index] if index < len(paragraphs) else ""
            if ((pending_runtime or pending_commit_graph[3]) and not following.startswith(COMPLETION_FOOTER_HEADER_MARKER)
                    and not _is_completion_footer_line(following)):
                commits, stars, tokens, losses = pending_commit_graph
                lines.extend(_compose_completion_footer_with_graph(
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
        graph_row = (_decode_commit_graph_row(paragraph)
                     if paragraph.startswith(COMMIT_GRAPH_ROW_PAYLOAD_MARKER) else None)
        if graph_row is not None:
            row_indent, (row_counts, row_stars, row_tokens, row_losses) = graph_row
            lines.extend(
                expand_commit_graph_row_lines(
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
        catalog_cells = _cells_from_catalog_payload(paragraph)
        if catalog_cells is not None:
            lines.extend(pack_display_columns(catalog_cells, width=wrap_char_count))
            index += 1
            continue
        timeline_frame = _frame_from_timeline_payload(paragraph)
        if timeline_frame is not None:
            rendered = format_event_timeline(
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
        if paragraph.startswith(COMPLETION_FOOTER_HEADER_MARKER):
            header_line = paragraph
            index += 1
            footer_block: list[str] = []
            while index < len(paragraphs) and _is_completion_footer_line(
                paragraphs[index]
            ):
                footer_block.append(paragraphs[index])
                index += 1
            status_budget = completion_footer_status_budget(
                wrap_char_count,
                graph_present=pending_commit_graph is not None,
                runtime_width=_runtime_lane_width(pending_runtime),
                loss_width=_STAR_LOSS_LANE_WIDTH if pending_commit_graph and pending_commit_graph[3] else 0,
            )
            repacked = _repack_completion_footer_lines(footer_block, status_budget)
            block_width = completion_footer_block_width(
                footer_block, budget=status_budget
            )
            lines.append(
                _recenter_completion_footer_header(header_line, wrap_char_count)
            )
            lines.extend(
                _compose_completion_footer_with_graph(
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
        if _is_completion_footer_line(paragraph):
            footer_block: list[str] = []
            while index < len(paragraphs) and _is_completion_footer_line(
                paragraphs[index]
            ):
                footer_block.append(paragraphs[index])
                index += 1
            status_budget = completion_footer_status_budget(
                wrap_char_count,
                graph_present=pending_commit_graph is not None,
                runtime_width=_runtime_lane_width(pending_runtime),
                loss_width=_STAR_LOSS_LANE_WIDTH if pending_commit_graph and pending_commit_graph[3] else 0,
            )
            lines.extend(
                _compose_completion_footer_with_graph(
                    _repack_completion_footer_lines(footer_block, status_budget),
                    pending_commit_graph[0] if pending_commit_graph else None,
                    star_counts=(
                        pending_commit_graph[1] if pending_commit_graph else None
                    ),
                    token_counts=(
                        pending_commit_graph[2] if pending_commit_graph else None
                    ),
                    loss_counts=pending_commit_graph[3] if pending_commit_graph else None,
                    runtime_cells=pending_runtime,
                    block_width=completion_footer_block_width(
                        footer_block, budget=status_budget
                    ),
                    wrap_char_count=wrap_char_count,
                )
            )
            pending_commit_graph, pending_runtime = None, {}
            continue
        # Deadline wash is outermost on the wire (left of project square); strip
        # it first so project/row markers and ▶/▶⤷ detection see clean text.
        deadline_bg_hex, paragraph = _split_deadline_bg_marker(paragraph)
        project_hex, project_label, paragraph = _split_project_marker(paragraph)
        marker, paragraph = _split_row_marker(paragraph)
        # Grey ages and history times are placed by _apply_age_column below.
        # Strip them before wrapping and reserve their actual visible width.
        acc_label = ""
        if paragraph.endswith("\ue091") and "\ue090" in paragraph:
            paragraph, acc_label = paragraph.rsplit("\ue090", 1)
            acc_label = acc_label[:-1]
            paragraph, _ = split_age_suffix(paragraph)
        paragraph, history_time = split_history_timestamp_suffix(paragraph)
        paragraph, age_text = split_age_suffix(paragraph)
        suffix_text = history_time or age_text
        row_budget = wrap_char_count
        if suffix_text:
            row_budget = max(
                wrap_char_count - max(AGE_FIELD_WIDTH, len(suffix_text)) - AGE_COLUMN_GAP, 1
            )
        if acc_label:
            acc_label = acc_label[:max(wrap_char_count - 4, 1)]
            row_budget = max(wrap_char_count - len(acc_label) - AGE_COLUMN_GAP, 1)
        formatted: list[str]
        if paragraph.startswith("▶⤷ "):
            formatted = _wrap_expanded_selected_row(paragraph, wrap_char_count)
        elif paragraph.startswith("▶ "):
            paragraph, had_multiline_pending = resolve_collapsed_multiline_suffix(
                paragraph, row_budget
            )
            truncated = _truncate_row(paragraph, row_budget)
            selected_needs_expand = (
                truncated != paragraph
                or collapsed_multiline_row_needs_expand(paragraph)
                or had_multiline_pending
            )
            formatted = [truncated]
        elif paragraph.startswith("  "):
            formatted = [_truncate_row(paragraph, row_budget)]
        elif "x-expand" in paragraph and not selected_needs_expand:
            formatted = _wrap_plain_paragraph(
                _strip_expand_hint(paragraph), wrap_char_count
            )
        else:
            formatted = _wrap_plain_paragraph(paragraph, wrap_char_count)
        if marker:
            formatted = [marker + line for line in formatted]
        if project_hex and formatted:
            # The square (and optional label) mark only the note's first line.
            formatted[0] = (
                project_row_prefix(project_hex, project_label) + formatted[0]
            )
        if deadline_bg_hex:
            # Re-prefix every wrapped line so notes_overlay_markup paints the
            # green→red wash on continuations, not only the first line.
            prefix = DEADLINE_BG_ROW_MARKER + deadline_bg_hex
            formatted = [prefix + line for line in formatted]
        if suffix_text and formatted:
            spill_prefix = marker
            if deadline_bg_hex:
                spill_prefix = DEADLINE_BG_ROW_MARKER + deadline_bg_hex + spill_prefix
            ages[len(lines) + len(formatted) - 1] = (suffix_text, spill_prefix, bool(history_time))
        if acc_label and formatted:
            acc_labels[len(lines)] = acc_label
        lines.extend(formatted)
        index += 1
    for row_index, label in acc_labels.items():
        padding = max(wrap_char_count - row_display_width(lines[row_index]) - len(label), AGE_COLUMN_GAP)
        lines[row_index] += " " * padding + "\ue092" + label + "\ue093"
    result = "\n".join(_apply_age_column(lines, ages, wrap_char_count, measure))
    print(result)
    return result


def _split_deadline_bg_marker(line: str) -> tuple[str, str]:
    """Split a leading deadline-background prefix off an overlay row.

    Args:
        line: One overlay row that may start with
            :data:`DEADLINE_BG_ROW_MARKER` followed by six ``RRGGBB`` hex digits.

    Returns:
        A ``(hex_color, remainder)`` pair; ``hex_color`` is empty for rows
        without a deadline-background prefix. A marker with fewer than six
        following hex digits is treated as stray text and left in place.
    """
    if line.startswith(DEADLINE_BG_ROW_MARKER) and len(line) >= 1 + _DEADLINE_HEX_LEN:
        candidate = line[1 : 1 + _DEADLINE_HEX_LEN]
        if _HEX_RE.match(candidate):
            return candidate, line[1 + _DEADLINE_HEX_LEN :]
    return "", line


def _split_project_marker(line: str) -> tuple[str, str, str]:
    """Split a leading project color prefix off an overlay row.

    Args:
        line: One overlay row that may start with :data:`PROJECT_ROW_MARKER`
            followed by six ``RRGGBB`` hex digits.

    Returns:
        A ``(hex_color, label, remainder)`` triple; ``hex_color`` and ``label``
        are empty for rows without a project prefix, and ``label`` is empty when
        the prefix carries a color square but no external tag.
    """
    if line.startswith(PROJECT_ROW_MARKER) and len(line) >= 1 + _PROJECT_HEX_LEN:
        hex_color = line[1 : 1 + _PROJECT_HEX_LEN]
        rest = line[1 + _PROJECT_HEX_LEN :]
        if rest.startswith(PROJECT_LABEL_MARKER):
            end = rest.find(PROJECT_LABEL_MARKER, len(PROJECT_LABEL_MARKER))
            if end != -1:
                return (
                    hex_color,
                    rest[len(PROJECT_LABEL_MARKER) : end],
                    rest[end + len(PROJECT_LABEL_MARKER) :],
                )
        return hex_color, "", rest
    return "", "", line


def _split_row_marker(line: str) -> tuple[str, str]:
    """Split a leading color marker (overdue or priority) off an overlay row.

    Args:
        line: One overlay row that may start with a private-use marker.

    Returns:
        A ``(marker, remainder)`` pair; ``marker`` is empty for plain rows.
    """
    if line and line[0] in _MARKER_COLORS:
        return line[0], line[1:]
    return "", line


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

    Args:
        line: One overlay row that may carry zero or more inline
            ``PROJECT_ROW_MARKER`` + ``RRGGBB`` runs (after any leading
            project marker has already been split off by
            :func:`_split_project_marker`).

    Returns:
        ``(body, projects)`` where ``body`` is ``line`` with each project
        run replaced by a distinct placeholder, and ``projects`` is the ordered
        list of ``(placeholder, hex_color, label)`` triples (``label`` is the
        optional external tag carried in :data:`PROJECT_LABEL_MARKER`
        delimiters, or ``""``). A marker with fewer than six following hex
        digits is treated as a stray glyph and copied through as text rather
        than producing a malformed token.
    """
    projects: list[tuple[str, str, str]] = []
    parts: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == PROJECT_ROW_MARKER and i + 1 + _PROJECT_HEX_LEN <= n:
            body = line[i + 1 :]
            if _HEX_RE.match(body[:_PROJECT_HEX_LEN]):
                hex_color = body[:_PROJECT_HEX_LEN]
                rest = body[_PROJECT_HEX_LEN:]
                label = ""
                consumed = 1 + _PROJECT_HEX_LEN
                if rest.startswith(PROJECT_LABEL_MARKER):
                    end = rest.find(
                        PROJECT_LABEL_MARKER, len(PROJECT_LABEL_MARKER)
                    )
                    if end != -1:
                        label = rest[len(PROJECT_LABEL_MARKER) : end]
                        consumed += end + len(PROJECT_LABEL_MARKER)
                placeholder = f"\x00PROJ{len(projects)}\x00"
                projects.append((placeholder, hex_color, label))
                parts.append(placeholder)
                i += consumed
                continue
        parts.append(line[i])
        i += 1
    return "".join(parts), projects


def _split_commit_cell_segments(
    line: str,
    *,
    trace: bool = True,
) -> tuple[str, list[tuple[str, str, int, str, int | None, bool]]]:
    """Replace encoded commit and runtime cells with markup placeholders.

    Parameters: line - overlay row that may carry cell tokens; trace - whether
        to write diagnostics to stdout.
    Returns: the placeholder row and each cell's placeholder, color, opacity,
        label, optional weekly fill as alpha, and runtime marker flag.
        Malformed markers remain text.
    """
    if trace:
        print(f"line={line}, trace={trace}")
    cells: list[tuple[str, str, int, str, int | None, bool]] = []
    parts: list[str] = []
    i = 0
    n = len(line)
    fields_len = 1 + _COMMIT_CELL_HEX_LEN + _COMMIT_CELL_ALPHA_LEN
    token_len = fields_len + _COMMIT_CELL_LABEL_LEN
    while i < n:
        is_runtime = line[i] == RUNTIME_CELL_MARKER
        start = i + int(is_runtime)
        week_fill = None
        if (start + 6 < n and line[start] == WEEK_TOKEN_FILL_MARKER
                and line[start + 1:start + 6].isdigit() and line[start + 6] == COMMIT_CELL_MARKER):
            week_fill = int(line[start + 1:start + 6])
            start += 6
        if start + token_len <= n and line[start] == COMMIT_CELL_MARKER:
            hex_color = line[start + 1 : start + 1 + _COMMIT_CELL_HEX_LEN]
            alpha_text = line[start + 1 + _COMMIT_CELL_HEX_LEN : fields_len + start]
            label = line[start + fields_len : start + token_len]
            if _HEX_RE.match(hex_color) and alpha_text.isdigit():
                placeholder = f"\x00CELL{len(cells)}\x00"
                if is_runtime:
                    label = label[:COMMIT_GRID_TOKEN_WIDTH]
                cells.append((placeholder, hex_color, int(alpha_text), label, week_fill, is_runtime))
                parts.append(placeholder)
                i = start + token_len
                continue
        parts.append(line[i])
        i += 1
    result = "".join(parts), cells
    if trace:
        print(result)
    return result


# Leading selection markers on a list row, longest first so ``▶⤷`` is matched
# before ``▶``. The project square is inserted after this prefix so the caret
# keeps the leftmost column and the square sits directly before the note text.
_SELECTION_PREFIXES = ("▶⤷ ", "▶ ", "  ")


def _leading_selection_width(text: str) -> int:
    """Return the character length of a row's leading caret/indent, or ``0``."""
    for prefix in _SELECTION_PREFIXES:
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
    if trace:
        print(f"display_text_chars={len(display_text)}, trace={trace}")
    plain_lines: list[str] = []
    markup_lines: list[str] = []
    for line in display_text.replace(REVIEW_FOOTER, "\n").split("\n"):
        line = line.removeprefix(AUTO_PUSH_DISABLED_MARKER)
        acc_label = ""
        if line.endswith("\ue093") and "\ue092" in line:
            line, acc_label = line.rsplit("\ue092", 1)
            acc_label = acc_label[:-1]
            line += "\ue094"
        if line.startswith(CODE_ROW_START):
            visible, contents = split_history_code_row(line)
            if contents is not None:
                plain_lines.append(visible)
                markup_lines.append('<span foreground="#b9e4f4">' + escape(visible) + '</span>')
                continue
        # The centered completion-footer header carries a leading marker so the
        # overlay formatter passes it through unwrapped; strip it here before
        # the rest of the pipeline treats it as row text.
        if line.startswith(COMPLETION_FOOTER_HEADER_MARKER):
            line = line[len(COMPLETION_FOOTER_HEADER_MARKER) :].removeprefix(AUTO_PUSH_DISABLED_MARKER)
        # Pull the pixel-exact age padding out first and carry it as a single
        # placeholder char through the rest of the pipeline; it is restored as
        # plain spaces (plain text) and a stretched blank (markup) at the end.
        head, tail, pad_spaces, pad_extra_px = _split_age_pad(line)
        if pad_spaces >= 0:
            line = f"{head}{_AGE_PAD_PLACEHOLDER}{tail}"
        deadline_bg_hex, line = _split_deadline_bg_marker(line)
        project_hex, project_label, line = _split_project_marker(line)
        marker, plain = _split_row_marker(line)
        # The completion footer packs several PROJECT_ROW_MARKER+RRGGBB runs
        # onto one line; only the leading one was split above, so replace
        # every additional inline project run with a placeholder and re-insert
        # each as a colored ■ below (otherwise the 2nd/3rd/4th projects render
        # as the raw hex glued onto the project name, since the leading-marker
        # strip above only handles the first one).
        plain, _inline_projects = _split_inline_project_segments(plain)
        # Tags may sit inline (between the project square and the bell) rather
        # than at the tail, so replace each segment with a placeholder and
        # re-insert the colored, cursive name span at its original position.
        plain, _tag_tokens = _split_tag_segments(plain)
        # Commit-activity grid cells: one placeholder per drawn day, each with
        # its own colour *and* opacity, re-inserted as a one-glyph span below.
        plain, _commit_cells = _split_commit_cell_segments(plain, trace=trace)
        # Colored-foreground runs (the (N) unpushed suffix and the UNPUSHED
        # COMMITS counter) ride as opaque placeholders so the visible text is
        # preserved in plain and wrapped in a Pango span of the run's own color
        # in markup below.
        plain, _fg_tokens = _split_fg_segments(plain)
        # Keep the map outside the code selection. The two cursors move independently.
        map_text = map_markup = ""
        if marker in REVIEW_ROW_TEXT_COLORS and _fg_tokens:
            token, cell, tint = _fg_tokens[-1]
            suffix = " │ " + token
            if plain.endswith(suffix) and tint in (REVIEW_PENDING_TEXT_COLOR, REVIEW_REVIEWED_TEXT_COLOR):
                _fg_tokens.pop()
                plain = plain.removesuffix(suffix)
                map_text = " │ " + cell
                map_markup = " │ " + _colored(escape(cell), tint)
        color = _MARKER_COLORS.get(marker) if marker else None
        struck = marker == DONE_ROW_MARKER
        if project_hex:
            # Split the leading caret/indent off so the square lands between it
            # and the note text: "▶ ■ text" rather than "■ ▶ text". A leading
            # pin (leftmost status glyph) stays between caret and square:
            # "▶ 📌 ■ text".
            width = _leading_selection_width(plain)
            head, body = plain[:width], plain[width:]
            pin_plain, body = _split_leading_pin(body)
            label_plain = f"{project_label} " if project_label else ""
            plain = f"{head}{pin_plain}{label_plain}■ {body}"
            head_markup = _colored(escape(head), color)
            pin_markup = _colored(escape(pin_plain), color) if pin_plain else ""
            body_markup = _colored(escape(body), color)
            label_markup = (
                f'<span foreground="#{project_hex}">{escape(project_label)} </span>'
                if project_label
                else ""
            )
            square_markup = f'<span foreground="#{project_hex}">■</span> '
            markup = (
                f"{head_markup}{pin_markup}{label_markup}{square_markup}{body_markup}"
            )
        else:
            markup = _colored(escape(plain), color)
        # Re-insert each inline completion-bar project as a colored ■ in
        # place, with its optional external label just left of the square in the
        # same color; the leading project (note-row square) was handled above.
        for placeholder, hex_color, inline_label in _inline_projects:
            label_plain = f"{inline_label} " if inline_label else ""
            plain = plain.replace(placeholder, f"{label_plain}■ ")
            label_markup = (
                f'<span foreground="#{hex_color}">{escape(inline_label)} </span>'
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
            inner = f"<b>{escape(name)}</b>" if is_badge else f"<i>{escape(name)}</i>"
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
                    f'<span background="#{WEEK_TIME_FILL_HEX}" background_alpha="{week_fill or 0}">'
                    f'<span foreground="#{hex_color}"><b>{escape(label)}</b></span></span>'
                )
                markup = markup.replace(placeholder, label_markup)
                continue
            label_markup = escape(label)
            star_start = COMMIT_GRID_STAR_LEFT_PAD
            star_end = star_start + 1 + COMMIT_GRID_STAR_DIGITS
            if alpha > 0 and label[star_start:star_start + 1] == "★":
                star_run = label[star_start:star_end].rstrip()
                label_markup = (
                    f'{escape(label[:star_start])}'
                    f'<span foreground="{STAR_TEXT_COLOR}">'
                    f'{escape(star_run)}</span>'
                    f'{escape(label[star_start + len(star_run):])}'
                )
            ink = COMMIT_GRID_LABEL_HEX
            if week_fill is not None:
                # Keep daily commit tint confined to its label area. The token
                # lane exposes the continuous weekly background with light ink.
                commit_label = label[:-COMMIT_GRID_TOKEN_WIDTH]
                label_markup = escape(commit_label)
                if "★" in commit_label:
                    star_run = commit_label[star_start:star_end].rstrip()
                    label_markup = (
                        escape(commit_label[:star_start])
                        + f'<span foreground="{STAR_TEXT_COLOR}">{escape(star_run)}</span>'
                        + escape(commit_label[star_start + len(star_run):])
                    )
                if alpha > 0:
                    label_markup = (
                        f'<span background="#{hex_color}" background_alpha="{alpha}" '
                        f'foreground="#{ink}">{label_markup}</span>'
                    )
                token_markup = (
                    f'<span foreground="#f5f5f5">{escape(label[-COMMIT_GRID_TOKEN_WIDTH:])}</span>'
                )
                if week_fill > 0:
                    # Paint only the right-hand token lane; daily commit and
                    # star styling remain separate from the weekly meter.
                    token_markup = (
                        f'<span background="#{WEEK_TOKEN_FILL_HEX}" '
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
                f'<span foreground="{color}">{escape(content)}</span>',
            )
        if font_scale := _MARKER_FONT_SCALES.get(marker):
            markup = f'<span size="{font_scale:.0%}">{markup}</span>'
        if pad_spaces >= 0:
            # letter_spacing stretches the trailing blank by the residual
            # pixels, so the age token starts on the exact measured column even
            # when the row carries emoji or CJK glyphs that are not a whole
            # number of monospace cells wide.
            spacing = int(pad_extra_px) * _PANGO_SCALE
            stretched = f'<span letter_spacing="{spacing}"> </span>'
            plain = plain.replace(_AGE_PAD_PLACEHOLDER, " " * pad_spaces)
            markup = markup.replace(
                _AGE_PAD_PLACEHOLDER,
                " " * max(pad_spaces - 1, 0) + stretched,
            )
        if acc_label:
            plain = plain.replace("\ue094", acc_label)
            markup = markup.replace("\ue094", '<span background="#3e203d" foreground="#ffffff">' + escape(acc_label) + '</span>')
        if struck:
            markup = f"<s>{markup}</s>"
        is_selected = plain.startswith(("▶ ", "▶⤷ "))
        # Skip the flat blue selection span when a deadline wash is present:
        # nested Pango backgrounds do not blend (innermost fully replaces the
        # outer), so nesting blue over the wash would hide the proximity color
        # under the caret. Selected deadline rows lighten the wash instead.
        if is_selected and not deadline_bg_hex:
            markup = (
                f'<span background="{SELECTED_ROW_BACKGROUND_COLOR}" '
                f'background_alpha="{SELECTED_ROW_BACKGROUND_ALPHA}">'
                f"{markup}</span>"
            )
        if deadline_bg_hex:
            wash_hex = (
                lighten_hex_color(deadline_bg_hex, SELECTED_DEADLINE_LIGHTEN)
                if is_selected
                else deadline_bg_hex
            )
            markup = (
                f'<span background="#{wash_hex}" '
                f'background_alpha="{DEADLINE_BG_ALPHA}">'
                f"{markup}</span>"
            )
        plain_lines.append(plain + map_text)
        markup_lines.append(markup + map_markup)
    result = "\n".join(plain_lines), "\n".join(markup_lines)
    if trace:
        print(f"plain_chars={len(result[0])} markup_chars={len(result[1])}")
    return result


def _colored(escaped: str, color: str | None) -> str:
    """Wrap already-escaped text in a Pango color span, or return it unchanged."""
    if not color:
        return escaped
    return f'<span foreground="{color}">{escaped}</span>'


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


def longest_selected_line(display_text: str) -> str | None:
    """Return the longest ``▶`` row in formatted overlay text, if any.

    Leading color markers are stripped so a selected overdue or prioritized row
    measures the same width as an unmarked one.
    """
    selected = [
        stripped
        for line in display_text.splitlines()
        for after_bg in (_split_deadline_bg_marker(line)[1],)
        for stripped in (_split_row_marker(after_bg)[1],)
        if stripped.startswith("▶ ")
    ]
    if not selected:
        return None
    return max(selected, key=len)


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
    selected = longest_selected_line(display_text)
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
    selected = longest_selected_line(display_text)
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
    return overlay_window_width_px(content_width_px, monitor_width_px)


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

    Args:
        previous_size: Size held so far, or None when the popup was just
            (re)shown — which snaps it to the fresh content's natural size.
        natural_size: Natural ``(width, height)`` of the current content.

    Returns:
        The ``(width, height)`` to enforce as the window's minimum size.
    """
    natural_w = max(int(natural_size[0]), 1)
    natural_h = max(int(natural_size[1]), 1)
    if previous_size is None:
        return (natural_w, natural_h)
    return (
        max(int(previous_size[0]), natural_w),
        max(int(previous_size[1]), natural_h),
    )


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


def selected_line_start_visible_in_viewport(horizontal_scroll_offset: int) -> bool:
    """Return whether the ``▶`` marker at the label's left edge is in view.

    Args:
        horizontal_scroll_offset: Current horizontal scroll offset in pixels.

    Returns:
        True when the viewport includes column zero (the marker column).
    """
    return int(horizontal_scroll_offset) <= 0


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

    Args:
        display_text: Overlay label text after formatting.
        pixels_per_char: Measured average character width from the GTK probe.
        base_max_width_px: Default monitor-derived overlay width cap.
        monitor_width_px: On-screen popup width cap (monitor width).
        horizontal_scroll_offset: Current horizontal scroll offset in pixels.

    Returns:
        True when the entire selected row is visible without horizontal scroll.
    """
    line_width = selected_line_width_px(
        display_text,
        pixels_per_char=pixels_per_char,
    )
    if line_width is None:
        return True
    content = required_content_width_px(
        display_text,
        pixels_per_char=pixels_per_char,
        base_max_width_px=base_max_width_px,
    )
    window = notes_overlay_window_width_px(
        display_text,
        content,
        monitor_width_px,
        pixels_per_char=pixels_per_char,
    )
    offset = int(horizontal_scroll_offset)
    return offset <= 0 and offset + window >= line_width


def _wrap_expanded_selected_row(paragraph: str, wrap_char_count: int) -> list[str]:
    """Continue an expanded ``▶⤷`` row's full text on wrapped lines below the marker."""
    body = paragraph[3:]
    budget = max(wrap_char_count - 2, 1)
    chunks = _wrap_body_to_chunks(body, budget)
    if not chunks:
        return ["▶ "]
    lines = ["▶ " + chunks[0]]
    lines.extend("  " + chunk for chunk in chunks[1:])
    return lines


def _wrap_plain_paragraph(paragraph: str, wrap_char_count: int) -> list[str]:
    if not paragraph:
        return [""]
    return _wrap_body_to_chunks(paragraph, wrap_char_count)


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
        cut = _last_whitespace(segment)
        if cut is None or cut <= 0:
            cut = len(segment)
        chunks.append(body[start : start + cut])
        start += cut
    return chunks


def _last_whitespace(text: str) -> int | None:
    for index in range(len(text) - 1, -1, -1):
        if text[index].isspace():
            return index + 1
    return None
