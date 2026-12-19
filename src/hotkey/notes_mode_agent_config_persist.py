"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_config.py (SRP split): persist.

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


def _impl_NotesAgentConfigMixin__persist_model_selection(self, index: int, target: NoteEntry, model_id: str | None, cli: str | None, direction: str, *, action: str, apply_to_marked: bool=True):
    """Write a model/provider change and refresh the selected browse row.

    Both model-by-model cycling and provider skipping use this shared
    mutation path so effort snapping, metadata preservation, diagnostics,
    and the confirmation toast cannot drift apart.

    Args:
        index: Unified active-list index of the selected note.
        target: Selected note before the change.
        model_id: Canonical destination model, or ``None`` to clear it.
        cli: Destination launcher/provider, or ``None`` when clearing.
        direction: ``"back"`` or ``"forward"`` for logs and toast arrows.
        action: Diagnostic action suffix (``cycle_model`` or
            ``skip_provider``).
        apply_to_marked: False for a CX assignment scoped to one selected task.
    """
    if cli is None:
        model_id = None
    elif self._model_option_for_selection(cli, model_id) is None:
        destination_models = self._enabled_catalog_options(cli)
        if destination_models:
            replacement = destination_models[
                0 if direction == "forward" else -1
            ]
            self.log_entry(
                "notes_mode.py__model_pair_normalized",
                note_id=target.id,
                requested_harness=cli,
                requested_model=model_id,
                selected_model=replacement.model_id,
            )
            model_id = replacement.model_id
        else:
            self.log_entry(
                "notes_mode.py__model_pair_cleared",
                note_id=target.id,
                requested_harness=cli,
                requested_model=model_id,
                reason="provider_has_no_enabled_models",
            )
            cli = None
            model_id = None
    effort = self._closest_effort_for_model(
        model_id, cli, target.agent_effort
    )
    source = self._active_store_for_cursor()
    source.update_text_and_metadata_at(
        self._store_index(index),
        target.text,
        deadline=target.deadline,
        event_date=target.event_date,
        notify_before=target.notify_before,
        notify=target.notify,
        priority=target.priority,
        project=target.project,
        daily=target.daily,
        tags=list(target.tags),
        agent_harness=cli,
        agent_model=model_id,
        agent_effort=effort,
    )
    self.log_entry(
        f"notes_mode.py__{action}",
        note_id=target.id,
        direction=direction,
        from_harness=target.agent_harness,
        to_harness=cli,
        from_model=target.agent_model,
        to_model=model_id,
        marked=len(self._marked_ids),
        to_effort=effort,
    )
    if apply_to_marked:
        self._apply_to_marked(
            "agent", (cli, model_id, effort), skip_id=target.id
        )
    self._reload_active_selection(target.id)
    self.overlay.update(self._render_view())
    self._show_model_cycle_toast(target.id, model_id, effort, direction)
    return False, None, None


def _impl_NotesAgentConfigMixin__show_model_cycle_toast(self, note_id: str, model_id: str | None, effort: str | None, direction: str):
    """Show a corner toast confirming the selected note's new model.

    Args:
        note_id: Stable id of the note whose model changed (logged only).
        model_id: The resulting canonical model id (``None`` for cleared).
        effort: The resulting reasoning effort after the closest-rung snap.
        direction: ``"forward"``/``"back"`` for the cycle arrow, or
            ``"clear"`` for the dedicated Alt+Backspace clear toast.
    """
    notifier = self.workflow_notifier
    if notifier is None or not hasattr(notifier, "present_corner_toast"):
        return
    if direction == "clear":
        arrow = "✕"
    else:
        arrow = "▶" if direction == "forward" else "◀"
    model_label = (model_id or "no model").upper()
    effort_label = f"\n⚡{effort.upper()}" if effort else ""
    body = f"{arrow} model\n{model_label}{effort_label}"
    try:
        notifier.present_corner_toast(
            body, corner="top-center", color=_facade()._css_color(_facade().MODEL_CYCLE_TOAST_RGB)
        )
    except Exception as error:  # pragma: no cover - defensive
        self.logger.warn(
            "notes_mode.py__model_cycle_toast", note_id=note_id, error=str(error)
        )


