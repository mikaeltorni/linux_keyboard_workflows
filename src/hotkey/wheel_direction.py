"""Normalize vertical mouse-wheel steps from evdev REL events."""

from typing import Literal

from evdev import InputEvent, ecodes

WheelDirection = Literal["up", "down"]


def parse_wheel_direction(event: InputEvent) -> WheelDirection | None:
    """Return scroll direction from a ``REL_WHEEL`` event.

    Wheel direction follows list-navigation intent: a step toward the bottom of
    the browse menu maps to ``"down"`` and a step toward the top maps to
    ``"up"``. The sign of ``REL_WHEEL`` is inverted from the raw evdev delta so
    physical scroll-down moves the highlight down (matching ↓) and scroll-up
    moves it up (matching ↑). Zero deltas and non-wheel relative events return
    ``None`` so callers can forward them unchanged.

    Args:
        event: An evdev input event, typically from a grabbed pointer device.

    Returns:
        ``"down"`` or ``"up"`` for a wheel step, otherwise ``None``.
    """
    if event.type != ecodes.EV_REL or event.code != ecodes.REL_WHEEL:
        return None
    if event.value > 0:
        return "up"
    if event.value < 0:
        return "down"
    return None