"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/overlay_window.py (SRP split): widgets.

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


def _impl_SequenceOverlayWindow__create_new_widgets(self):
    """Create a fresh GTK popup window, scroll viewport, and label.

    The label sits inside a :class:`Gtk.ScrolledWindow` above the review footer
    inside a :class:`Gtk.Overlay`; a small italic sync-status badge label
    is layered over its top-right corner. The badge is hidden by default
    and only shown when a badge payload arrives (see
    :meth:`_apply_sync_badge`), so non-notes overlays are unaffected.
    Parameters: self - overlay owning the popup.
    Returns: the window, scrolling viewport and body label.
    """
    print(f"self={object.__repr__(self)}")
    window = _facade().Gtk.Window(type=_facade().Gtk.WindowType.POPUP)
    window.set_accept_focus(False)
    window.set_focus_on_map(False)
    window.set_decorated(False)
    window.set_keep_above(True)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    window.set_resizable(False)

    self._enable_rgba(window)

    overlay = _facade().Gtk.Overlay()

    scrolled = _facade().Gtk.ScrolledWindow()
    scrolled.set_policy(_facade().Gtk.PolicyType.AUTOMATIC, _facade().Gtk.PolicyType.NEVER)
    scrolled.set_shadow_type(_facade().Gtk.ShadowType.NONE)
    scrolled.set_overlay_scrolling(False)
    # A ScrolledWindow's natural size is a tiny minimum unless it is told to
    # follow its child; without these the popup collapses to a sliver that
    # cuts the text off and breaks the centring math (which uses the
    # measured content width).
    scrolled.set_propagate_natural_width(True)
    scrolled.set_propagate_natural_height(True)

    content = _facade().Gtk.Box(orientation=_facade().Gtk.Orientation.VERTICAL, spacing=6)
    label = _facade().Gtk.Label(label=self.EMPTY_PLACEHOLDER)
    label.set_xalign(0.0)
    label.set_line_wrap(False)
    label.get_style_context().add_class("phrase-overlay-box")
    label.connect("draw", self._draw_week_token_meters)
    content.pack_start(label, False, False, 0)
    self._image_flow = _facade().Gtk.FlowBox()
    self._image_flow.set_selection_mode(_facade().Gtk.SelectionMode.NONE)
    self._image_flow.set_max_children_per_line(5)
    self._image_flow.set_row_spacing(6)
    self._image_flow.set_column_spacing(6)
    self._image_flow.set_no_show_all(True)
    content.pack_start(self._image_flow, False, False, 0)
    scrolled.add(content)
    self._review_footer = self._create_review_footer()
    stack = _facade().Gtk.Box(orientation=_facade().Gtk.Orientation.VERTICAL)
    stack.pack_start(scrolled, True, True, 0)
    stack.pack_end(self._review_footer, False, True, 0)
    self._review_stack = stack
    overlay.add(stack)

    # Italic sync-status badge floating in the top-right corner. Kept hidden
    # by default; ``_apply_sync_badge`` shows it only when a badge line is
    # present in the payload. ``no_show_all`` keeps ``show_all`` from
    # resurrecting it after a hide.
    badge_label = _facade().Gtk.Label(label="")
    badge_label.set_xalign(1.0)
    badge_label.set_halign(_facade().Gtk.Align.END)
    badge_label.set_valign(_facade().Gtk.Align.START)
    badge_label.set_no_show_all(True)
    badge_label.get_style_context().add_class("phrase-sync-badge")
    overlay.add_overlay(badge_label)

    window.add(overlay)
    self._badge_label = badge_label
    for scrollbar in (scrolled.get_hscrollbar(), scrolled.get_vscrollbar()):
        if scrollbar is not None:
            scrollbar.set_no_show_all(True)
            scrollbar.hide()
    print((window, scrolled, label))
    return window, scrolled, label


def _impl_SequenceOverlayWindow__create_review_footer(self):
    """Wrap review controls within the available width without enlarging the popup.
    Parameters: self - popup receiving pointer region updates.
    Returns: hidden footer label for the vertical stack.
    """
    print(f"self={object.__repr__(self)}")
    from gi.repository import Pango

    footer = _facade().Gtk.Label()
    footer.set_no_show_all(True)
    footer.set_xalign(0)
    footer.set_line_wrap(True)
    footer.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    footer.set_max_width_chars(1)
    footer.get_style_context().add_class("phrase-review-text")
    footer.connect("size-allocate", self._refresh_history_code_input)
    print(footer)
    return footer


