"""Public termux reader factory."""
from .builder import ClipboardReadStrategyBuilder

build_strategies = ClipboardReadStrategyBuilder._build_termux_strategies
