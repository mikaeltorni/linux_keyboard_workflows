"""Clipboard write strategies for cross-desktop text placement.

This package contains platform-specific clipboard write strategy builders.
The main entry point is ``ClipboardWriteStrategyBuilder`` which assembles
all available strategies in priority order.

Sub-packages:
    - wayland: Wayland utilities (wl-copy).
    - terminal: Terminal emulator clipboards (kitty).
    - macos: macOS utilities (pbcopy).
    - powershell: PowerShell/Windows clipboard.
    - termux: Termux Android clipboard.
    - x11: X11 utilities (xclip, xsel).
    - toolkit: Gtk/Tk fallback writers.
"""

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class ClipboardWriteStrategy:
    """Represents a named clipboard write attempt.

    Attributes:
        name: Human-readable identifier for this strategy (e.g., 'wl-copy', 'xclip').
        writer: Callable that writes text to the clipboard and returns True on success.
    """

    name: str
    writer: Callable[[], bool]


from .builder import ClipboardWriteStrategyBuilder  # noqa: E402, F811

__all__ = [
    "ClipboardWriteStrategy",
    "ClipboardWriteStrategyBuilder",
]
