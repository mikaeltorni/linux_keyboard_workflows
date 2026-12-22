"""CSS colour formatting shared by the corner toasts."""

from __future__ import annotations


def css_rgba(rgb: tuple[int, int, int], alpha: float = 0.94) -> str:
    """Return a CSS rgba string for an overlay background.

    Parameters: rgb - red, green and blue channels; alpha - opacity.
    Returns: the ``rgba(...)`` text.
    """
    # No trace: writing one here yields the thread before the toast is shown,
    # which lets NotesCopyNotifier.wait_for_dismiss return too early.
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {alpha})"
