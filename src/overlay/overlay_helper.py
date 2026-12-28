"""Standalone GTK overlay process driven over stdin.

The main application runs inside an isolated ``uv`` virtual environment that does
not contain PyGObject (``gi``); PyGObject is provided system-wide instead. To
keep GTK out of that environment entirely, the overlay is hosted in this small
helper which is launched with the *system* Python interpreter (where ``gi`` is
available) and controlled through a newline-delimited command protocol on
stdin.

The overlay defaults to GNOME's configured primary monitor. ``CENTER_AT`` can
anchor a focused-window presentation to that window's monitor; placement and
wrapping stay inside its usable work area.

Protocol (one command per line, UTF-8):
    SHOW            -> show the overlay at the current POSITION (text cleared)
    SHOW CENTER     -> show centred on the configured primary monitor
                       (resets POSITION to center; clears a prior CENTER_AT
                       unless CENTER_AT was issued for this presentation)
    UPDATE <text>   -> set the displayed text (``<text>`` may be empty/contain spaces)
    HIDE            -> hide the overlay (also clears any CENTER_AT absolute anchor)
    COLOR <value>   -> override the background color (``default`` resets it)
    POSITION <value> -> center or a primary-monitor edge/corner
    CENTER_AT x y   -> arm absolute screen centre for the next centered SHOW
                       (e.g. focused kitty for §+0 vibe confirm); sticky only
                       for that presentation's UPDATEs until HIDE or a later
                       plain SHOW CENTER without a fresh CENTER_AT
    ABOVE_TASKBAR_AT x y -> like CENTER_AT, but rest just above that monitor's taskbar
    HOVER <on|off>  -> opt a notification into/out of hover dimming
    QUIT            -> destroy the overlay and exit

Run as a module::

    python3 -m src.overlay.overlay_helper

This file is intentionally importable without side effects; the GTK loop only
starts when :func:`main` is invoked.
"""

from __future__ import annotations

import os
import sys
import time
import threading
from typing import Optional

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gdk, GLib, Gtk  # type: ignore  # noqa: E402

# Support both ``python -m src.overlay.overlay_helper`` (package context) and a
# direct ``python overlay_helper.py`` invocation by falling back to absolute
# imports when the relative ones are unavailable.
try:  # pragma: no cover - import-path shim
    from .caret_locator import CaretLocator, CaretPosition
    from .debug_log import append_debug_line
    from .overlay_placement import (
        HOVER_DIM_OPACITY,
        centered_top_left,
        corner_top_left,
        hover_opacity,
    )
    from .overlay_window import SequenceOverlayWindow
    from .review_button import CODE_REVIEW_OVERLAY_COLOR, review_inset
    from .text_protocol import unescape_overlay_text
except ImportError:  # pragma: no cover - direct-script execution
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from src.overlay.caret_locator import CaretLocator, CaretPosition
    from src.overlay.debug_log import append_debug_line
    from src.overlay.overlay_placement import (
        HOVER_DIM_OPACITY,
        centered_top_left,
        corner_top_left,
        hover_opacity,
    )
    from src.overlay.overlay_window import SequenceOverlayWindow
    from src.overlay.review_button import CODE_REVIEW_OVERLAY_COLOR, review_inset
    from src.overlay.text_protocol import unescape_overlay_text

# How often the helper samples the pointer to decide hover dimming. The window
# is click-through, so enter/leave events never arrive and polling is the only
# way to notice the mouse over the toast.
HOVER_POLL_INTERVAL_MS = 100
_HELPER_DEBUG = os.environ.get("KBW_DEBUG") == "1"


def _debug(message: str) -> None:
    """Append a timestamped line to the overlay debug log when enabled.

    Controlled by the ``KBW_OVERLAY_DEBUG`` environment variable,
    which names the log file path. A no-op when the variable is unset.

    Parameters: message - debug event.
    Returns: None.
    """
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(f"message=<private>", file=sys.stderr)
    path = os.environ.get("KBW_OVERLAY_DEBUG")
    if not path:
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    try:
        append_debug_line(path, f"{time.time():.3f} {message}\n")
    except Exception:
        pass
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _parse_center_request(argument: str) -> tuple[int, ...] | None:
    """Parse absolute center coordinates and optional viewport dimensions.

    Parameters: argument - raw CENTER_AT operands.
    Returns: two coordinates with optional positive dimensions, or None.
    """
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(f"argument=<private>", file=sys.stderr)
    parts = argument.split()
    if len(parts) not in (2, 4):
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    try:
        request = tuple(int(part) for part in parts)
    except ValueError:
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    if len(request) == 4 and (request[2] <= 0 or request[3] <= 0):
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(request, file=sys.stderr)
    return request


