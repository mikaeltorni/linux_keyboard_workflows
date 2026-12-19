"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_config.py (SRP split): advance.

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


def _impl_NotesAgentConfigMixin__closest_effort_for_model(self, model_id: str | None, cli: str | None, effort: str | None):
    """Return the stored effort, snapped to the closest enabled rung.

    The model fast-cycle preserves the selected note's reasoning effort
    across a model change. Effort ladders are model-specific, so when the
    new model does not support the stored effort (for example moving from a
    GPT-6-astra note with ``ultra`` to a GPT-5.5 note that stops at
    ``xhigh``), the closest enabled rung on the new model is chosen rather
    than dropping effort to ``None`` or storing an unsupported value.

    The "closest enabled rung" is the same canonical ladder
    (_REASONING_EFFORT_LEVELS); the new model's ladder supplies the set of
    allowed rungs, and the stored effort snaps to the nearest allowed index
    (clamping to the nearest endpoint when it falls outside the allowed
    band). When the new model supports the stored effort verbatim it is
    returned unchanged.

    A cleared model slot (``None``) falls back to the launcher's generic
    ladder (or the shared 4-level ladder), so effort survives clearing the
    model too.

    Args:
        model_id: Canonical model id of the target model (``None`` for the
            cleared slot).
        cli: Owning launcher for the target model (``None`` for cleared).
        effort: The stored reasoning effort to preserve, or ``None``.

    Returns:
        The effort to store on the new model: the unchanged stored effort
        when supported, the closest enabled rung otherwise, or ``None``.
    """
    if effort is None:
        return None
    if self is not None and hasattr(self, "_catalog_effort_rows"):
        rows = self._catalog_effort_rows(cli, model_id)
    else:
        rows = _facade().effort_rows_for(cli, model_id) or _facade()._AGENT_EFFORTS_BY_CLI.get(
            cli or "", _facade()._AGENT_EFFORTS
        )
    allowed = [label for label, _flag in rows]
    if not allowed:
        return None
    if effort in allowed:
        return effort
    ladder = list(_facade()._REASONING_EFFORT_LEVELS)
    try:
        stored_pos = ladder.index(effort)
    except ValueError:
        # Unknown stored effort: safest is to clear it rather than invent a
        # rung; the menu will offer the new model's ladder from scratch.
        return None
    # Snap to the nearest allowed index by clamping the stored position
    # into the allowed band of the canonical ladder.
    min_allowed = min(ladder.index(a) for a in allowed)
    max_allowed = max(ladder.index(a) for a in allowed)
    snapped_pos = min(max(stored_pos, min_allowed), max_allowed)
    return ladder[snapped_pos]


def _impl_NotesAgentConfigMixin__clear_selected_model(self):
    """Clear the selected active note's agent model and provider in one press.

    Alt+Backspace jumps straight to the cleared slot of
    :meth:`_model_cycle`, so a long model catalog does not have to be
    stepped through with Alt+K just to reach "no model". The stored
    reasoning effort is preserved via the cleared model slot's fallback
    ladder (see :meth:`_closest_effort_for_model`), so a later Alt+K/L
    or Alt+I/O snaps it onto whatever model comes next. Like the cycle,
    the clear also works on in-progress rows so a Ctrl+R retry can
    relaunch without a stored model.

    Returns:
        A swallow decision; the list re-renders immediately.
    """
    cycle = self._model_cycle()
    if not self.notes or not cycle:
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        return False, None, None
    return self._persist_model_selection(
        index,
        target,
        None,
        None,
        "clear",
        action="clear_model",
    )


def _impl_NotesAgentConfigMixin__agent_model_options(self, cli: str):
    """Return enabled model rows in the legacy selector shape."""
    return tuple(
        (option.label, option.launch_value or option.model_id)
        for option in self._enabled_catalog_options(cli)
    )


def _impl_NotesAgentConfigMixin__catalog_effort_rows(self, cli: str | None, model_selection: str | None):
    """Return the target model's effort ladder, including dynamic rows."""
    option = self._model_option_for_selection(cli or "", model_selection)
    if option is not None:
        return option.efforts
    return _facade().effort_rows_for(cli, model_selection)


