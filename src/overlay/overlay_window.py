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


class SequenceOverlayWindow:
    """A borderless translucent popup showing the captured sequence text.

    The widget is created lazily on first show so that constructing the object
    (e.g. in the controller's thread bootstrap) does not require a realized
    display until it is actually needed.

    All methods in this class must be invoked from the GTK main thread.
    """

    # Placeholder rendered when no characters have been captured yet, giving the
    # empty box a stable ~1 character width instead of collapsing to nothing.
    EMPTY_PLACEHOLDER = " "  # thin space
    MAX_WIDTH_FALLBACK_PX = 1600
    MIN_WRAP_WIDTH_PX = 240

    def _create_new_widgets(self) -> tuple[Gtk.Window, Gtk.ScrolledWindow, Gtk.Label]:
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
        window = Gtk.Window(type=Gtk.WindowType.POPUP)
        window.set_accept_focus(False)
        window.set_focus_on_map(False)
        window.set_decorated(False)
        window.set_keep_above(True)
        window.set_skip_taskbar_hint(True)
        window.set_skip_pager_hint(True)
        window.set_resizable(False)

        self._enable_rgba(window)

        overlay = Gtk.Overlay()

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        scrolled.set_shadow_type(Gtk.ShadowType.NONE)
        scrolled.set_overlay_scrolling(False)
        # A ScrolledWindow's natural size is a tiny minimum unless it is told to
        # follow its child; without these the popup collapses to a sliver that
        # cuts the text off and breaks the centring math (which uses the
        # measured content width).
        scrolled.set_propagate_natural_width(True)
        scrolled.set_propagate_natural_height(True)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        label = Gtk.Label(label=self.EMPTY_PLACEHOLDER)
        label.set_xalign(0.0)
        label.set_line_wrap(False)
        label.get_style_context().add_class("phrase-overlay-box")
        label.connect("draw", self._draw_week_token_meters)
        content.pack_start(label, False, False, 0)
        self._image_flow = Gtk.FlowBox()
        self._image_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._image_flow.set_max_children_per_line(5)
        self._image_flow.set_row_spacing(6)
        self._image_flow.set_column_spacing(6)
        self._image_flow.set_no_show_all(True)
        content.pack_start(self._image_flow, False, False, 0)
        scrolled.add(content)
        self._review_footer = self._create_review_footer()
        stack = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        stack.pack_start(scrolled, True, True, 0)
        stack.pack_end(self._review_footer, False, True, 0)
        self._review_stack = stack
        overlay.add(stack)

        # Italic sync-status badge floating in the top-right corner. Kept hidden
        # by default; ``_apply_sync_badge`` shows it only when a badge line is
        # present in the payload. ``no_show_all`` keeps ``show_all`` from
        # resurrecting it after a hide.
        badge_label = Gtk.Label(label="")
        badge_label.set_xalign(1.0)
        badge_label.set_halign(Gtk.Align.END)
        badge_label.set_valign(Gtk.Align.START)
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

    def _create_review_footer(self) -> Gtk.Label:
        """Wrap review controls within the available width without enlarging the popup.
        Parameters: self - popup receiving pointer region updates.
        Returns: hidden footer label for the vertical stack.
        """
        print(f"self={object.__repr__(self)}")
        from gi.repository import Pango

        footer = Gtk.Label()
        footer.set_no_show_all(True)
        footer.set_xalign(0)
        footer.set_line_wrap(True)
        footer.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        footer.set_max_width_chars(1)
        footer.get_style_context().add_class("phrase-review-text")
        footer.connect("size-allocate", self._refresh_history_code_input)
        print(footer)
        return footer

    def __init__(self):
        """Create the popup window, label, and styling without showing it."""
        self._window, self._scrolled, self._label = self._create_new_widgets()
        self._apply_css()
        self._color_provider: Gtk.CssProvider | None = None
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

    def _draw_week_token_meters(self, label, context):
        """Render meter backgrounds before the unchanged Pango foreground."""
        regions = getattr(self, "_token_meter_regions", ())
        if not regions:
            return False
        # Only the GTK helper performs drawing; the grabbed input loop does no
        # new I/O, process launch, or GTK work for this presentation change.
        style = label.get_style_context()
        allocation = label.get_allocation()
        Gtk.render_background(style, context, 0, 0, allocation.width, allocation.height)
        Gtk.render_frame(style, context, 0, 0, allocation.width, allocation.height)
        layout = label.get_layout()
        x, y = label.get_layout_offsets()
        paint_token_meter_regions(context, layout, regions, x, y)
        Gtk.render_layout(style, context, x, y, layout)
        return True

    def _enable_rgba(self, window: Gtk.Window) -> None:
        """Give the window an RGBA visual so its corners can be transparent.

        Args:
            window: The popup window to configure for per-pixel alpha.
        """
        screen = window.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            window.set_visual(visual)
        window.set_app_paintable(True)

    def _history_code_rectangles(self) -> list:
        """Measure clickable rows in window coordinates from the real layout.

        Parameters: self - GTK overlay window.
        Returns: pixel rectangles paired with code contents or review button message bytes.
        """
        print(f"self={object.__repr__(self)}")
        import cairo

        rectangles = []
        footer = getattr(self, "_review_footer", None)
        if footer is not None and footer.get_visible():
            rectangles.extend(self._footer_rectangles(footer))
        rows = getattr(self, "_history_code_rows", {})
        if rows:
            origin = self._label.translate_coordinates(self._window, 0, 0)
            if origin is not None:
                layout_x, layout_y = self._label.get_layout_offsets()
                layout = self._label.get_layout()
                iterator = layout.get_iter()
                plain_rows = self._label.get_text().split("\n")
                for index in range(layout.get_line_count()):
                    if index in rows:
                        line = iterator.get_line_readonly()
                        _, extent = iterator.get_line_extents()
                        indent = plain_rows[index][:len(plain_rows[index]) - len(plain_rows[index].lstrip())]
                        start = layout.index_to_pos(line.start_index + len(indent.encode("utf-8")))
                        rect = cairo.RectangleInt(
                            origin[0] + layout_x + start.x // 1024,
                            origin[1] + layout_y + extent.y // 1024,
                            max(1, (extent.x + extent.width - start.x) // 1024),
                            max(1, extent.height // 1024),
                        )
                        rectangles.append((rect, rows[index]))
                    iterator.next_line()
        print(f"rectangle_count={len(rectangles)}")
        return rectangles

    def _footer_rectangles(self, footer: Gtk.Label) -> list:
        """Map each wrapped action fragment to its original keyboard action.
        Parameters: self - popup owner; footer - allocated control label.
        Returns: visible rectangles paired with action bytes.
        """
        print(f"self={object.__repr__(self)} footer={footer}")
        import cairo

        from gi.repository import Pango

        rectangles = []
        origin = footer.get_parent().translate_coordinates(self._window, 0, 0)
        if origin is not None:
            x, y = footer.get_layout_offsets()
            text = footer.get_text().encode()
            iterator = footer.get_layout().get_iter()
            while True:
                offset = iterator.get_line_readonly().start_index
                start = text.rfind(b"\n", 0, offset) + 1
                row = text[start:].partition(b"\n")[0].decode()
                if row in REVIEW_ACTIONS:
                    _, rect = iterator.get_line_extents()
                    rectangles.append((cairo.RectangleInt(
                        origin[0] + x + rect.x // Pango.SCALE,
                        origin[1] + y + rect.y // Pango.SCALE,
                        rect.width // Pango.SCALE, rect.height // Pango.SCALE,
                    ), REVIEW_ACTIONS[row]))
                if not iterator.next_line():
                    break
        print(rectangles)
        return rectangles

    def _on_history_code_click(self, window, event) -> bool:
        """Handle a review action or copy a clicked code block.

        Parameters: self - GTK overlay; window - event source; event - pointer button event.
        Returns: True when a left click activated a row, otherwise False.
        """
        print(f"self={object.__repr__(self)} window={window} event={event}")
        if event.button == 1:
            _, origin_x, origin_y = window.get_window().get_origin()
            x, y = event.x_root - origin_x, event.y_root - origin_y
            for rect, contents in self._history_code_rectangles():
                if rect.x <= x < rect.x + rect.width and rect.y <= y < rect.y + rect.height:
                    if isinstance(contents, bytes):
                        sent = request_review_action(contents)
                        print(sent)
                        return sent
                    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(contents, -1)
                    self._show_history_copy_confirmation()
                    print(True)
                    return True
        print(False)
        return False

    def _show_history_copy_confirmation(self) -> None:
        """Show a brief confirmation over history without changing its rows.

        Parameters: self - GTK overlay that successfully copied a code block.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._clear_history_copy_confirmation()
        label = getattr(self, "_copy_confirmation_label", None)
        if label is None:
            label = Gtk.Label(label="Copied")
            label.set_halign(Gtk.Align.END)
            label.set_valign(Gtk.Align.START)
            label.set_no_show_all(True)
            label.get_style_context().add_class("phrase-copy-confirmation")
            self._window.get_child().add_overlay(label)
            self._copy_confirmation_label = label
        label.show()
        self._copy_confirmation_timer = GLib.timeout_add(1200, self._expire_history_copy_confirmation)
        print(None)

    def _clear_history_copy_confirmation(self) -> None:
        """Cancel any pending confirmation and hide its reusable label.

        Parameters: self - GTK overlay window.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        timer = getattr(self, "_copy_confirmation_timer", None)
        if timer is not None:
            GLib.source_remove(timer)
            self._copy_confirmation_timer = None
        label = getattr(self, "_copy_confirmation_label", None)
        if label is not None:
            label.hide()
        print(None)

    def _expire_history_copy_confirmation(self) -> bool:
        """Hide the expired confirmation without removing the active GLib source.

        Parameters: self - GTK overlay window.
        Returns: False to stop the timer.
        """
        print(f"self={object.__repr__(self)}")
        self._copy_confirmation_timer = None
        self._clear_history_copy_confirmation()
        print(False)
        return False

    def _refresh_history_code_input(self, *_args) -> None:
        """Refresh mouse targets after allocation or viewport scrolling.

        Parameters: self - GTK overlay; _args - GTK signal arguments.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} _args={_args}")
        self._make_click_through(self._window)
        print(None)

    def _make_click_through(self, window: Gtk.Window) -> None:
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

    def _apply_css(self) -> None:
        """Register the overlay stylesheet on the default screen."""
        provider = Gtk.CssProvider()
        provider.load_from_data(_OVERLAY_CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def set_text(self, text: str) -> None:
        """Replace the rendered text, falling back to a placeholder when empty.

        Args:
            text: The captured buffer to display. An empty string keeps the box
                at its minimum single-character width.
        """
        self._rebuild_widgets(text)

    def _split_review_footer(self, body: str) -> str:
        """Keep review controls outside the scrolling content.
        Parameters: self - popup owner; body - frame after badge and image extraction.
        Returns: the remaining scrollable payload.
        """
        print(f"self={object.__repr__(self)} body_chars={len(body)}")
        footer = getattr(self, "_review_footer", None)
        if footer is not None:
            content, marker, controls = body.rpartition(REVIEW_FOOTER)
            if marker and getattr(self, "_review_limits", None):
                body = content
                footer.set_markup(notes_overlay_markup(controls)[1])
                footer.show()
            else:
                footer.hide()
        print(f"body_chars={len(body)}")
        return body

    def _rebuild_widgets(self, text: str) -> None:
        """Render text and refresh code-copy metadata with the visible layout.

        Parameters: self - GTK overlay; text - incoming overlay protocol payload.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} text=redacted chars={len(text)}")
        self._clear_history_copy_confirmation()
        has_actions = CODE_ROW_START in text or any(label in text for label in REVIEW_ACTIONS)
        if has_actions and not getattr(self, "_history_code_input_connected", False):
            self._window.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            self._window.connect("button-press-event", self._on_history_code_click)
            self._label.connect("size-allocate", self._refresh_history_code_input)
            for adjustment in (self._scrolled.get_hadjustment(), self._scrolled.get_vadjustment()):
                if adjustment is not None:
                    adjustment.connect("value-changed", self._refresh_history_code_input)
            self._history_code_input_connected = True
        # Pull a leading sync-status badge line (if any) out of the payload
        # before wrapping/markup so it is rendered as a separate corner label
        # and never leaks into the notes text body.
        badge, body = extract_sync_badge(text)
        image_paths, body = extract_image_manager_payload(body)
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
            if row.startswith(CODE_ROW_START)
            and (contents := split_history_code_row(row)[1]) is not None
        }
        for index, row in enumerate(wrapped_text.splitlines()):
            if row in REVIEW_ACTIONS:
                self._history_code_rows[index] = REVIEW_ACTIONS[row]
        plain_text, markup = notes_overlay_markup(wrapped_text)
        markup, self._token_meter_regions = extract_token_meter_regions(markup)
        # Use markup whenever the rendered representation differs from the
        # payload. This covers row colors and the selected-row background even
        # when the markup leaves the visible plain text unchanged.
        if markup != wrapped_text:
            self._label.set_markup(markup)
        else:
            self._label.set_text(plain_text)
        self._content_width_px = self._measure_content_width(plain_text)

        if self._viewport_width_px is not None:
            window_width = notes_overlay_window_width_px(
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

    def _set_image_thumbnails(self, paths: list[str]) -> None:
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
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            try:
                # A scaled pixbuf avoids expanding the popup to the source
                # image's natural dimensions.
                from gi.repository import GdkPixbuf

                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    path, 160, 110, True
                )
                tile.pack_start(Gtk.Image.new_from_pixbuf(pixbuf), False, False, 0)
            except Exception:
                tile.pack_start(
                    Gtk.Label(label="⚠ unavailable image"), False, False, 0
                )
            tile.pack_start(
                Gtk.Label(label="🖼 " + path.rsplit("/", 1)[-1][:12]),
                False,
                False,
                0,
            )
            flow.add(tile)
        flow.show_all()

    def _apply_sync_badge(self, badge: str | None) -> None:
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

    def set_viewport_width(self, width: int | None) -> None:
        """Cap the on-screen popup width to the monitor and enable horizontal scroll.

        Args:
            width: Monitor width in pixels, or ``None`` to disable the cap.
        """
        try:
            requested = int(width) if width else None
            self._viewport_width_px = (
                max(requested or 0, 1) if requested is not None else None
            )
        except (TypeError, ValueError):
            self._viewport_width_px = None

    def ensure_selected_note_visible(self) -> None:
        """Reset horizontal scroll so the ``▶`` marker stays at the viewport edge."""
        if self._scrolled is None or self._label is None:
            return
        text = self._label.get_text()
        if "▶ " not in text:
            return
        adjustment = self._scrolled.get_hadjustment()
        if adjustment is None:
            return
        if self._viewport_width_px is None:
            adjustment.set_value(0.0)
            return
        base = self._max_width or self.MAX_WIDTH_FALLBACK_PX
        offset = horizontal_scroll_offset_for_selected_line(
            text,
            pixels_per_char=self._pixels_per_char,
            base_max_width_px=base,
            monitor_width_px=self._viewport_width_px,
        )
        adjustment.set_value(float(offset))

    def set_color(self, color: str | None) -> None:
        """Override the box's background color, or restore the default.

        The override lives in a widget-level CSS provider so it layers above the
        screen-level default stylesheet and can be removed without touching it.

        Parameters: self - GTK overlay instance;
        color - CSS background override, or None to restore the default
        Returns: None.

        """
        print(f"self={object.__repr__(self)} color={color}")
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
            print(None)
            return

        provider = Gtk.CssProvider()
        css = ".phrase-overlay-box, .phrase-review-frame { background-color: %s; }" % color
        try:
            provider.load_from_data(css.encode("utf-8"))
        except Exception:
            # An invalid color from config must never crash the helper.
            print(None)
            return

        context = self._label.get_style_context()
        if self._color_provider is not None:
            context.remove_provider(self._color_provider)
            self._scrolled.get_style_context().remove_provider(self._color_provider)
            self._color_provider = None
        context.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self._scrolled.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        if stack is not None:
            stack.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self._color_provider = provider
        self._last_color = color
        print(None)

    def set_max_width(self, width: int | None) -> None:
        """Limit overlays to a maximum wrapped width in pixels.

        Args:
            width: Maximum wrapped content width. A value below ``1`` disables
                wrapping and lets GTK size the overlay naturally.
        """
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
            return

        if self._label is not None and self._max_width != self._applied_max_width:
            probe = Gtk.Label(label="")
            probe.get_style_context().add_class("phrase-overlay-box")
            long_text = "M" * 200
            short_text = "M"
            probe_window = Gtk.Window(type=Gtk.WindowType.POPUP)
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
            self._wrap_char_count = overlay_wrap_char_count(
                self._max_width,
                pixels_per_char=self._pixels_per_char,
            )
            set_completion_footer_wrap_char_count(self._wrap_char_count)
            self._applied_max_width = self._max_width

        self._apply_wrap_request()

    def move_to(self, x: int, y: int) -> None:
        """Position the top-left corner of the window in screen coordinates.

        Args:
            x: Horizontal screen pixel offset.
            y: Vertical screen pixel offset.
        """
        self._window.move(int(x), int(y))

    def show(self) -> None:
        """Realize and display the popup at its current position."""
        self._visible = True
        self._window.show_all()
        # Make the popup transparent to clicks so the mouse keeps working
        # underneath it while any § interface is open.
        self._make_click_through(self._window)

    def hide(self) -> None:
        """Hide the popup without destroying it, so it can be reused.

        Draining the event loop after the unmap forces the X server to process
        the hide immediately, so the popup never lingers on screen when a HIDE
        is followed by no further events.
        Parameters: self - GTK overlay window.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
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
        print(None)

    def is_visible(self) -> bool:
        """Return whether the popup is currently mapped on screen."""
        return self._window.get_visible()

    def _drain_gtk_events(self) -> None:
        """Process pending GTK/GDK events until no new ones are waiting."""
        for _ in range(20):
            gdk_events_pending = getattr(Gdk, "events_pending", None)
            gtk_events_pending = getattr(Gtk, "events_pending", lambda: False)
            pending_gdk = gdk_events_pending() if gdk_events_pending else False
            pending_gtk = gtk_events_pending()
            if not pending_gdk and not pending_gtk:
                break
            Gtk.main_iteration_do(False)

    def _measure_content_width(self, display_text: str) -> int:
        """Return the pixel width required for the current label text."""
        base = self._max_width or self.MAX_WIDTH_FALLBACK_PX
        return required_content_width_px(
            display_text,
            pixels_per_char=self._pixels_per_char,
            base_max_width_px=base,
        )

    def content_width_px(self) -> int:
        """Return the measured content width of the current label text."""
        if self._content_width_px is not None:
            return self._content_width_px
        text = self._label.get_text() if self._label is not None else ""
        return self._measure_content_width(text)

    def preferred_height(self) -> int:
        """Return the box's natural pixel height for vertical centring.

        Uses the natural size request, which is valid even before the window is
        mapped, so callers can centre the box on the caret without a visible
        reposition flicker.

        Parameters: self - GTK overlay instance.
        Returns: fixed viewport dimension or natural content dimension in pixels.

        """
        print(f"self={object.__repr__(self)}")
        if getattr(self, "_fixed_size", None) is not None:
            result = self._fixed_size[1]
            print(result)
            return result
        natural = self._window.get_preferred_size()[1]
        result = natural.height
        print(result)
        return result

    def actual_width(self) -> int:
        """Return the realized window width, or 0 when unmapped/unavailable."""
        getter = getattr(self._window, "get_size", None)
        if getter is None or not self.is_visible():
            return 0
        try:
            return int(getter()[0])
        except Exception:
            return 0

    def actual_height(self) -> int:
        """Return the realized window height, or 0 when unmapped/unavailable."""
        getter = getattr(self._window, "get_size", None)
        if getter is None or not self.is_visible():
            return 0
        try:
            return int(getter()[1])
        except Exception:
            return 0

    def screen_rect(self) -> tuple[int, int, int, int] | None:
        """Return the mapped window rect ``(x, y, width, height)``, or None.

        Returns None when the window is not visible or its geometry is not
        yet available, so hover-dim polling can skip that tick safely.
        """
        if not self.is_visible():
            return None
        getter = getattr(self._window, "get_position", None)
        if getter is None:
            return None
        try:
            x, y = getter()
        except Exception:
            return None
        width = self.actual_width()
        height = self.actual_height()
        if width <= 0 or height <= 0:
            return None
        return (int(x), int(y), width, height)

    def set_hover_dimmed(self, dimmed: bool, *, dim_opacity: float) -> None:
        """Fade the window while the pointer hovers it, restore otherwise.

        The window is click-through, so this is the only hover affordance it
        can offer: the toast gets out of the way visually while the mouse is
        over it (e.g. the top-center deadline notification).

        Args:
            dimmed: True to apply ``dim_opacity``, False for full opacity.
            dim_opacity: Opacity to use while hovered, in [0.0, 1.0].
        """
        setter = getattr(self._window, "set_opacity", None)
        if setter is None:
            return
        try:
            setter(dim_opacity if dimmed else 1.0)
        except Exception:
            pass

    def preferred_width(self) -> int:
        """Return the on-screen popup width for the current label text.

        Uses the window's natural size, which the scrolled viewport now
        propagates from the label (and caps via ``set_max_content_width``), so
        centring is based on the exact Pango-rendered width rather than the
        per-character estimate.

        Parameters: self - GTK overlay instance.
        Returns: fixed viewport dimension or natural content dimension in pixels.

        """
        print(f"self={object.__repr__(self)}")
        if getattr(self, "_fixed_size", None) is not None:
            result = self._fixed_size[0]
            print(result)
            return result
        size_getter = getattr(self._window, "get_preferred_size", None)
        natural = int(size_getter()[1].width) if size_getter is not None else 0
        if natural > 0:
            result = natural
            print(result)
            return result
        content = self.content_width_px()
        text = self._label.get_text() if self._label is not None else ""
        if self._viewport_width_px is not None:
            result = notes_overlay_window_width_px(text, content, self._viewport_width_px, pixels_per_char=self._pixels_per_char)
            print(result)
            return result
        result = max(content, 1)
        print(result)
        return result

    # Pixels kept free on each side so a full-width overlay never touches the
    # monitor edge.
    MONITOR_EDGE_MARGIN_PX = 24

    @classmethod
    def width_for_monitor_geometry(
        cls,
        monitor_rect: tuple[int, int, int, int],
    ) -> int:
        """Return the wrapped overlay width cap for ``monitor_rect``.

        List rows may run until the end of the monitor before they are
        truncated, so the cap is the full monitor width minus a small margin.
        """
        _x, _y, monitor_width, _height = monitor_rect
        target_width = max(int(monitor_width) - 2 * cls.MONITOR_EDGE_MARGIN_PX, 1)
        return max(cls.MIN_WRAP_WIDTH_PX, target_width)

    def _default_wrap_width(self) -> int | None:
        """Return the default wrapped overlay width for this display."""
        display = Gdk.Display.get_default()
        if display is None or display.get_n_monitors() == 0:
            return self.MAX_WIDTH_FALLBACK_PX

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
            return self.MAX_WIDTH_FALLBACK_PX
        width = max(int(geometry.width), 1)
        height = max(int(geometry.height), 1)
        return self.width_for_monitor_geometry(
            (int(geometry.x), int(geometry.y), width, height),
        )

    def _measure_markup_px(self, markup: str) -> float | None:
        """Return the rendered pixel width of ``markup`` in the label's font.

        This is the only place in the codebase with a real Pango context, so
        the pure formatter in :mod:`overlay.notes_display` delegates its
        right-aligned age column here for pixel-exact alignment. Returns None
        when no layout can be created (headless tests, pre-realize), which makes
        the formatter fall back to whole-cell padding.

        Args:
            markup: Pango markup for a single rendered row.

        Returns:
            The logical width in pixels, or None when measurement is impossible.
        """
        label = self._label
        if label is None:
            return None
        try:
            layout = label.create_pango_layout("")
            layout.set_markup(markup, -1)
            return float(layout.get_pixel_size()[0])
        except Exception:
            _logger.debug("overlay_window: Pango measurement failed", exc_info=True)
            return None

    def _wrapped_display_text(self, text: str) -> str:
        """Wrap prose while preserving already framed history code rows.

        Parameters: self - GTK overlay; text - complete display payload.
        Returns: wrapped prose and unaltered framed rows.
        """
        print(f"self={object.__repr__(self)} text=redacted chars={len(text)}")
        result = text
        if text and self._max_width is not None and self._wrap_char_count is not None:
            if CODE_ROW_START in text:
                chunks = []
                prose = []
                for row in text.split("\n"):
                    if row.startswith(CODE_ROW_START):
                        if prose:
                            chunks.append(format_notes_overlay_text(
                                "\n".join(prose), self._wrap_char_count, measure=self._measure_markup_px,
                            ))
                            prose.clear()
                        chunks.append(row)
                    else:
                        prose.append(row)
                if prose:
                    chunks.append(format_notes_overlay_text(
                        "\n".join(prose), self._wrap_char_count, measure=self._measure_markup_px,
                    ))
                result = "\n".join(chunks)
            else:
                result = format_notes_overlay_text(
                    text, self._wrap_char_count, measure=self._measure_markup_px,
                )
        print(f"wrapped_chars={len(result)}")
        return result

    def set_review_limits(self, limits: tuple[int, int] | None) -> None:
        """Fill the inset rectangle without overriding a subsequent history viewport.
        Parameters: self - GTK window; limits - inset width and height or None after review.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} limits={limits}")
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
        print(None)

    def set_viewport_size(self, size: tuple[int, int] | None) -> None:
        """Set a fixed history or review viewport, or restore natural overlay sizing.

        Parameters: self - GTK overlay; size - positive width/height, or None to reset.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} size={size}")
        self._fixed_size = size
        self._sticky_size = None
        self._scrolled.set_propagate_natural_width(size is None)
        self._scrolled.set_propagate_natural_height(size is None)
        self._scrolled.set_policy(Gtk.PolicyType.AUTOMATIC,
                                  Gtk.PolicyType.AUTOMATIC if size else Gtk.PolicyType.NEVER)
        context = self._scrolled.get_style_context()
        if size is not None and not getattr(self, "_review_limits", None):
            context.add_class("phrase-overlay-box")
        else:
            context.remove_class("phrase-overlay-box")
        self._apply_wrap_request()
        print(None)

    def _apply_sticky_size(self) -> None:
        """Enforce a grow-only window size while the popup stays visible.

        Measures the natural size of the freshly rendered content and holds
        the largest size seen since the popup was mapped as the window's
        minimum size request. This keeps the popup perfectly still while
        arrowing through notes of different lengths; :meth:`hide` clears the
        held size so the next open snaps back to natural.

        Parameters: self - instance receiving the operation
        Returns: None.

        """
        print(f"self={object.__repr__(self)}")
        if getattr(self, "_fixed_size", None) is not None:
            self._apply_wrap_request()
            print(None)
            return
        size_getter = getattr(self._window, "get_preferred_size", None)
        set_request = getattr(self._window, "set_size_request", None)
        if size_getter is None or set_request is None:
            print(None)
            return
        natural = size_getter()[1]
        self._sticky_size = sticky_popup_size(
            self._sticky_size,
            (int(natural.width), int(natural.height)),
        )
        set_request(*self._sticky_size)
        print(None)

    def _apply_wrap_request(self) -> None:
        """Apply the fixed history viewport or restore natural sizing.

        Parameters: self - instance receiving the operation
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        size = getattr(self, "_fixed_size", None)
        self._window.set_size_request(*(size or (-1, -1)))
        if size is not None:
            self._window.resize(*size)
        print(None)

    def destroy(self) -> None:
        """Destroy the underlying GTK window and release its resources."""
        self._window.destroy()
