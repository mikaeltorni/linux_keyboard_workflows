"""Cursor navigation, section lookup, and multi-select/marking for notes overlay.

Splits the selection subsystem out of ``notes_mode.py``: it owns the combined
note list, the section boundaries used to map a flat cursor index onto the
per-collection stores, cursor movement (up/down/jump/page), history selection,
and the shift-range / marked-note bookkeeping shared by bulk actions.
"""

from __future__ import annotations

import math
import re
import time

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
    PAGE_SIZE,
    RouteDecision,
)


class NotesSelectionMixin:
    """Cursor movement, section resolution, and marked-note helpers.

    Mixed into :class:`~src.hotkey.notes_mode.NotesModeController`; every method
    relies on controller state (``self.store``, ``self.cursor``, ``self.marked``)
    rather than owning it, so the mixin stays free of its own constructor.
    """

    def _sync_combined_notes(self) -> None:
        """Rebuild the unified browse list (in progress / scheduled / todo / blocked)."""
        self.notes = (
            [entry.text for entry in self.in_progress_entries]
            + [entry.text for entry in self.scheduled_entries]
            + [entry.text for entry in self.entries]
            + [entry.text for entry in self.blocked_entries]
        )

    def _section_entries(self, section: str) -> list[NoteEntry]:
        """Return the display entry list backing an active-list block."""
        if section == "todo":
            return self.entries
        return getattr(self, f"{section}_entries")

    def _section_bounds(self) -> list[tuple[str, int, int]]:
        """Return ``(name, start, end)`` unified-index bounds per section.

        ``end`` is exclusive. Bounds follow :attr:`_SECTION_ORDER`, so all
        cursor/section math stays correct if sections are added or reordered.
        """
        bounds: list[tuple[str, int, int]] = []
        start = 0
        for name in self._SECTION_ORDER:
            end = start + len(self._section_entries(name))
            bounds.append((name, start, end))
            start = end
        return bounds

    def _section_for_index(self, index: int) -> str:
        """Return which block a unified browse-list index falls in."""
        bounds = self._section_bounds()
        for name, start, end in bounds:
            if index < end:
                return name
        return bounds[-1][0]

    def _cursor_section(self) -> str:
        """Return which block the cursor sits in (in_progress / scheduled / todo / blocked)."""
        return self._section_for_index(self.cursor)

    def _section_local_index(self) -> int:
        """Return the cursor index within the active block's entry list."""
        for name, start, end in self._section_bounds():
            if self.cursor < end:
                return self.cursor - start
        return self.cursor - start

    def _entry_at_unified_index(self, index: int) -> NoteEntry | None:
        """Return the note entry at a unified browse-list index, if any."""
        if index < 0:
            return None
        for name, start, end in self._section_bounds():
            if index < end:
                return self._section_entries(name)[index - start]
        return None

    def _store_for_section(self, section: str) -> NotesStore:
        """Return the backing store for an active-list block."""
        if section in ("in_progress", "scheduled", "blocked") and getattr(self, f"{section}_store") is not None:
            return getattr(self, f"{section}_store")
        return self.store

    def _active_store_for_cursor(self) -> NotesStore:
        """Return the store backing the note under the current cursor."""
        return self._store_for_section(self._cursor_section())

    def _store_index_for_section(self, section: str, local_index: int) -> int:
        """Translate a block-local display index into a store sorted index."""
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
            return local_index
        target_id = entries[local_index].id
        for store_index, entry in enumerate(store.read_entries_sorted()):
            if entry.id == target_id:
                return store_index
        return local_index

    def _store_index(self, index: int) -> int:
        """Translate a unified display index into the store's sorted index.

        The browse list may be narrowed by project/tag filters or daily-task
        exclusion, so positions in the combined display do not match
        :meth:`NotesStore.read_entries_sorted` positions. Store ``*_at``
        mutations must use the store's own index or they hit the wrong note.

        Args:
            index: Index of the note in the unified (possibly filtered) list.

        Returns:
            The matching index in the unfiltered sorted store listing.
        """
        for name, start, end in self._section_bounds():
            if index < end:
                return self._store_index_for_section(name, index - start)
        return self._store_index_for_section(self._SECTION_ORDER[-1], index - start)

    def _keep_cursor_in_section(self, section: str, local_index: int) -> None:
        """Re-anchor the cursor to ``local_index`` within ``section`` after a reload.

        Args:
            section: The block the cursor sat in before the mutation.
            local_index: The cursor's row offset within that block.
        """
        section_lengths = (
            ("in_progress", len(self.in_progress_entries)),
            ("scheduled", len(self.scheduled_entries)),
            ("todo", len(self.entries)),
            ("blocked", len(self.blocked_entries)),
        )
        start = 0
        for name, length in section_lengths:
            if name == section:
                if length:
                    self.cursor = start + min(local_index, length - 1)
                else:
                    # The block emptied; clamp to the nearest remaining row.
                    total = len(self.notes)
                    self.cursor = min(self.cursor, total - 1) if total else 0
                self.revealed = max(
                    self.revealed, min(self.cursor + 1, len(self.notes))
                )
                return
            start += length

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
        """Move the selection up, wrapping to the bottom when leaving the top."""
        self.multiline_expanded = False
        navigation = (
            self._navigation_indices()
            if self.list_kind == "active"
            else list(range(len(self.notes)))
        )
        if not navigation:
            return
        try:
            position = navigation.index(self.cursor)
        except ValueError:
            position = 0
        if position <= 0:
            self.cursor = navigation[-1]
            self.revealed = len(self.notes)
            return
        self.cursor = navigation[position - 1]

    def _move_down(self) -> None:
        """Advance the selection, revealing another page at the boundary.

        Wrapping to the top happens once the last row is both reached and
        revealed, so paginated lists still expand page-by-page before the
        final wrap.
        """
        self.multiline_expanded = False
        total = len(self.notes)
        if total == 0:
            return
        navigation = (
            self._navigation_indices()
            if self.list_kind == "active"
            else list(range(total))
        )
        if not navigation:
            return
        try:
            position = navigation.index(self.cursor)
        except ValueError:
            position = 0
        if position >= len(navigation) - 1 and self.revealed >= total:
            self.cursor = navigation[0]
            self.revealed = min(PAGE_SIZE, total) if self.paginated else total
            return
        target = navigation[min(position + 1, len(navigation) - 1)]
        if target >= self.revealed and self.revealed < total:
            self.revealed = min(total, self.revealed + PAGE_SIZE)
        self.cursor = min(target, total - 1, max(self.revealed - 1, 0))

    def _jump(self, direction: int, count: int = NAV_JUMP_SIZE) -> None:
        """Move the selection ``count`` rows without wrapping (Ctrl+↑/↓).

        Steps through :meth:`_move_up`/:meth:`_move_down` so pagination
        reveals behave exactly as with single-row moves, but stops at the
        list edges instead of wrapping so a big jump never overshoots past
        the top or bottom.

        Args:
            direction: ``-1`` to jump up, ``1`` to jump down.
            count: Maximum number of rows to move.
        """
        step = self._move_up if direction < 0 else self._move_down
        for _ in range(count):
            navigation = (
                self._navigation_indices()
                if self.list_kind == "active"
                else list(range(len(self.notes)))
            )
            if not navigation:
                return
            try:
                position = navigation.index(self.cursor)
            except ValueError:
                position = 0
            if direction < 0 and position <= 0:
                return
            if (
                direction > 0
                and position >= len(navigation) - 1
                and self.revealed >= len(self.notes)
            ):
                return
            step()

    def _jump_to_section_edge(self, direction: int) -> None:
        """Jump to the top/bottom of the cursor's section (Ctrl+Shift+↑/↓).

        Up moves to the first row of the current section; pressing it again at
        that edge crosses into the first row of the previous section. Down
        mirrors this with last rows and the next section. Section membership is
        looked up per navigation row via :meth:`_section_for_index`, so the jump
        keeps working unchanged when a new section is added to
        :attr:`_SECTION_ORDER` — every row follows its section's displayed
        position, including chained tasks in the Blocked section.

        Args:
            direction: ``-1`` to jump up, ``1`` to jump down.
        """
        total = len(self.notes)
        if total == 0:
            return
        self.multiline_expanded = False
        navigation = (
            self._navigation_indices()
            if self.list_kind == "active"
            else list(range(total))
        )
        if not navigation:
            return
        sections = [self._section_for_index(index) for index in navigation]
        try:
            position = navigation.index(self.cursor)
        except ValueError:
            position = 0
        current = sections[position]
        if direction < 0:
            edge = sections.index(current)
            if position > edge:
                target = edge
            elif position == 0:
                return
            else:
                target = sections.index(sections[position - 1])
        else:
            edge = len(sections) - 1 - sections[::-1].index(current)
            if position < edge:
                target = edge
            elif position >= len(sections) - 1:
                return
            else:
                nxt = sections[position + 1]
                target = len(sections) - 1 - sections[::-1].index(nxt)
        index = navigation[target]
        if index >= self.revealed:
            self.revealed = min(total, index + 1)
        self.cursor = index

    def _toggle_mark(self) -> RouteDecision:
        """Toggle the spacebar multi-select mark on the highlighted note.

        Marking advances the selection so pressing space repeatedly checks a
        run of consecutive notes. Marks only apply to the active list.

        Returns:
            A swallow decision; the list re-renders with the mark updated.
        """
        if not self.notes:
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        entry = self._entry_at_unified_index(index)
        if entry is None:
            return False, None, None
        if self._cursor_section() == "scheduled":
            self.logger.info(
                "notes_mode.py:scheduled_multi_select_noop",
                note_id=entry.id,
            )
            return False, None, None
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
        return False, None, None

    def _shift_select_move(self, direction: int) -> RouteDecision:
        """Grow or shrink the Shift+↑/↓ range selection on the active list.

        The first Shift+arrow press anchors the range on the highlighted row;
        each further press while Shift stays held moves the cursor one row and
        re-marks every note between the anchor and the cursor — selecting
        more, or less when stepping back toward the anchor. The range is
        merged into the regular spacebar marks, so every multi-note action
        (Enter send-to-agent, project tagging, →/f done) sees one selection.

        Args:
            direction: ``-1`` for Shift+↑, ``1`` for Shift+↓.

        Returns:
            A swallow decision; the list re-renders with the range updated.
        """
        if not self.notes:
            return False, None, None
        if self._cursor_section() == "scheduled":
            self.logger.info("notes_mode.py:scheduled_shift_select_noop")
            return False, None, None
        navigation = self._multi_select_navigation()
        if not navigation:
            return False, None, None
        if self._shift_select_anchor is None:
            self._shift_select_anchor = min(self.cursor, len(self.notes) - 1)
        # Step without wrapping so the range never inverts across the list
        # edge (a wrap would silently flip which side of the anchor grows).
        try:
            position = navigation.index(self.cursor)
        except ValueError:
            return False, None, None
        if direction < 0:
            if position > 0:
                self.cursor = navigation[position - 1]
        elif position < len(navigation) - 1:
            target = navigation[position + 1]
            if target >= self.revealed and self.revealed < len(self.notes):
                self.revealed = min(len(self.notes), self.revealed + PAGE_SIZE)
            self.cursor = min(
                target, len(self.notes) - 1, max(self.revealed - 1, 0)
            )
        self.expanded = False
        self.multiline_expanded = False
        self._refresh_shift_range()
        self.overlay.update(self._render_view())
        return False, None, None

    def _refresh_shift_range(self) -> None:
        """Re-mark every note between the Shift-select anchor and the cursor.

        Only the ids owned by the current range are replaced, so independent
        spacebar marks (and earlier committed ranges) survive shrinking.
        Scheduled rows are excluded: their actions are time-based and never
        apply to a multi-selection.
        """
        anchor = self._shift_select_anchor
        if anchor is None:
            return
        navigation = self._multi_select_navigation()
        if not navigation or not self.notes:
            return
        try:
            start = navigation.index(min(anchor, len(self.notes) - 1))
        except ValueError:
            start = 0
        try:
            end = navigation.index(min(self.cursor, len(self.notes) - 1))
        except ValueError:
            end = start
        low, high = (start, end) if start <= end else (end, start)
        new_ids: set[str] = set()
        for nav_position in range(low, high + 1):
            index = navigation[nav_position]
            entry = self._entry_at_unified_index(index)
            if entry is not None:
                new_ids.add(entry.id)
        self._marked_ids -= self._shift_range_ids
        self._shift_range_ids = new_ids
        self._marked_ids |= new_ids
        self.log_entry(
            "notes_mode.py__shift_select_range",
            anchor=self._shift_select_anchor,
            cursor=self.cursor,
            selected=len(self._marked_ids),
        )

    def _multi_select_navigation(self) -> list[int]:
        """Return active-list navigation rows eligible for multi-selection."""
        navigation = self._navigation_indices()
        scheduled_start = self._in_progress_count()
        scheduled_end = scheduled_start + self._scheduled_count()
        return [
            index
            for index in navigation
            if not scheduled_start <= index < scheduled_end
        ]

    def _clear_multi_select(self) -> None:
        """Drop every mark plus the Shift-select anchor/range bookkeeping."""
        self._marked_ids.clear()
        self._shift_range_ids = set()
        self._shift_select_anchor = None

    def _marked_note_ids(self) -> list[str]:
        """Return marked active-note ids in visible top-to-bottom order."""
        return [
            entry.id
            for index in self._marked_display_indices()
            if (entry := self._entry_at_unified_index(index)) is not None
        ]

    def _marked_texts(self) -> list[str]:
        """Return the text of every marked active note, top-to-bottom."""
        return [
            entry.text
            for index in self._marked_display_indices()
            if (entry := self._entry_at_unified_index(index)) is not None
        ]

    def _marked_display_indices(self) -> list[int]:
        """Return the display indices of marked notes, in top-to-bottom order."""
        if not self._marked_ids:
            return []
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
        return indices

    def _store_index_of_id(self, note_id: str) -> int | None:
        """Return the current sorted-store index of a note by stable id, if present."""
        for store_index, entry in enumerate(self.store.read_entries_sorted()):
            if entry.id == note_id:
                return store_index
        if self.in_progress_store is not None:
            for store_index, entry in enumerate(
                self.in_progress_store.read_entries_sorted()
            ):
                if entry.id == note_id:
                    return store_index
        if self.blocked_store is not None:
            for store_index, entry in enumerate(
                self.blocked_store.read_entries_sorted()
            ):
                if entry.id == note_id:
                    return store_index
        return None

    def _store_for_note_id(self, note_id: str) -> NotesStore | None:
        """Return which active store currently holds a note id."""
        if any(entry.id == note_id for entry in self.in_progress_entries):
            return self.in_progress_store
        if any(entry.id == note_id for entry in self.entries):
            return self.store
        if any(entry.id == note_id for entry in self.blocked_entries):
            return self.blocked_store
        return None

    def _store_for_any_note_id(self, note_id: str) -> NotesStore | None:
        """Return which store holds a note id, including finished phases.

        Extends :meth:`_store_for_note_id` past the active blocks to the
        scheduled, done, and used-history collections so key handlers that work
        on a note in *any* phase (F9 restore-original) can resolve its owner.

        Args:
            note_id: Stable note id to locate.

        Returns:
            The owning store, or ``None`` when no loaded collection has the id.
        """
        active = self._store_for_note_id(note_id)
        if active is not None:
            return active
        if any(entry.id == note_id for entry in self.scheduled_entries):
            return self.scheduled_store
        for store in (self.done_store, self.history_store):
            if store is None:
                continue
            if any(entry.id == note_id for entry in store.read_entries_sorted()):
                return store
        return None

    def _consume_marked(self, note_ids: list[str], keep: bool) -> None:
        """Move each marked active note done/archived, resolving ids one at a time.

        Store indices shift as notes are removed, so every id is re-resolved
        against the live store before it is moved.

        Args:
            note_ids: Stable ids of the marked notes to consume.
            keep: When True keep the notes in place (Ctrl paste), only
                acknowledging their notification bell; when False mark them done
                (or archive to the used history when no done store exists).
        """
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

    def _select(self, keep: bool) -> RouteDecision:
        """Paste the highlighted note (Enter), optionally keeping it in place.

        Args:
            keep: When True keep the note in the list (Ctrl+Enter); when False
                mark it done after pasting (plain Enter).

        Returns:
            A route decision carrying a synthetic ``paste_command`` binding that
            pastes the note text, or a swallow decision when the list is empty.
        """
        if not self.notes:
            return False, None, None
        if self._paste_blocked():
            return True, None, None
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
            return False, HotkeyBinding(
                sequence="",
                action="paste_command",
                description="Paste selected notes",
                command=text,
                append_enter=False,
            ), None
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
        return False, binding, None


    def _unified_index_for_note_id(self, note_id: str) -> int | None:
        """Find a note's stable display index across the active stores."""
        for index, entry in enumerate(self.in_progress_entries):
            if entry.id == note_id:
                return index
        scheduled_start = self._in_progress_count()
        for index, entry in enumerate(self.scheduled_entries):
            if entry.id == note_id:
                return scheduled_start + index
        todo_start = scheduled_start + self._scheduled_count()
        for index, entry in enumerate(self.entries):
            if entry.id == note_id:
                return todo_start + index
        blocked_start = todo_start + len(self.entries)
        for index, entry in enumerate(self.blocked_entries):
            if entry.id == note_id:
                return blocked_start + index
        return None

    def _navigation_indices(self) -> list[int]:
        """Return active-row indices in the same flat order as the rendered sections.

        Chained tasks stay in the blocked collection for workflow safety and
        appear in the Blocked table, so navigation follows the unified section
        order instead of walking a parent/child tree. The list is cached because
        Up/Down invoke this method on every keypress; the cache is invalidated
        whenever the active lists change.
        """
        if self._navigation_indices_cache is not None:
            return self._navigation_indices_cache
        self._navigation_indices_cache = list(range(len(self.notes)))
        return self._navigation_indices_cache
