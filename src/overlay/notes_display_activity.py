"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): activity.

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
    return _facade().CATALOG_PAYLOAD_MARKER + _facade().json.dumps(items, separators=(",", ":"))

def _cells_from_catalog_payload(line: str) -> list[str] | None:
    """Decode a :func:`catalog_columns_payload` line, or ``None``.

    Args:
        line: A single overlay line, possibly a catalog payload.

    Returns:
        The catalog cells, or ``None`` when the line is not a payload or its
        JSON is malformed (in which case the caller renders it verbatim).
    """
    if not line.startswith(_facade().CATALOG_PAYLOAD_MARKER):
        return None
    try:
        data = _facade().json.loads(line[len(_facade().CATALOG_PAYLOAD_MARKER):])
    except (ValueError, TypeError):
        return None
    if not isinstance(data, list):
        return None
    return [str(cell) for cell in data]

def _activity_counts_from_commit_graph_payload(
    line: str,
) -> tuple[dict[str, int], dict[str, int], dict[str, int]] | None:
    """Read the count fields for legacy activity consumers.

    Parameters: line - one raw overlay payload line.
    Returns: commit, star and token maps, or None for other lines.
    """
    print(f"line={line}")
    decoded = _facade()._decode_commit_graph_payload(line)
    result = decoded[0][:3] if decoded is not None else None
    print(result)
    return result

