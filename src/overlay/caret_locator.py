"""Resolve the on-screen position at which to render the sequence overlay.

The overlay is always centred on GNOME's configured primary monitor so the
live sequence text and notes menu stay on the user's main display. The primary
monitor may be below or beside desktop origin in a stacked layout, so monitor
zero and ``(0, 0)`` are not reliable substitutes. Earlier revisions anchored
the box at the AT-SPI caret (with focused-window and mouse-pointer fallbacks);
that caret-tracking machinery has been removed in favour of one predictable
centred placement.

Components:
    - CaretPosition: Immutable screen coordinate where the overlay is anchored.
    - CaretLocator: Resolves the configured primary monitor using an injectable
      monitor provider so the decision logic can be unit tested without a live
      display.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from ..base_component import BaseComponent

# A monitor rectangle in screen coordinates: (x, y, width, height).
MonitorRect = Tuple[int, int, int, int]
MonitorOrigin = Tuple[int, int]


@dataclass(frozen=True)
class CaretPosition:
    """Screen anchor for the overlay window.

    Attributes:
        x: Horizontal pixel offset from the top-left of the screen.
        y: Vertical pixel offset from the top-left of the screen.
        centered: Whether ``x``/``y`` mark the overlay's centre (always ``True``
            now that placement is centred; retained so the helper can map the
            anchor to the window's top-left using the box's own size).
    """

    x: int
    y: int
    centered: bool = False


class CaretLocator(BaseComponent):
    """Resolve the configured primary monitor centre for the overlay.

    The monitor geometry source is supplied as a callable so the class can be
    exercised in tests without a display server. In production it defaults to a
    GDK-backed implementation that fails closed (returning ``None``) on any
    error, in which case the caller skips positioning.
    """

    def __init__(
        self,
        monitor_rect_provider: Optional[Callable[[], Optional[MonitorRect]]] = None,
        logger=None,
    ):
        """Initialize the locator with an optional monitor-geometry override.

        Args:
            monitor_rect_provider: Returns the primary monitor rectangle in
                screen coordinates, or None. Defaults to a GDK-backed
                implementation.
            logger: Shared debug logger or None to create a default one.
        """
        super().__init__(logger)
        self._monitor_rect_provider = monitor_rect_provider or self._gdk_primary_monitor_rect
        self.log_entry("caret_locator.py_CaretLocator.__init__")

    def locate_overlay_monitor_center(self) -> Optional[CaretPosition]:
        """Resolve the centre point of the configured primary monitor.

        Returns:
            A centered CaretPosition when overlay-monitor geometry is available,
            otherwise None.
        """
        monitor = self._safe_call(self._monitor_rect_provider, "monitor_rect_provider")
        if monitor is None:
            self.log_entry("caret_locator.py_locate_overlay_monitor_center", origin="none")
            return None
        mx, my, mw, mh = monitor
        x = mx + mw // 2
        y = my + mh // 2
        self.log_entry(
            "caret_locator.py_locate_overlay_monitor_center",
            origin="primary",
            x=x,
            y=y,
        )
        return CaretPosition(x=int(x), y=int(y), centered=True)

    def locate_primary_monitor_center(self) -> Optional[CaretPosition]:
        """Return the overlay centre through the legacy public method name."""
        return self.locate_overlay_monitor_center()

    def overlay_monitor_rect(self) -> Optional[MonitorRect]:
        """Return the configured primary monitor used for overlay centring.

        Returns:
            The overlay monitor rectangle, or ``None`` when it cannot be resolved.
        """
        self.log_entry("caret_locator.py_overlay_monitor_rect")
        return self._safe_call(self._monitor_rect_provider, "monitor_rect_provider")

    def primary_monitor_rect(self) -> Optional[MonitorRect]:
        """Return overlay bounds through the legacy public method name."""
        return self.overlay_monitor_rect()

    def _safe_call(self, provider: Callable, name: str):
        """Invoke a provider, swallowing and logging any failure.

        Args:
            provider: The zero-argument provider callable to invoke.
            name: Human-readable provider name used in failure logs.

        Returns:
            The provider's return value, or None if it raised.
        """
        try:
            return provider()
        except Exception as error:  # pragma: no cover - defensive guard
            self.log_entry("caret_locator.py__safe_call", provider=name, error=str(error))
            return None

    def _gdk_primary_monitor_rect(self) -> Optional[MonitorRect]:
        """Return GNOME's configured primary monitor geometry via GDK.

        GTK's X11 backend reports the primary monitor directly. GTK's Wayland
        backend may return ``None``; in that case Mutter's DisplayConfig state
        supplies the primary logical-monitor origin, which is matched back to
        GDK geometry. Monitor zero is only a defensive final fallback.

        Returns:
            (x, y, width, height) in screen pixels, or None when GDK has no
            default display or monitor.
        """
        self.log_entry("caret_locator.py__gdk_primary_monitor_rect")
        import gi

        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk  # type: ignore

        display = Gdk.Display.get_default()
        if display is None or display.get_n_monitors() == 0:
            return None
        return self._primary_monitor_rect_from_display(display)

    def _primary_monitor_rect_from_display(
        self,
        display,
        *,
        primary_origin_provider: Optional[
            Callable[[], Optional[MonitorOrigin]]
        ] = None,
    ) -> Optional[MonitorRect]:
        """Resolve the rectangle for GNOME's configured primary monitor.

        Args:
            display: GDK-like display exposing monitor enumeration methods.
            primary_origin_provider: Optional provider for the desktop's
                authoritative primary logical-monitor ``(x, y)`` origin.
                Defaults to Mutter's DisplayConfig D-Bus API.

        Returns:
            ``(x, y, width, height)`` for the primary GDK monitor, or ``None``
            when no monitor is available.
        """
        n_monitors = int(display.get_n_monitors())
        if n_monitors <= 0:
            return None
        primary_monitor = display.get_primary_monitor()
        if isinstance(primary_monitor, int):
            index = max(0, min(primary_monitor, n_monitors - 1))
            monitor = display.get_monitor(index)
        elif primary_monitor is None:
            origin_provider = (
                primary_origin_provider or self._mutter_primary_monitor_origin
            )
            primary_origin = self._safe_call(
                origin_provider,
                "primary_monitor_origin_provider",
            )
            monitor = self._monitor_at_origin(
                display,
                primary_origin,
                n_monitors=n_monitors,
            )
            if monitor is None:
                monitor = display.get_monitor(0)
        else:
            monitor = primary_monitor
        if monitor is None:
            return None
        try:
            geometry = monitor.get_geometry()
        except Exception:
            monitor = display.get_monitor(0)
            geometry = monitor.get_geometry()
        return self._usable_rect(monitor, geometry)

    def _usable_rect(self, monitor, geometry) -> MonitorRect:
        """Return the monitor's work area, falling back to its full geometry.

        Overlays are centred inside this rectangle, so it must exclude the
        desktop panel (dash-to-panel reserves 48px at the bottom of the primary
        monitor). Centring on the raw geometry instead splits the panel's height
        unevenly: the overlay sits half a panel too low, its bottom edge runs
        under the bar, and the visible gap above it is larger than the gap
        below. GDK reports the reserved space through ``get_workarea``.

        Args:
            monitor: GDK-like monitor object; ``get_workarea`` is optional.
            geometry: The monitor's full geometry rectangle, used as fallback.

        Returns:
            ``(x, y, width, height)`` of the usable area in screen pixels.
        """
        fallback = (
            int(geometry.x),
            int(geometry.y),
            int(geometry.width),
            int(geometry.height),
        )
        workarea_getter = getattr(monitor, "get_workarea", None)
        if workarea_getter is None:
            return fallback
        try:
            workarea = workarea_getter()
            rect = (
                int(workarea.x),
                int(workarea.y),
                int(workarea.width),
                int(workarea.height),
            )
        except (AttributeError, TypeError, ValueError):
            # Test doubles and older GDK builds may not report a work area.
            return fallback
        if rect[2] <= 0 or rect[3] <= 0:
            return fallback
        if rect != fallback:
            self.log_entry(
                "caret_locator.py_monitor_workarea_applied",
                geometry=fallback,
                workarea=rect,
            )
        return rect

    def _monitor_at_origin(
        self,
        display,
        origin: Optional[MonitorOrigin],
        *,
        n_monitors: int,
    ):
        """Return the GDK monitor whose geometry begins at ``origin``.

        Args:
            display: GDK-like display exposing ``get_monitor``.
            origin: Logical-monitor ``(x, y)`` origin, or ``None``.
            n_monitors: Number of monitors available from ``display``.

        Returns:
            The matching GDK monitor object, or ``None``.
        """
        if origin is None:
            return None
        expected_x, expected_y = (int(value) for value in origin)
        for index in range(n_monitors):
            monitor = display.get_monitor(index)
            if monitor is None:
                continue
            geometry = monitor.get_geometry()
            if int(geometry.x) == expected_x and int(geometry.y) == expected_y:
                self.log_entry(
                    "caret_locator.py_mutter_primary_monitor_matched",
                    index=index,
                    x=expected_x,
                    y=expected_y,
                )
                return monitor
        self.logger.warn(
            "caret_locator.py_mutter_primary_monitor_unmatched",
            x=expected_x,
            y=expected_y,
            monitor_count=n_monitors,
        )
        return None

    def _mutter_primary_monitor_origin(self) -> Optional[MonitorOrigin]:
        """Return GNOME Mutter's primary logical-monitor origin over D-Bus.

        Returns:
            ``(x, y)`` for the logical monitor marked primary, or ``None`` when
            Mutter is unavailable or does not report one.
        """
        self.log_entry("caret_locator.py__mutter_primary_monitor_origin")
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio  # type: ignore

            proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.NONE,
                None,
                "org.gnome.Mutter.DisplayConfig",
                "/org/gnome/Mutter/DisplayConfig",
                "org.gnome.Mutter.DisplayConfig",
                None,
            )
            reply = proxy.call_sync(
                "GetCurrentState",
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            _serial, _monitors, logical_monitors, _properties = reply.unpack()
            for logical_monitor in logical_monitors:
                if len(logical_monitor) >= 5 and bool(logical_monitor[4]):
                    origin = (int(logical_monitor[0]), int(logical_monitor[1]))
                    self.log_entry(
                        "caret_locator.py_mutter_primary_monitor_origin",
                        x=origin[0],
                        y=origin[1],
                    )
                    return origin
        except Exception as error:  # pragma: no cover - desktop boundary guard
            self.logger.warn(
                "caret_locator.py_mutter_primary_monitor_query_failed",
                error=str(error),
            )
            return None
        self.logger.warn("caret_locator.py_mutter_primary_monitor_missing")
        return None
