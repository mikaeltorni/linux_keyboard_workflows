"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_agent_config.py (SRP split): cycle.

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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_agent_config")


def _impl_NotesAgentConfigMixin__nudge_selected_reasoning_effort(self, direction: str):
    """Nudge the selected active note's reasoning effort up or down a rung.

    Alt+, lowers the effort one supported rung and Alt+. raises it, letting
    the user tune a note's reasoning effort fast without opening the full
    agent-config menu. Configured notes use the selected model's catalog
    ladder, so models without reasoning control (including Grok) are a
    logged no-op and can never acquire an invalid effort. Unconfigured
    notes use the full canonical ladder. The change writes immediately and
    clamps inside the valid ladder; lowering its bottom rung clears the
    setting.

    The nudge also works on in-progress rows: the stored value does not
    alter the already-running agent, but it is exactly what the Ctrl+R
    retry popup (and any later relaunch) reads, so retuning it before a
    retry is the supported way to try again at a different effort.

    Parameters: self - notes controller; direction - cycle or effort direction.
    Returns: key routing decision.
    """
    if not self.notes:
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        return False, None, None
    current = target.agent_effort
    cli = target.agent_harness or ""
    if cli:
        model_id, _default_effort = self._resolved_agent_metadata(
            cli, target.agent_model, None
        )
        rows = self._catalog_effort_rows(cli, model_id)
        ladder = [label for label, _flag in rows]
    else:
        model_id = None
        ladder = list(_facade()._REASONING_EFFORT_LEVELS)
    if not ladder:
        self.log_entry(
            "notes_mode.py__nudge_reasoning_effort_ignored",
            note_id=target.id,
            direction=direction,
            harness=cli or None,
            model=model_id,
            reason="model_has_no_reasoning_control",
        )
        self._reload_active_selection(target.id)
        self.overlay.update(self._render_view())
        return False, None, None
    normalized_current = (
        self._closest_effort_for_model(model_id, cli, current)
        if cli and current is not None
        else current
    )
    # A note with no stored effort sits below the bottom rung. Raising from
    # empty lands on ``low``; lowering from empty is a no-op (already at the
    # floor). Lowering from ``low`` clears the effort back to ``None`` so
    # the key acts as a toggle around the lowest rung rather than getting
    # stuck on ``low``.
    current_pos = (
        ladder.index(normalized_current)
        if normalized_current in ladder
        else -1
    )
    if direction == "up":
        new_pos = current_pos + 1
        if new_pos >= len(ladder):
            new_pos = len(ladder) - 1
        new_effort = ladder[new_pos]
    else:
        if normalized_current is None:
            # Already cleared: lowering is a no-op, no write needed.
            self._reload_active_selection(target.id)
            self.overlay.update(self._render_view())
            return False, None, None
        new_pos = max(current_pos - 1, -1)
        # new_pos == -1 means "clear the effort" (back off the bottom rung).
        new_effort = None if new_pos < 0 else ladder[new_pos]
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
        agent_harness=target.agent_harness,
        agent_model=target.agent_model,
        agent_effort=new_effort,
    )
    self.log_entry(
        "notes_mode.py__nudge_reasoning_effort",
        note_id=target.id,
        direction=direction,
        from_effort=current,
        to_effort=new_effort,
    )
    self._apply_to_marked("effort", new_effort, skip_id=target.id)
    self._reload_active_selection(target.id)
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesAgentConfigMixin__cycle_selected_model(self, direction: str):
    """Cycle the selected active note's agent model across all providers.

    Alt+K steps to the previous model in :data:`_MODEL_CYCLE` (toward the
    cleared slot) and Alt+L steps to the next model, letting the user change
    the note's model/provider quickly without opening the full agent-config
    menu. The cycle spans every model the browse metadata knows regardless
    of provider/launcher (GPT models on ca, opus/fable on cca,
    Ox Alpha on oa, plus a leading cleared slot), so it is a flat cross-provider walk.
    The note's stored provider is updated to the launcher that owns the
    selected model so the next launch receives a valid model/provider pair.

    The note's reasoning effort is preserved across the change: when the
    target model's effort ladder does not include the stored effort, the
    closest enabled rung is selected via :meth:`_closest_effort_for_model`.
    The change writes immediately and wraps around the cycle ends.

    Like the effort nudge, the cycle also works on in-progress rows: the
    stored value does not alter the already-running agent, but the Ctrl+R
    retry popup (and any later relaunch) launches with it, so stepping the
    model here is how the user retries a task on a different model.

    Parameters: self - notes controller; direction - cycle or effort direction.
    Returns: key routing decision.
    """
    cycle = self._model_cycle()
    if not self.notes or not cycle:
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        return False, None, None
    # Resolve the note's current position in the cycle. Prefer the exact
    # provider/model pair when catalogs share IDs; fall back to the model
    # alone for legacy notes with a missing or obsolete harness pairing.
    current_model = target.agent_model
    current_pos = 0
    fallback_pos: int | None = None
    for pos, (model_id, _cli) in enumerate(cycle):
        current_option = self._model_option_for_selection(
            target.agent_harness or "", current_model
        )
        model_matches = model_id == current_model or (
            current_option is not None and model_id == current_option.model_id
        )
        if model_matches and fallback_pos is None:
            fallback_pos = pos
        if model_matches and (
            target.agent_harness is None or _cli == target.agent_harness
        ):
            current_pos = pos
            break
    else:
        current_pos = fallback_pos or 0
    if direction == "forward":
        new_pos = (current_pos + 1) % len(cycle)
    else:
        new_pos = (current_pos - 1) % len(cycle)
    new_model_id, new_cli = cycle[new_pos]
    return self._persist_model_selection(
        index,
        target,
        new_model_id,
        new_cli,
        direction,
        action="cycle_model",
    )


