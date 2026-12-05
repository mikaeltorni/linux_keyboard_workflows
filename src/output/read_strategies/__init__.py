"""Clipboard read strategies for cross-desktop text retrieval.

This package contains platform-specific clipboard read strategy builders.
The main entry point is ``ClipboardReadStrategyBuilder`` which assembles
all available strategies in priority order.

Sub-packages:
    - env: Environment variable-based clipboard reading.
    - wayland: Wayland utilities (wl-paste).
    - terminal: Terminal emulator clipboards (kitty).
    - macos: macOS utilities (pbpaste).
    - powershell: PowerShell/Windows clipboard.
    - termux: Termux Android clipboard.
    - x11: X11 utilities (xclip, xsel).
    - toolkit: Gtk/Tk fallback readers.
"""

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class ClipboardReadStrategy:
    """Represents a named clipboard read attempt.

    Attributes:
        name: Human-readable identifier for this strategy (e.g., 'wl-paste', 'xclip').
        reader: Callable that returns the clipboard text or None on failure.
    """

    name: str
    reader: Callable[[], str | None]


from .builder import ClipboardReadStrategyBuilder  # noqa: E402, F811

__all__ = [
    "ClipboardReadStrategy",
    "ClipboardReadStrategyBuilder",
]
