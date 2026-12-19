"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_config.py (SRP split): compat.

The facade notes_mode_agent_config.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import threading
from ..notes.notes_store import (
    AgentPreset,
    NoteEntry,
    _AGENT_EFFORT_LEVELS as _REASONING_EFFORT_LEVELS,
    _UNSET,
)
from ..notes.workflow_notifier import _css_color
from .model_catalog import (
    MODEL_CATALOGS,
    ModelOption,
    discover_models,
    effort_rows_for,
    merge_discovered_options,
    model_option_for,
)
from .notes_mode_constants import (
    MODEL_CYCLE_TOAST_RGB,
    RouteDecision,
    _AGENT_CLIS,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_agent_config (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_agent_config module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_agent_config')


def _compat_model_rows(cli: str) -> tuple[tuple[str, str], ...]:
    """Return the legacy ``(label, launch value)`` rows used by the menus."""
    return tuple(
        (option.label, option.launch_value or option.model_id)
        for option in _facade().MODEL_CATALOGS.get(cli, ())
    )

