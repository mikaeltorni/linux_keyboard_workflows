"""Public termux writer factory."""
from .builder import ClipboardWriteStrategyBuilder

build_strategies = ClipboardWriteStrategyBuilder._build_termux_strategies
