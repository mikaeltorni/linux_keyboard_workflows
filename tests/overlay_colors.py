"""Colors and marks that the native overlay markup writes, for tests to compare."""

from __future__ import annotations

COMMIT_CELL_MARKER = "\ue02c"
COMMIT_GRID_LABEL_HEX = "0a1626"
DEADLINE_BG_ALPHA = "32768"
SELECTED_DEADLINE_LIGHTEN = 0.28
SELECTED_ROW_BACKGROUND_COLOR = "#5e81ac"
SELECTED_ROW_BACKGROUND_ALPHA = "16384"


def lighten_hex_color(color: str, amount: float) -> str:
    """Move a color toward white.

    Parameters: color - six hex digits; amount - part of the way, from 0 to 1.
    Returns: The new color as six hex digits.
    """
    print(f"color={color} amount={amount}")
    channels = (int(color[at:at + 2], 16) for at in (0, 2, 4))
    result = "".join(f"{round(channel + (255 - channel) * amount):02x}" for channel in channels)
    print(result)
    return result
