"""CSS colour formatting shared by the corner toasts."""

from __future__ import annotations

from .. import native


def css_rgba(rgb: tuple[int, int, int], alpha: float = 0.94) -> str:
    """Return a CSS rgba string for an overlay background.

    Parameters: rgb - red, green and blue channels; alpha - opacity.
    Returns: the ``rgba(...)`` text.
    """
    # No trace: writing one here yields the thread before the toast is shown,
    # which lets NotesCopyNotifier.wait_for_dismiss return too early. Python
    # owns str() conversion so integer range and float representation stay exact.
    return native.call(
        "overlay_css_rgba",
        quiet=True,
        red=str(rgb[0]),
        green=str(rgb[1]),
        blue=str(rgb[2]),
        alpha=str(alpha),
    )
