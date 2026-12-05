"""Hotkey-related components for phrase automation.

This package contains modules for handling hotkey interception, binding configuration,
sequence tracking, and action execution.

Modules:
    - handler: HotkeyHandler — reacts to detected hotkey presses.
    - action_executor: HotkeyActionExecutor — executes actions from bindings.
    - command_mode: CommandModeController — collects free-form overlay commands.
    - modifier_tracker: ModifierTracker — tracks held and forwarded modifier keys.
    - sequence_tracker: HotkeySequenceTracker — tracks prefix-triggered sequences.
    - event_router: EventRouter — routes events through the capture pipeline.
    - config_loader: HotkeyConfig, HotkeyConfigLoader — loads configuration from disk.
    - settings: HotkeySettings — stores key code and binding configuration.
"""

from .action_executor import HotkeyActionExecutor
from .command_mode import CommandModeController
from .config_loader import HotkeyConfig, HotkeyConfigLoader
from .event_router import EventRouter, RouteContext
from .handler import HotkeyHandler
from .modifier_tracker import ModifierTracker
from .sequence_tracker import HotkeySequenceTracker, SequenceDecision
from .settings import HotkeySettings

__all__ = [
    "HotkeyActionExecutor",
    "CommandModeController",
    "HotkeyConfig",
    "HotkeyConfigLoader",
    "EventRouter",
    "RouteContext",
    "HotkeyHandler",
    "ModifierTracker",
    "HotkeySequenceTracker",
    "SequenceDecision",
    "HotkeySettings",
]
