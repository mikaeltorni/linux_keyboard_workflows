"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_config.py (SRP split): constants.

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

from .notes_mode_agent_config_compat import _compat_model_rows


# Launchers whose reasoning-effort flag maps onto the shared canonical ladder.
# Grok and LM Studio do not expose an effort argument in their wrappers; every
# other catalog can advertise the levels supported by its selected model.
_AGENT_EFFORT_CLIS = frozenset({"ca", "cca", "cla", "na", "oa", "oca"})

# Kept as a compatibility-shaped mapping because presets and tests from older
# revisions inspect it. The authoritative model definitions live in
# ``model_catalog.MODEL_CATALOGS`` and this map is generated from them.
_AGENT_MODELS = {cli: _compat_model_rows(cli) for cli in MODEL_CATALOGS}

# Reasoning-effort ladders. Effort levels are model-specific: GPT-5.5/5.4 show
# low/medium/high/xhigh, GPT-6.1 Sol supports max, and GPT-6 Astra also supports
# max and ultra. The authoritative per-model rows live in
# ``model_catalog.MODEL_CATALOGS``.
#
# Each launcher that exposes effort also has a fallback ladder (keyed by CLI)
# for when no model is selected yet or the selected model has no explicit
# ladder: Codex-family launchers (ca/na) use the shared 4-level ladder, and
# Claude Code adds max. Grok has no effort control and is excluded.
# Alt+K / Alt+L model fast-cycle list. Derived in provider menu order from
# _AGENT_MODELS, retaining provider identity even when two harnesses expose the
# same model ID. A leading "no model" slot lets the cycle clear the stored
# model and provider back to None. Effort is preserved across the change via
# :meth:`_closest_effort_for_model`.
_MODEL_CYCLE: tuple[tuple[str | None, str | None], ...] = ((None, None),)

for _mc_label, _mc_cli in _AGENT_CLIS:
    for _mc_model_id, _ in _AGENT_MODELS.get(_mc_cli, ()):
        _MODEL_CYCLE = (*_MODEL_CYCLE, (_mc_model_id, _mc_cli))

_AGENT_EFFORTS = (
    ("low", "-l"),
    ("medium", "-m"),
    ("high", "-h"),
    ("xhigh", "-xh"),
)

_AGENT_EFFORTS_GPT6_ASTRA = (
    *_AGENT_EFFORTS,
    ("max", "-max"),
    ("ultra", "-ultra"),
)

# Per-model reasoning-effort ladders mirroring models_cache.json. Every Codex
# catalog model is listed so the effort menu always matches the selected model.
_AGENT_MODEL_EFFORTS = {
    option.model_id: option.efforts
    for options in MODEL_CATALOGS.values()
    for option in options
    if option.efforts
}

# Fallback ladders keyed by CLI: used when a launcher has no model selected yet
# (or the model is fixed to one without an explicit ladder). Codex-family
# launchers show the shared 4-level ladder; Claude Code adds max.
_AGENT_EFFORTS_BY_CLI = {
    "ca": _AGENT_EFFORTS,
    "na": _AGENT_EFFORTS,
    "cca": (*_AGENT_EFFORTS, ("max", "-max")),
    "cla": _AGENT_EFFORTS,
    "oa": _AGENT_EFFORTS,
    "oca": (("high", "-h"), ("xhigh", "-xh"), ("max", "-max")),
}

# Harness defaults still expose model/effort metadata in note rows and presets.
# Resolve them at display and launch time so legacy harness-only data remains
# untouched while reflecting the current default selection.
_AGENT_FIXED_DEFAULTS = {
    "ga": ("grok-4.7", None),
    "oa": ("stealth/ox-alpha", "high"),
}

