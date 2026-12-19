"""Semi-transparent GTK popup that renders the in-progress § sequence.

The window is a borderless, click-through-feeling popup (it never accepts
keyboard focus, so it cannot steal input from the application underneath). It
renders the captured characters in a monospace label on a translucent rounded
background, sizing itself to its content: a single character wide when empty and
growing as more characters are typed.

This module imports GTK at import time and must therefore only be loaded when a
display is available. Callers that may run headless should guard the import.

Components:
    - SequenceOverlayWindow: The GTK popup widget and its rendering helpers.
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

from .overlay_window_geometry import _impl_SequenceOverlayWindow__apply_sticky_size, _impl_SequenceOverlayWindow__apply_wrap_request, _impl_SequenceOverlayWindow__default_wrap_width, _impl_SequenceOverlayWindow__measure_content_width, _impl_SequenceOverlayWindow__measure_markup_px, _impl_SequenceOverlayWindow__wrapped_display_text, _impl_SequenceOverlayWindow_actual_height, _impl_SequenceOverlayWindow_actual_width, _impl_SequenceOverlayWindow_content_width_px, _impl_SequenceOverlayWindow_destroy, _impl_SequenceOverlayWindow_ensure_selected_note_visible, _impl_SequenceOverlayWindow_hide, _impl_SequenceOverlayWindow_is_visible, _impl_SequenceOverlayWindow_move_to, _impl_SequenceOverlayWindow_preferred_height, _impl_SequenceOverlayWindow_preferred_width, _impl_SequenceOverlayWindow_screen_rect, _impl_SequenceOverlayWindow_set_color, _impl_SequenceOverlayWindow_set_hover_dimmed, _impl_SequenceOverlayWindow_set_max_width, _impl_SequenceOverlayWindow_set_review_limits, _impl_SequenceOverlayWindow_set_viewport_size, _impl_SequenceOverlayWindow_set_viewport_width, _impl_SequenceOverlayWindow_show, _impl_SequenceOverlayWindow_width_for_monitor_geometry
from .overlay_window_history import _impl_SequenceOverlayWindow__clear_history_copy_confirmation, _impl_SequenceOverlayWindow__draw_week_token_meters, _impl_SequenceOverlayWindow__expire_history_copy_confirmation, _impl_SequenceOverlayWindow__footer_rectangles, _impl_SequenceOverlayWindow__history_code_rectangles, _impl_SequenceOverlayWindow__on_history_code_click, _impl_SequenceOverlayWindow__refresh_history_code_input, _impl_SequenceOverlayWindow__show_history_copy_confirmation
from .overlay_window_input import _impl_SequenceOverlayWindow__apply_css, _impl_SequenceOverlayWindow__drain_gtk_events, _impl_SequenceOverlayWindow__enable_rgba, _impl_SequenceOverlayWindow__make_click_through
from .overlay_window_theme import _OVERLAY_CSS, _logger
from .overlay_window_widgets import _impl_SequenceOverlayWindow___init__, _impl_SequenceOverlayWindow__apply_sync_badge, _impl_SequenceOverlayWindow__create_new_widgets, _impl_SequenceOverlayWindow__create_review_footer, _impl_SequenceOverlayWindow__rebuild_widgets, _impl_SequenceOverlayWindow__set_image_thumbnails, _impl_SequenceOverlayWindow__split_review_footer, _impl_SequenceOverlayWindow_set_text



class SequenceOverlayWindow:
    """A borderless translucent popup showing the captured sequence text.

