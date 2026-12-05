"""Pure geometry helpers for overlay window placement.

These functions contain no GTK or protocol logic so placement math can be
unit-tested without a display server.
"""

from __future__ import annotations

from typing import Optional

from .notes_display import clamp_overlay_x

# Monitor rectangle in screen coordinates: (x, y, width, height).
MonitorBounds = tuple[int, int, int, int]

# Opacity applied while the pointer hovers the toast, so notifications such as
# the top-center deadline alert fade out of the way instead of covering the
# content underneath. The window is click-through, so hovering costs nothing.
HOVER_DIM_OPACITY = 0.15


def pointer_within_rect(
    pointer_x: int,
    pointer_y: int,
    *,
    x: int,
    y: int,
    width: int,
    height: int,
) -> bool:
    """Return whether a pointer position falls inside a window rectangle.

    Args:
        pointer_x: Pointer x in screen coordinates.
        pointer_y: Pointer y in screen coordinates.
        x: Window top-left x in screen coordinates.
        y: Window top-left y in screen coordinates.
        width: Window width in pixels; non-positive rects contain nothing.
        height: Window height in pixels; non-positive rects contain nothing.
    """
    if width <= 0 or height <= 0:
        return False
    return x <= pointer_x < x + width and y <= pointer_y < y + height


def hover_opacity(
    pointer_x: int,
    pointer_y: int,
    *,
    x: int,
    y: int,
    width: int,
    height: int,
    dim_opacity: float = HOVER_DIM_OPACITY,
) -> float:
    """Return the opacity the overlay should use for a pointer position.

    Args:
        pointer_x: Pointer x in screen coordinates.
        pointer_y: Pointer y in screen coordinates.
        x: Window top-left x in screen coordinates.
        y: Window top-left y in screen coordinates.
        width: Window width in pixels.
        height: Window height in pixels.
        dim_opacity: Opacity while hovered; full opacity (1.0) otherwise.
    """
    inside = pointer_within_rect(
        pointer_x, pointer_y, x=x, y=y, width=width, height=height
    )
    return dim_opacity if inside else 1.0


def centered_top_left(
    *,
    center_x: int,
    center_y: int,
    window_width: int,
    window_height: int,
    bounds: Optional[MonitorBounds] = None,
) -> tuple[int, int]:
    """Map a monitor-centre anchor to the window's clamped top-left corner."""
    width = max(int(window_width), 1)
    height = max(int(window_height), 1)
    x = int(center_x) - width // 2
    y = int(center_y) - height // 2
    if bounds is None:
        return (x, y)
    min_x = int(bounds[0])
    monitor_width = max(int(bounds[2]), 1)
    x = clamp_overlay_x(
        center_x=center_x,
        window_width=width,
        monitor_min_x=min_x,
        monitor_width=monitor_width,
    )
    min_y = int(bounds[1])
    max_y = min_y + max(int(bounds[3]), height) - height
    y = max(min_y, min(y, max_y))
    return (x, y)


def corner_top_left(
    *,
    position: str,
    window_width: int,
    window_height: int,
    bounds: MonitorBounds,
    margin: int,
) -> tuple[int, int]:
    """Place the window at a primary-monitor corner or edge."""
    x0, y0, monitor_width, monitor_height = (int(value) for value in bounds)
    max_width = max(monitor_width - 2 * margin, 1)
    width = min(max(int(window_width), 1), max_width)
    height = max(int(window_height), 1)
    if position.endswith("center"):
        x = x0 + max((monitor_width - width) // 2, margin)
    elif position.endswith("left"):
        x = x0 + margin
    else:
        x = x0 + monitor_width - width - margin
    if position in ("left", "right"):
        y = y0 + max((monitor_height - height) // 2, 0)
    else:
        y = (
            y0 + margin
            if position.startswith("top")
            else y0 + monitor_height - height - margin
        )
    return (max(x0, x), max(y0, y))