def _impl_NotesAgentConfigMixin__queue_model_catalog_save(self):
    """Persist model visibility asynchronously so evdev never blocks."""
    def _save() -> None:
        try:
            self.model_catalog_preferences.save()
            self.log_entry("notes_mode.py__model_catalog_save_complete")
        except (OSError, TypeError, ValueError) as error:
            self.logger.error(
                "notes_mode.py:model_catalog_save_failed", error=str(error)
            )

    self.log_entry("notes_mode.py__model_catalog_save_queued")
    self._model_catalog_save_runner(_save)


def _impl_NotesAgentConfigMixin__resolved_agent_metadata(cli: str, model_id: str | None, effort: str | None):
    """Return explicit metadata plus defaults for a configured harness.

    Args:
        cli: Agent harness selected by a note or reusable preset.
        model_id: Explicit stored model identifier, if any.
        effort: Explicit stored reasoning level, if any.

    Returns:
        Explicit metadata, with any missing fixed values supplied without
        persisting a migration to the user's notes document.
    """
    default_model, default_effort = _facade()._AGENT_FIXED_DEFAULTS.get(
        cli, (None, None)
    )
    return model_id or default_model, effort or default_effort


def _impl_NotesAgentConfigMixin__skip_selected_provider(self, direction: str):
    """Jump to the adjacent enabled provider for the selected note.

    Alt+I selects the last model of the previous provider and Alt+O selects
    the first model of the next provider. Providers with no enabled models
    are omitted, so Ctrl+Shift+M choices are honored immediately. Like Alt+K/L,
    the jump also works on in-progress rows so a Ctrl+R retry can relaunch
    on a different provider.
    """
    if not self.notes:
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        return False, None, None
    groups = self._model_provider_groups()
    if not groups:
        return False, None, None
    current_group = next(
        (
            position
            for position, (cli, _models) in enumerate(groups)
            if cli == target.agent_harness
        ),
        None,
    )
    if current_group is None:
        destination = 0 if direction == "forward" else len(groups) - 1
    elif direction == "forward":
        destination = (current_group + 1) % len(groups)
    else:
        destination = (current_group - 1) % len(groups)
    _cli, models = groups[destination]
    model_id, new_cli = models[0 if direction == "forward" else -1]
    return self._persist_model_selection(
        index,
        target,
        model_id,
        new_cli,
        direction,
        action="skip_provider",
    )


def _impl_NotesAgentConfigMixin__skip_compose_provider(self, direction: str):
    """Skip the compose draft's agent model to the adjacent provider.

    Alt+I selects the last model of the previous provider and Alt+O the
    first model of the next provider, mirroring the browse-list shortcut
    (:meth:`_skip_selected_provider`). Providers with no enabled models
    are omitted, so Ctrl+Shift+M choices are honored immediately. An
    unconfigured draft lands on the first (Alt+O) or last (Alt+I)
    enabled provider group. The draft's reasoning effort is preserved
    via :meth:`_closest_effort_for_model`. Only draft state is mutated;
    persistence happens when the compose is saved.

    Args:
        direction: ``"back"`` (Alt+I) or ``"forward"`` (Alt+O).

    Returns:
        A swallow decision; the compose overlay re-renders immediately.
    """
    groups = self._model_provider_groups()
    if not groups:
        return False, None, None
    current_harness = self._compose_agent_harness
    current_group = next(
        (
            position
            for position, (cli, _models) in enumerate(groups)
            if cli == current_harness
        ),
        None,
    )
    if current_group is None:
        destination = 0 if direction == "forward" else len(groups) - 1
    elif direction == "forward":
        destination = (current_group + 1) % len(groups)
    else:
        destination = (current_group - 1) % len(groups)
    _cli, models = groups[destination]
    new_model_id, new_cli = models[0 if direction == "forward" else -1]
    effort = self._closest_effort_for_model(
        new_model_id, new_cli, self._compose_agent_effort
    )
    self.log_entry(
        "notes_mode.py__compose_skip_provider",
        direction=direction,
        from_harness=current_harness,
        to_harness=new_cli,
        from_model=self._compose_agent_model,
        to_model=new_model_id,
        to_effort=effort,
    )
    self._compose_agent_harness = new_cli
    self._compose_agent_model = new_model_id
    self._compose_agent_effort = effort
    self.overlay.update(self._render_compose())
    self._show_model_cycle_toast("compose", new_model_id, effort, direction)
    return False, None, None


