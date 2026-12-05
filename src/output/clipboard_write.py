"""Clipboard write strategies for cross-desktop text placement.

This module re-exports from the modular ``write_strategies`` package
for backward compatibility with existing imports.

See :mod:`src.output.write_strategies` for the full implementation.
"""

from .write_strategies import (  # noqa: F401
    ClipboardWriteStrategy,
    ClipboardWriteStrategyBuilder,
)

__all__ = [
    "ClipboardWriteStrategy",
    "ClipboardWriteStrategyBuilder",
]
