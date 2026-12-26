"""Public wayland writer factory."""
from .builder import ClipboardWriteStrategyBuilder

build_strategies = ClipboardWriteStrategyBuilder._build_wayland_strategies
