"""Note attribute toggles: chronotype sort bands, bench reveal, per-note
notification/night-mode/priority/chronotype toggles, and marked-note sweeps.

Mixed into :class:`NotesModeController`; every method here needs the
controller's store, selection, and overlay helpers.
"""

from __future__ import annotations

import sys
from .notes_mode_rendering_constants import rendering_diagnostics_enabled
from datetime import (
    datetime,
)
from ..notes.notes_store import (
    CHRONOTYPES,
    NoteEntry,
    current_chronotype,
)
from ..overlay.notes_display import (
    BENCH_FOOTER_MARKER,
)
from .notes_mode_constants import (
    RouteDecision,
)


class NotesAttributesMixin:
    """Marking, sorting, and per-note attribute mutation for the notes overlay."""

    def _chronotype_sort_now(self) -> datetime:
        """Return the moment the chronotype sort orders around.

        Split out from :func:`datetime.now` so the ordering has one clock the
        badge, the log line and the sort itself all share, and so tests can pin
        the band by replacing this hook instead of freezing global time.
        Parameters: self - notes controller.
        Returns: local sort time.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        result = datetime.now()
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _current_sort_band(self) -> str:
        """Return the energy band the chronotype sort currently leads with.
        Parameters: self - notes controller.
        Returns: current energy band.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        result = current_chronotype(self._chronotype_sort_now())
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _toggle_chronotype_sort(self) -> RouteDecision:
        """Toggle the chronotype sort on the list that is already on screen.

        F11 is the energy-level counterpart of F10 and behaves the same way: no
        menu, no view change. It flips ``self._chronotype_sort``, which
        re-orders each section so the notes suiting the current part of the day
        lead, followed by the neighbouring bands and finally the notes with no
        band set (see :func:`notes_store.sort_by_chronotype`). Sections, counts
        and headers are untouched. The two sorts are mutually exclusive, so
        turning this one on clears the last-edited sort rather than stacking an
        ambiguous ordering. The state is persisted, so the list comes back in
        the same order after a restart.
        Parameters: self - notes controller.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        self.log_entry("notes_mode.py_toggle_chronotype_sort")
        self._pending_delete = None
        self._pending_paste = None
        self._pending_prompt_copy = None
        self._hide_confirm_popup()
        self._chronotype_sort = not self._chronotype_sort
        if self._chronotype_sort:
            self._last_edited_sort = False
        self._persist_chronotype_sort()
        self.cursor = 0
        self._reload_active_lists()
        self.overlay.update(self._render_view())
        band = self._current_sort_band()
        self.logger.info(
            "notes_mode.py:_toggle_chronotype_sort",
            enabled=self._chronotype_sort,
            band=band,
            list_kind=self.list_kind,
        )
        print(
            "§ chronotype sort "
            + (f"on — {band} first" if self._chronotype_sort else "off")
            + " (F11 toggles)."
        )
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _read_persisted_chronotype_sort(self) -> bool:
        """Return the stored F11 sort state, defaulting to off.

        A store that predates the chronotype sort (or a read failure mid
        migration) must never keep the browse list from opening, so any problem
        degrades to the normal ordering.
        Parameters: self - notes controller.
        Returns: whether the flag is enabled.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        reader = getattr(self.store, "read_chronotype_sort", None)
        if reader is None:
            result = False
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        try:
            result = bool(reader())
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        except (OSError, ValueError) as error:
            self.log_entry(
                "notes_mode.py__read_persisted_chronotype_sort", error=str(error)
            )
            result = False
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result

    def _persist_chronotype_sort(self) -> None:
        """Write the current F11 sort state so it survives a restart.

        Persisting is best effort: a failed write only costs the sort state on
        the next start and must not break the toggle the user just pressed.
        Parameters: self - notes controller.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        writer = getattr(self.store, "write_chronotype_sort", None)
        if writer is None:
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        try:
            writer(self._chronotype_sort)
        except (OSError, ValueError) as error:
            self.log_entry("notes_mode.py__persist_chronotype_sort", error=str(error))
        if rendering_diagnostics_enabled():
            print(None, file=sys.stderr)

    def _toggle_selected_notification(
        self, sweep_code: int | None = None
    ) -> RouteDecision:
        """Toggle the selected active note's bell and refresh the JSON-backed view.

        The list re-renders but the cursor stays on the same list row it was
        on before the toggle; the note's row may jump elsewhere as the list
        re-sorts, and the selection follows the row, not the note.
        Parameters: self - notes controller; sweep_code - held key or None.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> sweep_code={sweep_code}", file=sys.stderr)
        if not self.notes:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        source = self._active_store_for_cursor()
        if sweep_code is not None:
            source.begin_sync_batch()
            self._sweep_batch_open = True
        source.toggle_notification_at(self._store_index(index))
        self._apply_to_marked("bell", not target.notify, skip_id=target.id)
        if sweep_code is not None:
            self._sweep_code = sweep_code
            self._sweep_action = ("bell", not target.notify)
        self._reload_preserving_selection()
        self.overlay.update(self._render_view())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _toggle_selected_night_mode(
        self, sweep_code: int | None = None
    ) -> RouteDecision:
        """Toggle autonomous night mode on the selected active note and re-render.
        Parameters: self - notes controller; sweep_code - held key or None.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> sweep_code={sweep_code}", file=sys.stderr)
        if not self.notes:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        source = self._active_store_for_cursor()
        if sweep_code is not None:
            source.begin_sync_batch()
            self._sweep_batch_open = True
        source.toggle_night_mode_at(self._store_index(index))
        self._apply_to_marked("night_mode", not target.night_mode, skip_id=target.id)
        if sweep_code is not None:
            self._sweep_code = sweep_code
            self._sweep_action = ("night_mode", not target.night_mode)
        self._reload_active_selection(target.id)
        self.overlay.update(self._render_view())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _project_cannot_one_agent(self, project_id: str | None) -> bool:
        """Return whether a project id carries the cannot-one-agent default.
        Parameters: self - notes controller; project_id - optional project identifier.
        Returns: whether the flag is enabled.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> project_id=<private>", file=sys.stderr)
        if not project_id:
            result = False
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        for project in getattr(self, "_projects", None) or ():
            if project.id == project_id:
                result = bool(project.cannot_one_agent)
                if rendering_diagnostics_enabled():
                    print(result, file=sys.stderr)
                return result
        # Cache may be stale outside the project menu; read once.
        for project in self.store.read_projects():
            if project.id == project_id:
                result = bool(project.cannot_one_agent)
                if rendering_diagnostics_enabled():
                    print(result, file=sys.stderr)
                return result
        result = False
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _effective_cannot_one_agent(self, entry) -> bool:
        """Return whether a note is marked cannot-one (per-note or project default).
        Parameters: self - notes controller; entry - selected note.
        Returns: whether the flag is enabled.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> entry=<private>", file=sys.stderr)
        if entry is None:
            result = False
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        if getattr(entry, "cannot_one_agent", False):
            result = True
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        result = self._project_cannot_one_agent(getattr(entry, 'project', None))
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _show_cannot_one_override_popup(self) -> RouteDecision:
        """Show a silent centered popup: project default blocks per-note change.

        Dismissed by the next key (same family as reset-schedule warnings).
        Parameters: self - notes controller.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        message = (
            "⚠ cannot change mark — overridden by the project default "
            "(Ctrl+X in the projects menu)"
        )
        self._pending_reset_warning = message
        self.log_entry("notes_mode.py__cannot_one_override_blocked")
        if self.confirm_overlay is not None:
            self._show_confirmation_popup(message)
        elif self.active:
            self.overlay.update(self._render_view())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _toggle_selected_cannot_one_agent(
        self, sweep_code: int | None = None
    ) -> RouteDecision:
        """Toggle the "cannot be done with one agent" mark and re-render.

        When set, send-to-agent paths arm a danger-red confirmation before
        launching. The flag is additive metadata only (see AGENTS.md). Notes
        whose project carries the same default cannot be toggled; a silent
        popup explains the override.
        Parameters: self - notes controller; sweep_code - held key or None.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> sweep_code={sweep_code}", file=sys.stderr)
        if not self.notes:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        if self._project_cannot_one_agent(target.project):
            result = self._show_cannot_one_override_popup()
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        source = self._active_store_for_cursor()
        if sweep_code is not None:
            source.begin_sync_batch()
            self._sweep_batch_open = True
        new_value = not target.cannot_one_agent
        source.toggle_cannot_one_agent_at(self._store_index(index))
        self._apply_to_marked("cannot_one_agent", new_value, skip_id=target.id)
        if sweep_code is not None:
            self._sweep_code = sweep_code
            self._sweep_action = ("cannot_one_agent", new_value)
        self.log_entry(
            "notes_mode.py__toggle_selected_cannot_one_agent",
            note_id=target.id,
            cannot_one_agent=new_value,
        )
        self._reload_active_selection(target.id)
        self.overlay.update(self._render_view())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _set_selected_priority(
        self, priority: str, sweep_code: int | None = None
    ) -> RouteDecision:
        """Set the selected active note's priority, or clear it on a repeat press.

        The list re-sorts and re-renders immediately, but the cursor stays on
        the same list row it occupied before the change. The note being edited
        may move to a new position as the list re-sorts; the selection follows
        the row, not the note, so the user keeps their place in the list.
        Parameters: self - notes controller; priority - requested priority; sweep_code - held key or None.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> priority={priority} sweep_code={sweep_code}", file=sys.stderr)
        if not self.notes:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        new_priority = None if target.priority == priority else priority
        self.log_entry(
            "notes_mode.py__set_selected_priority",
            note_id=target.id,
            priority=new_priority,
        )
        source = self._active_store_for_cursor()
        if sweep_code is not None:
            source.begin_sync_batch()
            self._sweep_batch_open = True
        source.set_priority_at(self._store_index(index), new_priority)
        self._apply_to_marked("priority", new_priority, skip_id=target.id)
        if sweep_code is not None:
            self._sweep_code = sweep_code
            self._sweep_action = ("priority", new_priority)
        self._reload_preserving_selection()
        self.overlay.update(self._render_view())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _cycle_selected_chronotype(self) -> RouteDecision:
        """Step the selected active note through the chronotype bands.

        Each F5 press advances the note one band in day order — morning →
        midday → night — and the press after ``night`` clears the
        band back to "anytime" (``None``), so the key both sets and unsets
        without a submenu. The chronotype is a preference only: storing it never
        schedules, notifies or moves the note, it only feeds the chronotype
        sort and the badge in the list. With a multi-selection active the
        resulting band is copied onto every marked note, matching how priority
        and the other metadata hotkeys converge a selection.
        Parameters: self - notes controller.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        if not self.notes:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        source = self._active_store_for_cursor()
        if source is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        cycle: tuple[str | None, ...] = CHRONOTYPES + (None,)
        current = target.chronotype if target.chronotype in CHRONOTYPES else None
        new_chronotype = cycle[(cycle.index(current) + 1) % len(cycle)]
        self.log_entry(
            "notes_mode.py__cycle_selected_chronotype",
            note_id=target.id,
            chronotype=new_chronotype,
        )
        source.set_chronotype_at(self._store_index(index), new_chronotype)
        self._apply_to_marked("chronotype", new_chronotype, skip_id=target.id)
        # Under the chronotype sort a re-banded note jumps to another group,
        # so follow it by id instead of holding the row position.
        self._reload_active_selection(target.id)
        self.overlay.update(self._render_view())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _apply_to_marked(
        self, kind: str, value: object, skip_id: str
    ) -> None:
        """Converge every other marked note on the cursor note's new state.

        With a multi-selection active, an attribute edit (H/M/L priority,
        bell, night mode) applies to the whole selection, not just the cursor
        row. The cursor note's resulting state is the source of truth: every
        other marked note is *set* to that state rather than toggled, so a
        mixed selection ends up uniform instead of flipping each note its own
        way.

        The metadata kinds converge the same way. ``"tags"`` copies the whole
        resulting tag list, and ``"agent"`` copies the harness/model pair with
        the effort re-clamped per note so a model without reasoning control
        never acquires an invalid rung. ``"effort"`` copies only the effort,
        again clamped against each note's own model, so marked notes on models
        that cannot express the cursor's rung land on their nearest one instead
        of being skipped.
        Parameters: self - notes controller; kind - attribute to apply; value - target attribute state; skip_id - already edited note.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> kind={kind} value=<private> skip_id=<private>", file=sys.stderr)
        if not self._marked_ids:
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        for note_id in self._marked_ids:
            if note_id == skip_id:
                continue
            store = self._store_for_note_id(note_id)
            if store is None:
                continue
            entry = None
            store_index = None
            for candidate_index, candidate in enumerate(
                store.read_entries_sorted()
            ):
                if candidate.id == note_id:
                    entry, store_index = candidate, candidate_index
                    break
            if entry is None or store_index is None:
                continue
            if kind == "priority" and entry.priority != value:
                store.set_priority_at(store_index, value)
            elif kind == "chronotype" and entry.chronotype != value:
                store.set_chronotype_at(store_index, value)
            elif kind == "bell" and entry.notify != value:
                store.toggle_notification_at(store_index)
            elif kind == "night_mode" and entry.night_mode != value:
                store.toggle_night_mode_at(store_index)
            elif kind == "cannot_one_agent" and entry.cannot_one_agent != value:
                if self._project_cannot_one_agent(entry.project):
                    continue
                store.toggle_cannot_one_agent_at(store_index)
            elif kind == "pin" and entry.pinned != value:
                store.toggle_pin_at(store_index)
            elif kind == "tags" and set(entry.tags) != set(value or []):
                store.set_tags_at(store_index, list(value or []))
            elif kind == "tag_toggle":
                tag_id, remove = value
                if remove:
                    new_tags = [t for t in entry.tags if t != tag_id]
                elif tag_id in entry.tags:
                    new_tags = list(entry.tags)
                else:
                    new_tags = [*entry.tags, tag_id]
                if new_tags == list(entry.tags):
                    continue
                store.set_tags_at(store_index, new_tags)
            elif kind in ("agent", "effort"):
                if kind == "agent":
                    harness, model, effort = value
                else:
                    harness, model = entry.agent_harness, entry.agent_model
                    effort = value
                effort = self._closest_effort_for_model(model, harness, effort)
                if (
                    entry.agent_harness == harness
                    and entry.agent_model == model
                    and entry.agent_effort == effort
                ):
                    continue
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
                "notes_mode.py__apply_to_marked",
                note_id=note_id,
                kind=kind,
                value=value,
            )
        if rendering_diagnostics_enabled():
            print(None, file=sys.stderr)

    def _apply_sweep(self, is_history: bool) -> None:
        """Replicate the armed hold-to-sweep state onto the selected note.

        Called after ↑/↓ moved the selection while a priority/bell/project key
        is still held. Notes already in the target state are left untouched so
        sweeping over them is idempotent.
        Parameters: self - notes controller; is_history - whether browsing history.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> is_history={is_history}", file=sys.stderr)
        if self._sweep_action is None or is_history or not self.notes:
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        source = self._active_store_for_cursor()
        kind, value = self._sweep_action
        if kind == "priority" and target.priority != value:
            source.set_priority_at(self._store_index(index), value)
        elif kind == "bell" and target.notify != value:
            source.toggle_notification_at(self._store_index(index))
        elif kind == "project" and target.project != value:
            source.set_project_at(self._store_index(index), value)
        elif kind == "pin" and target.pinned != value:
            source.toggle_pin_at(self._store_index(index))
        elif kind == "night_mode" and target.night_mode != value:
            source.toggle_night_mode_at(self._store_index(index))
        elif kind == "cannot_one_agent" and target.cannot_one_agent != value:
            if self._project_cannot_one_agent(target.project):
                result = None
                if rendering_diagnostics_enabled():
                    print(result, file=sys.stderr)
                return result
            source.toggle_cannot_one_agent_at(self._store_index(index))
        else:
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        self.log_entry(
            "notes_mode.py__apply_sweep", note_id=target.id, kind=kind, value=value
        )
        if kind == "pin":
            # Pin re-sorts the swept note away; dragging the caret after it
            # would derail the sweep the user is still steering with ↑/↓.
            self._reload_active_keeping_cursor()
        else:
            self._reload_active_selection(target.id)
        if rendering_diagnostics_enabled():
            print(None, file=sys.stderr)

    def _clear_sweep(self) -> None:
        """Disarm hold-to-sweep and flush its batched git commit on release.
        Parameters: self - notes controller.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        self._sweep_code = None
        self._sweep_action = None
        # Only close a batch this sweep opened. Ending unconditionally would
        # pop the session-wide batch from reset() and run the commit+push
        # synchronously on the hotkey thread — the exact lag the background
        # session flush exists to avoid.
        if self._sweep_batch_open:
            self._sweep_batch_open = False
            self.store.end_sync_batch()
        if rendering_diagnostics_enabled():
            print(None, file=sys.stderr)

    def _exclude_benched(self, entries: list[NoteEntry]) -> list[NoteEntry]:
        """Drop benched notes from one already-filtered active section.

        This is the single place the bench becomes invisible. Because it runs
        inside :meth:`_reload_active_lists`, every consumer downstream — the
        unified browse list, the section counts and headers, cursor navigation,
        and the Ctrl+Shift+R batch — sees a list that simply does not contain
        the benched notes, with no extra index arithmetic anywhere.
        Parameters: self - notes controller; entries - section notes.
        Returns: visible section notes.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> entries=<private>", file=sys.stderr)
        visible = [entry for entry in entries if not entry.benched]
        benched = len(entries) - len(visible)
        self._benched_total += benched
        if self.bench_revealed:
            result = entries
            if rendering_diagnostics_enabled():
                print("result=<private notes>", file=sys.stderr)
            return result
        self._benched_hidden += benched
        result = visible
        if rendering_diagnostics_enabled():
            print("result=<private notes>", file=sys.stderr)
        return result

    def _toggle_selected_bench(self) -> RouteDecision:
        """Bench or un-bench the selected active note (F6).

        Benching keeps the note in its own collection with its session, agent
        and schedule intact; it only leaves the visible list (and the
        Ctrl+Shift+R launch batch) until it is called back in. Only offered on
        the active list — history and done notes have nothing to sideline.
        Parameters: self - notes controller.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        if not self.notes:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        source = self._active_store_for_cursor()
        if source is None:
            result = (False, None, None)
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        new_benched = not target.benched
        self.log_entry(
            "notes_mode.py__toggle_selected_bench",
            note_id=target.id,
            benched=new_benched,
        )
        source.toggle_benched_at(self._store_index(index))
        if new_benched and self._live_tmux_provider is not None:
            try:
                tmux_name = self._live_tmux_provider(target.id)
            except Exception as error:  # pragma: no cover - monitor boundary
                self.logger.warn(
                    "notes_mode.py:bench_window_tmux_lookup_failed",
                    note_id=target.id,
                    error=str(error),
                )
            else:
                if tmux_name:
                    self._close_benched_window(target.id, tmux_name)
        # A newly benched note vanishes from the list unless the bench is open,
        # so keep the cursor on the row rather than chasing the note away.
        if new_benched and not self.bench_revealed:
            self._reload_preserving_selection()
        else:
            self._reload_active_selection(target.id)
        self.overlay.update(self._render_view())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _toggle_bench_reveal(self) -> RouteDecision:
        """Show or re-hide the benched notes in every active section (F7).

        Revealing is display-only: benched notes stay excluded from the
        Ctrl+Shift+R launch batch even while they are on screen.
        Parameters: self - notes controller.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        self.bench_revealed = not self.bench_revealed
        self.log_entry(
            "notes_mode.py__toggle_bench_reveal",
            revealed=self.bench_revealed,
        )
        self._persist_bench_reveal()
        self._reload_preserving_selection()
        self.overlay.update(self._render_view())
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _read_persisted_bench_reveal(self) -> bool:
        """Return the stored F7 reveal state, defaulting to hidden.

        A store that predates the bench (or a read failure on a store that is
        still being migrated) must never keep the browse list from opening, so
        any problem degrades to the hidden default.
        Parameters: self - notes controller.
        Returns: whether the flag is enabled.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        reader = getattr(self.store, "read_bench_revealed", None)
        if reader is None:
            result = False
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        try:
            result = bool(reader())
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        except (OSError, ValueError) as error:
            self.log_entry("notes_mode.py__read_persisted_bench_reveal", error=str(error))
            result = False
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result

    def _persist_bench_reveal(self) -> None:
        """Write the current F7 reveal state so it survives a restart.

        Persisting is best effort: a failed write only costs the reveal state
        on the next start and must not break the toggle the user just pressed.
        Parameters: self - notes controller.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        writer = getattr(self.store, "write_bench_revealed", None)
        if writer is None:
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        try:
            writer(self.bench_revealed)
        except (OSError, ValueError) as error:
            self.log_entry("notes_mode.py__persist_bench_reveal", error=str(error))
        if rendering_diagnostics_enabled():
            print(None, file=sys.stderr)

    def _bench_footer_line(self) -> str | None:
        """Return the small bench indicator shown under the In Progress block.

        The count is always reported — revealed or not — so the sidelined pile
        never becomes invisible bookkeeping. The line carries
        :data:`BENCH_FOOTER_MARKER` so the GTK boundary paints the whole row in
        the dim status grey instead of ordinary note-text white.
        Parameters: self - notes controller.
        Returns: bench hint or None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        if self._benched_total <= 0:
            result = None
            if rendering_diagnostics_enabled():
                print(result, file=sys.stderr)
            return result
        noun = "task" if self._benched_total == 1 else "tasks"
        if self.bench_revealed:
            hint = f"{self._benched_total} benched {noun} shown — F7 hides them (F6 un-benches)"
        else:
            hint = f"{self._benched_total} benched {noun} — F7 shows them"
        result = f'{BENCH_FOOTER_MARKER}   🪑 {hint}'
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result
