"""Public powershell writer factory."""
from .builder import ClipboardWriteStrategyBuilder

build_strategies = ClipboardWriteStrategyBuilder._build_powershell_strategies