def _impl_NotesAgentConfigMixin__agent_model_flag_for(self, cli: str, model_id: str | None):
    """Resolve a stored model id to its launcher flag for ``cli``.

    Args:
        cli: Launcher executable (ca, oa, na, cca, ...).
        model_id: Stored model identifier (e.g. ``gpt-6-astra``), or None.

    Returns:
        The matching ``-gpt-...`` / ``-opus`` flag, or ``None`` when the
        launcher has no model menu or no model is stored.
    """
    model_id, _ = self._resolved_agent_metadata(cli, model_id, None)
    if not model_id:
        return None
    cli = self._launch_harness_for_model(cli, model_id)
    option = self._model_option_for_selection(cli, model_id)
    return option.launch_value if option is not None else None


def _impl_NotesAgentConfigMixin__agent_effort_flag_for(self, cli: str, effort: str | None, model: str | None=None):
    """Resolve and clamp a saved effort against its selected model.

    Parameters: self - controller; cli - launcher family; effort - stored tier;
        model - explicit model ID or flag, or None to use the current picker.
    Returns: launcher effort flag, or None when no effort applies.
    """
    print(f"self={object.__repr__(self)} cli={cli} effort={effort} model={model}")
    _, effort = self._resolved_agent_metadata(cli, None, effort)
    if not effort:
        print(None)
        return None
    model_selection = model or self._agent_model_flag
    if model_selection:
        cli = self._launch_harness_for_model(cli, model_selection)
        selected = self._model_option_for_selection(cli, model_selection)
        if selected is not None:
            effort = self._closest_effort_for_model(selected.model_id, cli, effort)
        table = self._catalog_effort_rows(cli, model_selection)
    else:
        table = _facade()._AGENT_EFFORTS_BY_CLI.get(cli, _facade()._AGENT_EFFORTS)
    for label, flag in table:
        if label == effort:
            print(flag)
            return flag
    print(None)
    return None


def _impl_NotesAgentConfigMixin__agent_effort_rows(self):
    """Return the reasoning-effort rows for the currently selected model.

    Effort is model-specific: a GPT-5.5 note must not offer max/ultra, while
    GPT-6 Astra adds max and ultra above the shared xhigh tier. When a
    Codex-family model is selected the ladder comes from
    ``_AGENT_MODEL_EFFORTS``; if no model is selected yet (or the model has
    no explicit ladder) the CLI fallback ladder is used.

    Returns:
        The (label, flag) rows to render in the effort stage.
    """
    if self._agent_cli == "oa" and self._agent_model_flag == "stealth/ox-alpha":
        # Preserve the legacy OpenRouter wrapper's fixed default send path.
        return (("high", "-h"),)
    if self._agent_model_flag:
        return self._catalog_effort_rows(self._agent_cli, self._agent_model_flag)
    return _facade()._AGENT_EFFORTS_BY_CLI.get(self._agent_cli or "", _facade()._AGENT_EFFORTS)


def _impl_NotesAgentConfigMixin__apply_compose_agent_preset(self, preset: AgentPreset):
    """Copy a preset to draft state; persistence happens only on save."""
    self._compose_agent_harness = preset.harness
    model, effort = self._resolved_agent_metadata(
        preset.harness, preset.model, preset.effort
    )
    self._compose_agent_model = model
    self._compose_agent_effort = effort
    self.log_entry("notes_mode.py__apply_compose_agent_preset", preset_id=preset.id)


def _impl_NotesAgentConfigMixin__apply_compose_agent_preset_by_slot(self, slot: int):
    """Apply or clear a catalog agent preset on the compose draft by slot.

    Super+digit mirrors the browse list's :meth:`_apply_agent_preset_by_slot`
    and the inline text editor: the preset in ``slot`` is copied onto the
    draft's agent fields, and pressing the same slot again (when the draft
    already carries that preset) clears them. Empty slots are a silent no-op
    and the compose overlay stays open. Only draft state is mutated;
    persistence happens when the compose is saved.

    Args:
        slot: Zero-based preset slot (number-row 1-9 then 0).

    Returns:
        A route decision swallowing the key.
    """
    presets = self.store.read_agent_presets()
    if slot >= len(presets):
        return False, None, None
    preset = presets[slot]
    clearing = (
        self._compose_agent_harness == preset.harness
        and self._compose_agent_model == preset.model
        and self._compose_agent_effort == preset.effort
    )
    if clearing:
        self._compose_agent_harness = None
        self._compose_agent_model = None
        self._compose_agent_effort = None
    else:
        self._apply_compose_agent_preset(preset)
    self.log_entry(
        "notes_mode.py__apply_compose_agent_preset_by_slot",
        preset_id=preset.id,
        slot=slot,
        cleared=clearing,
    )
    self.overlay.update(self._render_compose())
    return False, None, None


