"""Note attribute toggles: chronotype sort bands, bench reveal, per-note
notification/night-mode/priority/chronotype toggles, and marked-note sweeps.

Mixed into :class:`NotesModeController`; every method here needs the
controller's store, selection, and overlay helpers.
"""

from __future__ import annotations

import sys
from ..native import review_module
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
        Parameters: self - notes controller; sweep_code - held key or None.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> sweep_code={sweep_code}", file=sys.stderr)
        review_module().edit_attribute(self, "bell", None, sweep_code)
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
        review_module().edit_attribute(self, "night_mode", None, sweep_code)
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
        Parameters: self - notes controller; sweep_code - held key or None.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> sweep_code={sweep_code}", file=sys.stderr)
        denied = review_module().edit_attribute(self, "cannot_one_agent", None, sweep_code)
        result = self._show_cannot_one_override_popup() if denied else (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _set_selected_priority(
        self, priority: str, sweep_code: int | None = None
    ) -> RouteDecision:
        """Set the selected active note's priority, or clear it on a repeat press.
        Parameters: self - notes controller; priority - requested priority; sweep_code - held key or None.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> priority={priority} sweep_code={sweep_code}", file=sys.stderr)
        review_module().edit_attribute(self, "priority", priority, sweep_code)
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _cycle_selected_chronotype(self) -> RouteDecision:
        """Step the selected active note through the chronotype bands.
        Parameters: self - notes controller.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        review_module().edit_attribute(self, "chronotype", CHRONOTYPES, None)
        result = (False, None, None)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _apply_to_marked(
        self, kind: str, value: object, skip_id: str
    ) -> None:
        """Converge every other marked note on the cursor note's new state.
        Parameters: self - notes controller; kind - attribute to apply; value - target attribute state; skip_id - already edited note.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> kind={kind} value=<private> skip_id=<private>", file=sys.stderr)
        result = review_module().apply_marked(self, kind, value, skip_id)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

    def _apply_sweep(self, is_history: bool) -> None:
        """Replicate the armed hold-to-sweep state onto the selected note.
        Parameters: self - notes controller; is_history - whether browsing history.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> is_history={is_history}", file=sys.stderr)
        result = review_module().sweep_attribute(self, is_history)
        if rendering_diagnostics_enabled():
            print(result, file=sys.stderr)
        return result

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
        Parameters: self - notes controller; entries - section notes.
        Returns: visible section notes.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private> entries=<private>", file=sys.stderr)
        result = review_module().visible_notes(self, entries)
        if rendering_diagnostics_enabled():
            print("result=<private notes>", file=sys.stderr)
        return result

    def _toggle_selected_bench(self) -> RouteDecision:
        """Bench or un-bench the selected active note (F6).
        Parameters: self - notes controller.
        Returns: the handled key decision.
        """
        if rendering_diagnostics_enabled():
            print(f"self=<private>", file=sys.stderr)
        review_module().edit_attribute(self, "bench", None, None)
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

    def _close_selected_bench_window(self, note_id: str) -> None:
        """Close the live window for a newly benched note if the provider finds one.
        Parameters: self - notes controller; note_id - stable note identifier.
        Returns: None.
        """
        if rendering_diagnostics_enabled():
            print("self=<controller> note_id=<private>", file=sys.stderr)
        if self._live_tmux_provider is not None:
            try:
                tmux_name = self._live_tmux_provider(note_id)
            except Exception as error:
                self.logger.warn("notes_mode.py:bench_window_tmux_lookup_failed", note_id=note_id, error=str(error))
            else:
                if tmux_name:
                    self._close_benched_window(note_id, tmux_name)
        if rendering_diagnostics_enabled():
            print(None, file=sys.stderr)
