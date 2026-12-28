"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/overlay_window.py (SRP split): geometry.

The facade overlay_window.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import sys
import threading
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

from ..lazy_facade import facade_loader

_GEOMETRY_DEBUG = os.environ.get("KBW_DEBUG") == "1"
_facade = facade_loader(__package__, "overlay_window")


def _impl_SequenceOverlayWindow_set_viewport_width(self, width: int | None):
    """Cap the on-screen popup width to the monitor and enable horizontal scroll.

    Parameters: self - GTK overlay; width - optional width in pixels.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} width={width}", file=sys.stderr)
    try:
        requested = int(width) if width else None
        self._viewport_width_px = (
            max(requested or 0, 1) if requested is not None else None
        )
    except (TypeError, ValueError):
        self._viewport_width_px = None
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_ensure_selected_note_visible(self):
    """Reset horizontal scroll so the ``▶`` marker stays at the viewport edge.

    Parameters: self - GTK overlay.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    if self._scrolled is None or self._label is None:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    text = self._label.get_text()
    if "▶ " not in text:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    adjustment = self._scrolled.get_hadjustment()
    if adjustment is None:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    if self._viewport_width_px is None:
        adjustment.set_value(0.0)
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    base = self._max_width or self.MAX_WIDTH_FALLBACK_PX
    offset = _facade().horizontal_scroll_offset_for_selected_line(
        text,
        pixels_per_char=self._pixels_per_char,
        base_max_width_px=base,
        monitor_width_px=self._viewport_width_px,
    )
    adjustment.set_value(float(offset))
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_set_color(self, color: str | None):
    """Override the box's background color, or restore the default.

    The override lives in a widget-level CSS provider so it layers above the
    screen-level default stylesheet and can be removed without touching it.

    Parameters: self - GTK overlay instance;
    color - CSS background override, or None to restore the default
    Returns: None.

    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} color={color}", file=sys.stderr)
    stack = getattr(self, "_review_stack", None)
    if stack is not None and self._color_provider is not None:
        stack.get_style_context().remove_provider(self._color_provider)
    if not color:
        context = self._label.get_style_context()
        if self._color_provider is not None:
            context.remove_provider(self._color_provider)
            self._scrolled.get_style_context().remove_provider(self._color_provider)
            self._color_provider = None
        self._last_color = None
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None

    provider = _facade().Gtk.CssProvider()
    css = ".phrase-overlay-box, .phrase-review-frame { background-color: %s; }" % color
    try:
        provider.load_from_data(css.encode("utf-8"))
    except Exception:
        # An invalid color from config must never crash the helper.
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None

    context = self._label.get_style_context()
    if self._color_provider is not None:
        context.remove_provider(self._color_provider)
        self._scrolled.get_style_context().remove_provider(self._color_provider)
        self._color_provider = None
    context.add_provider(provider, _facade().Gtk.STYLE_PROVIDER_PRIORITY_USER)
    self._scrolled.get_style_context().add_provider(provider, _facade().Gtk.STYLE_PROVIDER_PRIORITY_USER)
    if stack is not None:
        stack.get_style_context().add_provider(provider, _facade().Gtk.STYLE_PROVIDER_PRIORITY_USER)
    self._color_provider = provider
    self._last_color = color
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_set_max_width(self, width: int | None):
    """Limit overlays to a maximum wrapped width in pixels.

    Parameters: self - GTK overlay; width - optional width in pixels.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} width={width}", file=sys.stderr)
    try:
        requested_width = int(width) if width else None
        self._max_width = (
            max(requested_width or 0, 1)
            if requested_width is not None
            else None
        )
    except (TypeError, ValueError):
        self._max_width = None

    if self._max_width is None:
        self._wrap_char_count = None
        self._applied_max_width = None
        self._apply_wrap_request()
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None

    if self._label is not None and self._max_width != self._applied_max_width:
        probe = _facade().Gtk.Label(label="")
        probe.get_style_context().add_class("phrase-overlay-box")
        long_text = "M" * 200
        short_text = "M"
        probe_window = _facade().Gtk.Window(type=_facade().Gtk.WindowType.POPUP)
        self._enable_rgba(probe_window)
        probe_window.add(probe)
        # The probe is only mapped to force GTK to compute its preferred
        # size; it must be destroyed afterwards or it lingers on screen as a
        # stray "M" bar. The finally guard runs even if measuring raises.
        try:
            probe.set_text(long_text)
            probe_window.show_all()
            self._drain_gtk_events()
            wide_width = int(probe.get_preferred_size()[1].width)
            probe.set_text(short_text)
            self._drain_gtk_events()
            base_width = int(probe.get_preferred_size()[1].width)
        finally:
            probe_window.destroy()
            self._drain_gtk_events()
        if wide_width <= base_width:
            self._pixels_per_char = 8.0
        else:
            self._pixels_per_char = (wide_width - base_width) / 199
        self._wrap_char_count = _facade().overlay_wrap_char_count(
            self._max_width,
            pixels_per_char=self._pixels_per_char,
        )
        _facade().set_completion_footer_wrap_char_count(self._wrap_char_count)
        self._applied_max_width = self._max_width

    self._apply_wrap_request()
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_move_to(self, x: int, y: int):
    """Position the top-left corner of the window in screen coordinates.

    Parameters: self - GTK overlay; x - horizontal origin; y - vertical origin.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} x={x} y={y}", file=sys.stderr)
    self._window.move(int(x), int(y))
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_show(self):
    """Realize and display the popup at its current position.

    Parameters: self - GTK overlay.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    self._visible = True
    self._window.show_all()
    # Make the popup transparent to clicks so the mouse keeps working
    # underneath it while any § interface is open.
    self._make_click_through(self._window)
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_hide(self):
    """Hide the popup without destroying it, so it can be reused.

    Draining the event loop after the unmap forces the X server to process
    the hide immediately, so the popup never lingers on screen when a HIDE
    is followed by no further events.
    Parameters: self - GTK overlay window.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    self._clear_history_copy_confirmation()
    self._visible = False
    # Drop the sticky browse size so the next open snaps back to the
    # natural size of its fresh content instead of a stale large window.
    self._sticky_size = None
    set_request = getattr(self._window, "set_size_request", None)
    if set_request is not None:
        set_request(-1, -1)
    self._window.hide()
    if getattr(self, "_review_limits", None):
        self.set_review_limits(None)
    self._drain_gtk_events()
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_is_visible(self):
    """Return whether the popup is currently mapped on screen.

    Parameters: self - GTK overlay.
    Returns: whether GTK shows the window.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    result = self._window.get_visible()
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow__measure_content_width(self, display_text: str):
    """Return the pixel width required for the current label text.

    Parameters: self - GTK overlay; display_text - rendered label.
    Returns: dimension in pixels.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} display_text=<private>", file=sys.stderr)
    base = self._max_width or self.MAX_WIDTH_FALLBACK_PX
    result = _facade().required_content_width_px(
        display_text,
        pixels_per_char=self._pixels_per_char,
        base_max_width_px=base,
    )
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow_content_width_px(self):
    """Return the measured content width of the current label text.

    Parameters: self - GTK overlay.
    Returns: dimension in pixels.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    if self._content_width_px is not None:
        result = self._content_width_px
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    text = self._label.get_text() if self._label is not None else ""
    result = self._measure_content_width(text)
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow_preferred_height(self):
    """Return the box's natural pixel height for vertical centring.

    Uses the natural size request, which is valid even before the window is
    mapped, so callers can centre the box on the caret without a visible
    reposition flicker.

    Parameters: self - GTK overlay instance.
    Returns: fixed viewport dimension or natural content dimension in pixels.

    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    if getattr(self, "_fixed_size", None) is not None:
        result = self._fixed_size[1]
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    natural = self._window.get_preferred_size()[1]
    result = natural.height
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow_actual_width(self):
    """Return the realized window width, or 0 when unmapped/unavailable.

    Parameters: self - GTK overlay.
    Returns: dimension in pixels.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    getter = getattr(self._window, "get_size", None)
    if getter is None or not self.is_visible():
        result = 0
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    try:
        result = int(getter()[0])
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    except Exception:
        result = 0
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_actual_height(self):
    """Return the realized window height, or 0 when unmapped/unavailable.

    Parameters: self - GTK overlay.
    Returns: dimension in pixels.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    getter = getattr(self._window, "get_size", None)
    if getter is None or not self.is_visible():
        result = 0
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    try:
        result = int(getter()[1])
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    except Exception:
        result = 0
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_screen_rect(self):
    """Return the mapped window rect ``(x, y, width, height)``, or None.

    Returns None when the window is not visible or its geometry is not
    yet available, so hover-dim polling can skip that tick safely.

    Parameters: self - GTK overlay.
    Returns: visible rectangle or None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    if not self.is_visible():
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    getter = getattr(self._window, "get_position", None)
    if getter is None:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    try:
        x, y = getter()
    except Exception:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    width = self.actual_width()
    height = self.actual_height()
    if width <= 0 or height <= 0:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    result = (int(x), int(y), width, height)
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow_set_hover_dimmed(self, dimmed: bool, *, dim_opacity: float):
    """Fade the window while the pointer hovers it, restore otherwise.

    The window is click-through, so this is the only hover affordance it
    can offer: the toast gets out of the way visually while the mouse is
    over it (e.g. the top-center deadline notification).

    Parameters: self - GTK overlay; dimmed - pointer overlap state; dim_opacity - opacity during overlap.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} dimmed={dimmed} dim_opacity={dim_opacity}", file=sys.stderr)
    setter = getattr(self._window, "set_opacity", None)
    if setter is None:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    try:
        setter(dim_opacity if dimmed else 1.0)
    except Exception:
        pass
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_preferred_width(self):
    """Return the on-screen popup width for the current label text.

    Uses the window's natural size, which the scrolled viewport now
    propagates from the label (and caps via ``set_max_content_width``), so
    centring is based on the exact Pango-rendered width rather than the
    per-character estimate.

    Parameters: self - GTK overlay instance.
    Returns: fixed viewport dimension or natural content dimension in pixels.

    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    if getattr(self, "_fixed_size", None) is not None:
        result = self._fixed_size[0]
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    size_getter = getattr(self._window, "get_preferred_size", None)
    natural = int(size_getter()[1].width) if size_getter is not None else 0
    if natural > 0:
        result = natural
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    content = self.content_width_px()
    text = self._label.get_text() if self._label is not None else ""
    if self._viewport_width_px is not None:
        result = _facade().notes_overlay_window_width_px(text, content, self._viewport_width_px, pixels_per_char=self._pixels_per_char)
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    result = max(content, 1)
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow_width_for_monitor_geometry(cls, monitor_rect: tuple[int, int, int, int]):
    """Return the wrapped overlay width cap for ``monitor_rect``.

    List rows may run until the end of the monitor before they are
    truncated, so the cap is the full monitor width minus a small margin.

    Parameters: cls - overlay class; monitor_rect - monitor origin and size.
    Returns: dimension in pixels.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"cls={cls} monitor_rect={monitor_rect}", file=sys.stderr)
    _x, _y, monitor_width, _height = monitor_rect
    target_width = max(int(monitor_width) - 2 * cls.MONITOR_EDGE_MARGIN_PX, 1)
    result = max(cls.MIN_WRAP_WIDTH_PX, target_width)
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow__default_wrap_width(self):
    """Return the default wrapped overlay width for this display.

    Parameters: self - GTK overlay.
    Returns: dimension in pixels.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    display = _facade().Gdk.Display.get_default()
    if display is None or display.get_n_monitors() == 0:
        result = self.MAX_WIDTH_FALLBACK_PX
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result

    primary_monitor = display.get_primary_monitor()
    n_monitors = display.get_n_monitors()
    if isinstance(primary_monitor, int):
        index = max(0, min(primary_monitor, n_monitors - 1))
        geometry = display.get_monitor(index).get_geometry()
    elif primary_monitor is None:
        geometry = display.get_monitor(0).get_geometry()
    else:
        geometry = primary_monitor.get_geometry()
    if geometry is None:
        result = self.MAX_WIDTH_FALLBACK_PX
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    width = max(int(geometry.width), 1)
    height = max(int(geometry.height), 1)
    result = self.width_for_monitor_geometry(
        (int(geometry.x), int(geometry.y), width, height),
    )
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(result, file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow__measure_markup_px(self, markup: str):
    """Return the rendered pixel width of ``markup`` in the label's font.

    This is the only place in the codebase with a real Pango context, so
    the pure formatter in :mod:`overlay.notes_display` delegates its
    right-aligned age column here for pixel-exact alignment. Returns None
    when no layout can be created (headless tests, pre-realize), which makes
    the formatter fall back to whole-cell padding.

    Parameters: self - GTK overlay; markup - Pango markup.
    Returns: measured pixels or None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} markup=<private>", file=sys.stderr)
    label = self._label
    if label is None:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    try:
        layout = label.create_pango_layout("")
        layout.set_markup(markup, -1)
        result = float(layout.get_pixel_size()[0])
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result
    except Exception:
        _facade()._logger.debug("overlay_window: Pango measurement failed", exc_info=True)
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow__wrapped_display_text(self, text: str):
    """Wrap prose while preserving already framed history code rows.

    Parameters: self - GTK overlay; text - complete display payload.
    Returns: wrapped prose and unaltered framed rows.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} text=<private>", file=sys.stderr)
    result = text
    if text and self._max_width is not None and self._wrap_char_count is not None:
        if _facade().CODE_ROW_START in text:
            chunks = []
            prose = []
            for row in text.split("\n"):
                if row.startswith(_facade().CODE_ROW_START):
                    if prose:
                        chunks.append(_facade().format_notes_overlay_text(
                            "\n".join(prose), self._wrap_char_count, measure=self._measure_markup_px,
                        ))
                        prose.clear()
                    chunks.append(row)
                else:
                    prose.append(row)
            if prose:
                chunks.append(_facade().format_notes_overlay_text(
                    "\n".join(prose), self._wrap_char_count, measure=self._measure_markup_px,
                ))
            result = "\n".join(chunks)
        else:
            result = _facade().format_notes_overlay_text(
                text, self._wrap_char_count, measure=self._measure_markup_px,
            )
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return result