def _impl_NotesAgentConfigMixin__clear_compose_model(self):
    """Clear the compose draft's agent model and provider in one press.

    Alt+Backspace jumps straight to the cleared slot of
    :meth:`_model_cycle`, mirroring :meth:`_clear_selected_model` for the
    browse list. Only draft state is mutated; persistence happens when the
    compose is saved. The stored reasoning effort is preserved via the
    cleared model slot's fallback ladder
    (:meth:`_closest_effort_for_model`), so the effort badge stays as-is
    until a later model is chosen or the compose is saved.

    Returns:
        A swallow decision; the compose overlay re-renders immediately.
    """
    cycle = self._model_cycle()
    if not cycle:
        return False, None, None
    current_model = self._compose_agent_model
    current_harness = self._compose_agent_harness
    new_cli: str | None = None
    new_model_id: str | None = None
    effort = self._closest_effort_for_model(
        new_model_id, new_cli, self._compose_agent_effort
    )
    self._compose_agent_harness = new_cli
    self._compose_agent_model = new_model_id
    self._compose_agent_effort = effort
    self.log_entry(
        "notes_mode.py__compose_clear_model",
        from_harness=current_harness,
        to_harness=new_cli,
        from_model=current_model,
        to_model=new_model_id,
        to_effort=effort,
    )
    self.overlay.update(self._render_compose())
    self._show_model_cycle_toast("compose", new_model_id, effort, "clear")
    return False, None, None


def _impl_NotesAgentConfigMixin__apply_agent_preset_by_slot(self, slot: int):
    """Apply or clear a catalog agent preset on the browse-selected note.

    Pressing the slot's Super+digit directly mirrors project/tag quick-assign:
    the preset is written onto the note under the cursor, and pressing the
    same slot again clears the stored agent config when it already matches.
    Empty slots are a silent no-op.

    Args:
        slot: Zero-based preset slot (number-row 1-9 then 0).

    Returns:
        A route decision swallowing the key.
    """
    if not self.notes:
        return False, None, None
    presets = self.store.read_agent_presets()
    if slot >= len(presets):
        return False, None, None
    preset = presets[slot]
    index = min(self.cursor, len(self.notes) - 1)
    entry = self._entry_at_unified_index(index)
    if entry is None:
        return False, None, None
    clearing = self._note_matches_agent_preset(entry, preset)
    harness = None if clearing else preset.harness
    model = None if clearing else preset.model
    effort = None if clearing else preset.effort
    section = self._cursor_section()
    store = self._store_for_section(section)
    store_index = self._store_index(index)
    store.update_text_and_metadata_at(
        store_index,
        entry.text,
        deadline=entry.deadline,
        event_date=entry.event_date,
        notify_before=entry.notify_before,
        notify=entry.notify,
        priority=entry.priority,
        project=entry.project,
        daily=entry.daily,
        tags=list(entry.tags),
        agent_harness=harness,
        agent_model=model,
        agent_effort=effort,
    )
    self.log_entry(
        "notes_mode.py__apply_agent_preset_by_slot",
        note_id=entry.id,
        preset_id=preset.id,
        slot=slot,
        cleared=clearing,
    )
    self._reload_active_lists()
    self.mode = "view"
    self.overlay.update(self._render_view())
    if clearing:
        self._show_agent_config_saved("", None, None)
    else:
        resolved_model, resolved_effort = self._resolved_agent_metadata(
            preset.harness, preset.model, preset.effort
        )
        self._show_agent_config_saved(
            preset.harness, resolved_model, resolved_effort
        )
    return False, None, None


def _impl_NotesAgentConfigMixin__catalog_options_for(self, cli: str):
    """Return static and refreshed rows for one harness."""
    return _facade().merge_discovered_options(
        cli, self._model_catalog_discovered.get(cli, ())
    )


def _impl_NotesAgentConfigMixin__begin_agent_preset_editor(self, preset: AgentPreset | None):
    """Reuse the harness/model/effort selector to add or edit a preset."""
    self._agent_preset_mode = True
    self._agent_preset_edit_id = preset.id if preset else None
    self._agent_cli = preset.harness if preset else None
    self._agent_model_flag = self._agent_model_flag_for(
        preset.harness if preset else "", preset.model if preset else None
    )
    self._agent_effort_flag = self._agent_effort_flag_for(
        preset.harness if preset else "", preset.effort if preset else None
    )
    self._agent_cursor = next(
        (i for i, (_, cli) in enumerate(_facade()._AGENT_CLIS) if cli == self._agent_cli), 0
    )
    self._agent_stage = "cli"
    self.mode = "agent"
    self.overlay.update(self._render_agent_menu())


