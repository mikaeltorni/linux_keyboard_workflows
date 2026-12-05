"""Clipboard output strategies for phrase automation.

This package contains modules for clipboard read/write operations across
multiple platforms (Wayland, X11, macOS, Terminal, etc.).

Packages:
    - read_strategies: Platform-specific clipboard read strategy builders.
    - write_strategies: Platform-specific clipboard write strategy builders.

Modules:
    - clipboard_manager: Orchestrates read/write strategies.
    - clipboard_commands: Command executor for clipboard operations.

Backward compatibility:
    The ``clipboard_read`` and ``clipboard_write`` modules re-export from
    the new subpackages for existing import paths.
"""

from .clipboard_manager import ClipboardManager  # noqa: F401
from .clipboard_commands import ClipboardCommandExecutor  # noqa: F401

__all__ = [
    "ClipboardManager",
    "ClipboardCommandExecutor",
]