def _impl_SequenceOverlayWindow_set_review_limits(self, limits: tuple[int, int] | None):
    """Fill the inset rectangle without overriding a subsequent history viewport.
    Parameters: self - GTK window; limits - inset width and height or None after review.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} limits={limits}", file=sys.stderr)
    previous = getattr(self, "_review_limits", None)
    if limits != previous:
        self._review_limits = limits
        if hasattr(self, "_review_stack"):
            frame = self._review_stack.get_style_context()
            body = self._label.get_style_context()
            if limits:
                frame.add_class("phrase-review-frame")
                body.remove_class("phrase-overlay-box")
                body.add_class("phrase-review-text")
            else:
                frame.remove_class("phrase-review-frame")
                body.remove_class("phrase-review-text")
                body.add_class("phrase-overlay-box")
                self._review_footer.hide()
    # CENTER_AT can clear the viewport between reviews on the same monitor.
    fixed = getattr(self, "_fixed_size", None)
    if limits != fixed and (limits or fixed == previous):
        self.set_viewport_size(limits)
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_set_viewport_size(self, size: tuple[int, int] | None):
    """Set a fixed history or review viewport, or restore natural overlay sizing.

    Parameters: self - GTK overlay; size - positive width/height, or None to reset.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)} size={size}", file=sys.stderr)
    self._fixed_size = size
    self._sticky_size = None
    self._scrolled.set_propagate_natural_width(size is None)
    self._scrolled.set_propagate_natural_height(size is None)
    self._scrolled.set_policy(_facade().Gtk.PolicyType.AUTOMATIC,
                              _facade().Gtk.PolicyType.AUTOMATIC if size else _facade().Gtk.PolicyType.NEVER)
    context = self._scrolled.get_style_context()
    if size is not None and not getattr(self, "_review_limits", None):
        context.add_class("phrase-overlay-box")
    else:
        context.remove_class("phrase-overlay-box")
    self._apply_wrap_request()
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow__apply_sticky_size(self):
    """Enforce a grow-only window size while the popup stays visible.

    Measures the natural size of the freshly rendered content and holds
    the largest size seen since the popup was mapped as the window's
    minimum size request. This keeps the popup perfectly still while
    arrowing through notes of different lengths; :meth:`hide` clears the
    held size so the next open snaps back to natural.

    Parameters: self - instance receiving the operation
    Returns: None.

    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    if getattr(self, "_fixed_size", None) is not None:
        self._apply_wrap_request()
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    size_getter = getattr(self._window, "get_preferred_size", None)
    set_request = getattr(self._window, "set_size_request", None)
    if size_getter is None or set_request is None:
        if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    natural = size_getter()[1]
    self._sticky_size = _facade().sticky_popup_size(
        self._sticky_size,
        (int(natural.width), int(natural.height)),
    )
    set_request(*self._sticky_size)
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow__apply_wrap_request(self):
    """Apply the fixed history viewport or restore natural sizing.

    Parameters: self - instance receiving the operation
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    size = getattr(self, "_fixed_size", None)
    self._window.set_size_request(*(size or (-1, -1)))
    if size is not None:
        self._window.resize(*size)
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_SequenceOverlayWindow_destroy(self):
    """Destroy the underlying GTK window and release its resources.

    Parameters: self - GTK overlay.
    Returns: None.
    """
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(f"self={object.__repr__(self)}", file=sys.stderr)
    self._window.destroy()
    if _GEOMETRY_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


