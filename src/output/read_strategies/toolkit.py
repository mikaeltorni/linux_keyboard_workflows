"""Public toolkit reader factory."""
from .builder import ClipboardReadStrategyBuilder

build_strategies = ClipboardReadStrategyBuilder._build_toolkit_strategies
