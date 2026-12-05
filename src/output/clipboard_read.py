"""Clipboard read strategies for cross-desktop text retrieval.

This module re-exports from the modular ``read_strategies`` package
for backward compatibility with existing imports.

See :mod:`src.output.read_strategies` for the full implementation.
"""

from .read_strategies import (  # noqa: F401
    ClipboardReadStrategy,
    ClipboardReadStrategyBuilder,
)

__all__ = [
    "ClipboardReadStrategy",
    "ClipboardReadStrategyBuilder",
]