class OverlayHelper:
    """Owns the overlay window and applies commands parsed from stdin.

    All methods run on the GTK main thread (driven by the GLib stdin watch), so
    no additional synchronisation is required.
    """

    def __init__(self, window: SequenceOverlayWindow, locator: CaretLocator):
        """Initialize the helper with its window and monitor-centre locator.

        Parameters: self - overlay helper; window - GTK popup; locator - monitor resolver.
        Returns: None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)} window={object.__repr__(window)} locator={object.__repr__(locator)}", file=sys.stderr)
        self._window = window
        self._locator = locator
        self._position = "center"
        self._center_anchor: Optional[CaretPosition] = None
        # When True, ``_center_anchor`` is a focused-window screen point and
        # placement uses the monitor containing it instead of primary bounds.
        # Sticky only for the presentation that armed it (see
        # ``_center_at_pending``); HIDE or a later plain primary SHOW clears it.
        self._center_anchor_absolute = False
        # Set True by CENTER_AT; consumed by the next centered SHOW so a later
        # primary-centered consumer (notes browse) cannot reuse a stale kitty
        # window anchor after the confirm session.
        self._center_at_pending = False
        # Set by HIDE so a later UPDATE cannot remap the popup after an
        # intentional dismiss (e.g. Ctrl+E save close racing a stale render).
        self._hidden_by_command = False
        # Set by ABOVE_TASKBAR_AT; cleared together with the absolute anchor.
        self._above_taskbar = False
        # GLib source id for the hover-dim pointer poll; None when not running.
        self._hover_poll_id: Optional[int] = None
        self._hover_dimmed = False
        # Hover dimming is notification-only. Centered notes UI, the daily box,
        # and other persistent overlays must stay fully opaque even when the
        # pointer rests over them; corner notification presenters opt in via
        # the HOVER protocol command.
        self._hover_enabled = False
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)

    def _start_hover_poll(self) -> None:
        """Begin sampling the pointer so the toast dims while hovered.

        Parameters: self - overlay helper.
        Returns: None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)}", file=sys.stderr)
        if not self._hover_enabled:
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(None, file=sys.stderr)
            return None
        if self._hover_poll_id is not None:
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(None, file=sys.stderr)
            return None
        self._hover_poll_id = GLib.timeout_add(
            HOVER_POLL_INTERVAL_MS, self._hover_poll_tick
        )
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)

    def _stop_hover_poll(self) -> None:
        """Stop the hover poll and restore full opacity.

        Parameters: self - overlay helper.
        Returns: None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)}", file=sys.stderr)
        if self._hover_poll_id is not None:
            GLib.source_remove(self._hover_poll_id)
            self._hover_poll_id = None
        if self._hover_dimmed:
            self._hover_dimmed = False
            self._window.set_hover_dimmed(False, dim_opacity=HOVER_DIM_OPACITY)
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)

    def _pointer_position(self) -> Optional[tuple[int, int]]:
        """Return the pointer position in screen coordinates, or None.

        Parameters: self - overlay helper.
        Returns: screen point or None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)}", file=sys.stderr)
        try:
            display = Gdk.Display.get_default()
            if display is None:
                if _HELPER_DEBUG and not threading.current_thread().daemon:
                    print(None, file=sys.stderr)
                return None
            pointer = display.get_default_seat().get_pointer()
            if pointer is None:
                if _HELPER_DEBUG and not threading.current_thread().daemon:
                    print(None, file=sys.stderr)
                return None
            _screen, x, y = pointer.get_position()
            result = (int(x), int(y))
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(result, file=sys.stderr)
            return result
        except Exception:
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(None, file=sys.stderr)
            return None

    def _hover_poll_tick(self) -> bool:
        """One hover-dim sample; keeps the GLib timeout alive while visible.

        Parameters: self - overlay helper.
        Returns: whether to continue polling.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)}", file=sys.stderr)
        if not self._window.is_visible():
            self._hover_poll_id = None
            if self._hover_dimmed:
                self._hover_dimmed = False
                self._window.set_hover_dimmed(False, dim_opacity=HOVER_DIM_OPACITY)
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(False, file=sys.stderr)
            return False
        rect = self._window.screen_rect()
        pointer = self._pointer_position()
        if rect is None or pointer is None:
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(True, file=sys.stderr)
            return True
        x, y, width, height = rect
        opacity = hover_opacity(
            pointer[0], pointer[1], x=x, y=y, width=width, height=height
        )
        dimmed = opacity < 1.0
        if dimmed != self._hover_dimmed:
            self._hover_dimmed = dimmed
            self._window.set_hover_dimmed(dimmed, dim_opacity=HOVER_DIM_OPACITY)
            _debug(f"HOVER dimmed={dimmed} pointer={pointer} rect={rect}")
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(True, file=sys.stderr)
        return True

    def handle_line(self, line: str) -> bool:
        """Apply a single protocol line.

        Parameters: self - instance receiving the operation;
        line - A raw command line (without the trailing newline).
        Returns: False for shutdown, True to continue processing.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)} line=<private>", file=sys.stderr)
        command, _, argument = line.partition(" ")
        command = command.strip().upper()

        if command == "SHOW":
            centered = argument.strip().upper() == "CENTER"
            self._show(centered=centered)
        elif command == "UPDATE":
            bounds = self._overlay_monitor_bounds(
                center=self._center_anchor if self._center_anchor_absolute else None,
            )
            self._window.set_text(unescape_overlay_text(argument))
            was_visible = self._window.is_visible()
            self._move_to_selected_position(bounds)
            if not was_visible and not self._hidden_by_command:
                self._window.show()
                # Reposition again once the window is realized: corner
                # placement computed from a pre-map preferred width of ~1px
                # puts the left edge at the monitor centre instead of
                # centring the toast ("leaning right").
                self._move_to_selected_position(bounds)
            if self._window.is_visible() and self._hover_enabled:
                self._start_hover_poll()
            # UPDATE may contain the full notes viewport. Keep diagnostics
            # bounded and never duplicate private note text into the log.
            _debug(f"UPDATE chars={len(argument)}")
        elif command == "HIDE":
            self._hidden_by_command = True
            self._clear_absolute_center_anchor()
            self._stop_hover_poll()
            self._window.hide()
            _debug("HIDE -> visible=%s" % self._window.is_visible())
        elif command == "COLOR":
            value = argument.strip()
            self._review = value == CODE_REVIEW_OVERLAY_COLOR
            self._window.set_color(None if not value or value == "default" else value)
            _debug(f"COLOR {value!r}")
        elif command == "POSITION":
            value = argument.strip().lower()
            valid = {
                "center",
                "top-left",
                "top-center",
                "top-right",
                "bottom-right",
                "bottom-left",
                "bottom-center",
                "right",
                "left",
            }
            self._position = value if value in valid else "center"
            if self._position != "center":
                self._clear_absolute_center_anchor()
            _debug(f"POSITION {self._position!r}")
        elif command in ("CENTER_AT", "ABOVE_TASKBAR_AT"):
            request = _parse_center_request(argument)
            if request is not None:
                self._arm_center_request(request)
                self._above_taskbar = command == "ABOVE_TASKBAR_AT"
        elif command == "HOVER":
            value = argument.strip().lower()
            if value not in {"on", "off"}:
                _debug(f"HOVER ignored invalid value={value!r}")
                result = True
                if _HELPER_DEBUG and not threading.current_thread().daemon:
                    print(result, file=sys.stderr)
                return result
            self._hover_enabled = value == "on"
            if self._hover_enabled:
                if self._window.is_visible():
                    self._start_hover_poll()
            else:
                self._stop_hover_poll()
            _debug(f"HOVER enabled={self._hover_enabled}")
        elif command == "QUIT":
            self._stop_hover_poll()
            result = False
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(result, file=sys.stderr)
            return result
        result = True
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result

    def _arm_center_request(self, request: tuple[int, ...]) -> None:
        """Arm a screen center and optional fixed viewport for one presentation.

        Parameters: self - overlay helper; request - parsed center and optional positive dimensions.
        Returns: None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)} request={request}", file=sys.stderr)
        self._position = "center"
        self._center_anchor = CaretPosition(x=request[0], y=request[1], centered=True)
        self._center_anchor_absolute = True
        self._center_at_pending = True
        self._viewport_size = request[2:] if len(request) == 4 else None
        if hasattr(self._window, "set_viewport_size"):
            self._window.set_viewport_size(self._viewport_size)

    def _clear_absolute_center_anchor(self) -> None:
        """Drop a focused-window CENTER_AT so later primary placement is clean.

        Called on HIDE, non-center POSITION, and when a plain primary-centered
        SHOW runs without a freshly armed CENTER_AT. The primary SHOW path
        rewrites ``_center_anchor`` from the locator when needed.

        Parameters: self - instance receiving the operation
        Returns: None.

        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)}", file=sys.stderr)
        if self._center_anchor_absolute or self._center_at_pending:
            _debug(
                "clear absolute center anchor "
                f"absolute={int(self._center_anchor_absolute)} "
                f"pending={int(self._center_at_pending)}"
            )
        self._center_anchor_absolute = False
        self._center_at_pending = False
        self._above_taskbar = False
        if getattr(self, "_viewport_size", None) is not None:
            self._viewport_size = None
            self._window.set_viewport_size(None)

    def _show(self, *, centered: bool = False) -> None:
        """Position the overlay and display it with text cleared.

        ``SHOW CENTER`` (``centered=True``) resets placement to the configured
        primary monitor centre so a prior corner ``POSITION`` from another overlay
        consumer cannot leak into § command capture. Plain ``SHOW`` keeps the
        current ``POSITION`` for deadline notifications and similar corner UI.

        A pending ``CENTER_AT`` (focused kitty) wins for *this* presentation only
        so the overlay stays near the console in use while clamping it to that
        monitor; a later plain ``SHOW CENTER`` without a fresh ``CENTER_AT``
        returns to the primary centre and clamp.

        The selected monitor anchor is mapped to the overlay's true centre and
        kept inside that monitor when the text wraps.

        Parameters: self - overlay helper; centered - force primary placement unless an anchor is pending.
        Returns: None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)} centered={centered}", file=sys.stderr)
        _debug(
            "_show centered=%s absolute=%s pending=%s"
            % (
                centered,
                self._center_anchor_absolute,
                self._center_at_pending,
            )
        )
        self._hidden_by_command = False
        if centered:
            self._position = "center"
        self._window.set_text("")
        # Prefer a freshly armed CENTER_AT (focused kitty) over primary centre
        # for this presentation only; consume pending so the next plain
        # SHOW CENTER cannot leak the absolute point.
        use_absolute = (
            self._position == "center"
            and self._center_anchor_absolute
            and self._center_at_pending
            and self._center_anchor is not None
        )
        if use_absolute:
            center = self._center_anchor
            self._center_at_pending = False
            _debug(
                f"SHOW using CENTER_AT x={center.x} y={center.y}"
            )
        else:
            if self._position == "center":
                # Drop sticky absolute from a prior confirm so primary clamp
                # and centre apply (notes browse, § capture, etc.).
                self._clear_absolute_center_anchor()
            center = self._locator.locate_overlay_monitor_center()
            if self._position == "center":
                self._center_anchor = center
                self._center_anchor_absolute = False
        bounds = self._overlay_monitor_bounds(center=center if use_absolute else None)
        self._move_to_selected_position(bounds, center=center)
        self._window.show()
        self._start_hover_poll()
        # Post-show reposition for every POSITION (not just center): corner
        # coordinates depend on the realized window width, which is only
        # reliable after the first map.
        self._move_to_selected_position(bounds)
        _debug(
            f"SHOW -> position={center} absolute={self._center_anchor_absolute} "
            f"bounds={bounds} hover={self._hover_enabled}"
        )
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)

    def _move_to_selected_position(
        self,
        bounds: Optional[tuple[int, int, int, int]],
        center: Optional[CaretPosition] = None,
    ) -> None:
        """Move to the configured center/corner within overlay-monitor bounds.

        Parameters: self - overlay helper; bounds - available rectangle; center - optional anchor.
        Returns: None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)} bounds={bounds} center={center}", file=sys.stderr)
        if self._position == "center" or bounds is None:
            anchor = center or self._center_anchor or self._locator.locate_overlay_monitor_center()
            if center is not None:
                self._center_anchor = center
            self._move_to_position(anchor, bounds=bounds)
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(None, file=sys.stderr)
            return None
        margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
        x0, y0, monitor_width, monitor_height = (int(value) for value in bounds)
        max_corner_width = max(
            monitor_width - 2 * margin,
            SequenceOverlayWindow.MIN_WRAP_WIDTH_PX,
        )
        # Prefer the realized on-screen size when the window is mapped; the
        # pre-map preferred size can be ~1px, which would anchor the toast's
        # left edge at the monitor centre for ``top-center``.
        actual_width = int(getattr(self._window, "actual_width", lambda: 0)())
        actual_height = int(getattr(self._window, "actual_height", lambda: 0)())
        width = min(
            max(int(self._window.preferred_width()), actual_width, 1),
            max_corner_width,
        )
        height = max(int(self._window.preferred_height()), actual_height, 1)
        x, y = corner_top_left(
            position=self._position,
            window_width=width,
            window_height=height,
            bounds=bounds,
            margin=margin,
        )
        self._window.move_to(x, y)
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)

    def _wrap_width_for_geometry(
        self,
        geometry: tuple[int, int, int, int],
    ) -> int:
        """Return the wrapped overlay width cap for the current POSITION.

        Parameters: self - overlay helper; geometry - monitor rectangle.
        Returns: width cap in pixels.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)} geometry={geometry}", file=sys.stderr)
        full_width = SequenceOverlayWindow.width_for_monitor_geometry(geometry)
        if self._position == "center":
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(full_width, file=sys.stderr)
            return full_width
        margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
        monitor_width = max(int(geometry[2]), 1)
        result = max(
            min(full_width, monitor_width - 2 * margin),
            SequenceOverlayWindow.MIN_WRAP_WIDTH_PX,
        )
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result

    def _overlay_monitor_bounds(
        self,
        *,
        center: Optional[CaretPosition] = None,
    ) -> Optional[tuple[int, int, int, int]]:
        """Return wrapped bounds for the anchor's monitor or the primary monitor.

        Parameters: self - instance receiving the operation;
        center - focused window center, optionally followed by width and height
        Returns: placement bounds inset for reviews, or None when unavailable.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)} center={center}", file=sys.stderr)
        review = getattr(self, "_review", False) and self._position == "center"
        if review and center is None:
            center = self._locator.locate_overlay_monitor_center()
        geometry = None
        if center is not None:
            geometry = self._monitor_rect_at_point(center, full_screen=review)
        if geometry is None:
            try:
                geometry = self._locator.overlay_monitor_rect()
            except AttributeError:
                geometry = None
        if geometry is None or not hasattr(self._window, "set_max_width"):
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(None, file=sys.stderr)
            return None
        if review:
            x, y, width, height = geometry
            dx, dy = review_inset(width), review_inset(height)
            geometry = (x + dx, y + dy, max(1, width - 2 * dx), max(1, height - 2 * dy))
            self._window.set_review_limits(geometry[2:])
        elif hasattr(self._window, "set_review_limits"):
            self._window.set_review_limits(None)
        wrap_width = self._wrap_width_for_geometry(geometry)
        viewport = getattr(self, "_viewport_size", None)
        if viewport is not None:
            wrap_width = max(1, min(wrap_width, viewport[0] - 16))
        self._window.set_max_width(wrap_width)
        monitor_width = max(int(geometry[2]), 1)
        if hasattr(self._window, "set_viewport_width"):
            viewport_width = monitor_width if self._position == "center" else wrap_width
            self._window.set_viewport_width(viewport_width)
        result = (int(geometry[0]), int(geometry[1]), monitor_width, max(int(geometry[3]), 1))
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(result, file=sys.stderr)
        return result

    @staticmethod
    def _monitor_rect_at_point(
        center: CaretPosition, *, full_screen: bool,
    ) -> Optional[tuple[int, int, int, int]]:
        """Resolve the monitor containing the anchor using GDK.
        Parameters: center - anchor point; full_screen - include panel space for reviews.
        Returns: screen or work area rectangle, or None if lookup fails.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"center={center} full_screen={full_screen}", file=sys.stderr)
        display_type = getattr(Gdk, "Display", None)
        get_default = getattr(display_type, "get_default", None)
        if get_default is None:
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(None, file=sys.stderr)
            return None
        try:
            display = get_default()
            if display is None:
                if _HELPER_DEBUG and not threading.current_thread().daemon:
                    print(None, file=sys.stderr)
                return None
            monitor = display.get_monitor_at_point(int(center.x), int(center.y))
            if monitor is None:
                if _HELPER_DEBUG and not threading.current_thread().daemon:
                    print(None, file=sys.stderr)
                return None
            get_workarea = getattr(monitor, "get_workarea", None)
            rect = get_workarea() if not full_screen and get_workarea is not None else None
            if rect is None or int(rect.width) <= 0 or int(rect.height) <= 0:
                rect = monitor.get_geometry()
            result = (
                int(rect.x),
                int(rect.y),
                max(int(rect.width), 1),
                max(int(rect.height), 1),
            )
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(result, file=sys.stderr)
            return result
        except Exception as error:
            # GDK monitor APIs vary with the active backend; callers fall back
            # to the configured primary monitor when focused lookup is absent.
            _debug(f"focused monitor lookup failed: {type(error).__name__}: {error}")
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(None, file=sys.stderr)
            return None

    def _move_to_position(
        self,
        position: Optional[CaretPosition],
        bounds: Optional[tuple[int, int, int, int]] = None,
    ) -> None:
        """Centre the window on a resolved monitor-centre anchor, if available.

        The anchor marks the desired *centre* of the overlay; it is mapped to the
        window's top-left using the box's own size and then clamped inside the
        monitor ``bounds`` so a wrapped overlay never spills off-screen.

        Parameters: self - overlay helper; position - target anchor; bounds - available rectangle.
        Returns: None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)} position={position} bounds={bounds}", file=sys.stderr)
        if position is None:
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(None, file=sys.stderr)
            return None
        self._drain_gtk_events()
        for _ in range(3):
            width = max(int(self._window.preferred_width()), 1)
            height = max(int(self._window.preferred_height()), 1)
            x, y = centered_top_left(
                center_x=position.x,
                center_y=position.y,
                window_width=width,
                window_height=height,
                bounds=bounds,
            )
            if self._above_taskbar and bounds is not None:
                # Bounds are the work area, whose lower edge is the taskbar's top.
                lowest = bounds[1] + bounds[3] - SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX - height
                y = max(bounds[1], lowest)
            self._window.move_to(x, y)
            if hasattr(self._window, "ensure_selected_note_visible"):
                self._window.ensure_selected_note_visible()
            self._drain_gtk_events()
            settled_width = max(int(self._window.preferred_width()), 1)
            settled_height = max(int(self._window.preferred_height()), 1)
            if settled_width == width and settled_height == height:
                break
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)

    def _drain_gtk_events(self) -> None:
        """Process pending GTK/GDK events until the layout queue is idle.

        Parameters: self - overlay helper.
        Returns: None.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"self={object.__repr__(self)}", file=sys.stderr)
        for _ in range(20):
            gdk_events_pending = getattr(Gdk, "events_pending", None)
            gtk_events_pending = getattr(Gtk, "events_pending", lambda: False)
            pending_gdk = gdk_events_pending() if gdk_events_pending else False
            pending_gtk = gtk_events_pending()
            if not pending_gdk and not pending_gtk:
                break
            Gtk.main_iteration_do(False)
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)


def _make_stdin_watch(helper: OverlayHelper, fd: int):
    """Create a GLib IO callback that feeds stdin lines to ``helper``.

    The callback reads directly from the raw file descriptor with ``os.read``
    rather than ``sys.stdin.readline``. Buffered text I/O is unusable here: a
    single ``readline`` pulls every available byte into Python's internal buffer
    and returns only the first line, stranding the rest. Because GLib watches the
    *OS* descriptor — now drained — it never wakes again, so trailing commands
    (notably ``HIDE``) sit unprocessed until the next keypress. Reading the raw
    fd and splitting all complete lines ourselves guarantees every command is
    applied on the wakeup that delivered it.

    Parameters: helper - command receiver; fd - nonblocking input descriptor.
    Returns: GLib input callback.
    """
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(f"helper={object.__repr__(helper)} fd={fd}", file=sys.stderr)
    pending = bytearray()

    def on_stdin(channel, condition):
        # IO_HUP/IO_ERR fire when the parent closes the write end of the pipe;
        # treat them (and an empty read, i.e. EOF) as a shutdown request so the
        # helper never lingers after the interceptor exits.
        """Read a ready input chunk and dispatch complete commands.

        Parameters: channel - GLib channel; condition - readiness flags.
        Returns: whether to continue reading.
        """
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(f"channel={object.__repr__(channel)} condition={condition}", file=sys.stderr)
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            Gtk.main_quit()
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(False, file=sys.stderr)
            return False
        try:
            chunk = os.read(fd, 65536)
        except BlockingIOError:  # pragma: no cover - spurious readiness
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(True, file=sys.stderr)
            return True
        if not chunk:  # EOF: parent closed the pipe.
            Gtk.main_quit()
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(False, file=sys.stderr)
            return False

        pending.extend(chunk)
        # Pull all complete protocol lines out at once. Large notes UPDATEs can
        # fill the pipe while GTK lays out the prior frame; rendering every
        # stale selection frame here makes key-repeat latency grow without
        # bound. Keep only the newest UPDATE in each consecutive run while
        # retaining command boundaries such as SHOW/HIDE/COLOR/POSITION.
        final_newline = pending.rfind(b"\n")
        if final_newline < 0:
            if _HELPER_DEBUG and not threading.current_thread().daemon:
                print(True, file=sys.stderr)
            return True
        complete = bytes(pending[:final_newline])
        del pending[: final_newline + 1]
        lines = complete.decode("utf-8", "replace").split("\n")
        commands = _coalesce_consecutive_updates(lines)
        dropped = len(lines) - len(commands)
        if dropped:
            _debug(f"PIPE coalesced_updates={dropped}")
        for line in commands:
            if not helper.handle_line(line):
                Gtk.main_quit()
                if _HELPER_DEBUG and not threading.current_thread().daemon:
                    print(False, file=sys.stderr)
                return False
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(True, file=sys.stderr)
        return True

    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print("result=<callback>", file=sys.stderr)
    return on_stdin


def _coalesce_consecutive_updates(lines: list[str]) -> list[str]:
    """Keep only the latest UPDATE in each uninterrupted command run.

    The overlay protocol is stateful, so commands other than UPDATE are strict
    ordering barriers. Consecutive UPDATE payloads are replaceable frames: only
    the final one can become the correct visible state.

    Parameters: lines - decoded commands.
    Returns: commands without stale updates.
    """
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(f"lines=<private>", file=sys.stderr)
    coalesced: list[str] = []
    pending_update: str | None = None
    for line in lines:
        command = line.partition(" ")[0].strip().upper()
        if command == "UPDATE":
            pending_update = line
            continue
        if pending_update is not None:
            coalesced.append(pending_update)
            pending_update = None
        coalesced.append(line)
    if pending_update is not None:
        coalesced.append(pending_update)
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print("result=<private>", file=sys.stderr)
    return coalesced


def install_parent_death_signal() -> None:
    """Ask the kernel to kill this process when its parent dies (Linux only).

    The overlay is a child of the interceptor. If the interceptor exits or is
    restarted (e.g. by the systemd/tmux supervisor) the helper must not survive
    as an orphan — a stranded GLib stdin watch on the now-closed pipe would busy
    loop at ~100% CPU. ``PR_SET_PDEATHSIG`` makes the kernel deliver SIGTERM the
    instant the parent dies, guaranteeing the helper is reaped regardless of how
    the pipe behaves.

    A race is also handled: if the parent already died before this call (we have
    been reparented to PID 1), exit immediately.

    Parameters: none.
    Returns: None.
    """
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(f"parameters=none", file=sys.stderr)
    import ctypes
    import os
    import signal

    PR_SET_PDEATHSIG = 1
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)
    except Exception:  # pragma: no cover - non-Linux / missing libc
        if _HELPER_DEBUG and not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None

    # If the parent already exited between fork and this call, bail out now.
    if os.getppid() == 1:
        os._exit(0)
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def main() -> None:
    """Initialise GTK, wire up the stdin watch, and run the main loop.

    Parameters: none.
    Returns: None.
    """
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(f"parameters=none", file=sys.stderr)
    install_parent_death_signal()
    Gtk.init_check()
    # The overlay is centred on the configured primary monitor, so positioning
    # needs only monitor geometry — no AT-SPI caret tracking.
    locator = CaretLocator()
    helper = OverlayHelper(window=SequenceOverlayWindow(), locator=locator)
    # Read the raw fd directly (see _make_stdin_watch); make it non-blocking so a
    # spurious readiness notification can never stall the GTK loop.
    import fcntl

    fd = sys.stdin.fileno()
    flags = fcntl.fcntl(fd, fcntl.F_GETFL)
    fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    GLib.io_add_watch(
        fd,
        GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
        _make_stdin_watch(helper, fd),
    )
    Gtk.main()
    if _HELPER_DEBUG and not threading.current_thread().daemon:
        print(None, file=sys.stderr)


if __name__ == "__main__":  # pragma: no cover - process entry point
    main()
