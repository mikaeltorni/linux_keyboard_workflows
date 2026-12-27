"""Browse-list filtering, search, and browse-overlay navigation for notes mode.

Splits the browse subsystem out of :mod:`notes_mode`: the filter draft/apply/
persist cycle, the ``/`` search overlay, workspace filtering, and the
hold-to-move browse navigation plus the overlay suppress/restore helpers used
around external edits.  :class:`NotesBrowseMixin` carries no state of its own —
it is mixed into ``NotesModeController``, which owns every attribute it reads.
"""

from __future__ import annotations

from .. import native

import sys
import time
from datetime import datetime, timezone

from evdev import ecodes

from ..notes.browse_filter import (
    FILTER_NONE,
    BrowseFilterState,
    any_filter_active,
    filter_browse_entries,
)
from ..notes.notes_store import (
    NoteEntry,
    sort_by_chronotype,
    sort_by_last_edited,
)
from ..notes import trello_sync
from ..notes.trello_config import TrelloBinding, binding_for_workspace
from ..notes.workspace_runtime import current_workspace
from .model_catalog import MODEL_CATALOGS
from .notes_keymap import TODO_DONE_KEYCODE
from .notes_mode_agent_config import (
    _AGENT_EFFORTS,
    _AGENT_FIXED_DEFAULTS,
    _AGENT_MODEL_EFFORTS,
)
from .notes_mode_constants import (
    _AGENT_CLIS,
    PAGE_SIZE,
    _normalize,
    RouteDecision,
)


_api = sys.modules[__name__]


