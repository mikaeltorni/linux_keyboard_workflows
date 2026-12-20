"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/overlay/overlay_window.py (SRP split): history.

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


def _impl_SequenceOverlayWindow__draw_week_token_meters(self, label, context):
    """Render meter backgrounds before the unchanged Pango foreground."""
    regions = getattr(self, "_token_meter_regions", ())
    if not regions:
        return False
    # Only the GTK helper performs drawing; the grabbed input loop does no
    # new I/O, process launch, or GTK work for this presentation change.
    style = label.get_style_context()
    allocation = label.get_allocation()
    _facade().Gtk.render_background(style, context, 0, 0, allocation.width, allocation.height)
    _facade().Gtk.render_frame(style, context, 0, 0, allocation.width, allocation.height)
    layout = label.get_layout()
    x, y = label.get_layout_offsets()
    _facade().paint_token_meter_regions(context, layout, regions, x, y)
    _facade().Gtk.render_layout(style, context, x, y, layout)
    return True


def _impl_SequenceOverlayWindow__history_code_rectangles(self):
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


def _impl_SequenceOverlayWindow__footer_rectangles(self, footer: Gtk.Label):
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
            if row in _facade().REVIEW_ACTIONS:
                _, rect = iterator.get_line_extents()
                rectangles.append((cairo.RectangleInt(
                    origin[0] + x + rect.x // Pango.SCALE,
                    origin[1] + y + rect.y // Pango.SCALE,
                    rect.width // Pango.SCALE, rect.height // Pango.SCALE,
                ), _facade().REVIEW_ACTIONS[row]))
            if not iterator.next_line():
                break
    print(rectangles)
    return rectangles


def _impl_SequenceOverlayWindow__on_history_code_click(self, window, event):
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
                    sent = _facade().request_review_action(contents)
                    print(sent)
                    return sent
                _facade().Gtk.Clipboard.get(_facade().Gdk.SELECTION_CLIPBOARD).set_text(contents, -1)
                self._show_history_copy_confirmation()
                print(True)
                return True
    print(False)
    return False


def _impl_SequenceOverlayWindow__show_history_copy_confirmation(self):
    """Show a brief confirmation over history without changing its rows.

    Parameters: self - GTK overlay that successfully copied a code block.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    self._clear_history_copy_confirmation()
    label = getattr(self, "_copy_confirmation_label", None)
    if label is None:
        label = _facade().Gtk.Label(label="Copied")
        label.set_halign(_facade().Gtk.Align.END)
        label.set_valign(_facade().Gtk.Align.START)
        label.set_no_show_all(True)
        label.get_style_context().add_class("phrase-copy-confirmation")
        self._window.get_child().add_overlay(label)
        self._copy_confirmation_label = label
    label.show()
    self._copy_confirmation_timer = _facade().GLib.timeout_add(1200, self._expire_history_copy_confirmation)
    print(None)


def _impl_SequenceOverlayWindow__clear_history_copy_confirmation(self):
    """Cancel any pending confirmation and hide its reusable label.

    Parameters: self - GTK overlay window.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    timer = getattr(self, "_copy_confirmation_timer", None)
    if timer is not None:
        _facade().GLib.source_remove(timer)
        self._copy_confirmation_timer = None
    label = getattr(self, "_copy_confirmation_label", None)
    if label is not None:
        label.hide()
    print(None)


def _impl_SequenceOverlayWindow__expire_history_copy_confirmation(self):
    """Hide the expired confirmation without removing the active GLib source.

    Parameters: self - GTK overlay window.
    Returns: False to stop the timer.
    """
    print(f"self={object.__repr__(self)}")
    self._copy_confirmation_timer = None
    self._clear_history_copy_confirmation()
    print(False)
    return False


def _impl_SequenceOverlayWindow__refresh_history_code_input(self, *_args):
    """Refresh mouse targets after allocation or viewport scrolling.

    Parameters: self - GTK overlay; _args - GTK signal arguments.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} _args={_args}")
    self._make_click_through(self._window)
    print(None)


