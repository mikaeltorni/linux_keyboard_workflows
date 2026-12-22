"""Overlay controller interface and a safe no-op implementation.

This module deliberately contains **no GUI imports** so it can be loaded in any
environment (headless CI, tests, servers without a display). The concrete GTK
backed controller lives in :mod:`overlay_controller` and is only imported when
a display is actually available.

Components:
    - OverlayController: Abstract interface describing the overlay lifecycle.
    - NullOverlayController: No-op controller used when no display is available
      or when the overlay is disabled. Every method is a safe no-op.
"""

from __future__ import annotations

from ..base_component import BaseComponent


class OverlayController(BaseComponent):
    """Abstract lifecycle interface for the in-progress sequence overlay.

    Implementations render (or pretend to render) a small text box centred on
    the configured primary monitor showing the characters captured so far. The
    interface is kept intentionally tiny so the interceptor pipeline can drive
    it without knowing anything about the GUI toolkit behind it.

    Methods:
        show(initial_text, centered): Display the overlay seeded with
            ``initial_text``.
        update(text): Replace the displayed text, growing the box as needed.
        hide(): Remove the overlay from the screen.
        set_hover_dim_enabled(enabled): Opt notification overlays into hover
            dimming; notes UI leaves this disabled.
        shutdown(): Tear down any background resources (threads, windows).
    """

    def show(self, initial_text: str = "", centered: bool = False) -> None:
        """Display the overlay.

        Args:
            initial_text: Text to seed the overlay with. Usually empty because
                capture begins before any sequence character is typed.
            centered: Retained for API compatibility. Placement is always centred
                on the configured primary monitor.
        """
        raise NotImplementedError

    def update(self, text: str) -> None:
        """Replace the overlay's displayed text.

        Args:
            text: The full captured buffer to render. The box width grows to
                fit the text, starting from a single-character minimum.
        """
        raise NotImplementedError

    def hide(self) -> None:
        """Hide the overlay (no-op if it is not currently shown)."""
        raise NotImplementedError

    def set_color(self, color: str | None) -> None:
        """Override the overlay's background color.

        Args:
            color: A CSS color string (e.g. ``rgba(255, 111, 60, 0.9)``) for the
                command-entry overlay, or None to restore the default styling.
        """
        raise NotImplementedError

    def set_position(self, position: str | None) -> None:
        """Select center or an overlay-monitor corner for subsequent shows."""
        raise NotImplementedError

    def set_center_at(self, x: int, y: int, width: int | None = None, height: int | None = None) -> None:
        """Arm absolute centre for the next centered SHOW presentation only.

        Parameters: self - instance receiving the operation;
        x - Screen X of the desired overlay centre.;
        y - Screen Y of the desired overlay centre.;
        width - optional viewport width in pixels;
        height - optional viewport height in pixels
        Returns: None.
        """
        print(f"self={object.__repr__(self)} x={x} y={y} width={width} height={height}")
        raise NotImplementedError

    def set_above_taskbar_at(self, x: int, y: int) -> None:
        """Arm placement just above the taskbar for the next centered SHOW.

        Parameters: self - instance receiving the operation; x - screen X to centre on;
            y - screen Y selecting the monitor.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} x={x} y={y}")
        raise NotImplementedError

    def set_hover_dim_enabled(self, enabled: bool) -> None:
        """Enable or disable pointer-hover dimming for notification overlays.

        Args:
            enabled: ``True`` for transient/persistent notifications that may
                yield opacity while hovered; ``False`` for notes and other UI
                that must remain fully opaque.
        """
        raise NotImplementedError

    def shutdown(self) -> None:
        """Release any background resources. Safe to call multiple times."""
        raise NotImplementedError


class NullOverlayController(OverlayController):
    """No-op overlay used when rendering is unavailable or disabled.

    Selecting this implementation lets the rest of the pipeline call
    ``show``/``update``/``hide`` unconditionally without branching on whether a
    display is present. Every call is logged at debug level and otherwise does
    nothing.
    """

    def __init__(self, logger=None):
        """Initialize the no-op controller.

        Args:
            logger: Shared debug logger or None to create a default one.
        """
        super().__init__(logger)
        self.log_entry("overlay_protocol.py_NullOverlayController.__init__")

    def show(self, initial_text: str = "", centered: bool = False) -> None:
        """Log and ignore the show request.

        Args:
            initial_text: Text the overlay would be seeded with (ignored).
            centered: Whether the overlay would be centered (ignored).
        """
        self.log_entry("overlay_protocol.py_show", initial_text=initial_text, centered=centered)

    def update(self, text: str) -> None:
        """Log and ignore the update request.

        Args:
            text: The captured buffer the overlay would render (ignored).
        """
        self.log_entry("overlay_protocol.py_update", text=text)

    def hide(self) -> None:
        """Log and ignore the hide request."""
        self.log_entry("overlay_protocol.py_hide")

    def set_color(self, color: str | None) -> None:
        """Log and ignore the color request.

        Args:
            color: CSS color string the overlay would apply, or None (ignored).
        """
        self.log_entry("overlay_protocol.py_set_color", color=color)

    def set_position(self, position: str | None) -> None:
        """Log and ignore a placement request."""
        self.log_entry("overlay_protocol.py_set_position", position=position)

    def set_center_at(self, x: int, y: int, width: int | None = None, height: int | None = None) -> None:
        """Log and ignore a screen-coordinate centre request.

        Parameters: self - instance receiving the operation;
        x - absolute screen X of the overlay center;
        y - absolute screen Y of the overlay center;
        width - optional viewport width in pixels;
        height - optional viewport height in pixels
        Returns: None.
        """
        print(f"self={object.__repr__(self)} x={x} y={y} width={width} height={height}")
        self.log_entry("overlay_protocol.py_set_center_at", x=x, y=y, width=width, height=height)
        print(None)

    def set_above_taskbar_at(self, x: int, y: int) -> None:
        """Log and ignore a taskbar placement request.

        Parameters: self - instance receiving the operation; x - screen X to centre on;
            y - screen Y selecting the monitor.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} x={x} y={y}")
        self.log_entry("overlay_protocol.py_set_above_taskbar_at", x=x, y=y)
        print(None)

    def set_hover_dim_enabled(self, enabled: bool) -> None:
        """Log and ignore a hover-dimming capability request.

        Args:
            enabled: Whether the overlay would dim when hovered (ignored).
        """
        self.log_entry("overlay_protocol.py_set_hover_dim_enabled", enabled=enabled)

    def shutdown(self) -> None:
        """Log and ignore the shutdown request."""
        self.log_entry("overlay_protocol.py_shutdown")