def _impl_NotesAgentConfigMixin__save_agent_preset(self):
    """Save the selected preset and return to its menu.

    Parameters: self - notes controller.
    Returns: the route decision for the preset menu.
    """
    print(f"self={self}")
    cli = self._agent_cli or ""
    selected = self._model_option_for_selection(cli, self._agent_model_flag)
    model = selected.model_id if selected is not None else None
    effort = next(
        (label for label, flag in self._agent_effort_rows()
         if flag == self._agent_effort_flag),
        None,
    )
    if self._agent_preset_edit_id:
        self.store.update_agent_preset(self._agent_preset_edit_id, cli, model, effort)
    else:
        after_id = (self._agent_presets[self._agent_preset_cursor].id
                    if self._agent_presets else None)
        self.store.add_agent_preset(cli, model, effort, after_id=after_id)
    self.log_entry("notes_mode.py__save_agent_preset", harness=cli, model=model, effort=effort)
    self._agent_preset_mode = False
    self._agent_preset_edit_id = None
    result = self._enter_agent_presets()
    print(result)
    return result


def _impl_NotesAgentConfigMixin__save_note_agent_config(self):
    """Persist the selected agent config to the note and return to the list.

    Writes the resolved harness/model/effort (model/effort stored as their
    canonical identifiers, not launcher flags) back onto the note, replacing
    its other metadata unchanged, then re-renders the browse list and shows
    a corner toast confirming the saved configuration. The note stays in the
    list so the user can later Enter to send it straight to the agent.

    Returns:
        A route decision swallowing the key, back in the browse list.
    """
    store = self._agent_config_store
    index = self._agent_config_index
    note_id = self._agent_config_id
    if store is None or index is None or note_id is None:
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    # Read the live entry so we carry its full metadata (text, deadline,
    # priority, project, tags, ...) through the replace unchanged.
    entry = next((e for e in store.read_entries_sorted() if e.id == note_id), None)
    if entry is None:
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    cli = self._agent_cli or ""
    model_id = None
    if self._agent_model_flag:
        selected = self._model_option_for_selection(cli, self._agent_model_flag)
        # Store the canonical model id, never a launcher flag or a provider
        # alias. Legacy opus/fable values remain unchanged because the
        # catalog deliberately uses their existing metadata spellings.
        model_id = selected.model_id if selected is not None else self._agent_model_flag.lstrip("-")
    effort = None
    if self._agent_effort_flag:
        # The effort flag (-l/-m/-h/-xh/-max/-ultra) resolves to its
        # canonical level name for validation-safe storage. Match it
        # against the currently selected model's ladder, falling back to the
        # CLI ladder when no model is selected yet.
        effort = self._agent_effort_flag.lstrip("-")
        rows = self._agent_effort_rows()
        effort = next(
            (label for label, flag in rows
             if flag == self._agent_effort_flag),
            effort,
        )
    store.update_text_and_metadata_at(
        index,
        entry.text,
        deadline=entry.deadline,
        event_date=entry.event_date,
        notify_before=entry.notify_before,
        notify=entry.notify,
        priority=entry.priority,
        project=entry.project,
        daily=entry.daily,
        tags=list(entry.tags),
        agent_harness=cli or None,
        agent_model=model_id,
        agent_effort=effort,
        # The agent-config editor changes only harness/model/effort; leave
        # the note's existing night-mode flag untouched when saving.
        night_mode=_facade()._UNSET,
    )
    self.log_entry(
        "notes_mode.py__save_note_agent_config",
        note_id=note_id,
        harness=cli,
        model=model_id,
        effort=effort,
    )
    # The store mutated; reload so the row badge reflects the new config.
    self._reload_active_lists()
    # Drop the config-edit context now that it is persisted, otherwise the
    # next send flow's final stage would route back into config mode and
    # silently re-save (or no-op on a stale id) instead of launching.
    self._clear_agent_config_state()
    self.mode = "view"
    self.overlay.update(self._render_view())
    self._show_agent_config_saved(cli, model_id, effort)
    return False, None, None