def _impl_SequenceOverlayWindow___init__(self):
    """Create the popup window, label, and styling without showing it."""
    self._window, self._scrolled, self._label = self._create_new_widgets()
    self._apply_css()
    self._color_provider: _facade().Gtk.CssProvider | None = None
    self._last_color: str | None = None
    self._wrap_char_count: int | None = None
    self._applied_max_width: int | None = None
    self._pixels_per_char: float = 8.0
    self._viewport_width_px: int | None = None
    self._content_width_px: int | None = None
    # Largest (width, height) shown since the popup was last mapped. Held
    # as the window's minimum size so arrowing through notes never shrinks
    # the popup mid-browse; cleared on hide so a fresh open snaps back to
    # the natural content size.
    self._sticky_size: tuple[int, int] | None = None
    # Tracks whether the popup is currently meant to be on screen. Text
    # updates must never remap a hidden window: a stray UPDATE arriving after
    # a HIDE would otherwise resurrect a stale popup that nothing can dismiss.
    self._visible = False
    self.set_max_width(self._default_wrap_width())


def _impl_SequenceOverlayWindow_set_text(self, text: str):
    """Replace the rendered text, falling back to a placeholder when empty.

    Args:
        text: The captured buffer to display. An empty string keeps the box
            at its minimum single-character width.
    """
    self._rebuild_widgets(text)


def _impl_SequenceOverlayWindow__split_review_footer(self, body: str):
    """Keep review controls outside the scrolling content.
    Parameters: self - popup owner; body - frame after badge and image extraction.
    Returns: the remaining scrollable payload.
    """
    print(f"self={object.__repr__(self)} body_chars={len(body)}")
    footer = getattr(self, "_review_footer", None)
    if footer is not None:
        content, marker, controls = body.rpartition(_facade().REVIEW_FOOTER)
        if marker and getattr(self, "_review_limits", None):
            body = content
            footer.set_markup(_facade().notes_overlay_markup(controls)[1])
            footer.show()
        else:
            footer.hide()
    print(f"body_chars={len(body)}")
    return body


