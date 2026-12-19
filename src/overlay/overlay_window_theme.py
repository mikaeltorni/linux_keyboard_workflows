"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/overlay_window.py (SRP split): theme.

The facade overlay_window.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import gi
from .review_button import EDITOR_BUTTON, REVIEW_ACTIONS, REVIEW_FOOTER, request_review_action
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk, GLib  # type: ignore  # noqa: E402
from .notes_display import (
    format_notes_overlay_text,
    horizontal_scroll_offset_for_selected_line,
    notes_overlay_window_width_px,
    notes_overlay_markup,
    overlay_wrap_char_count,
    required_content_width_px,
    sticky_popup_size,
    extract_image_manager_payload,
    set_completion_footer_wrap_char_count,
)
from .history_code import CODE_ROW_START, split_history_code_row
from .sync_badge import extract_sync_badge
from .token_meter import extract_token_meter_regions, paint_token_meter_regions
from ..debug_logger import get_logger

import importlib as _importlib


def _facade():
    """Return the facade module overlay.overlay_window (lazy import avoids a cycle).

    Parameters: none.
    Returns: the overlay.overlay_window module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'overlay_window')


_logger = get_logger("overlay_window", "overlay_window.log")

# CSS controlling the translucent box. Kept here so the visual style lives in
# one place and can be tuned without touching layout code.
_OVERLAY_CSS = b"""
.phrase-overlay-box, .phrase-review-frame {
    background-color: rgba(20, 20, 20, 0.78);
    border-radius: 8px;
}
.phrase-overlay-box {
    border: 1px solid rgba(255, 255, 255, 0.18);
}
.phrase-review-frame {
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.18);
}
.phrase-review-frame scrolledwindow undershoot {
    box-shadow: none;
    border: none;
    background-color: transparent;
    background-image: none;
}
.phrase-overlay-box, .phrase-review-text {
    color: #f5f5f5;
    padding: 4px 8px;
    font-family: monospace;
    font-size: 13pt;
}
.phrase-sync-badge {
    font-style: italic;
    font-size: 10pt;
    color: #bfbfbf;
    padding: 0 4px;
}
.phrase-copy-confirmation {
    color: #f5f5f5;
    background-color: rgba(20, 45, 65, 0.97);
    border: 1px solid #b9e4f4;
    border-radius: 4px;
    padding: 3px 8px;
}
"""