def _impl_NotesAgentConfigMixin__model_provider_groups(self):
    """Return enabled models grouped by provider in harness menu order.

    Parameters: self - notes controller.
    Returns: enabled groups by harness.
    """
    groups: list[tuple[str, tuple[tuple[str, str], ...]]] = []
    for _label, cli in _facade()._AGENT_CLIS:
        models = tuple(
            (option.model_id, cli)
            for option in self._enabled_catalog_options(cli)
        )
        if models:
            groups.append((cli, models))
    return tuple(groups)


def _impl_NotesAgentConfigMixin__model_cycle(self):
    """Build the enabled cross-harness cycle, retaining provider identity.

    Codex and NVIDIA expose the same model family, but they remain separate
    entries here so Alt+I/O can actually reach both providers. Ctrl+Shift+M
    enablement is applied independently to each provider group.

    Parameters: self - notes controller.
    Returns: ordered model and harness pairs.
    """
    cycle: list[tuple[str | None, str | None]] = [(None, None)]
    for _label, cli in _facade()._AGENT_CLIS:
        for option in self._enabled_catalog_options(cli):
            cycle.append((option.model_id, cli))
    return tuple(cycle)


def _impl_NotesAgentConfigMixin__model_option_for_selection(self, cli: str, selection: str | None):
    """Resolve a menu launch value, stored id, or legacy alias.

    Parameters: self - notes controller; cli - harness identifier; selection - model name or alias.
    Returns: matching option or None.
    """
    wanted = (selection or "").strip()
    if not wanted:
        return None
    for option in self._catalog_options_for(cli):
        if (
            wanted == option.model_id
            or wanted == option.launch_value
            or wanted in option.aliases
        ):
            return option
    return _facade().model_option_for(cli, wanted)


def _impl_NotesAgentConfigMixin__model_catalog_harness_rows(self):
    """Return the provider rows shown by Ctrl+Shift+M in stable menu order.

    Parameters: self - notes controller.
    Returns: harness rows.
    """
    return _facade()._AGENT_CLIS


def _impl_NotesAgentConfigMixin__model_catalog_model_rows(self):
    """Return all model rows for the selected provider.

    Parameters: self - notes controller.
    Returns: model rows.
    """
    return self._catalog_options_for(self._model_catalog_harness or "")


def _impl_NotesAgentConfigMixin__drain_model_catalog_refresh(self):
    """Apply a completed discovery result on the hotkey thread.

    Parameters: self - notes controller.
    Returns: None.
    """
    with self._model_catalog_refresh_lock:
        result = self._model_catalog_refresh_result
        self._model_catalog_refresh_result = None
    if result is None:
        return
    cli, rows, error_text = result
    self._model_catalog_refresh_pending = False
    if error_text:
        self.logger.warn(
            "notes_mode.py:model_catalog_refresh_failed",
            harness=cli,
            error=error_text,
        )
    else:
        previous_ids = {
            option.model_id for option in self._catalog_options_for(cli)
        }
        self._model_catalog_discovered[cli] = rows
        new_rows = tuple(
            option for option in rows if option.model_id not in previous_ids
        )
        self.model_catalog_preferences.include_new_models(cli, new_rows)
        self.log_entry(
            "notes_mode.py__model_catalog_refresh_complete",
            harness=cli,
            discovered=len(rows),
        )
    if self.mode == "model_catalog":
        self._model_catalog_model_cursor = min(
            self._model_catalog_model_cursor,
            max(len(self._model_catalog_model_rows()) - 1, 0),
        )
        self.overlay.update(self._render_model_catalog())