class NotesBrowseMixin:
    """Browse-list filters, search, and browse-overlay navigation."""

    # Repeat guard for browse movement keys mirrored by multiple grabbed
    # interfaces: a second device may echo the same physical press.
    _BROWSE_MOVE_COOLDOWN_S = 0.28
    # Second grabbed interface may mirror the same physical key only in this
    # window after the first press; later value-1 spam does not raise depth.
    _BROWSE_MOVE_MULTI_DEVICE_JOIN_S = 0.05

    def _resume_browse_overlay(self) -> None:
        """Re-allow browse overlay UPDATEs when notes mode opens.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().overlay_updates(self, True)
        print(None)

    def _trello_binding(self, workspace: int | None = None) -> TrelloBinding | None:
        """Return the Trello board bound to a desktop workspace.

        Parameters: self - controller; workspace - workspace number.
        Returns: workspace binding if available.
        """
        print(f"self={object.__repr__(self)} workspace={workspace}")
        result = native.review_module().board_binding(self, _api, workspace)
        print("result=<private>")
        return result

    def _trello_entries(self, *, done: bool = False) -> list[NoteEntry]:
        """Mirror the bound board's cards as ephemeral notes for the browse list.

        The cards are never written to ``notes.json``: they are rebuilt from the
        cached board snapshot on every reload, so the shared document (and the
        git-tracked configuration) stays free of Trello content.

        Parameters: self - controller; done - completed cards.
        Returns: matching note rows.
        """
        print(f"self={object.__repr__(self)} done={done}")
        result = native.review_module().board_rows(self, _api, done)
        print("result=<private>")
        return result

    def _suppress_browse_overlay(self) -> None:
        """Drop stray browse UPDATEs after an intentional close hide.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().overlay_updates(self, False)
        print(None)

    def _suspend_browse_for_external_edit(self) -> None:
        """Hide the browse UI and release keyboard/wheel capture for VS Code.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().external_browse(self, False)
        print(None)

    def _restore_browse_after_external_edit_failure(self) -> None:
        """Bring the browse list back when a Ctrl+Shift+E round-trip fails.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().external_browse(self, True)
        print(None)

    def _is_browse_collection_move_key(
        self,
        code: int,
        *,
        shift_down: set[int],
        ctrl_down: bool,
        alt_down: bool,
    ) -> bool:
        """Return whether ``code`` changes note collection membership in browse.

        Parameters: self - controller; code - evdev key; shift_down - held Shift keys; ctrl_down - Ctrl state; alt_down - Alt state.
        Returns: whether the key moves a note.
        """
        print(f"self={object.__repr__(self)} code={code} shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down}")
        result = native.review_module().collection_key(self, code, bool(shift_down), ctrl_down, alt_down, ecodes, TODO_DONE_KEYCODE)
        print(result)
        return result

    def _note_browse_move_press(self, code: int) -> bool:
        """Register a value-1 press for a collection-moving browse key.

        Parameters: self - controller; code - evdev key.
        Returns: whether the move is suppressed.
        """
        print(f"self={object.__repr__(self)} code={code}")
        result = native.review_module().browse_press(self, code, time.monotonic(), False)
        print(result)
        return result

    def _note_browse_move_repeat(self, code: int) -> None:
        """Treat value-2 as proof the key is still down after a partial release.

        Parameters: self - controller; code - evdev key.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} code={code}")
        native.review_module().browse_press(self, code, time.monotonic(), True)
        print(None)

    def _note_browse_move_release(self, code: int) -> None:
        """Drop one unmatched press; clear the latch only when depth hits zero.

        Parameters: self - controller; code - evdev key.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} code={code}")
        native.review_module().browse_release(self, code)
        print(None)

    def _clear_browse_move_hold_state(self) -> None:
        """Reset single-fire latch/cooldown state for collection-moving keys.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().browse_release(self)
        print(None)

    def _esc_close_active_browse(self) -> RouteDecision:
        """Close the main active browse list — the Esc path users expect.

        Ctrl+Shift+E save uses this same helper so VS Code return closes the session
        identically to pressing Esc in the browse menu.

        Parameters: self - controller.
        Returns: routing decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().draft_navigation(self)
        print("result=<private>")
        return result

    def _refresh_live_browse_ticks(self) -> None:
        """Re-render browse rows whose Sch: or agent elapsed prefixes use wall-clock time.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().browse_tick(self)
        print(None)

    def _browse_from_compose(self, from_top: bool) -> RouteDecision:
        """Open the browse list from compose while holding the current draft.

        Parameters: self - controller; from_top - start at newest row.
        Returns: routing decision for the triggering key.
        """
        print(f"self={object.__repr__(self)} from_top={from_top}")
        self.log_entry("notes_mode.py__browse_from_compose", from_top=from_top)
        result = native.review_module().draft_navigation(self, from_top)
        print("result=<private>")
        return result

    def _filter_entries(
        self,
        entries: list[NoteEntry],
        *,
        preserve_due_notifications: bool = False,
    ) -> list[NoteEntry]:
        """Filter one active section, then apply the current list ordering.

        This is the single boundary every active section (in progress,
        scheduled, todo, blocked) passes through in :meth:`_reload_active_lists`,
        so it is where the F10 last-edited sort is applied. Because each section
        is filtered and ordered separately, the sort re-orders rows *within* a
        section only — notes never move between sections and the section counts
        and headers are unaffected.

        Parameters: self - controller; entries - note rows; preserve_due_notifications - include due reminders.
        Returns: matching note rows.
        """
        print(f"self={object.__repr__(self)} entries=<private> preserve_due_notifications={preserve_due_notifications}")
        result = native.review_module().ordered_notes(self, _api, entries, preserve_due_notifications)
        print("result=<private>")
        return result

    def _apply_browse_filters(
        self,
        entries: list[NoteEntry],
        *,
        preserve_due_notifications: bool = False,
    ) -> list[NoteEntry]:
        """Restrict active-list entries to the active browse filters.

        Ctrl+F deliberately bypasses the S browse filter and searches every
        non-daily active entry. Clearing the query restores the S-filtered view.
        When ``preserve_due_notifications`` is true, enabled, unacknowledged
        notifications whose trigger time has passed remain visible even if the
        browse filters exclude them.

        Parameters: self - controller; entries - note rows; preserve_due_notifications - include due reminders.
        Returns: matching note rows.
        """
        print(f"self={object.__repr__(self)} entries=<private> preserve_due_notifications={preserve_due_notifications}")
        result = native.review_module().filter_notes(self, _api, entries, False, preserve_due_notifications)
        print("result=<private>")
        return result

    def _any_filter_active(self) -> bool:
        """Return whether any browse-list filter dimension is active.

        Parameters: self - controller.
        Returns: whether the predicate matches.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().filters_active(self, _api)
        print(result)
        return result

    def _active_filter_label(self, *, include_projects: bool = True) -> str | None:
        """Return a readable summary of the active filter dimensions.

        Parameters: self - controller; include_projects - show project labels.
        Returns: active label if any.
        """
        print(f"self={object.__repr__(self)} include_projects={include_projects}")
        result = native.review_module().filter_label(self, _api, include_projects)
        print("result=<private>")
        return result

    def _toggle_search(self) -> RouteDecision:
        """Open or close the temporary search box.

        Opening seeds the box from the current visible query (so it reopens
        where you left off) and keeps the caret at the end. Closing with a
        non-empty query keeps the filter applied; closing with an empty query
        clears the search entirely so the S browse filter shows through.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().search_mode(self)
        result = (False, None, None)
        print(result)
        return result

    def _apply_search(self, entries: list[NoteEntry]) -> list[NoteEntry]:
        """Narrow entries by the active Ctrl+F query, if any.

        Matches case- and accent-insensitively against the note text, its
        project name, and every tag label. An empty query returns the entries
        unchanged so the S browse filter stays in effect on its own.

        Parameters: self - controller; entries - note rows.
        Returns: matching note rows.
        """
        print(f"self={object.__repr__(self)} entries=<private>")
        result = native.review_module().search_notes(self, _api, entries)
        print("result=<private>")
        return result

    @staticmethod
    def _filter_model_choices() -> tuple[tuple[str, str], ...]:
        """Return deduplicated (label, model_id) rows for the model filter.

        Parameters: none.
        Returns: distinct display choices.
        """
        print(f"parameters=none")
        result = tuple(native.review_module().filter_choices(_api, True))
        print("result=<private>")
        return result

    @staticmethod
    def _filter_effort_choices() -> tuple[tuple[str, str], ...]:
        """Return deduplicated (label, effort) rows for the effort filter.

        Parameters: none.
        Returns: distinct display choices.
        """
        print(f"parameters=none")
        result = tuple(native.review_module().filter_choices(_api, False))
        print("result=<private>")
        return result

    def _load_applied_filters_from_store(self) -> None:
        """Load persisted browse filters and apply them to the active list.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().commit_filters(self, True)
        print(None)

    def _persist_applied_filters(self) -> None:
        """Write the applied browse filters back to ``notes.json``.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().persist_filters(self, BrowseFilterState)
        print(None)

    def _begin_filter_draft(self) -> None:
        """Snapshot the applied browse filters into the in-menu draft.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().begin_filters(self, False)
        print(None)

    def _commit_filter_draft(self) -> None:
        """Promote the in-menu draft to the applied browse filters.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().commit_filters(self, False)
        print(None)

    def _filter_set_for_category(self, category: str, *, draft: bool = False) -> set[str]:
        """Return the applied or in-menu draft filter set for ``category``.

        Parameters: self - controller; category - filter dimension; draft - use pending choices.
        Returns: selected IDs.
        """
        print(f"self={object.__repr__(self)} category={category} draft={draft}")
        result = native.review_module().filter_set(self, category, draft)
        print("result=<private>")
        return result

    def _filter_rows_for_category(self, category: str) -> list[tuple[str, str, str]]:
        """Return ``(row_id, label, kind)`` rows for the active filter category.

        ``kind`` is ``"clear"`` for the all-notes row, ``"none"`` for the unset
        agent-metadata row, or ``"item"`` for a selectable value.

        Parameters: self - controller; category - filter dimension.
        Returns: menu identities, labels and kinds.
        """
        print(f"self={object.__repr__(self)} category={category}")
        result = native.review_module().filter_rows(self, _api, category)
        print("result=<private>")
        return result



    def _toggle_filter_row(
        self,
        category: str,
        row_id: str,
        kind: str,
        *,
        ensure_present: bool = False,
    ) -> None:
        """Toggle a row in the active filter dimension.

        Parameters: self - controller; category - filter dimension; row_id - filter row; kind - row type; ensure_present - force selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} category={category} row_id=<private> kind={kind} ensure_present={ensure_present}")
        native.review_module().toggle_filter(self, category, row_id, kind, ensure_present)
        print(None)

    def _set_filter_for_category(
        self, category: str, values: set[str], *, draft: bool = False
    ) -> None:
        """Replace the applied or in-menu draft filter set for one dimension.

        Parameters: self - controller; category - filter dimension; values - selected IDs; draft - use pending choices.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} category={category} values=<private> draft={draft}")
        native.review_module().replace_filter(self, category, values, draft)
        print(None)

    def _apply_filters(self) -> RouteDecision:
        """Apply every active filter dimension and return to the browse list.

        Parameters: self - controller.
        Returns: routing decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().apply_filters(self, PAGE_SIZE)
        result = False, None, None
        print("result=<private>")
        return result

    def _clear_all_filters(self) -> RouteDecision:
        """Clear every browse-list filter dimension and reopen the list.

        Parameters: self - controller.
        Returns: routing decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().begin_filters(self, True)
        result = self._apply_filters()
        print("result=<private>")
        return result


    def _load_persisted_workspace_filter_modes(self) -> dict[int, bool]:
        """Load saved per-desktop Ctrl+W choices without breaking startup.

        A store that predates persistence simply has no reader/key yet. Any
        read problem degrades to no remembered views so the browse list always
        opens; toggling can still write new state afterwards.

        Parameters: self - controller.
        Returns: saved workspace modes.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().workspace_modes(self, False)
        print("result=<private>")
        return result

    def _persist_workspace_filter_modes(self) -> None:
        """Save the current per-desktop Ctrl+W choices, best effort.

        Persistence must never break the chord the user just pressed: a failed
        store write only costs the setting across the next app restart.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().workspace_modes(self, True)
        print(None)

    def _refresh_workspace_filter(self) -> None:
        """Re-resolve the workspace filter when the overlay opens.

        The chosen view is remembered *per workspace* in
        ``_workspace_filter_modes``, so opening the overlay restores whatever
        was last set on the desktop it opens on: leaving Ctrl+Shift+W on at
        workspace 2 and reopening at workspace 5 gives workspace 5 its own
        setting (usually off), not workspace 2's. The project assignments may
        also have changed in between, so the resolved view is always recomputed
        rather than reused. A failing desktop lookup falls back to no filter
        instead of filtering against a stale workspace, and deliberately leaves
        the remembered map untouched so the setting returns with the desktop.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().workspace_filter(self, _api)
        print(None)

    def _pin_current_workspace_in_progress(self) -> None:
        """Sort this desktop's In Progress tasks to the top of the block.

        The In Progress list mixes every desktop's work, so the tasks belonging
        to the workspace the user is actually on can sit anywhere in it. This
        reorders :attr:`in_progress_entries` so those tasks lead the block —
        their relative order (and every other task's) is preserved, nothing is
        hidden — and records how many of them there are in
        ``_workspace_top_count`` so the renderer can close the run with the
        dashed workspace rule.

        The pinning is skipped, leaving the store order untouched and the count
        at 0, when it would say nothing: while a workspace filter chord (Ctrl+W
        / Ctrl+Shift+W) is on, because then every visible row already belongs to
        this desktop; when the desktop the overlay opened on could not be identified; when it
        has no assigned projects; and when the split is degenerate (no task or
        every task matches), because a rule at the very top or the very bottom
        of the block separates nothing.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().pin_workspace(self)
        print(None)

    def _apply_workspace_filter(self, entries: list[NoteEntry]) -> list[NoteEntry]:
        """Restrict entries to the current workspace's assigned projects.

        Active only while either workspace-filter chord is on. It is a hard
        visibility wall: it applies before both the S browse filters and the
        Ctrl+F search so notes from other workspaces never leak into this one.
        The Ctrl+Shift+W variant adds FILTER_NONE; plain Ctrl+W does not.

        Parameters: self - controller; entries - note rows.
        Returns: matching note rows.
        """
        print(f"self={object.__repr__(self)} entries=<private>")
        result = native.review_module().filter_notes(self, _api, entries, True, False)
        print("result=<private>")
        return result

    def _toggle_workspace_filter(self, *, include_unprojected: bool) -> RouteDecision:
        """Toggle one of the workspace-filter views on the browse list.

        Plain Left Ctrl+W shows only notes tagged to projects assigned to the
        current workspace. Left Ctrl+Shift+W uses the same workspace wall but
        includes notes with no project tag. Pressing the active chord again
        resets the restriction; pressing the other chord switches views. When
        the desktop cannot be identified the chord is swallowed and the list
        stays unfiltered.

        Whatever the press settles on is stored against the current workspace
        in ``_workspace_filter_modes``, so the setting is remembered per
        desktop rather than globally. The desktop is re-read on every press
        rather than trusting the resolved view, because a parked session can be
        resumed on a different workspace than the one it was resolved for;
        keying the toggle off stale state let a press on one desktop turn the
        filter off on another.

        Parameters: self - controller; include_unprojected - include untagged notes.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} include_unprojected={include_unprojected}")
        native.review_module().workspace_filter(self, _api, include_unprojected)
        result = (False, None, None)
        print(result)
        return result