def _impl_NotesAgentConfigMixin__show_agent_config_saved(self, cli: str, model_id: str | None, effort: str | None):
    """Show a corner toast confirming the saved agent configuration."""
    notifier = self.workflow_notifier
    if notifier is None or not hasattr(notifier, "present_corner_toast"):
        return
    parts = [f"{cli}"] if cli else []
    if model_id:
        parts.append(model_id)
    if effort:
        parts.append(effort)
    summary = " ".join(parts) if parts else "(cleared)"
    body = f"🤖 agent config saved\n{summary}"
    try:
        notifier.present_corner_toast(body, corner="top-center")
    except Exception as error:  # pragma: no cover - defensive
        self.logger.warn("notes_mode.py__agent_config_toast", error=str(error))


def _impl_NotesAgentConfigMixin__persist_agent_project_pick(self, project_id: str):
    """Tag the send-flow note with the picked project permanently.

    Args:
        project_id: Stable id of the project row confirmed in the picker.

    Returns:
        True when the note was found and updated in its backing store.
    """
    note_id = self._agent_note_id
    if not note_id:
        return False
    source = self._store_for_note_id(note_id)
    if source is None:
        return False
    store_index = self._store_index_of_id(note_id)
    if store_index is None:
        return False
    source.set_project_at(store_index, project_id)
    self.log_entry(
        "notes_mode.py__persist_agent_project_pick",
        note_id=note_id,
        project_id=project_id,
    )
    selected = self.cursor
    self._reload_active_lists()
    for index in range(len(self.notes)):
        entry = self._entry_at_unified_index(index)
        if entry is not None and entry.id == note_id:
            self.cursor = index
            break
    else:
        self.cursor = min(selected, max(len(self.notes) - 1, 0))
    self.revealed = max(self.revealed, min(len(self.notes), self.cursor + 1))
    return True


def _impl_NotesAgentConfigMixin__retreat_agent_stage(self):
    """Step back one menu stage, or leave the flow back to browsing."""
    if self._agent_stage == "effort" and self._agent_model_options(self._agent_cli or ""):
        self._agent_stage = "model"
    elif self._agent_stage in ("model", "effort"):
        self._agent_stage = "cli"
    elif self._agent_stage == "cli" and self._agent_preset_mode:
        self._agent_preset_mode = False
        self._agent_preset_edit_id = None
        return self._enter_agent_presets()
    elif self._agent_stage == "cli" and self._agent_projects:
        # The flow began with the project picker, so back out to it.
        self._agent_stage = "project"
    else:
        # Leaving the flow entirely: drop any per-note config-edit state so
        # a later send flow does not inherit this note's edit context. An
        # abandoned dispatch run is dropped with it, otherwise its "launch"
        # marker would hijack the next ordinary agent launch.
        if self._dispatch_prompt_stage is not None:
            self.log_entry(
                "notes_mode.py__abandon_dispatch_prompt",
                skills=list(self._dispatch_prompt_skills),
                projects=len(self._dispatch_prompt_projects),
            )
            self._clear_dispatch_prompt()
        self._clear_handoff_state()
        self._agent_config_store = None
        self._agent_config_index = None
        self._agent_config_id = None
        self._agent_config_note = None
        self._agent_config_path = None
        self._agent_config_extra_env = {}
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    self._agent_cursor = 0
    self.overlay.update(self._render_agent_menu())
    return False, None, None