def _impl_NotesAgentConfigMixin__launch_harness_for_model(cli: str, model_id: str | None):
    """Route legacy NVIDIA/GPT catalog selections to Codex without writes.

    Only known Codex models and their aliases qualify; an unset NVIDIA
    model continues using the NVIDIA wrapper's configured default.

    Parameters: cli - harness identifier; model_id - stored model.
    Returns: launch harness.
    """
    if (
        cli == "na"
        and _facade().model_option_for("ca", (model_id or "").lstrip("-")) is not None
    ):
        return "ca"
    return cli


def _impl_NotesAgentConfigMixin__cycle_compose_model(self, direction: str):
    """Cycle the compose draft's agent model across all providers.

    Alt+K steps to the previous entry and Alt+L to the next entry of the
    same cross-provider :meth:`_model_cycle` the browse list walks
    (including the leading cleared slot), so the note being written gets
    the identical fast model/provider change without opening the Ctrl+U
    preset picker. The draft's reasoning effort is preserved across the
    change via :meth:`_closest_effort_for_model`. Only draft state is
    mutated; persistence happens when the compose is saved.

    Parameters: self - notes controller; direction - cycle or effort direction.
    Returns: key routing decision.
    """
    cycle = self._model_cycle()
    if not cycle:
        return False, None, None
    current_model = self._compose_agent_model
    current_harness = self._compose_agent_harness
    # Resolve the draft's current position in the cycle. Prefer the exact
    # provider/model pair; fall back to the model alone when the harness
    # is unset (mirrors :meth:`_cycle_selected_model`).
    current_option = self._model_option_for_selection(
        current_harness or "", current_model
    )
    current_pos = 0
    fallback_pos: int | None = None
    for pos, (model_id, cli) in enumerate(cycle):
        model_matches = model_id == current_model or (
            current_option is not None and model_id == current_option.model_id
        )
        if model_matches and fallback_pos is None:
            fallback_pos = pos
        if model_matches and (
            current_harness is None or cli == current_harness
        ):
            current_pos = pos
            break
    else:
        current_pos = fallback_pos or 0
    step = 1 if direction == "forward" else -1
    new_model_id, new_cli = cycle[(current_pos + step) % len(cycle)]
    effort = self._closest_effort_for_model(
        new_model_id, new_cli, self._compose_agent_effort
    )
    self._compose_agent_harness = new_cli
    self._compose_agent_model = new_model_id
    self._compose_agent_effort = effort
    self.log_entry(
        "notes_mode.py__compose_cycle_model",
        direction=direction,
        from_harness=current_harness,
        to_harness=new_cli,
        from_model=current_model,
        to_model=new_model_id,
        to_effort=effort,
    )
    self.overlay.update(self._render_compose())
    self._show_model_cycle_toast("compose", new_model_id, effort, direction)
    return False, None, None


def _impl_NotesAgentConfigMixin__nudge_compose_reasoning_effort(self, direction: str):
    """Nudge the compose draft's reasoning effort up or down a rung.

    Alt+, lowers the effort one supported rung and Alt+. raises it,
    mirroring the browse-list nudge. A configured draft uses the selected
    model's catalog ladder (models without reasoning control are a logged
    no-op); an unconfigured draft uses the full canonical ladder. Raising
    from empty lands on the bottom rung and lowering the bottom rung
    clears the setting, exactly like the browse-list behavior. Only draft
    state is mutated; persistence happens when the compose is saved.

    Parameters: self - notes controller; direction - cycle or effort direction.
    Returns: key routing decision.
    """
    current = self._compose_agent_effort
    cli = self._compose_agent_harness or ""
    if cli:
        model_id, _default_effort = self._resolved_agent_metadata(
            cli, self._compose_agent_model, None
        )
        rows = self._catalog_effort_rows(cli, model_id)
        ladder = [label for label, _flag in rows]
    else:
        model_id = None
        ladder = list(_facade()._REASONING_EFFORT_LEVELS)
    if not ladder:
        self.log_entry(
            "notes_mode.py__compose_nudge_reasoning_effort_ignored",
            direction=direction,
            harness=cli or None,
            model=model_id,
            reason="model_has_no_reasoning_control",
        )
        return False, None, None
    normalized_current = (
        self._closest_effort_for_model(model_id, cli, current)
        if cli and current is not None
        else current
    )
    current_pos = (
        ladder.index(normalized_current)
        if normalized_current in ladder
        else -1
    )
    if direction == "up":
        new_effort = ladder[min(current_pos + 1, len(ladder) - 1)]
    else:
        if normalized_current is None:
            # Already cleared: lowering is a no-op, nothing to change.
            return False, None, None
        new_pos = max(current_pos - 1, -1)
        # new_pos == -1 clears the effort (back off the bottom rung).
        new_effort = None if new_pos < 0 else ladder[new_pos]
    self._compose_agent_effort = new_effort
    self.log_entry(
        "notes_mode.py__compose_nudge_reasoning_effort",
        direction=direction,
        from_effort=current,
        to_effort=new_effort,
    )
    self.overlay.update(self._render_compose())
    return False, None, None


