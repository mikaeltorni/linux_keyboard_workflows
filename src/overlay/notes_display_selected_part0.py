"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display_selected.py (SRP split): part0.

The facade notes_display_selected.py re-exports these names so existing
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

import importlib as _importlib


def _facade():
    """Return the facade module overlay.notes_display_selected (lazy import avoids a cycle).

    Parameters: none.
    Returns: the overlay.notes_display_selected module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_display_selected')


def _facade():
    """Return the facade module overlay.notes_display (lazy import avoids a cycle).

    Parameters: none.
    Returns: the overlay.notes_display module, which re-exports every name moved out of it.
    """
    import importlib as _il
    return _il.import_module(__package__ + "." + 'notes_display')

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

# A line holding this marker plus a JSON list of catalog cells expands,
# helper-side, into a row-major grid packed to the real window width (0xE029 is
# the next free private-use codepoint). Same reason as the rule above: the app
# process cannot measure the font, so a pre-packed grid either wastes two thirds
# of the width or overflows it (see :func:`catalog_columns_payload`).
CATALOG_PAYLOAD_MARKER = "\ue029"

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

ActivityCountMaps = tuple[dict[str, int], dict[str, int], dict[str, int], dict[str, int]]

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

def _split_age_pad(line: str) -> tuple[str, str, int, int]:
    """Split a pixel-exact age padding run out of a row.

    Args:
        line: One overlay row that may contain an age padding run.

    Returns:
        ``(head, tail, spaces, extra_px)`` with the run removed between ``head``
        and ``tail``; ``spaces`` is ``-1`` when the row carries no (well-formed)
        padding run, in which case ``head`` holds the untouched line.
    """
    start = line.find(_facade().AGE_PAD_MARKER)
    if start == -1:
        return line, "", -1, 0
    end = line.find(_facade().AGE_PAD_END, start)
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

def split_age_suffix(line: str) -> tuple[str, str]:
    """Split a trailing age run off an overlay row.

    Args:
        line: One overlay row that may end with an age run.

    Returns:
        ``(body, age_text)``; ``age_text`` is ``""`` when the row carries no
        (well-formed) trailing age run, leaving ``body`` untouched.
    """
    if not line.endswith(_facade().AGE_SUFFIX_END):
        return line, ""
    start = line.rfind(_facade().AGE_SUFFIX_MARKER)
    if start == -1:
        return line, ""
    return line[:start], line[start + 1 : -1]

def split_history_timestamp_suffix(line: str) -> tuple[str, str]:
    """Extract a history timestamp without treating arbitrary row text as one."""
    if not line.endswith(_facade().HISTORY_TIMESTAMP_FG_END):
        return line, ""
    start = line.rfind(_facade().HISTORY_TIMESTAMP_FG_MARKER)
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
    if index < 0 or index >= banks * _facade().SLOT_BANK_SIZE:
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

def _split_completion_footer_segments(line: str) -> list[str]:
    """Split a packed footer row into per-project segments."""
    parts = line.split(f"  {_facade().PROJECT_ROW_MARKER}")
    if not parts:
        return [line]
    segments = [parts[0]]
    segments.extend(f"{_facade().PROJECT_ROW_MARKER}{part}" for part in parts[1:])
    return segments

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

# Gap between the header's status clusters (UNPUSHED COMMITS and TOTAL).
# A single fixed separator keeps the two runs a visually grouped cluster and
# keeps the centering math a simple ``len(sep) * (count - 1)`` correction.
_HEADER_CLUSTER_SEP = "    "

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

# Blank columns between the bars block and the graph, so the graph reads as a
# separate panel instead of running into the widest bar row.
COMMIT_GRAPH_GAP = 2

def _star_loss_lane(count: int) -> str:
    """Draw an unsigned red star field before the day's regular activity cell.

    Parameters: count - published number of removals for the local day.
    Returns: the colored field padded to the graph's reserved visible width.
    """
    print(f"count={count}")
    label = ""
    if count > 0:
        amount = str(count) if count < 10 ** _facade().COMMIT_GRID_STAR_DIGITS else "+"
        label = f"★{amount}"
    result = (
        f"{_facade().DIFF_DEL_FG_MARKER}{label}{_facade().DIFF_DEL_FG_END}" if label else ""
    ) + " " * (_facade()._STAR_LOSS_LANE_WIDTH - len(label))
    print(result)
    return result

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

# Appended to a collapsed selected row when a note has hidden lines below.
COLLAPSED_MULTILINE_SUFFIX = " ..."

# Shipped in raw overlay rows; resolved to :data:`COLLAPSED_MULTILINE_SUFFIX`
# only when the row still fits after appending it.
COLLAPSED_MULTILINE_PENDING = "\x00mlpending\x00"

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