def _impl_NotesAgentConfigMixin__clear_agent_config_state(self):
    """Reset the per-note config-editor context so send mode is clean."""
    # Also drops any Alt+W new-instance target so an abandoned worktree
    # launch can never hijack the next note send.
    self._agent_worktree_launch = None
    self._agent_config_store = None
    self._agent_config_index = None
    self._agent_config_id = None
    self._agent_config_note = None
    self._agent_config_path = None
    self._agent_config_extra_env = {}


def _impl_NotesAgentConfigMixin__agent_options(self):
    """Return the (label, value) rows of the current agent menu stage."""
    if self._agent_stage == "project":
        return tuple((p.name, p.id) for p in self._agent_projects)
    if self._agent_stage == "cli":
        return _facade()._AGENT_CLIS
    if self._agent_stage == "model":
        return self._agent_model_options(self._agent_cli or "")
    return self._agent_effort_rows()


def _impl_NotesAgentConfigMixin__advance_agent_stage(self, options: tuple[tuple[str, str], ...]):
    """Confirm the highlighted row and move to the next stage or launch."""
    value = options[min(self._agent_cursor, len(options) - 1)][1]
    if self._agent_stage == "project":
        project = next(
            (p for p in self._agent_projects if p.id == value), None
        )
        if project is None or not project.path:
            if project is not None:
                self.log_entry(
                    "notes_mode.py__agent_project_pick_no_repo",
                    project_id=value,
                )
                self._agent_repo_confirm_after_tag = project.id
                return self._enter_project_repo(project.id, return_to="agent")
            return False, None, None
        self._persist_agent_project_pick(project.id)
        self._agent_path = project.path
        # Past the repo gate: move the note into IP before CLI/model stages.
        self._promote_agent_send_note_to_in_progress()
        self._agent_stage = "cli"
        self._agent_cursor = 0
        self.overlay.update(self._render_agent_menu())
        return False, None, None
    if self._agent_stage == "cli":
        self._agent_cli = value
        # Picking a CLI discards flags chosen for a previously highlighted
        # one (Esc back from cca's model/effort stages must not leak
        # -opus/-fable or an effort into another launcher's argv).
        self._agent_model_flag = None
        self._agent_effort_flag = None
        model_options = self._agent_model_options(value)
        # The existing oa wrapper owns its default model in the send/preset
        # flow. Ctrl+Shift+M and Alt+K/L still expose every OpenRouter row, while
        # preserving this compatibility path avoids rewriting old presets.
        if value in {"oa", "qa"}:
            self._agent_model_flag = "stealth/ox-alpha" if value == "oa" else None
            model_options = ()
        if model_options:
            self._agent_stage = "model"
            self._agent_cursor = 0
            # A fixed catalog entry is still recorded, but does not make
            # the user confirm a menu containing only one row.
            if len(model_options) == 1:
                self._agent_model_flag = model_options[0][1]
        if value in _facade()._AGENT_EFFORT_CLIS and len(model_options) == 1:
            self._agent_stage = "effort"
            effort_options = self._agent_effort_rows()
            self._agent_cursor = 0
            if len(effort_options) == 1:
                self._agent_effort_flag = effort_options[0][1]
                return self._finish_agent_stage()
            self.overlay.update(self._render_agent_menu())
            return False, None, None
        if value in _facade()._AGENT_EFFORT_CLIS and not model_options:
            self._agent_stage = "effort"
            effort_options = self._agent_effort_rows()
            self._agent_cursor = 0
            if len(effort_options) == 1:
                self._agent_effort_flag = effort_options[0][1]
                return self._finish_agent_stage()
        elif not model_options:
            return self._finish_agent_stage()
        self._agent_cursor = 0
        self.overlay.update(self._render_agent_menu())
        return False, None, None
    if self._agent_stage == "model":
        self._agent_model_flag = value
        if self._agent_cli in _facade()._AGENT_EFFORT_CLIS:
            self._agent_stage = "effort"
            self._agent_cursor = 0
            effort_options = self._agent_effort_rows()
            if len(effort_options) == 1:
                self._agent_effort_flag = effort_options[0][1]
                return self._finish_agent_stage()
            self.overlay.update(self._render_agent_menu())
            return False, None, None
        return self._finish_agent_stage()
    self._agent_effort_flag = value
    return self._finish_agent_stage()


