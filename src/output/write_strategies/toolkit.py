"""Public toolkit writer factory."""
from .builder import ClipboardWriteStrategyBuilder

build_strategies = ClipboardWriteStrategyBuilder._build_toolkit_strategies