def _impl_NotesAgentConfigMixin__note_matches_agent_preset(entry: NoteEntry, preset: AgentPreset):
    """Return whether a note's stored agent fields match a catalog preset.

    Parameters: entry - note being checked; preset - saved agent preset.
    Returns: whether agent settings match.
    """
    return (
        entry.agent_harness == preset.harness
        and entry.agent_model == preset.model
        and entry.agent_effort == preset.effort
    )


def _impl_NotesAgentConfigMixin__live_agent_model_for_entry(self, entry: NoteEntry | None):
    """Return a cached pane-observed model without probing tmux on input.

    Parameters: self - notes controller; entry - note being checked.
    Returns: cached model or None.
    """
    if entry is None or self._agent_model_provider is None:
        return None
    try:
        return self._agent_model_provider(entry.id)
    except Exception as error:  # pragma: no cover - defensive provider boundary
        self.logger.warn(
            "notes_mode.py:live_agent_model_provider_failed",
            note_id=entry.id,
            error=str(error),
        )
        return None


def _impl_NotesAgentConfigMixin__note_has_full_agent_config(self, index: int):
    """Return whether the note at ``index`` carries a complete agent config.

    Launchers without model or effort menus (``ga``, ``cla``, ``qa``,
    ``oa``, ...) need only a harness. Others need the harness plus either
    a model or an effort (some expose one menu but not the other).

    Parameters: self - notes controller; index - unified note position.
    Returns: whether the note is configured.
    """
    return self._entry_has_full_agent_config(self._entry_at_unified_index(index))


def _impl_NotesAgentConfigMixin__entry_has_full_agent_config(self, entry: NoteEntry | None):
    """Return whether ``entry`` carries a complete agent config.

    Same rules as :meth:`_note_has_full_agent_config`, keyed by entry so
    the multi-select send can test notes without a display index.

    Parameters: self - notes controller; entry - note being checked.
    Returns: whether the entry is configured.
    """
    if entry is None or not entry.agent_harness:
        return False
    cli = entry.agent_harness
    # These wrappers own their default model, so harness-only notes are
    # launchable without requiring stored model metadata.
    if cli in {"ga", "oa", "qa", "na"} and entry.agent_model is None:
        return True
    if cli not in _facade()._AGENT_MODELS and cli not in _facade()._AGENT_EFFORT_CLIS:
        return True
    return bool(entry.agent_model) or bool(entry.agent_effort)


def _impl_NotesAgentConfigMixin__enabled_catalog_options(self, cli: str):
    """Return the currently visible model rows for one harness.

    Parameters: self - notes controller; cli - harness identifier.
    Returns: visible model options.
    """
    return self.model_catalog_preferences.enabled_options(
        cli, self._catalog_options_for(cli)
    )


def _impl_NotesAgentConfigMixin__finish_agent_stage(self):
    """Launch (send mode) or persist (config mode) at the final stage.

    The agent selector is shared by the send-to-agent flow and the per-note
    configuration editor; this decides which one the current run is. Config
    mode (``_agent_config_store`` set) writes the resolved harness/model/
    effort back onto the note and returns to the list; otherwise the picked
    command is launched in the resolved repo.

    Parameters: self - notes controller.
    Returns: key routing decision.
    """
    if self._agent_config_store is not None:
        return self._save_note_agent_config()
    if self._agent_preset_mode:
        return self._save_agent_preset()
    return self._launch_agent()


