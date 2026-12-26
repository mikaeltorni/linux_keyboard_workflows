"""Public macos writer factory."""
from .builder import ClipboardWriteStrategyBuilder

build_strategies = ClipboardWriteStrategyBuilder._build_macos_strategies
