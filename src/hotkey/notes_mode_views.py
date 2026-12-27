"""Notes-overlay view navigation: entering browse/compose/history/done/daily
views, toggling between them, the daily box, and reloading/reselecting the
active lists after mutations.

Extracted from ``notes_mode.py``; mixed into ``NotesModeController`` (see
``NotesViewsMixin``), so every method still runs against the controller's own
state and rendering helpers.
"""

from __future__ import annotations

from .. import native

import calendar
import re
import sys
import time

from datetime import (
    datetime,
)
from ..notes.notes_store import (
    NotesStore,
)
from ..overlay.notes_display import (
    format_daily_box,
)
from ..service_console import show_message
from .notes_mode_constants import (
    DAILY_BOX_COLOR,
    NOTES_OVERLAY_COLOR,
    PAGE_SIZE,
    RouteDecision,
    TIMELINE_DEFAULT_DIRECTION,
    TIMELINE_DEFAULT_HOURS,
    TODO_QUICK_OVERLAY_COLOR,
)


class NotesViewsMixin:
    """View entry/exit, the daily box, and post-mutation list reloads."""

    def enter_view(self, from_top: bool, paginated: bool) -> RouteDecision:
        """Open the browse list.

        A session parked with Ctrl+Esc wins over a fresh list: the browse
        openers are the documented way back into it. The first overlay frame
        is the note list (timeline and daily box included when they apply);
        per-project Git decorations are primed in the background and appear
        on a later paint.

        Parameters: self - controller; from_top - start at the newest note; paginated - reveal one page at a time.
        Returns: route decision for the triggering key.
        """
        print(f"self={object.__repr__(self)} from_top={from_top} paginated={paginated}")
        self.log_entry("notes_mode.py_enter_view", from_top=from_top, paginated=paginated)
        if self._suspended_session is not None:
            result = self._resume_suspended_session()
            print("result=<private route>")
            return result
        if not self.active:
            self.store.begin_sync_batch()
        self.mode = "view"
        self.list_kind = "active"
        # A collection-move press (Right review/promote, f, b, Delete) that
        # closed or handed off the overlay delivers its key release to the next
        # controller, so the single-fire latch would stay armed forever and
        # swallow every later press as "hold spam". A hold can never span a
        # browse reopen, so the latch is reset whenever the list opens.
        self._clear_browse_move_hold_state()
        self._projects = self.store.read_projects()
        self._tags = self.store.read_tags()
        self._groups = self.store.read_groups()
        self._load_applied_filters_from_store()
        self._refresh_workspace_filter()
        self._reload_active_lists()
        # Mark active only after the lists exist so a leftover Git-decoration
        # callback cannot repaint the emptied post-reset state as the first
        # overlay frame.
        self.active = True
        self.paginated = paginated
        self.expanded = False
        total = len(self.notes)
        self.revealed = min(PAGE_SIZE, total) if paginated else total
        if total == 0:
            self.cursor = 0
        elif from_top:
            self.cursor = 0
        else:
            self.cursor = self.revealed - 1
        self._focus_note_for_current_window()
        self._resume_browse_overlay()
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.show("", centered=True)
        # Every fresh open defaults to next 24h; cycle state from a previous
        # session never carries over into a new browse.
        self._timeline_direction = TIMELINE_DEFAULT_DIRECTION
        self._timeline_hours = TIMELINE_DEFAULT_HOURS
        self._timeline_user_cycled = False
        # Compute the pinned top timeline before the first render so it is part
        # of the initial frame rather than popping in a beat later.
        self._refresh_event_timeline()
        self.overlay.update(self._render_view())
        self._refresh_daily_box()
        # Warm the read-only unpushed recap after the first browse frame is
        # visible; its Git and GitHub probes stay on the background worker.
        self._prefetch_unpushed_overview()
        home_label = "done" if self.done_store is not None else "archive"
        archive_hint = (
            "PgDn archive, " if self.history_store is not None else ""
        )
        show_message(
            f"§ notes list open ({total} note(s)). ↑↓ move, space multi-select, "
            f"← new, → paste, b block, del archive, Shift+del permanent, F2 edit, t/n time, "
            f"e event, y schedule, c calendar, q/w timeline window, x expand, "
            f"z skills, "
            f"{archive_hint}home {home_label}, esc close."
        )
        print((False, None, None))
        return False, None, None

    def enter_compose(self, preserve: bool = False) -> RouteDecision:
        """Open the compose editor for a new note.

        Parameters: self - controller; preserve - keep the held editor buffer, otherwise
            resume a local draft if present or start a blank note.

        Returns: A route decision swallowing the trigger key while the overlay opens.
        """
        print(f"self={object.__repr__(self)} preserve={preserve}", file=sys.stderr)
        self.log_entry("notes_mode.py_enter_compose", preserve=preserve)
        if not self.active:
            self.store.begin_sync_batch()
        self.active = True
        self.mode = "compose"
        if not preserve:
            self._editor.reset("")
            self._editing_store = None
            self._editing_index = None
            self._compose_priority = None
            self._compose_pinned = False
            # A capture made while a workspace-filter view is on defaults to
            # that workspace's first assigned project instead of "no project",
            # so notes written on a workspace file themselves. Returns None
            # (the old behavior) whenever no workspace filter is active. Every
            # capture variant — plain compose, the Ctrl+Left quick todo, and
            # the brain dump — funnels through this reset, so they all inherit
            # the seed.
            self._compose_project = self._default_workspace_project()
            self._compose_agent_harness = None
            self._compose_agent_model = None
            self._compose_agent_effort = None
            self._compose_daily = False
            # Fresh compose must not inherit a prior draft's night-mode /
            # cannot-one-agent marks (Alt+Enter send skips reset() and returns
            # via the agent path, so these would otherwise leak into the next
            # blank note).
            self._compose_night_mode = False
            self._compose_cannot_one_agent = False
            self._deadline_value = None
            self._deadline_field = 0
            self._notify_before_value = None
            self._notify_before_field = 0
            self._event_value = None
            self._event_field = 0
            self._compose_time_focus = None
            self._compose_notify = True
            self._compose_tags = []
            self._compose_images = []
            # A brand-new plain compose is never the quick-add or brain dump
            # variant; only ``enter_todo_quick_compose`` and
            # ``enter_brain_dump_compose`` re-arm these flags after this reset.
            self._todo_quick = False
            self._brain_dump = False
            self._reset_live_duplicates()
            drafts = getattr(self.store, "drafts", None)
            if drafts is not None:
                drafts.restore(self._editor, compose=self)
        self._draft_pending = False
        # The compose view now lists the project and agent-preset slot catalogs,
        # so both caches must be current before the first render — otherwise a
        # project or preset added since the last browse/menu visit is missing
        # from the rows even though its hotkey already works.
        self._projects = self.store.read_projects()
        self._agent_presets = self.store.read_agent_presets()
        self._resume_browse_overlay()
        self.overlay.set_color(self._compose_overlay_color())
        self.overlay.show("", centered=True)
        self.overlay.update(self._render_compose())
        self._refresh_daily_box()
        show_message("§ note compose open. Type a note and press Enter or Esc to save.")
        print((False, None, None), file=sys.stderr)
        return False, None, None

    def enter_todo_quick_compose(self, preserve: bool = False) -> RouteDecision:
        """Open the compose editor flagged as a quick-add straight to In Progress.

        Reuses the plain :meth:`enter_compose` editor but saves new notes into
        ``in_progress_notes`` instead of the todo list. The overlay is recolored
        to :data:`TODO_QUICK_OVERLAY_COLOR` and a banner line is rendered above
        the note text reminding the user the note will be added straight to the
        In Progress list. Reached with ``Ctrl+Left`` from the § sequence overlay
        (any point after the prefix) or from inside the notes menu at any point.

        Parameters: self - controller; preserve - retain the editor buffer.
        Returns: route decision for the triggering key.
        """
        print(f"self={object.__repr__(self)} preserve={preserve}")
        decision = self.enter_compose(preserve=preserve)
        self._todo_quick = True
        self.overlay.set_color(TODO_QUICK_OVERLAY_COLOR)
        self.overlay.update(self._render_compose())
        self.log_entry(
            "notes_mode.py_enter_todo_quick_compose", preserve=preserve
        )
        show_message(
            "§ quick-add open. Type a note and press Enter/Esc to add it "
            "straight to the In Progress list."
        )
        print(decision)
        return decision

    def enter_history_view(self) -> RouteDecision:
        """Open the used-notes view (notes already pasted or deleted).

        The overlay is already on screen (Home is pressed while browsing), so
        this only swaps the rendered list. The newest used note sits on top, and
        the history is shown in full because it is capped at the store.

        Parameters: self - controller.
        Returns: route decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        self.log_entry("notes_mode.py_enter_history_view")
        self.active = True
        self.mode = "view"
        self.list_kind = "history"
        self.in_progress_entries = []
        self.scheduled_entries = []
        self.blocked_entries = []
        self.entries = self.history_store.read_entries_sorted() if self.history_store else []
        self.notes = [entry.text for entry in self.entries]
        self.paginated = False
        self.expanded = False
        total = len(self.notes)
        self.revealed = total
        self.cursor = 0
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.update(self._render_view())
        self._refresh_daily_box()
        show_message(
            f"§ archive open ({total} note(s)). ↑↓ move, → paste, "
            "F2 edit, del permanent(confirm), x expand, PgDn back, home/← back, esc back."
        )
        print((False, None, None))
        return False, None, None

    def enter_done_view(self) -> RouteDecision:
        """Open the done-tasks view (notes marked done by pasting them).

        Mirrors :meth:`enter_history_view` but backed by the ``done_notes``
        collection; opened with D while browsing.

        Parameters: self - controller.
        Returns: route decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        self.log_entry("notes_mode.py_enter_done_view")
        self.active = True
        self.mode = "view"
        self.list_kind = "done"
        self.in_progress_entries = []
        self.scheduled_entries = []
        self.blocked_entries = []
        self.entries = self.done_store.read_entries_sorted() if self.done_store else []
        # The bound board's Done list lives here, on its own menu, never in the
        # active list.
        self.entries = self.entries + self._trello_entries(done=True)
        self.notes = [entry.text for entry in self.entries]
        self.paginated = False
        self.expanded = False
        total = len(self.notes)
        self.revealed = total
        self.cursor = 0
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.update(self._render_view())
        self._refresh_daily_box()
        show_message(
            f"§ done view open ({total} task(s)). ↑↓ move, → paste, r-recover, "
            "Shift+R continue, F2 edit, x expand, PgDn archive, home/← back, "
            "esc back."
        )
        print((False, None, None))
        return False, None, None

    def _refresh_daily_box(self) -> None:
        """Show/update the right-side daily box, or hide it when nothing is pending.

        The box appears beside the notes overlay whenever at least one daily task
        is still undone for the day; when every daily task is done (or none
        exist) it is hidden. Done tasks stay listed, struck through, until the
        6 AM reset restores them. The DAILY marker itself is never shown here.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self.daily_overlay is None:
            print(None)
            return
        now = datetime.now().astimezone()
        entries = self.store.read_daily_entries()
        self._daily_entries = entries
        items = [(entry.text, entry.is_daily_done(now)) for entry in entries]
        if not items or all(done for _, done in items):
            self._hide_daily_box()
            print(None)
            return
        self.daily_overlay.set_color(DAILY_BOX_COLOR)
        self.daily_overlay.set_position("right")
        self.daily_overlay.update(format_daily_box(items))
        self._daily_box_shown = True
        print(None)

    def _hide_daily_box(self) -> None:
        """Hide the daily box if it is currently shown.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self.daily_overlay is not None and self._daily_box_shown:
            self.daily_overlay.hide()
        self._daily_box_shown = False
        print(None)

    def _mark_daily_slot(self, slot: int) -> RouteDecision:
        """Toggle the done state of the daily task in a numpad slot.

        Parameters: self - controller; slot - zero-based daily position.
        Returns: route decision for the triggering key.
        """
        print(f"self={object.__repr__(self)} slot={slot}")
        entries = self._daily_entries
        if slot >= len(entries):
            print((False, None, None))
            return False, None, None
        now = datetime.now().astimezone()
        entry = entries[slot]
        done = not entry.is_daily_done(now)
        self.store.mark_daily_done(entry.id, done, now)
        self.log_entry("notes_mode.py__mark_daily_slot", slot=slot, done=done)
        self._refresh_daily_box()
        print((False, None, None))
        return False, None, None

    def enter_daily_view(self) -> RouteDecision:
        """Open the daily-task edit list (active notes flagged daily).

        Reached with D from the active list; the used/done views remain on Home.
        Daily notes live in the active stash, so this behaves like the active
        list (F2 edits, priorities/deadlines/projects apply) but filtered to
        daily tasks, giving a focused place to review and edit them.

        Parameters: self - controller.
        Returns: route decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        self.log_entry("notes_mode.py_enter_daily_view")
        self.active = True
        self.mode = "view"
        self.list_kind = "daily"
        self._projects = self.store.read_projects()
        self.in_progress_entries = []
        self.scheduled_entries = []
        self.blocked_entries = []
        self.entries = [entry for entry in self.store.read_entries_sorted() if entry.daily]
        self.notes = [entry.text for entry in self.entries]
        self.paginated = False
        self.expanded = False
        total = len(self.notes)
        self.revealed = total
        self.cursor = 0
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.update(self._render_view())
        self._refresh_daily_box()
        show_message(f"§ daily tasks open ({total} task(s)). ↑↓ move, numpad-mark done, F2 edit, d/←/esc back.")
        print((False, None, None))
        return False, None, None

    def _reselect_editing_note(self) -> None:
        """Move the cursor back onto the note being edited after a metadata change.

        Priority/effort/model changes re-sort the list and the browse helpers
        keep the *row* position, not the note, so the edited note can slip out
        from under the cursor. Re-selecting it by stable id keeps the inline
        editor pinned to the right row, then re-renders.
        """
        if self._editing_note_id is not None:
            index = self._unified_index_for_note_id(self._editing_note_id)
            if index is not None:
                self.cursor = index
        self.overlay.update(self._render_view())

    def _restore_view_after_text_edit(self, note_id: str) -> None:
        """Re-read the open list in place, keeping the just-saved note selected.

        Saving used to *reopen* the originating menu, which rebuilt the overlay
        (a visible flash), reset pagination/expansion and the timeline window,
        and then resolved the cursor by scanning ``self.entries`` alone — so a
        saved in-progress, scheduled or blocked note landed on row 0 instead of
        on itself. Enter and Esc both save, so both jumped to the top.

        The list is now refreshed in place and the cursor pinned to the note by
        stable id across every rendered block, so the view stays exactly where
        the edit happened.

        Args:
            note_id: Stable id of the note whose text was just written.
        """
        is_history = self.list_kind not in ("active", "daily")
        self._refresh_after_mutation(is_history=is_history)
        if self.list_kind == "daily":
            # The daily view is a filtered slice of the active stash; the
            # generic refresh re-reads every active block, so re-apply the
            # filter before resolving the row.
            self.entries = [
                entry for entry in self.store.read_entries_sorted() if entry.daily
            ]
            self.notes = [entry.text for entry in self.entries]
            self.revealed = len(self.notes)
        if is_history or self.list_kind == "daily":
            index = next(
                (
                    position
                    for position, entry in enumerate(self.entries)
                    if entry.id == note_id
                ),
                None,
            )
        else:
            index = self._unified_index_for_note_id(note_id)
        if index is not None:
            self.cursor = index
            # A paginated list may not have revealed the edited row's page yet;
            # keep the selection inside the revealed window.
            if self.revealed <= index:
                self.revealed = index + 1
        self.log_entry(
            "notes_mode.py__restore_view_after_text_edit",
            note_id=note_id,
            list_kind=self.list_kind,
            index=index,
        )
        self.overlay.update(self._render_view())

    def _toggle_history(self, is_history: bool) -> RouteDecision:
        """Switch between the active list and the used-notes history.

        Args:
            is_history: Whether the history view is currently shown.

        Returns:
            A route decision swallowing the Home key while the view swaps. When
            no history store is configured the active list stays put.
        """
        if is_history:
            return self.enter_view(from_top=True, paginated=self._return_paginated)
        # When a done store is configured, Home surfaces the done view: notes
        # pasted with Right/Enter land there, so that is the list the user
        # expects behind Home. The used history remains the fallback.
        if self.done_store is not None:
            self._return_paginated = self.paginated
            return self.enter_done_view()
        if self.history_store is None:
            return False, None, None
        self._return_paginated = self.paginated
        return self.enter_history_view()

    def _toggle_last_edited(self) -> RouteDecision:
        """Toggle the last-edited sort on the list that is already on screen.

        F10 never opens a menu or view of its own. It flips
        ``self._last_edited_sort``, which re-orders each section of the current
        list most recently edited first (see
        :func:`notes_store.sort_by_last_edited`) — in progress, scheduled, todo
        and blocked each sorted independently, so no note moves between
        sections and the section counts stay put. Pin and priority are ignored
        while the sort is on; pressing F10 again restores the normal ordering.

        Returns:
            A route decision swallowing F10 while the list re-renders.
        """
        self.log_entry("notes_mode.py_toggle_last_edited")
        self._pending_delete = None
        self._pending_paste = None
        self._pending_prompt_copy = None
        self._pending_cannot_one_agent = None
        self._cannot_one_agent_bypass = False
        self._hide_confirm_popup()
        self._last_edited_sort = not self._last_edited_sort
        self.cursor = 0
        self._reload_active_lists()
        self.overlay.update(self._render_view())
        self.logger.info(
            "notes_mode.py:_toggle_last_edited",
            enabled=self._last_edited_sort,
            list_kind=self.list_kind,
        )
        print(
            "§ last-edited sort "
            + ("on" if self._last_edited_sort else "off")
            + " (F10 toggles)."
        )
        return False, None, None

    def _toggle_daily_view(self, is_active: bool) -> RouteDecision:
        """Switch between the active list and the daily-task edit view.

        The used/done views remain reachable with Home; D is dedicated to the
        daily tasks. From any drill-in (history/done/daily) D steps back to the
        active list.

        Args:
            is_active: Whether the main active list is currently shown.

        Returns:
            A route decision swallowing the D key while the view swaps.
        """
        if not is_active:
            return self.enter_view(from_top=True, paginated=self._return_paginated)
        self._return_paginated = self.paginated
        return self.enter_daily_view()

    def _refresh_after_mutation(self, is_history: bool) -> None:
        """Re-read the active store and clamp the cursor after a deletion.

        Parameters: self - controller; is_history - whether to refresh an auxiliary list.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} is_history={is_history}")
        native.review_module().refresh_notes(self, is_history)
        print(None)

    def _reload_active_selection(self, target_id: str) -> None:
        """Reload sorted entries and keep the edited note selected by stable id.

        Parameters: self - controller; target_id - identity to retain.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} target_id=<private>")
        native.review_module().reload_selection(self, target_id, False)
        print(None)

    def _reload_active_keeping_cursor(self) -> None:
        """Reload sorted entries while the caret stays on its current row.

        Used by re-sorting toggles such as pin: the toggled note moves to the
        top of its band on its own, and following it would yank the selector
        across the list. The row index stays put (clamped to the shortened
        list) so the note that slid under the caret becomes the selection.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().reload_selection(self, None, False)
        print(None)

    def _reload_active_lists(self) -> None:
        """Re-read the in-progress, scheduled, todo, and blocked blocks from their stores.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().reload_blocks(self)
        print(None)

    def _focus_note_id(self, note_id: str) -> bool:
        """Move the browse cursor onto the note with the given stable id.

        Parameters: self - controller; note_id - stable note identifier.
        Returns: whether the note was found.
        """
        print(f"self={object.__repr__(self)} note_id=<private>")
        result = native.review_module().focus_note(self, note_id)
        print(result)
        return result

    def _reload_preserving_selection(self) -> None:
        """Re-read the active list after tagging, keeping the same selection.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().reload_selection(self, None, True)
        print(None)

    def _return_to_edited_view(self, editing_store: NotesStore, note_id: str) -> None:
        """Reopen the edit's originating menu and keep the updated note selected.

        Parameters: self - controller; editing_store - original collection; note_id - stable note identifier.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} editing_store={object.__repr__(editing_store)} note_id=<private>")
        native.review_module().return_to_note(self, editing_store, note_id)
        print(None)
