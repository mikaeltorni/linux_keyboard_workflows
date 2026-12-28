"""Silent agent model selection adapters for the native notes controller."""
from __future__ import annotations

from ..lazy_facade import facade_loader
from ..native import review_module
from ..notes.notes_store import AgentPreset, NoteEntry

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
    return review_module().notes_nudge_effort(_facade(), self, direction, False)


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
    return review_module().notes_cycle_model(self, direction, False)


def _impl_NotesAgentConfigMixin__model_provider_groups(self):
    """Return enabled models grouped by provider in harness menu order.

    Parameters: self - notes controller.
    Returns: enabled groups by harness.
    """
    return review_module().notes_model_rows(_facade(), self, True)


def _impl_NotesAgentConfigMixin__model_cycle(self):
    """Build the enabled cross-harness cycle, retaining provider identity.

    Codex and NVIDIA expose the same model family, but they remain separate
    entries here so Alt+I/O can actually reach both providers. Ctrl+Shift+M
    enablement is applied independently to each provider group.

    Parameters: self - notes controller.
    Returns: ordered model and harness pairs.
    """
    return review_module().notes_model_rows(_facade(), self, False)


def _impl_NotesAgentConfigMixin__model_option_for_selection(self, cli: str, selection: str | None):
    """Resolve a menu launch value, stored id, or legacy alias.

    Parameters: self - notes controller; cli - harness identifier; selection - model name or alias.
    Returns: matching option or None.
    """
    return review_module().notes_model_option_for_selection(_facade(), self, cli, selection)


def _impl_NotesAgentConfigMixin__model_catalog_harness_rows(self):
    """Return the provider rows shown by Ctrl+Shift+M in stable menu order.

    Parameters: self - notes controller.
    Returns: harness rows.
    """
    return review_module().notes_model_catalog_harness_rows(_facade())


def _impl_NotesAgentConfigMixin__model_catalog_model_rows(self):
    """Return all model rows for the selected provider.

    Parameters: self - notes controller.
    Returns: model rows.
    """
    return review_module().notes_model_catalog_model_rows(self)


def _impl_NotesAgentConfigMixin__drain_model_catalog_refresh(self):
    """Apply a completed discovery result on the hotkey thread.

    Parameters: self - notes controller.
    Returns: None.
    """
    with self._model_catalog_refresh_lock:
        result = self._model_catalog_refresh_result
        self._model_catalog_refresh_result = None
    return review_module().notes_drain_model_catalog_refresh(self, result)


def _impl_NotesAgentConfigMixin__launch_harness_for_model(cli: str, model_id: str | None):
    """Route legacy NVIDIA/GPT catalog selections to Codex without writes.

    Only known Codex models and their aliases qualify; an unset NVIDIA
    model continues using the NVIDIA wrapper's configured default.

    Parameters: cli - harness identifier; model_id - stored model.
    Returns: launch harness.
    """
    return review_module().notes_launch_harness_for_model(_facade(), cli, model_id)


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
    return review_module().notes_cycle_model(self, direction, True)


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
    return review_module().notes_nudge_effort(_facade(), self, direction, True)


def _impl_NotesAgentConfigMixin__note_matches_agent_preset(entry: NoteEntry, preset: AgentPreset):
    """Return whether a note's stored agent fields match a catalog preset.

    Parameters: entry - note being checked; preset - saved agent preset.
    Returns: whether agent settings match.
    """
    return review_module().notes_note_matches_agent_preset(entry, preset)


def _impl_NotesAgentConfigMixin__live_agent_model_for_entry(self, entry: NoteEntry | None):
    """Return a cached pane-observed model without probing tmux on input.

    Parameters: self - notes controller; entry - note being checked.
    Returns: cached model or None.
    """
    return review_module().notes_live_agent_model_for_entry(self, entry)


def _impl_NotesAgentConfigMixin__note_has_full_agent_config(self, index: int):
    """Return whether the note at ``index`` carries a complete agent config.

    Launchers without model or effort menus (``ga``, ``cla``, ``qa``,
    ``oa``, ...) need only a harness. Others need the harness plus either
    a model or an effort (some expose one menu but not the other).

    Parameters: self - notes controller; index - unified note position.
    Returns: whether the note is configured.
    """
    return review_module().notes_note_has_full_agent_config(self, index)


def _impl_NotesAgentConfigMixin__entry_has_full_agent_config(self, entry: NoteEntry | None):
    """Return whether ``entry`` carries a complete agent config.

    Same rules as :meth:`_note_has_full_agent_config`, keyed by entry so
    the multi-select send can test notes without a display index.

    Parameters: self - notes controller; entry - note being checked.
    Returns: whether the entry is configured.
    """
    return review_module().notes_entry_has_full_agent_config(_facade(), entry)


def _impl_NotesAgentConfigMixin__enabled_catalog_options(self, cli: str):
    """Return the currently visible model rows for one harness.

    Parameters: self - notes controller; cli - harness identifier.
    Returns: visible model options.
    """
    return review_module().notes_enabled_catalog_options(self, cli)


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
    return review_module().notes_finish_agent_stage(self)
