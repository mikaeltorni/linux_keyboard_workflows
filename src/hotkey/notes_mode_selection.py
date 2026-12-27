"""Cursor navigation, section lookup, and multi-select/marking for notes overlay.

Splits the selection subsystem out of ``notes_mode.py``: it owns the combined
note list, the section boundaries used to map a flat cursor index onto the
per-collection stores, cursor movement (up/down/jump/page), history selection,
and the shift-range / marked-note bookkeeping shared by bulk actions.
"""

from __future__ import annotations

from functools import cached_property

from ..hotkey_binding import (
    HotkeyBinding,
)
from ..notes.worktree_transfer import (
    completion_collection_for_note,
)
from ..notes.notes_store import (
    NoteEntry,
    NotesStore,
)
from .notes_mode_constants import (
    NAV_JUMP_SIZE,
    RouteDecision,
)

from .screen import Screen


class NotesSelectionMixin:
    """Cursor movement, section resolution, and marked-note helpers.

    Mixed into :class:`~src.hotkey.notes_mode.NotesModeController`; every method
    relies on controller state (``self.store``, ``self.cursor``, ``self.marked``)
    rather than owning it, so the mixin stays free of its own constructor.
    """

    @cached_property
    def _screen(self) -> Screen:
        """Create the native screen on first use.

        Parameters: self - the controller.
        Returns: the screen.
        """
        return Screen()

    @property
    def cursor(self) -> int:
        """Read the highlighted row.

        Parameters: self - the controller.
        Returns: the row.
        """
        return self._screen.cursor

    @cursor.setter
    def cursor(self, row: int) -> None:
        """Highlight a row.

        Parameters: self - the controller; row - the row.
        Returns: None.
        """
        self._screen.cursor = row

    @property
    def revealed(self) -> int:
        """Read how many rows are shown so far.

        Parameters: self - the controller.
        Returns: the number of rows.
        """
        return self._screen.revealed

    @revealed.setter
    def revealed(self, rows: int) -> None:
        """Choose how many rows are shown.

        Parameters: self - the controller; rows - the number of rows.
        Returns: None.
        """
        self._screen.revealed = rows

    @property
    def paginated(self) -> bool:
        """Report whether the list starts with one page.

        Parameters: self - the controller.
        Returns: True when it does.
        """
        return bool(self._screen.paginated)

    @paginated.setter
    def paginated(self, paginated: bool) -> None:
        """Choose whether the list starts with one page.

        Parameters: self - the controller; paginated - whether it does.
        Returns: None.
        """
        self._screen.paginated = paginated

    @property
    def _shift_select_anchor(self) -> int | None:
        """Read the row where the Shift selection began.

        Parameters: self - the controller.
        Returns: the row, or None without a selection.
        """
        anchor = self._screen.anchor
        return None if anchor < 0 else anchor

    @_shift_select_anchor.setter
    def _shift_select_anchor(self, row: int | None) -> None:
        """Set or clear the row where the Shift selection began.

        Parameters: self - the controller; row - the row, or None to clear it.
        Returns: None.
        """
        self._screen.anchor = -1 if row is None else row

    def _sync_combined_notes(self) -> None:
        """Rebuild the unified browse list (in progress / scheduled / todo / blocked).

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self.notes = (
            [entry.text for entry in self.in_progress_entries]
            + [entry.text for entry in self.scheduled_entries]
            + [entry.text for entry in self.entries]
            + [entry.text for entry in self.blocked_entries]
        )
        print(None)

    def _section_entries(self, section: str) -> list[NoteEntry]:
        """Return the display entry list backing an active-list block."""
        if section == "todo":
            return self.entries
        return getattr(self, f"{section}_entries")

    def _list_screen(self) -> Screen:
        """Update the native screen with the current section sizes.

        Parameters: self - the controller.
        Returns: the screen, ready to locate rows.
        """
        screen = self._screen
        screen.total = len(self.notes)
        screen.in_progress = len(self.in_progress_entries)
        screen.scheduled = len(self.scheduled_entries)
        screen.todo = len(self.entries)
        screen.blocked = len(self.blocked_entries)
        return screen

    def _moving_screen(self) -> Screen:
        """Update the native screen for a key press that moves the cursor.

        Parameters: self - the controller.
        Returns: the screen, with the order in which the arrow keys visit rows.
        """
        screen = self._list_screen()
        active = self.list_kind == "active"
        screen.set_order(self._navigation_order() if active else None)
        return screen

    def _section_for_index(self, index: int) -> str:
        """Find the section of a row in the unified list.

        Parameters: self - the controller; index - the row.
        Returns: the section name; the last one when the row is past the end.
        """
        return self._SECTION_ORDER[self._list_screen().locate(index)[0]]

    def _cursor_section(self) -> str:
        """Return which block the cursor sits in (in_progress / scheduled / todo / blocked)."""
        return self._section_for_index(self.cursor)

    def _section_local_index(self) -> int:
        """Find the cursor's position inside its section.

        Parameters: self - the controller.
        Returns: the position.
        """
        return self._list_screen().locate(self.cursor)[1]

    def _entry_at_unified_index(self, index: int) -> NoteEntry | None:
        """Read the note on a row of the unified list.

        Parameters: self - the controller; index - the row.
        Returns: the note, or None when the row does not exist.
        """
        if index < 0:
            return None
        section, offset = self._list_screen().locate(index)
        entries = self._section_entries(self._SECTION_ORDER[section])
        return entries[offset] if offset < len(entries) else None

    def _store_for_section(self, section: str) -> NotesStore:
        """Return the backing store for an active-list block."""
        if section in ("in_progress", "scheduled", "blocked") and getattr(self, f"{section}_store") is not None:
            return getattr(self, f"{section}_store")
        return self.store

    def _active_store_for_cursor(self) -> NotesStore:
        """Return the store backing the note under the current cursor."""
        return self._store_for_section(self._cursor_section())

    def _store_index_for_section(self, section: str, local_index: int) -> int:
        """Translate a block-local display index into a store sorted index.

        Parameters: self - controller; section - active block; local_index - row inside the block.
        Returns: sorted row or original position when missing.
        """
        print(f"self={object.__repr__(self)} section={section} local_index={local_index}")
        if section == "in_progress":
            entries = self.in_progress_entries
            store = self.in_progress_store
        elif section == "scheduled":
            entries = self.scheduled_entries
            store = self.scheduled_store
        elif section == "blocked":
            entries = self.blocked_entries
            store = self.blocked_store
        else:
            entries = self.entries
            store = self.store
        if store is None or local_index < 0 or local_index >= len(entries):
            result = local_index
            print(result)
            return result
        target_id = entries[local_index].id
        for store_index, entry in enumerate(store.read_entries_sorted()):
            if entry.id == target_id:
                result = store_index
                print(result)
                return result
        result = local_index
        print(result)
        return result

    def _store_index(self, index: int) -> int:
        """Translate a unified row into its position in the store's sorted list.

        Filters can hide notes, so the two positions differ. Changes to a store
        must use the store's own position or they hit the wrong note.

        Parameters: self - the controller; index - the row.
        Returns: the position in the unfiltered store listing.
        """
        section, offset = self._list_screen().locate(index)
        return self._store_index_for_section(self._SECTION_ORDER[section], offset)

    def _keep_cursor_in_section(self, section: str, local_index: int) -> None:
        """Put the cursor back inside a section after the list changed.

        Parameters: self - the controller; section - its name; local_index - the row inside it.
        Returns: None.
        """
        if section in self._SECTION_ORDER:
            self._list_screen().keep(self._SECTION_ORDER.index(section), local_index)

    def _select_history(self) -> RouteDecision:
        """Paste a previously used note again, keeping it in the history.

        Returns:
            A route decision carrying a synthetic ``paste_command`` binding, or a
            swallow decision when the history is empty.
        """
        if not self.notes:
            return False, None, None
        if self._paste_blocked():
            return True, None, None
        index = min(self.cursor, len(self.notes) - 1)
        text = self.notes[index]
        self.log_entry("notes_mode.py__select_history", index=index, text=text)
        # Re-using a note bumps it back to the newest position in the history
        # without touching its metadata; done tasks stay where they are.
        if self.list_kind == "history" and self.history_store is not None:
            self.history_store.touch_at(index)
        self.reset()
        binding = HotkeyBinding(
            sequence="",
            action="paste_command",
            description="Paste archived note",
            command=text,
            append_enter=False,
        )
        return False, binding, None

    def _move_up(self) -> None:
        """Move up one row, wrapping to the bottom.

        Parameters: self - the controller.
        Returns: None.
        """
        self.multiline_expanded = False
        self._moving_screen().step(-1, wrap=True)

    def _move_down(self) -> None:
        """Move down one row, revealing the next page before wrapping to the top.

        Parameters: self - the controller.
        Returns: None.
        """
        self.multiline_expanded = False
        self._moving_screen().step(1, wrap=True)

    def _jump(self, direction: int, count: int = NAV_JUMP_SIZE) -> None:
        """Move several rows, stopping at the ends of the list.

        Parameters: self - the controller; direction - -1 for up, 1 for down; count - rows to move.
        Returns: None.
        """
        if self._moving_screen().step(direction * count, wrap=False):
            self.multiline_expanded = False

    def _jump_to_section_edge(self, direction: int) -> None:
        """Jump to the edge of the cursor's section, then of the next one.

        Parameters: self - the controller; direction - -1 for up, 1 for down.
        Returns: None.
        """
        if self.notes:
            self.multiline_expanded = False
            self._moving_screen().section_edge(up=direction < 0)

    def _toggle_mark(self) -> RouteDecision:
        """Toggle the spacebar multi-select mark on the highlighted note.

        Marking advances the selection so pressing space repeatedly checks a
        run of consecutive notes. Marks only apply to the active list.

        Parameters: self - controller.
        Returns: swallow decision.
        """
        print(f"self={object.__repr__(self)}")
        if not self.notes:
            result = False, None, None
            print(result)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        entry = self._entry_at_unified_index(index)
        if entry is None:
            result = False, None, None
            print(result)
            return result
        if self._cursor_section() == "scheduled":
            self.logger.info(
                "notes_mode.py:scheduled_multi_select_noop",
                note_id=entry.id,
            )
            result = False, None, None
            print(result)
            return result
        note_id = entry.id
        # Space commits any Shift-range in progress: its marks stay merged
        # into the selection, but the anchor drops so a later Shift+arrow
        # starts a fresh range instead of resizing the old one.
        self._shift_select_anchor = None
        self._shift_range_ids = set()
        if note_id in self._marked_ids:
            self._marked_ids.discard(note_id)
        else:
            self._marked_ids.add(note_id)
        self.log_entry("notes_mode.py__toggle_mark", note_id=note_id)
        self._move_down()
        self.expanded = False
        self.overlay.update(self._render_view())
        result = False, None, None
        print(result)
        return result

    def _shift_select_move(self, direction: int) -> RouteDecision:
        """Grow or shrink the Shift selection by one row.

        The first press anchors the range on the highlighted row. The range joins
        the spacebar marks, so every action on several notes sees one selection.

        Parameters: self - the controller; direction - -1 for up, 1 for down.
        Returns: a decision that swallows the key.
        """
        if self.notes and self._cursor_section() == "scheduled":
            self.logger.info("notes_mode.py:scheduled_shift_select_noop")
        elif rows := self._moving_screen().select(up=direction < 0):
            self.expanded = False
            self.multiline_expanded = False
            self._mark_shift_range(rows)
            self.overlay.update(self._render_view())
        return False, None, None

    def _mark_shift_range(self, rows: list[int]) -> None:
        """Mark the notes of the Shift selection.

        Only marks from the current range are replaced, so spacebar marks and
        earlier ranges survive when it shrinks.

        Parameters: self - controller; rows - selected display positions.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} rows={rows}")
        entries = map(self._entry_at_unified_index, rows)
        selected = {entry.id for entry in entries if entry is not None}
        self._marked_ids -= self._shift_range_ids
        self._shift_range_ids = selected
        self._marked_ids |= selected
        self.log_entry(
            "notes_mode.py__shift_select_range",
            anchor=self._shift_select_anchor,
            cursor=self.cursor,
            selected=len(self._marked_ids),
        )
        print(None)


    def _clear_multi_select(self) -> None:
        """Drop every mark plus the Shift-select anchor/range bookkeeping."""
        self._marked_ids.clear()
        self._shift_range_ids = set()
        self._shift_select_anchor = None

    def _marked_note_ids(self) -> list[str]:
        """Return marked active-note ids in visible top-to-bottom order.

        Parameters: self - controller.
        Returns: ordered note identifiers.
        """
        print(f"self={object.__repr__(self)}")
        result = [
            entry.id
            for index in self._marked_display_indices()
            if (entry := self._entry_at_unified_index(index)) is not None
        ]
        print(None if result is None else "result=<private selection>")
        return result

    def _marked_texts(self) -> list[str]:
        """Return the text of every marked active note, top-to-bottom.

        Parameters: self - controller.
        Returns: ordered note texts.
        """
        print(f"self={object.__repr__(self)}")
        result = [
            entry.text
            for index in self._marked_display_indices()
            if (entry := self._entry_at_unified_index(index)) is not None
        ]
        print(None if result is None else "result=<private selection>")
        return result

    def _marked_display_indices(self) -> list[int]:
        """Return the display indices of marked notes, in top-to-bottom order.

        Parameters: self - controller.
        Returns: marked visible rows.
        """
        print(f"self={object.__repr__(self)}")
        if not self._marked_ids:
            result = []
            print(result)
            return result
        indices: list[int] = []
        ip = self._in_progress_count()
        # Scheduled rows sit between in progress and todo in the unified
        # order, so the todo/blocked offsets must skip past them.
        todo_start = ip + self._scheduled_count()
        for index, entry in enumerate(self.in_progress_entries):
            if entry.id in self._marked_ids:
                indices.append(index)
        for index, entry in enumerate(self.entries):
            if entry.id in self._marked_ids:
                indices.append(todo_start + index)
        for index, entry in enumerate(self.blocked_entries):
            if entry.id in self._marked_ids:
                indices.append(todo_start + len(self.entries) + index)
        result = indices
        print(result)
        return result

    def _store_index_of_id(self, note_id: str) -> int | None:
        """Return the current sorted-store index of a note by stable id, if present.

        Parameters: self - controller; note_id - stable note identifier.
        Returns: sorted position or None.
        """
        print(f"self={object.__repr__(self)} note_id=<private>")
        for store_index, entry in enumerate(self.store.read_entries_sorted()):
            if entry.id == note_id:
                result = store_index
                print(result)
                return result
        if self.in_progress_store is not None:
            for store_index, entry in enumerate(
                self.in_progress_store.read_entries_sorted()
            ):
                if entry.id == note_id:
                    result = store_index
                    print(result)
                    return result
        if self.blocked_store is not None:
            for store_index, entry in enumerate(
                self.blocked_store.read_entries_sorted()
            ):
                if entry.id == note_id:
                    result = store_index
                    print(result)
                    return result
        result = None
        print(result)
        return result

    def _store_for_note_id(self, note_id: str) -> NotesStore | None:
        """Return which active store currently holds a note id.

        Parameters: self - controller; note_id - stable note identifier.
        Returns: active store or None.
        """
        print(f"self={object.__repr__(self)} note_id=<private>")
        if any(entry.id == note_id for entry in self.in_progress_entries):
            result = self.in_progress_store
            print(None if result is None else "result=<private selection>")
            return result
        if any(entry.id == note_id for entry in self.entries):
            result = self.store
            print(None if result is None else "result=<private selection>")
            return result
        if any(entry.id == note_id for entry in self.blocked_entries):
            result = self.blocked_store
            print(None if result is None else "result=<private selection>")
            return result
        result = None
        print(None if result is None else "result=<private selection>")
        return result

    def _store_for_any_note_id(self, note_id: str) -> NotesStore | None:
        """Return which store holds a note id, including finished phases.

        Extends :meth:`_store_for_note_id` past the active blocks to the
        scheduled, done, and used-history collections so key handlers that work
        on a note in *any* phase (F9 restore-original) can resolve its owner.

        Parameters: self - controller; note_id - stable note identifier.
        Returns: owning store or None.
        """
        print(f"self={object.__repr__(self)} note_id=<private>")
        active = self._store_for_note_id(note_id)
        if active is not None:
            result = active
            print(None if result is None else "result=<private selection>")
            return result
        if any(entry.id == note_id for entry in self.scheduled_entries):
            result = self.scheduled_store
            print(None if result is None else "result=<private selection>")
            return result
        for store in (self.done_store, self.history_store):
            if store is None:
                continue
            if any(entry.id == note_id for entry in store.read_entries_sorted()):
                result = store
                print(None if result is None else "result=<private selection>")
                return result
        result = None
        print(None if result is None else "result=<private selection>")
        return result

    def _consume_marked(self, note_ids: list[str], keep: bool) -> None:
        """Move each marked active note done/archived, resolving ids one at a time.

        Store indices shift as notes are removed, so every id is re-resolved
        against the live store before it is moved.

        Parameters: self - controller; note_ids - ordered note identifiers; keep - whether to preserve notes after pasting.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_ids=<private> keep={keep}")
        for note_id in note_ids:
            source = self._store_for_note_id(note_id)
            if source is None:
                continue
            store_index = next(
                (
                    index
                    for index, entry in enumerate(source.read_entries_sorted())
                    if entry.id == note_id
                ),
                None,
            )
            if store_index is None:
                continue
            entry = next(
                (
                    e
                    for e in source.read_entries_sorted()
                    if e.id == note_id
                ),
                None,
            )
            if keep:
                source.acknowledge_notification_at(store_index)
                continue
            target = completion_collection_for_note(
                transferred=bool(
                    entry is not None
                    and getattr(entry, "agent_transferred", False)
                )
            )
            if target == "used_notes" and self.history_store is not None:
                moved = source.move_at_to(
                    store_index,
                    "used_notes",
                    target_cap=self.history_store.max_entries,
                )
                if moved is not None:
                    self._deactivate_linked_session(note_id)
            elif self.done_store is not None and target == "done_notes":
                moved = source.move_at_to(
                    store_index,
                    "done_notes",
                    target_cap=self.done_store.max_entries,
                )
                if moved is not None:
                    self._deactivate_linked_session(note_id)
            elif self.history_store is not None:
                moved = source.move_at_to(
                    store_index,
                    "used_notes",
                    target_cap=self.history_store.max_entries,
                )
                if moved is not None:
                    self._deactivate_linked_session(note_id)
            else:
                if source.remove_at(store_index) is not None:
                    self._deactivate_linked_session(note_id)
        print(None)

    def _select(self, keep: bool) -> RouteDecision:
        """Paste the highlighted note (Enter), optionally keeping it in place.

        Parameters: self - controller; keep - whether to preserve notes after pasting.
        Returns: route decision with optional paste binding.
        """
        print(f"self={object.__repr__(self)} keep={keep}")
        if not self.notes:
            result = False, None, None
            print(None if result is None else "result=<private selection>")
            return result
        if self._paste_blocked():
            result = True, None, None
            print(None if result is None else "result=<private selection>")
            return result
        marked = self._marked_display_indices()
        if marked:
            note_ids = [
                self._entry_at_unified_index(i).id
                for i in marked
                if self._entry_at_unified_index(i) is not None
            ]
            text = "\n\n".join(self.notes[i] for i in marked)
            self.log_entry(
                "notes_mode.py__select_multi", count=len(note_ids), keep=keep
            )
            self._consume_marked(note_ids, keep=keep)
            self.reset()
            result = False, HotkeyBinding(
                sequence="",
                action="paste_command",
                description="Paste selected notes",
                command=text,
                append_enter=False,
            ), None
            print(None if result is None else "result=<private selection>")
            return result
        index = min(self.cursor, len(self.notes) - 1)
        text = self.notes[index]
        selected_entry = self._entry_at_unified_index(index)
        self.log_entry("notes_mode.py__select", index=index, keep=keep, text=text)
        section = self._cursor_section()
        source = self._store_for_section(section)
        if keep:
            source.acknowledge_notification_at(self._store_index(index))
        elif self.done_store is not None:
            # Using up a note marks the task done: it moves to the done_notes
            # collection surfaced by the D view instead of the used history.
            moved = source.move_at_to(
                self._store_index(index),
                "done_notes",
                target_cap=self.done_store.max_entries,
            )
            if moved is not None:
                self._deactivate_linked_session(moved.id)
        else:
            if self._archive_active_at(index) is not None:
                if selected_entry is not None:
                    self._deactivate_linked_session(selected_entry.id)
        self.reset()
        binding = HotkeyBinding(
            sequence="",
            action="paste_command",
            description="Paste selected note",
            command=text,
            append_enter=False,
        )
        result = False, binding, None
        print(None if result is None else "result=<private selection>")
        return result


    def _unified_index_for_note_id(self, note_id: str) -> int | None:
        """Find a note's stable display index across the active stores.

        Parameters: self - controller; note_id - stable note identifier.
        Returns: visible position or None.
        """
        print(f"self={object.__repr__(self)} note_id=<private>")
        for index, entry in enumerate(self.in_progress_entries):
            if entry.id == note_id:
                result = index
                print(result)
                return result
        scheduled_start = self._in_progress_count()
        for index, entry in enumerate(self.scheduled_entries):
            if entry.id == note_id:
                result = scheduled_start + index
                print(result)
                return result
        todo_start = scheduled_start + self._scheduled_count()
        for index, entry in enumerate(self.entries):
            if entry.id == note_id:
                result = todo_start + index
                print(result)
                return result
        blocked_start = todo_start + len(self.entries)
        for index, entry in enumerate(self.blocked_entries):
            if entry.id == note_id:
                result = blocked_start + index
                print(result)
                return result
        result = None
        print(result)
        return result

    def _navigation_order(self) -> list[int] | None:
        """Choose the order in which the arrow keys visit the active list.

        Parameters: self - the controller.
        Returns: None, meaning top to bottom.
        """
        return None
