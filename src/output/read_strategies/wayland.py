"""Public wayland reader factory."""
from .builder import ClipboardReadStrategyBuilder

build_strategies = ClipboardReadStrategyBuilder._build_wayland_strategies
