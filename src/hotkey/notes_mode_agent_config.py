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


# Launchers whose reasoning-effort flag maps onto the shared canonical ladder.
# Grok and LM Studio do not expose an effort argument in their wrappers; every
# other catalog can advertise the levels supported by its selected model.
_AGENT_EFFORT_CLIS = frozenset({"ca", "cca", "cla", "na", "oa", "oca"})


def _compat_model_rows(cli: str) -> tuple[tuple[str, str], ...]:
    """Return the legacy ``(label, launch value)`` rows used by the menus."""
    return tuple(
        (option.label, option.launch_value or option.model_id)
        for option in MODEL_CATALOGS.get(cli, ())
    )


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


class NotesAgentConfigMixin:
    """Model, reasoning-effort, and agent-preset behavior for the notes overlay."""

    def _nudge_selected_reasoning_effort(
        self, direction: str
    ) -> RouteDecision:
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

        Args:
            direction: ``"up"`` to raise effort (Alt+.) or ``"down"`` to lower
                it (Alt+,).

        Returns:
            A swallow decision; the list re-renders immediately.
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
            ladder = list(_REASONING_EFFORT_LEVELS)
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

    def _closest_effort_for_model(
        self, model_id: str | None, cli: str | None, effort: str | None
    ) -> str | None:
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
            rows = effort_rows_for(cli, model_id) or _AGENT_EFFORTS_BY_CLI.get(
                cli or "", _AGENT_EFFORTS
            )
        allowed = [label for label, _flag in rows]
        if not allowed:
            return None
        if effort in allowed:
            return effort
        ladder = list(_REASONING_EFFORT_LEVELS)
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

    def _persist_model_selection(
        self,
        index: int,
        target: NoteEntry,
        model_id: str | None,
        cli: str | None,
        direction: str,
        *,
        action: str,
        apply_to_marked: bool = True,
    ) -> RouteDecision:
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

    def _cycle_selected_model(self, direction: str) -> RouteDecision:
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

        Args:
            direction: ``"back"`` to step toward the previous model (Alt+K) or
                ``"forward"`` to step toward the next model (Alt+L).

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

    def _clear_selected_model(self) -> RouteDecision:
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

    def _model_provider_groups(
        self,
    ) -> tuple[tuple[str, tuple[tuple[str, str], ...]], ...]:
        """Return enabled models grouped by provider in harness menu order."""
        groups: list[tuple[str, tuple[tuple[str, str], ...]]] = []
        for _label, cli in _AGENT_CLIS:
            models = tuple(
                (option.model_id, cli)
                for option in self._enabled_catalog_options(cli)
            )
            if models:
                groups.append((cli, models))
        return tuple(groups)

    def _model_cycle(self) -> tuple[tuple[str | None, str | None], ...]:
        """Build the enabled cross-harness cycle, retaining provider identity.

        Codex and NVIDIA expose the same model family, but they remain separate
        entries here so Alt+I/O can actually reach both providers. Ctrl+Shift+M
        enablement is applied independently to each provider group.
        """
        cycle: list[tuple[str | None, str | None]] = [(None, None)]
        for _label, cli in _AGENT_CLIS:
            for option in self._enabled_catalog_options(cli):
                cycle.append((option.model_id, cli))
        return tuple(cycle)

    def _show_model_cycle_toast(
        self, note_id: str, model_id: str | None, effort: str | None, direction: str
    ) -> None:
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
                body, corner="top-center", color=_css_color(MODEL_CYCLE_TOAST_RGB)
            )
        except Exception as error:  # pragma: no cover - defensive
            self.logger.warn(
                "notes_mode.py__model_cycle_toast", note_id=note_id, error=str(error)
            )

    def _agent_model_options(self, cli: str) -> tuple[tuple[str, str], ...]:
        """Return enabled model rows in the legacy selector shape."""
        return tuple(
            (option.label, option.launch_value or option.model_id)
            for option in self._enabled_catalog_options(cli)
        )

    def _model_option_for_selection(
        self, cli: str, selection: str | None
    ) -> ModelOption | None:
        """Resolve a menu launch value, stored id, or legacy alias."""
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
        return model_option_for(cli, wanted)

    def _catalog_effort_rows(
        self, cli: str | None, model_selection: str | None
    ) -> tuple[tuple[str, str], ...]:
        """Return the target model's effort ladder, including dynamic rows."""
        option = self._model_option_for_selection(cli or "", model_selection)
        if option is not None:
            return option.efforts
        return effort_rows_for(cli, model_selection)


    def _model_catalog_harness_rows(self) -> tuple[tuple[str, str], ...]:
        """Return the provider rows shown by Ctrl+Shift+M in stable menu order."""
        return _AGENT_CLIS

    def _model_catalog_model_rows(self) -> tuple[ModelOption, ...]:
        """Return all model rows for the selected provider."""
        return self._catalog_options_for(self._model_catalog_harness or "")

    def _queue_model_catalog_save(self) -> None:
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

    def _start_model_catalog_refresh(self) -> None:
        """Start optional provider discovery in a worker thread."""
        cli = self._model_catalog_harness
        if not cli or self._model_catalog_refresh_pending:
            return
        self._model_catalog_refresh_pending = True
        self.log_entry("notes_mode.py__model_catalog_refresh_started", harness=cli)

        def _run() -> None:
            error_text = None
            rows: tuple[ModelOption, ...] = ()
            try:
                rows = discover_models(cli)
            except (OSError, ValueError, TypeError, TimeoutError) as error:
                error_text = str(error)
            with self._model_catalog_refresh_lock:
                self._model_catalog_refresh_result = (cli, rows, error_text)

        threading.Thread(
            target=_run,
            name=f"notes-model-discovery-{cli}",
            daemon=True,
        ).start()

    def _drain_model_catalog_refresh(self) -> None:
        """Apply a completed discovery result on the hotkey thread."""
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



    @staticmethod
    def _launch_harness_for_model(cli: str, model_id: str | None) -> str:
        """Route legacy NVIDIA/GPT catalog selections to Codex without writes.

        Only known Codex models and their aliases qualify; an unset NVIDIA
        model continues using the NVIDIA wrapper's configured default.
        """
        if (
            cli == "na"
            and model_option_for("ca", (model_id or "").lstrip("-")) is not None
        ):
            return "ca"
        return cli

    def _agent_model_flag_for(self, cli: str, model_id: str | None) -> str | None:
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

    def _agent_effort_flag_for(self, cli: str, effort: str | None, model: str | None = None) -> str | None:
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
            table = _AGENT_EFFORTS_BY_CLI.get(cli, _AGENT_EFFORTS)
        for label, flag in table:
            if label == effort:
                print(flag)
                return flag
        print(None)
        return None

    def _agent_effort_rows(self) -> tuple[tuple[str, str], ...]:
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
        return _AGENT_EFFORTS_BY_CLI.get(self._agent_cli or "", _AGENT_EFFORTS)

    @staticmethod
    def _resolved_agent_metadata(
        cli: str, model_id: str | None, effort: str | None
    ) -> tuple[str | None, str | None]:
        """Return explicit metadata plus defaults for a configured harness.

        Args:
            cli: Agent harness selected by a note or reusable preset.
            model_id: Explicit stored model identifier, if any.
            effort: Explicit stored reasoning level, if any.

        Returns:
            Explicit metadata, with any missing fixed values supplied without
            persisting a migration to the user's notes document.
        """
        default_model, default_effort = _AGENT_FIXED_DEFAULTS.get(
            cli, (None, None)
        )
        return model_id or default_model, effort or default_effort






    def _apply_compose_agent_preset(self, preset: AgentPreset) -> None:
        """Copy a preset to draft state; persistence happens only on save."""
        self._compose_agent_harness = preset.harness
        model, effort = self._resolved_agent_metadata(
            preset.harness, preset.model, preset.effort
        )
        self._compose_agent_model = model
        self._compose_agent_effort = effort
        self.log_entry("notes_mode.py__apply_compose_agent_preset", preset_id=preset.id)

    def _apply_compose_agent_preset_by_slot(self, slot: int) -> RouteDecision:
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

    def _cycle_compose_model(self, direction: str) -> RouteDecision:
        """Cycle the compose draft's agent model across all providers.

        Alt+K steps to the previous entry and Alt+L to the next entry of the
        same cross-provider :meth:`_model_cycle` the browse list walks
        (including the leading cleared slot), so the note being written gets
        the identical fast model/provider change without opening the Ctrl+U
        preset picker. The draft's reasoning effort is preserved across the
        change via :meth:`_closest_effort_for_model`. Only draft state is
        mutated; persistence happens when the compose is saved.

        Args:
            direction: ``"back"`` (Alt+K) or ``"forward"`` (Alt+L).

        Returns:
            A swallow decision; the compose overlay re-renders immediately.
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

    def _clear_compose_model(self) -> RouteDecision:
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

    def _nudge_compose_reasoning_effort(self, direction: str) -> RouteDecision:
        """Nudge the compose draft's reasoning effort up or down a rung.

        Alt+, lowers the effort one supported rung and Alt+. raises it,
        mirroring the browse-list nudge. A configured draft uses the selected
        model's catalog ladder (models without reasoning control are a logged
        no-op); an unconfigured draft uses the full canonical ladder. Raising
        from empty lands on the bottom rung and lowering the bottom rung
        clears the setting, exactly like the browse-list behavior. Only draft
        state is mutated; persistence happens when the compose is saved.

        Args:
            direction: ``"up"`` (Alt+.) or ``"down"`` (Alt+,).

        Returns:
            A swallow decision; the compose overlay re-renders immediately.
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
            ladder = list(_REASONING_EFFORT_LEVELS)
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

    @staticmethod
    def _note_matches_agent_preset(entry: NoteEntry, preset: AgentPreset) -> bool:
        """Return whether a note's stored agent fields match a catalog preset."""
        return (
            entry.agent_harness == preset.harness
            and entry.agent_model == preset.model
            and entry.agent_effort == preset.effort
        )

    def _apply_agent_preset_by_slot(self, slot: int) -> RouteDecision:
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


    def _live_agent_model_for_entry(self, entry: NoteEntry | None) -> str | None:
        """Return a cached pane-observed model without probing tmux on input."""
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

    def _skip_selected_provider(self, direction: str) -> RouteDecision:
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

    def _note_has_full_agent_config(self, index: int) -> bool:
        """Return whether the note at ``index`` carries a complete agent config.

        Launchers without model or effort menus (``ga``, ``cla``, ``qa``,
        ``oa``, ...) need only a harness. Others need the harness plus either
        a model or an effort (some expose one menu but not the other).

        Args:
            index: Unified browse-list index of the note.

        Returns:
            True when the note can be sent without opening the selector.
        """
        return self._entry_has_full_agent_config(self._entry_at_unified_index(index))

    def _entry_has_full_agent_config(self, entry: NoteEntry | None) -> bool:
        """Return whether ``entry`` carries a complete agent config.

        Same rules as :meth:`_note_has_full_agent_config`, keyed by entry so
        the multi-select send can test notes without a display index.
        """
        if entry is None or not entry.agent_harness:
            return False
        cli = entry.agent_harness
        # These wrappers own their default model, so harness-only notes are
        # launchable without requiring stored model metadata.
        if cli in {"ga", "oa", "qa", "na"} and entry.agent_model is None:
            return True
        if cli not in _AGENT_MODELS and cli not in _AGENT_EFFORT_CLIS:
            return True
        return bool(entry.agent_model) or bool(entry.agent_effort)

    def _catalog_options_for(self, cli: str) -> tuple[ModelOption, ...]:
        """Return static and refreshed rows for one harness."""
        return merge_discovered_options(
            cli, self._model_catalog_discovered.get(cli, ())
        )

    def _enabled_catalog_options(self, cli: str) -> tuple[ModelOption, ...]:
        """Return the currently visible model rows for one harness."""
        return self.model_catalog_preferences.enabled_options(
            cli, self._catalog_options_for(cli)
        )

    def _skip_compose_provider(self, direction: str) -> RouteDecision:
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

    def _begin_agent_preset_editor(self, preset: AgentPreset | None) -> None:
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
            (i for i, (_, cli) in enumerate(_AGENT_CLIS) if cli == self._agent_cli), 0
        )
        self._agent_stage = "cli"
        self.mode = "agent"
        self.overlay.update(self._render_agent_menu())

    def _save_agent_preset(self) -> RouteDecision:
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

    def _save_note_agent_config(self) -> RouteDecision:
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
            night_mode=_UNSET,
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

    def _clear_agent_config_state(self) -> None:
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

    def _show_agent_config_saved(
        self, cli: str, model_id: str | None, effort: str | None
    ) -> None:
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

    def _persist_agent_project_pick(self, project_id: str) -> bool:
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

    def _agent_options(self) -> tuple[tuple[str, str], ...]:
        """Return the (label, value) rows of the current agent menu stage."""
        if self._agent_stage == "project":
            return tuple((p.name, p.id) for p in self._agent_projects)
        if self._agent_stage == "cli":
            return _AGENT_CLIS
        if self._agent_stage == "model":
            return self._agent_model_options(self._agent_cli or "")
        return self._agent_effort_rows()

    def _advance_agent_stage(self, options: tuple[tuple[str, str], ...]) -> RouteDecision:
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
            if value in _AGENT_EFFORT_CLIS and len(model_options) == 1:
                self._agent_stage = "effort"
                effort_options = self._agent_effort_rows()
                self._agent_cursor = 0
                if len(effort_options) == 1:
                    self._agent_effort_flag = effort_options[0][1]
                    return self._finish_agent_stage()
                self.overlay.update(self._render_agent_menu())
                return False, None, None
            if value in _AGENT_EFFORT_CLIS and not model_options:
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
            if self._agent_cli in _AGENT_EFFORT_CLIS:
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

    def _finish_agent_stage(self) -> RouteDecision:
        """Launch (send mode) or persist (config mode) at the final stage.

        The agent selector is shared by the send-to-agent flow and the per-note
        configuration editor; this decides which one the current run is. Config
        mode (``_agent_config_store`` set) writes the resolved harness/model/
        effort back onto the note and returns to the list; otherwise the picked
        command is launched in the resolved repo.

        Returns:
            A route decision swallowing the key.
        """
        if self._agent_config_store is not None:
            return self._save_note_agent_config()
        if self._agent_preset_mode:
            return self._save_agent_preset()
        return self._launch_agent()

    def _retreat_agent_stage(self) -> RouteDecision:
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