The widget is created lazily on first show so that constructing the object
(e.g. in the controller's thread bootstrap) does not require a realized
display until it is actually needed.

All methods in this class must be invoked from the GTK main thread."""
    # Placeholder rendered when no characters have been captured yet, giving the
    # empty box a stable ~1 character width instead of collapsing to nothing.
    EMPTY_PLACEHOLDER = " "  # thin space

    MAX_WIDTH_FALLBACK_PX = 1600

    MIN_WRAP_WIDTH_PX = 240

    # Pixels kept free on each side so a full-width overlay never touches the
    # monitor edge.
    MONITOR_EDGE_MARGIN_PX = 24

    def _create_new_widgets(self):
        return _impl_SequenceOverlayWindow__create_new_widgets(self)
    def _create_review_footer(self):
        return _impl_SequenceOverlayWindow__create_review_footer(self)
    def __init__(self):
        return _impl_SequenceOverlayWindow___init__(self)
    def _draw_week_token_meters(self, label, context):
        return _impl_SequenceOverlayWindow__draw_week_token_meters(self, label, context)
    def _enable_rgba(self, window: Gtk.Window):
        return _impl_SequenceOverlayWindow__enable_rgba(self, window)
    def _history_code_rectangles(self):
        return _impl_SequenceOverlayWindow__history_code_rectangles(self)
    def _footer_rectangles(self, footer: Gtk.Label):
        return _impl_SequenceOverlayWindow__footer_rectangles(self, footer)
    def _on_history_code_click(self, window, event):
        return _impl_SequenceOverlayWindow__on_history_code_click(self, window, event)
    def _show_history_copy_confirmation(self):
        return _impl_SequenceOverlayWindow__show_history_copy_confirmation(self)
    def _clear_history_copy_confirmation(self):
        return _impl_SequenceOverlayWindow__clear_history_copy_confirmation(self)
    def _expire_history_copy_confirmation(self):
        return _impl_SequenceOverlayWindow__expire_history_copy_confirmation(self)
    def _refresh_history_code_input(self, *_args):
        return _impl_SequenceOverlayWindow__refresh_history_code_input(self, *_args)
    def _make_click_through(self, window: Gtk.Window):
        return _impl_SequenceOverlayWindow__make_click_through(self, window)
    def _apply_css(self):
        return _impl_SequenceOverlayWindow__apply_css(self)
    def set_text(self, text: str):
        return _impl_SequenceOverlayWindow_set_text(self, text)
    def _split_review_footer(self, body: str):
        return _impl_SequenceOverlayWindow__split_review_footer(self, body)
    def _rebuild_widgets(self, text: str):
        return _impl_SequenceOverlayWindow__rebuild_widgets(self, text)
    def _set_image_thumbnails(self, paths: list[str]):
        return _impl_SequenceOverlayWindow__set_image_thumbnails(self, paths)
    def _apply_sync_badge(self, badge: str | None):
        return _impl_SequenceOverlayWindow__apply_sync_badge(self, badge)
    def set_viewport_width(self, width: int | None):
        return _impl_SequenceOverlayWindow_set_viewport_width(self, width)
    def ensure_selected_note_visible(self):
        return _impl_SequenceOverlayWindow_ensure_selected_note_visible(self)
    def set_color(self, color: str | None):
        return _impl_SequenceOverlayWindow_set_color(self, color)
    def set_max_width(self, width: int | None):
        return _impl_SequenceOverlayWindow_set_max_width(self, width)
    def move_to(self, x: int, y: int):
        return _impl_SequenceOverlayWindow_move_to(self, x, y)
    def show(self):
        return _impl_SequenceOverlayWindow_show(self)
    def hide(self):
        return _impl_SequenceOverlayWindow_hide(self)
    def is_visible(self):
        return _impl_SequenceOverlayWindow_is_visible(self)
    def _drain_gtk_events(self):
        return _impl_SequenceOverlayWindow__drain_gtk_events(self)
    def _measure_content_width(self, display_text: str):
        return _impl_SequenceOverlayWindow__measure_content_width(self, display_text)
    def content_width_px(self):
        return _impl_SequenceOverlayWindow_content_width_px(self)
    def preferred_height(self):
        return _impl_SequenceOverlayWindow_preferred_height(self)
    def actual_width(self):
        return _impl_SequenceOverlayWindow_actual_width(self)
    def actual_height(self):
        return _impl_SequenceOverlayWindow_actual_height(self)
    def screen_rect(self):
        return _impl_SequenceOverlayWindow_screen_rect(self)
    def set_hover_dimmed(self, dimmed: bool, *, dim_opacity: float):
        return _impl_SequenceOverlayWindow_set_hover_dimmed(self, dimmed, dim_opacity=dim_opacity)
    def preferred_width(self):
        return _impl_SequenceOverlayWindow_preferred_width(self)
    @classmethod
    def width_for_monitor_geometry(cls, monitor_rect: tuple[int, int, int, int]):
        return _impl_SequenceOverlayWindow_width_for_monitor_geometry(cls, monitor_rect)
    def _default_wrap_width(self):
        return _impl_SequenceOverlayWindow__default_wrap_width(self)
    def _measure_markup_px(self, markup: str):
        return _impl_SequenceOverlayWindow__measure_markup_px(self, markup)
    def _wrapped_display_text(self, text: str):
        return _impl_SequenceOverlayWindow__wrapped_display_text(self, text)
    def set_review_limits(self, limits: tuple[int, int] | None):
        return _impl_SequenceOverlayWindow_set_review_limits(self, limits)
    def set_viewport_size(self, size: tuple[int, int] | None):
        return _impl_SequenceOverlayWindow_set_viewport_size(self, size)
    def _apply_sticky_size(self):
        return _impl_SequenceOverlayWindow__apply_sticky_size(self)
    def _apply_wrap_request(self):
        return _impl_SequenceOverlayWindow__apply_wrap_request(self)
    def destroy(self):
        return _impl_SequenceOverlayWindow_destroy(self)
