"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/overlay_window.py (SRP split): input.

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


def _impl_SequenceOverlayWindow__enable_rgba(self, window: Gtk.Window):
    """Give the window an RGBA visual so its corners can be transparent.

    Args:
        window: The popup window to configure for per-pixel alpha.
    """
    screen = window.get_screen()
    visual = screen.get_rgba_visual()
    if visual is not None:
        window.set_visual(visual)
    window.set_app_paintable(True)


def _impl_SequenceOverlayWindow__make_click_through(self, window: Gtk.Window):
    """Pass pointer clicks through except over visible framed code rows.

    Parameters: self - GTK overlay; window - popup whose input shape changes.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} window={window}")
    try:
        import cairo

        gdk_window = window.get_window()
        if gdk_window is not None:
            region = cairo.Region()
            for rect, _contents in self._history_code_rectangles():
                region.union(rect)
            gdk_window.input_shape_combine_region(region, 0, 0)
    except (ImportError, AttributeError, OSError):
        pass
    print(None)


def _impl_SequenceOverlayWindow__apply_css(self):
    """Register the overlay stylesheet on the default screen."""
    provider = _facade().Gtk.CssProvider()
    provider.load_from_data(_facade()._OVERLAY_CSS)
    _facade().Gtk.StyleContext.add_provider_for_screen(
        _facade().Gdk.Screen.get_default(),
        provider,
        _facade().Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


def _impl_SequenceOverlayWindow__drain_gtk_events(self):
    """Process pending GTK/GDK events until no new ones are waiting."""
    for _ in range(20):
        gdk_events_pending = getattr(_facade().Gdk, "events_pending", None)
        gtk_events_pending = getattr(_facade().Gtk, "events_pending", lambda: False)
        pending_gdk = gdk_events_pending() if gdk_events_pending else False
        pending_gtk = gtk_events_pending()
        if not pending_gdk and not pending_gtk:
            break
        _facade().Gtk.main_iteration_do(False)