def cached_completion_footer_wrap_budget() -> int | None:
    """Return the footer wrap budget configured by the overlay probe, if any."""
    return _facade()._COMPLETION_FOOTER_WRAP_BUDGET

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
    start_col = _facade()._hour_column(item.start_hours, frame_width, duration)
    end_col = (
        max(_facade()._hour_column(item.end_hours, frame_width, duration), start_col)
        if item.end_hours is not None
        else start_col
    )
    time_text = f"{item.marker()} {item.span_label()}"
    title = _facade()._timeline_label(item.text)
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
    top = _facade()._BOX_TL + (_facade()._BOX_H + time_text + " ").ljust(interior, _facade()._BOX_H)[:interior] + _facade()._BOX_TR
    middle = _facade()._BOX_V + (" " + title).ljust(interior)[:interior] + _facade()._BOX_V
    bottom = _facade()._BOX_BL + _facade()._BOX_H * interior + _facade()._BOX_BR
    return _facade()._EventBox(left=left, width=box_width, top=top, middle=middle, bottom=bottom)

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
        f"{_facade().TAG_ROW_MARKER}{hex_color}{name}{_facade().TAG_NAME_TERMINATOR}"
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
    hex_color = _facade().AGENT_PHASE_BADGE_COLORS.get(
        phase, _facade().AGENT_PHASE_BADGE_COLORS["UNKNOWN"]
    )
    return f"{_facade().AGENT_BADGE_MARKER}{hex_color}{text}{_facade().TAG_NAME_TERMINATOR}"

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
    hue = _facade()._BEHIND_HUE_GREEN + fraction * (_facade()._BEHIND_HUE_RED - _facade()._BEHIND_HUE_GREEN)
    red, green, blue = _facade().colorsys.hsv_to_rgb(
        hue / 360.0, _facade()._BEHIND_FG_SATURATION, _facade()._BEHIND_FG_VALUE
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
    hex_color = _facade().behind_badge_hex(behind, scale_max)
    return (
        f"{_facade().AGENT_BADGE_MARKER}{hex_color}{_facade().BEHIND_GLYPH}{behind}{_facade().TAG_NAME_TERMINATOR}"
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
    glyph, brand_hex = _facade().AGENT_BRANDS.get(cli, _facade().DEFAULT_AGENT_BRAND)
    segments = [
        f"{_facade().AGENT_BADGE_MARKER}{brand_hex}{glyph}{_facade().TAG_NAME_TERMINATOR}"
    ]
    if (
        cli == "ca"
        and isinstance(codex_instance, int)
        and not isinstance(codex_instance, bool)
        and codex_instance > 0
    ):
        segments.append(
            f"{_facade().AGENT_BADGE_MARKER}{_facade().CODEX_INSTANCE_BADGE_COLOR}"
            f"CX{codex_instance}{_facade().TAG_NAME_TERMINATOR}"
        )
    if model:
        segments.append(
            f"{_facade().AGENT_BADGE_MARKER}{brand_hex}"
            f"{model.upper()}{_facade().TAG_NAME_TERMINATOR}"
        )
    # The reasoning rung only makes sense next to a model: once the model is
    # cleared (Alt+Backspace) the effort no longer applies to anything, so a
    # leftover indicator would misreport the note's config.
    if effort and model:
        effort_hex = _facade().AGENT_EFFORT_COLORS.get(
            effort.lower(), _facade().DEFAULT_AGENT_EFFORT_COLOR
        )
        segments.append(
            f"{_facade().AGENT_BADGE_MARKER}{effort_hex}"
            f"{effort.upper()}{_facade().TAG_NAME_TERMINATOR}"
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
    return f"{_facade().NIGHT_MODE_MARKER}"

def build_cannot_one_agent_badge() -> str:
    """Return the robot+stop glyphs for a note marked not doable with one agent.

    Sits with the other status glyphs (pin / night mode / chronotype) so a
    marked note is obvious before the user presses Enter to send it.

    Returns:
        Adjacent robot face + stop sign (``CANNOT_ONE_AGENT_MARKER``). Overlay
        is monospaced text, so glyphs are sequential rather than true-stacked.
    """
    return _facade().CANNOT_ONE_AGENT_MARKER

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
    return _facade().CHRONOTYPE_BAND_MARKERS.get(chronotype or "", "")

def build_pin_badge() -> str:
    """Return the pushpin glyph marking a note pinned to the top of its list.

    The glyph is the leftmost content marker after the selection caret/indent
    (and left of the project square when one is present) so a pinned note is
    obvious at a glance without shifting row spacing when unpinned.

    Returns:
        A ``\U0001F4CC`` pushpin glyph treated as ordinary note text by the
        markup pass (no private-use row marker).
    """
    return f"{_facade().PIN_MARKER}"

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
    effort_hex = _facade().AGENT_EFFORT_COLORS.get(effort.lower(), _facade().DEFAULT_AGENT_EFFORT_COLOR)
    return (
        f"{_facade().AGENT_BADGE_MARKER}{effort_hex}"
        f"⚡{effort.upper()}{_facade().TAG_NAME_TERMINATOR}"
    )

def build_night_mode_badge() -> str:
    """Return the moon glyph marking a note flagged for autonomous night mode.

    The glyph sits right of the project color square in a note row so a
    night-mode note is identifiable without opening the agent menu.

    Returns:
        A ``\U0001F319`` moon glyph (the literal emoji; the markup pass treats
        it as ordinary note text, never as a private-use row marker).
    """
    return f"{_facade().NIGHT_MODE_MARKER}"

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
    widths = {index: _facade().row_display_width(lines[index]) for index in note_ages}
    age_width = max((len(text) for text, _prefix, _is_history in note_ages.values()), default=0)
    column = max(widths.values(), default=0) + _facade().AGE_COLUMN_GAP
    if column + age_width > wrap_char_count:
        column = max(wrap_char_count - age_width, 0)
    measured = _facade()._measured_row_widths(lines, note_ages, measure) if measure and note_ages else None
    if measured is not None:
        px_widths, space_px = measured
        column_px = max(px_widths.values()) + _facade().AGE_COLUMN_GAP * space_px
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
            _facade().format_history_timestamp_suffix(age_text)
            if is_history else _facade().format_age_suffix(age_text)
        )
        if is_history:
            out.append(line + " " * _facade().AGE_COLUMN_GAP + run)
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
            if pad < _facade().AGE_COLUMN_GAP and measure is not None:
                # The row overruns its reserved age field in pixels even though
                # it fits in cells: re-cut it so the age stays on this line.
                target_px = column_px + end_pad * space_px - _facade().AGE_COLUMN_GAP * space_px
                trimmed = _facade()._trim_row_to_px(line, target_px, space_px, measure)
                if trimmed is not None:
                    try:
                        trimmed_px = float(measure(_facade().notes_overlay_markup(trimmed)[1]))
                    except Exception:  # pragma: no cover - defensive
                        _facade()._logger.warning(
                            "notes_display: trimmed row measurement failed",
                            exc_info=True,
                        )
                        trimmed_px = None
                    if trimmed_px is not None:
                        _facade()._logger.debug(
                            "notes_display: trimmed an over-wide row for its age column"
                        )
                        line = trimmed
                        pad_px = column_px + end_pad * space_px - trimmed_px
                        pad = int(round(pad_px / space_px))
            if pad >= _facade().AGE_COLUMN_GAP:
                extra_px = int(round(pad_px - pad * space_px))
                out.append(line + _facade().format_age_pad(pad, extra_px) + run)
                continue
            spill_px = column_px + end_pad * space_px
            spill = int(round(spill_px / space_px))
            out.append(line)
            out.append(
                prefix
                + _facade().format_age_pad(spill, int(round(spill_px - spill * space_px)))
                + run
            )
            continue
        if pad >= _facade().AGE_COLUMN_GAP:
            out.append(line + " " * pad + run)
        else:
            out.append(line)
            out.append(prefix + " " * max(column + end_pad, 0) + run)
    return out

