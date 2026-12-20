"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/notes_display.py (SRP split): TimelineItem.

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
            _facade().TIMELINE_DEADLINE_MARKER
            if self.kind == "deadline"
            else _facade().TIMELINE_EVENT_MARKER
        )

    def span_label(self) -> str:
        """Return the ``HH:MM–HH:MM`` (or single ``HH:MM``) time label."""
        if self.end_label is not None:
            return f"{self.start_label}–{self.end_label}"
        return self.start_label

