"""Public powershell reader factory."""
from .builder import ClipboardReadStrategyBuilder

build_strategies = ClipboardReadStrategyBuilder._build_powershell_strategies
