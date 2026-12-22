"""Where the compact close box belongs, independent of the review monitor."""
from __future__ import annotations

from typing import NamedTuple


class CloseBoxAnchor(NamedTuple):
    """Screen point the close was started from.

    Fields: x - screen X; y - screen Y; above_taskbar - rest the box on the
    taskbar of the monitor holding the point instead of centring on it.
    """

    x: int
    y: int
    above_taskbar: bool = False


def arm_anchor(overlay, anchor) -> None:
    """Send an anchor to overlays that support absolute placement.

    Parameters: overlay - overlay controller; anchor - close-box anchor, plain centre or None.
    Returns: None.
    """
    print(f"overlay={object.__repr__(overlay)} anchor={anchor}")
    if anchor is not None:
        on_taskbar = isinstance(anchor, CloseBoxAnchor) and anchor.above_taskbar
        place = getattr(overlay, "set_above_taskbar_at" if on_taskbar else "set_center_at", None)
        if place is not None:
            place(anchor[0], anchor[1])
    print(None)