def _impl_SequenceOverlayWindow__rebuild_widgets(self, text: str):
    """Render text and refresh code-copy metadata with the visible layout.

    Parameters: self - GTK overlay; text - incoming overlay protocol payload.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} text=redacted chars={len(text)}")
    self._clear_history_copy_confirmation()
    has_actions = _facade().CODE_ROW_START in text or any(label in text for label in _facade().REVIEW_ACTIONS)
    if has_actions and not getattr(self, "_history_code_input_connected", False):
        self._window.add_events(_facade().Gdk.EventMask.BUTTON_PRESS_MASK)
        self._window.connect("button-press-event", self._on_history_code_click)
        self._label.connect("size-allocate", self._refresh_history_code_input)
        for adjustment in (self._scrolled.get_hadjustment(), self._scrolled.get_vadjustment()):
            if adjustment is not None:
                adjustment.connect("value-changed", self._refresh_history_code_input)
        self._history_code_input_connected = True
    # Pull a leading sync-status badge line (if any) out of the payload
    # before wrapping/markup so it is rendered as a separate corner label
    # and never leaks into the notes text body.
    badge, body = _facade().extract_sync_badge(text)
    image_paths, body = _facade().extract_image_manager_payload(body)
    self._set_image_thumbnails(image_paths)
    body = self._split_review_footer(body)
    # Keep an unchanged widget-level background provider attached while a
    # visible overlay swaps text. Removing and recreating it on every
    # review frame exposes the default background to GTK for one paint,
    # which reads as colors flashing during held-arrow navigation.

    if self._applied_max_width != self._max_width:
        self.set_max_width(self._max_width)
    limits = getattr(self, "_review_limits", None)
    wrapped_text = body or self.EMPTY_PLACEHOLDER
    if not limits:
        wrapped_text = self._wrapped_display_text(wrapped_text)
    self._history_code_rows = {
        index: contents for index, row in enumerate(wrapped_text.split("\n"))
        if row.startswith(_facade().CODE_ROW_START)
        and (contents := _facade().split_history_code_row(row)[1]) is not None
    }
    for index, row in enumerate(wrapped_text.splitlines()):
        if row in _facade().REVIEW_ACTIONS:
            self._history_code_rows[index] = _facade().REVIEW_ACTIONS[row]
    plain_text, markup = _facade().notes_overlay_markup(wrapped_text)
    markup, self._token_meter_regions = _facade().extract_token_meter_regions(markup)
    # Use markup whenever the rendered representation differs from the
    # payload. This covers row colors and the selected-row background even
    # when the markup leaves the visible plain text unchanged.
    if markup != wrapped_text:
        self._label.set_markup(markup)
    else:
        self._label.set_text(plain_text)
    self._content_width_px = self._measure_content_width(plain_text)

    if self._viewport_width_px is not None:
        window_width = _facade().notes_overlay_window_width_px(
            plain_text,
            self._content_width_px,
            self._viewport_width_px,
            pixels_per_char=self._pixels_per_char,
        )
        # Cap at the monitor width; never at the estimated content width,
        # so an underestimating character-width probe can't clip the text.
        # The popup itself never outgrows the monitor, keeping its size
        # stable while arrowing through notes.
        self._scrolled.set_max_content_width(
            limits[0] if limits else max(window_width, self._viewport_width_px)
        )
    else:
        self._scrolled.set_max_content_width(-1)

    self._apply_sync_badge(badge)

    # Toplevels never shrink on their own: snap back to the natural size so
    # a shorter text (or a narrower width cap) is not shown in a stale
    # oversized window, which would also throw off centring.
    #
    # Only do this while hidden. The sticky size below is grow-only, so on a
    # visible popup the collapse can never actually shrink the window - it
    # only inserts a 1x1 frame that the event drain then paints on the way
    # back up, which is the hard flashing seen while browsing a diff.
    if not self._visible:
        resize = getattr(self._window, "resize", None)
        if resize is not None:
            resize(1, 1)

    # While the popup stays visible, hold the largest size seen as the
    # window minimum so arrowing through notes of different lengths never
    # shrinks (and re-centres) the popup mid-browse. Cleared on hide().
    if self._visible:
        self._apply_sticky_size()

    # Only present the window when it is supposed to be visible. Re-showing
    # on every text change is what stranded a stale popup after a HIDE.
    if self._visible:
        self._window.show_all()
    self._drain_gtk_events()
    self.ensure_selected_note_visible()
    self._make_click_through(self._window)
    print(None)


def _impl_SequenceOverlayWindow__set_image_thumbnails(self, paths: list[str]):
    """Replace the image-manager thumbnail grid without exposing raw paths."""
    flow = getattr(self, "_image_flow", None)
    if flow is None:
        return
    for child in flow.get_children():
        flow.remove(child)
    if not paths:
        flow.hide()
        return
    for path in paths:
        tile = _facade().Gtk.Box(orientation=_facade().Gtk.Orientation.VERTICAL, spacing=2)
        try:
            # A scaled pixbuf avoids expanding the popup to the source
            # image's natural dimensions.
            from gi.repository import GdkPixbuf

            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                path, 160, 110, True
            )
            tile.pack_start(_facade().Gtk.Image.new_from_pixbuf(pixbuf), False, False, 0)
        except Exception:
            tile.pack_start(
                _facade().Gtk.Label(label="⚠ unavailable image"), False, False, 0
            )
        tile.pack_start(
            _facade().Gtk.Label(label="🖼 " + path.rsplit("/", 1)[-1][:12]),
            False,
            False,
            0,
        )
        flow.add(tile)
    flow.show_all()


def _impl_SequenceOverlayWindow__apply_sync_badge(self, badge: str | None):
    """Show or hide the top-right sync-status badge label.

    Args:
        badge: The badge string to display, or ``None``/empty to hide it.
            Guarded against a missing ``_badge_label`` so the pure-fake
            window used in placement tests (which bypass ``__init__``) is
            unaffected.
    """
    badge_label = getattr(self, "_badge_label", None)
    if badge_label is None:
        return
    if badge:
        badge_label.set_text(badge)
        badge_label.show()
    else:
        badge_label.set_text("")
        badge_label.hide()


