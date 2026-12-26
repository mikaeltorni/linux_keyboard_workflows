"""Public terminal reader factory."""
from .builder import ClipboardReadStrategyBuilder

build_strategies = ClipboardReadStrategyBuilder._build_terminal_strategies
