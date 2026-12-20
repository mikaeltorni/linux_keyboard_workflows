"""Agent harness catalog and model/reasoning-effort selection for the overlay.

Split out of ``notes_mode.py`` so the controller no longer carries the agent
launcher catalog plus every menu that edits it. This module owns two things:

* **Catalog constants** - the compatibility-shaped ``_AGENT_MODELS`` mapping
  derived from :data:`model_catalog.MODEL_CATALOGS`, the Alt+K/Alt+L
  ``_MODEL_CYCLE`` list, the per-model and per-CLI reasoning-effort ladders,
  and the fixed harness defaults. ``notes_mode`` re-exports these names for
  existing call sites and tests.
* :class:`NotesAgentConfigMixin` - the controller methods that read and mutate
  the selection: model cycling, reasoning-effort nudging, the model-catalog
  refresh/save jobs, agent metadata resolution, and the compose-side preset
  application.

Every method here is called through ``self`` on ``NotesModeController`` and
relies on controller state (``self._notes``, ``self._store``, ``self._overlay``);
the mixin is not usable standalone.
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

from .notes_mode_agent_config_advance import _impl_NotesAgentConfigMixin__advance_agent_stage, _impl_NotesAgentConfigMixin__agent_effort_flag_for, _impl_NotesAgentConfigMixin__agent_effort_rows, _impl_NotesAgentConfigMixin__agent_model_flag_for, _impl_NotesAgentConfigMixin__agent_model_options, _impl_NotesAgentConfigMixin__agent_options, _impl_NotesAgentConfigMixin__apply_agent_preset_by_slot, _impl_NotesAgentConfigMixin__apply_compose_agent_preset, _impl_NotesAgentConfigMixin__apply_compose_agent_preset_by_slot, _impl_NotesAgentConfigMixin__begin_agent_preset_editor, _impl_NotesAgentConfigMixin__catalog_effort_rows, _impl_NotesAgentConfigMixin__catalog_options_for, _impl_NotesAgentConfigMixin__clear_agent_config_state, _impl_NotesAgentConfigMixin__clear_compose_model, _impl_NotesAgentConfigMixin__clear_selected_model, _impl_NotesAgentConfigMixin__closest_effort_for_model
from .notes_mode_agent_config_compat import _compat_model_rows
from .notes_mode_agent_config_constants import _, _AGENT_EFFORTS, _AGENT_EFFORTS_BY_CLI, _AGENT_EFFORTS_GPT6_ASTRA, _AGENT_EFFORT_CLIS, _AGENT_FIXED_DEFAULTS, _AGENT_MODELS, _AGENT_MODEL_EFFORTS, _MODEL_CYCLE, _mc_cli, _mc_label, _mc_model_id
from .notes_mode_agent_config_cycle import _impl_NotesAgentConfigMixin__cycle_compose_model, _impl_NotesAgentConfigMixin__cycle_selected_model, _impl_NotesAgentConfigMixin__drain_model_catalog_refresh, _impl_NotesAgentConfigMixin__enabled_catalog_options, _impl_NotesAgentConfigMixin__entry_has_full_agent_config, _impl_NotesAgentConfigMixin__finish_agent_stage, _impl_NotesAgentConfigMixin__launch_harness_for_model, _impl_NotesAgentConfigMixin__live_agent_model_for_entry, _impl_NotesAgentConfigMixin__model_catalog_harness_rows, _impl_NotesAgentConfigMixin__model_catalog_model_rows, _impl_NotesAgentConfigMixin__model_cycle, _impl_NotesAgentConfigMixin__model_option_for_selection, _impl_NotesAgentConfigMixin__model_provider_groups, _impl_NotesAgentConfigMixin__note_has_full_agent_config, _impl_NotesAgentConfigMixin__note_matches_agent_preset, _impl_NotesAgentConfigMixin__nudge_compose_reasoning_effort, _impl_NotesAgentConfigMixin__nudge_selected_reasoning_effort
from .notes_mode_agent_config_persist import _impl_NotesAgentConfigMixin__persist_agent_project_pick, _impl_NotesAgentConfigMixin__persist_model_selection, _impl_NotesAgentConfigMixin__queue_model_catalog_save, _impl_NotesAgentConfigMixin__resolved_agent_metadata, _impl_NotesAgentConfigMixin__retreat_agent_stage, _impl_NotesAgentConfigMixin__save_agent_preset, _impl_NotesAgentConfigMixin__save_note_agent_config, _impl_NotesAgentConfigMixin__show_agent_config_saved, _impl_NotesAgentConfigMixin__show_model_cycle_toast, _impl_NotesAgentConfigMixin__skip_compose_provider, _impl_NotesAgentConfigMixin__skip_selected_provider
from .notes_mode_agent_config_start import _impl_NotesAgentConfigMixin__start_model_catalog_refresh



class NotesAgentConfigMixin:
    """Model, reasoning-effort, and agent-preset behavior for the notes overlay."""
    def _nudge_selected_reasoning_effort(self, direction: str):
        return _impl_NotesAgentConfigMixin__nudge_selected_reasoning_effort(self, direction)
    def _closest_effort_for_model(self, model_id: str | None, cli: str | None, effort: str | None):
        return _impl_NotesAgentConfigMixin__closest_effort_for_model(self, model_id, cli, effort)
    def _persist_model_selection(self, index: int, target: NoteEntry, model_id: str | None, cli: str | None, direction: str, *, action: str, apply_to_marked: bool=True):
        return _impl_NotesAgentConfigMixin__persist_model_selection(self, index, target, model_id, cli, direction, action=action, apply_to_marked=apply_to_marked)
    def _cycle_selected_model(self, direction: str):
        return _impl_NotesAgentConfigMixin__cycle_selected_model(self, direction)
    def _clear_selected_model(self):
        return _impl_NotesAgentConfigMixin__clear_selected_model(self)
    def _model_provider_groups(self):
        return _impl_NotesAgentConfigMixin__model_provider_groups(self)
    def _model_cycle(self):
        return _impl_NotesAgentConfigMixin__model_cycle(self)
    def _show_model_cycle_toast(self, note_id: str, model_id: str | None, effort: str | None, direction: str):
        return _impl_NotesAgentConfigMixin__show_model_cycle_toast(self, note_id, model_id, effort, direction)
    def _agent_model_options(self, cli: str):
        return _impl_NotesAgentConfigMixin__agent_model_options(self, cli)
    def _model_option_for_selection(self, cli: str, selection: str | None):
        return _impl_NotesAgentConfigMixin__model_option_for_selection(self, cli, selection)
    def _catalog_effort_rows(self, cli: str | None, model_selection: str | None):
        return _impl_NotesAgentConfigMixin__catalog_effort_rows(self, cli, model_selection)
    def _model_catalog_harness_rows(self):
        return _impl_NotesAgentConfigMixin__model_catalog_harness_rows(self)
    def _model_catalog_model_rows(self):
        return _impl_NotesAgentConfigMixin__model_catalog_model_rows(self)
    def _queue_model_catalog_save(self):
        return _impl_NotesAgentConfigMixin__queue_model_catalog_save(self)
    def _start_model_catalog_refresh(self):
        return _impl_NotesAgentConfigMixin__start_model_catalog_refresh(self)
    def _drain_model_catalog_refresh(self):
        return _impl_NotesAgentConfigMixin__drain_model_catalog_refresh(self)
    @staticmethod
    def _launch_harness_for_model(cli: str, model_id: str | None):
        return _impl_NotesAgentConfigMixin__launch_harness_for_model(cli, model_id)
    def _agent_model_flag_for(self, cli: str, model_id: str | None):
        return _impl_NotesAgentConfigMixin__agent_model_flag_for(self, cli, model_id)
    def _agent_effort_flag_for(self, cli: str, effort: str | None, model: str | None=None):
        return _impl_NotesAgentConfigMixin__agent_effort_flag_for(self, cli, effort, model)
    def _agent_effort_rows(self):
        return _impl_NotesAgentConfigMixin__agent_effort_rows(self)
    @staticmethod
    def _resolved_agent_metadata(cli: str, model_id: str | None, effort: str | None):
        return _impl_NotesAgentConfigMixin__resolved_agent_metadata(cli, model_id, effort)
    def _apply_compose_agent_preset(self, preset: AgentPreset):
        return _impl_NotesAgentConfigMixin__apply_compose_agent_preset(self, preset)
    def _apply_compose_agent_preset_by_slot(self, slot: int):
        return _impl_NotesAgentConfigMixin__apply_compose_agent_preset_by_slot(self, slot)
    def _cycle_compose_model(self, direction: str):
        return _impl_NotesAgentConfigMixin__cycle_compose_model(self, direction)
    def _clear_compose_model(self):
        return _impl_NotesAgentConfigMixin__clear_compose_model(self)
    def _nudge_compose_reasoning_effort(self, direction: str):
        return _impl_NotesAgentConfigMixin__nudge_compose_reasoning_effort(self, direction)
    @staticmethod
    def _note_matches_agent_preset(entry: NoteEntry, preset: AgentPreset):
        return _impl_NotesAgentConfigMixin__note_matches_agent_preset(entry, preset)
    def _apply_agent_preset_by_slot(self, slot: int):
        return _impl_NotesAgentConfigMixin__apply_agent_preset_by_slot(self, slot)
    def _live_agent_model_for_entry(self, entry: NoteEntry | None):
        return _impl_NotesAgentConfigMixin__live_agent_model_for_entry(self, entry)
    def _skip_selected_provider(self, direction: str):
        return _impl_NotesAgentConfigMixin__skip_selected_provider(self, direction)
    def _note_has_full_agent_config(self, index: int):
        return _impl_NotesAgentConfigMixin__note_has_full_agent_config(self, index)
    def _entry_has_full_agent_config(self, entry: NoteEntry | None):
        return _impl_NotesAgentConfigMixin__entry_has_full_agent_config(self, entry)
    def _catalog_options_for(self, cli: str):
        return _impl_NotesAgentConfigMixin__catalog_options_for(self, cli)
    def _enabled_catalog_options(self, cli: str):
        return _impl_NotesAgentConfigMixin__enabled_catalog_options(self, cli)
    def _skip_compose_provider(self, direction: str):
        return _impl_NotesAgentConfigMixin__skip_compose_provider(self, direction)
    def _begin_agent_preset_editor(self, preset: AgentPreset | None):
        return _impl_NotesAgentConfigMixin__begin_agent_preset_editor(self, preset)
    def _save_agent_preset(self):
        return _impl_NotesAgentConfigMixin__save_agent_preset(self)
    def _save_note_agent_config(self):
        return _impl_NotesAgentConfigMixin__save_note_agent_config(self)
    def _clear_agent_config_state(self):
        return _impl_NotesAgentConfigMixin__clear_agent_config_state(self)
    def _show_agent_config_saved(self, cli: str, model_id: str | None, effort: str | None):
        return _impl_NotesAgentConfigMixin__show_agent_config_saved(self, cli, model_id, effort)
    def _persist_agent_project_pick(self, project_id: str):
        return _impl_NotesAgentConfigMixin__persist_agent_project_pick(self, project_id)
    def _agent_options(self):
        return _impl_NotesAgentConfigMixin__agent_options(self)
    def _advance_agent_stage(self, options: tuple[tuple[str, str], ...]):
        return _impl_NotesAgentConfigMixin__advance_agent_stage(self, options)
    def _finish_agent_stage(self):
        return _impl_NotesAgentConfigMixin__finish_agent_stage(self)
    def _retreat_agent_stage(self):
        return _impl_NotesAgentConfigMixin__retreat_agent_stage(self)
