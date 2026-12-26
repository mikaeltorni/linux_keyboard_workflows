"""Normalize vertical mouse-wheel steps from evdev REL events."""

from typing import Literal

from evdev import InputEvent

from .. import native

WheelDirection = Literal["up", "down"]


def parse_wheel_direction(event: InputEvent) -> WheelDirection | None:
    """Return scroll direction from a ``REL_WHEEL`` event.

    Positive deltas move up and negative deltas move down. Zero deltas and
    non-wheel relative events return ``None`` so callers forward them unchanged.
    Parameters: event - evdev input event, typically from a grabbed pointer device.
    Returns: ``"down"`` or ``"up"`` for a wheel step, otherwise ``None``.
    """
    # No trace: classification runs on the grabbed input thread.
    return native.call(
        "wheel_direction",
        quiet=True,
        event_type=event.type,
        code=event.code,
        value=event.value,
    )
