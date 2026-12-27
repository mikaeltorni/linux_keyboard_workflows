"""Note lifecycle mutations for the notes overlay.

Covers duplication, deletion (single, marked, and confirmation flow), archive
and pin toggles, section moves, and todo/in-progress/blocked/done state
transitions. Mixed into :class:`NotesModeController`.
"""

import re
import time

from .. import native
from ..notes.worktree_transfer import (
    completion_collection_for_note,
)
from ..notes.notes_store import (
    NoteEntry,
)
from .notes_mode_constants import (
    NOTES_OVERLAY_COLOR,
    RouteDecision,
)


class NotesLifecycleMixin:
    """Create, duplicate, delete, archive, and re-section notes."""

    def _duplicate_selected(self) -> RouteDecision:
        """Clone the highlighted note as a fresh duplicate kept in the list.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        if self.list_kind not in ("active", "daily") or not self.notes:
            result = False, None, None
            print(result)
            return result
        marked_ids = self._marked_note_ids()
        if marked_ids:
            result = self._duplicate_marked(marked_ids)
            print(result)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        store_index = self._store_index(index)
        store = self._active_store_for_cursor()
        clone = store.duplicate_at(store_index)
        if clone is None:
            result = False, None, None
            print(result)
            return result
        self.log_entry(
            "notes_mode.py__duplicate_selected",
            index=index,
            store_index=store_index,
            note_id=clone.id,
        )
        self._refresh_after_mutation(is_history=False)
        # The daily view is a filtered slice of the active stash; the generic
        # refresh re-reads every active block, so re-apply the daily filter so
        # the cloned note (and any others) are reflected in the open view.
        if self.list_kind == "daily":
            self.entries = [
                entry for entry in self.store.read_entries_sorted() if entry.daily
            ]
            self.notes = [entry.text for entry in self.entries]
            self.revealed = len(self.notes)
            self.overlay.update(self._render_view())
        notifier = self.copy_notifier
        if notifier is not None:
            notifier.show_duplicate(clone.text)
        result = False, None, None
        print(result)
        return result

    def _duplicate_marked(self, note_ids: list[str]) -> RouteDecision:
        """Clone every marked note, resolving stable ids one at a time.

        Parameters: self - controller; note_ids - selected note identities.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} note_ids=<private>")
        clones = 0
        last_text: str | None = None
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
            clone = source.duplicate_at(store_index)
            if clone is None:
                continue
            clones += 1
            last_text = clone.text
        self.log_entry(
            "notes_mode.py__duplicate_marked",
            marked=len(note_ids),
            clones=clones,
        )
        if not clones:
            result = False, None, None
            print(result)
            return result
        self._refresh_after_mutation(is_history=False)
        # The daily view is a filtered slice of the active stash; the generic
        # refresh re-reads every active block, so re-apply the daily filter so
        # the clones are reflected in the open view.
        if self.list_kind == "daily":
            self.entries = [
                entry for entry in self.store.read_entries_sorted() if entry.daily
            ]
            self.notes = [entry.text for entry in self.entries]
            self.revealed = len(self.notes)
            self.overlay.update(self._render_view())
        notifier = self.copy_notifier
        if notifier is not None:
            notifier.show_duplicate(
                last_text if clones == 1 else f"{clones} notes duplicated"
            )
        result = False, None, None
        print(result)
        return result

    def _toggle_used_archive(self, in_used_archive: bool) -> RouteDecision:
        """Switch between the active list and the used-notes archive.

        Parameters: self - controller; in_used_archive - used archive is visible.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} in_used_archive={in_used_archive}")
        self._pending_delete = None
        self._pending_paste = None
        self._pending_prompt_copy = None
        self._hide_confirm_popup()
        if in_used_archive:
            result = self.enter_view(from_top=True, paginated=self._return_paginated)
            print(result)
            return result
        if self.history_store is None:
            result = False, None, None
            print(result)
            return result
        self._return_paginated = self.paginated
        result = self.enter_history_view()
        print(result)
        return result

    def _delete_selected(self, is_history: bool, shift_down: set[int]) -> RouteDecision:
        """Delete the highlighted note without leaving the list.

        Parameters: self - controller; is_history - secondary list is visible; shift_down - held Shift keys.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history} shift_down={shift_down}")
        if not self.notes:
            result = False, None, None
            print(result)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        text = self.notes[index]
        preview = text if len(text) <= 60 else text[:57] + "…"
        if is_history:
            if self.list_kind == "history":
                self.log_entry(
                    "notes_mode.py__arm_history_delete", index=index, text=text
                )
                self._pending_delete = {
                    "kind": "history",
                    "index": index,
                    "preview": preview,
                }
                self._show_confirm_popup()
                self.overlay.update(self._render_view())
                result = False, None, None
                print(result)
                return result
            aux_store = self._aux_store()
            if aux_store is not None:
                aux_store.remove_at(index)
            self._refresh_after_mutation(is_history)
            result = False, None, None
            print(result)
            return result
        selected_entry = self._entry_at_unified_index(index)
        marked_ids = self._marked_note_ids()
        if shift_down:
            if marked_ids:
                self.log_entry(
                    "notes_mode.py__arm_permanent_delete_multi",
                    count=len(marked_ids),
                )
                self._pending_delete = {
                    "kind": "active_multi",
                    "index": index,
                    "note_ids": marked_ids,
                    "preview": self._multi_delete_preview(len(marked_ids)),
                }
            else:
                self.log_entry(
                    "notes_mode.py__arm_permanent_delete", index=index, text=text
                )
                self._pending_delete = {
                    "kind": "active",
                    "index": index,
                    "note_id": selected_entry.id if selected_entry is not None else None,
                    "preview": preview,
                }
            self._show_confirm_popup()
            self.overlay.update(self._render_view())
            result = False, None, None
            print(result)
            return result
        if marked_ids:
            self.log_entry(
                "notes_mode.py__delete_selected_multi", count=len(marked_ids)
            )
            self._delete_marked(marked_ids, permanent=False)
            self._clear_multi_select()
            self._refresh_after_mutation(is_history)
            result = False, None, None
            print(result)
            return result
        self.log_entry(
            "notes_mode.py__delete_selected", index=index, is_history=False, text=text
        )
        archived = self._archive_active_at(index)
        if archived is not None and selected_entry is not None:
            self._cleanup_deleted_session(selected_entry.id)
        self._refresh_after_mutation(is_history)
        result = False, None, None
        print(result)
        return result

    @staticmethod
    def _multi_delete_preview(count: int) -> str:
        """Return the confirmation preview text for a multi-selection delete.

        Parameters: count - selection size.
        Returns: selection preview.
        """
        print(f"count={count}")
        result = f"{count} selected notes" if count != 1 else "1 selected note"
        print(result)
        return result

    def _delete_marked(self, note_ids: list[str], permanent: bool) -> int:
        """Archive or permanently drop every marked active note.

        Parameters: self - controller; note_ids - selected note identities; permanent - remove without archiving.
        Returns: number of affected notes.
        """
        print(f"self={object.__repr__(self)} note_ids=<private> permanent={permanent}")
        deleted = 0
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
            if permanent or self.history_store is None:
                deleted_entry = source.remove_at(store_index)
            else:
                deleted_entry = source.move_at_to(
                    store_index,
                    "used_notes",
                    target_cap=self.history_store.max_entries,
                )
            if deleted_entry is not None:
                deleted += 1
                self._cleanup_deleted_session(note_id)
        if deleted:
            self.log_entry(
                "notes_mode.py__delete_marked",
                count=deleted,
                permanent=permanent,
            )
        result = deleted
        print(result)
        return result

    def _execute_pending_delete(self) -> None:
        """Permanently remove the note named by :attr:`_pending_delete`.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        pending = self._pending_delete
        if pending is None:
            print(None)
            return
        kind = pending["kind"]
        index = pending["index"]
        self.log_entry(
            "notes_mode.py__confirm_permanent_delete", kind=kind, index=index
        )
        if kind == "active":
            deleted = self._permanently_delete_active_at(index)
            note_id = pending.get("note_id")
            if deleted is not None and isinstance(note_id, str) and note_id:
                self._cleanup_deleted_session(note_id)
        elif kind == "active_multi":
            # The marked ids were captured when the prompt was armed, so the
            # confirmation covers exactly the selection the user saw counted.
            self._delete_marked(list(pending.get("note_ids", ())), permanent=True)
            self._clear_multi_select()
        elif kind == "history" and self.history_store is not None:
            self.history_store.remove_at(index)
        print(None)

    def _toggle_selected_pin(
        self, sweep_code: int | None = None
    ) -> RouteDecision:
        """Toggle pin on the selected active note and re-render.

        Parameters: self - controller; sweep_code - held pin key.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} sweep_code={sweep_code}")
        if not self.notes:
            result = False, None, None
            print(result)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = False, None, None
            print(result)
            return result
        source = self._active_store_for_cursor()
        if source is None:
            result = False, None, None
            print(result)
            return result
        new_pinned = not target.pinned
        self.log_entry(
            "notes_mode.py__toggle_selected_pin",
            note_id=target.id,
            pinned=new_pinned,
        )
        if sweep_code is not None:
            source.begin_sync_batch()
            self._sweep_batch_open = True
        source.toggle_pin_at(self._store_index(index))
        self._apply_to_marked("pin", new_pinned, skip_id=target.id)
        if sweep_code is not None:
            self._sweep_code = sweep_code
            self._sweep_action = ("pin", new_pinned)
        # The pinned note re-sorts to the top of its band; the caret must not
        # ride along with it, so keep the selection on its current row.
        self._reload_active_keeping_cursor()
        self.overlay.update(self._render_view())
        result = False, None, None
        print(result)
        return result

    def _archive_active_at(self, index: int) -> NoteEntry | str | None:
        """Move an active note into the used-notes history with all metadata.

        Parameters: self - controller; index - unified row.
        Returns: archived entry or removed text, if found.
        """
        print(f"self={object.__repr__(self)} index={index}")
        section = self._cursor_section()
        source = self._store_for_section(section)
        store_index = self._store_index(index)
        if self.history_store is not None:
            result = source.move_at_to(
                store_index, "used_notes", target_cap=self.history_store.max_entries
            )
            print("result=<private>")
            return result
        result = source.remove_at(store_index)
        print("result=<private>")
        return result

    def _permanently_delete_active_at(self, index: int) -> str | None:
        """Remove an active note without recording it in the used archive.

        Parameters: self - controller; index - unified row.
        Returns: removed text or None.
        """
        print(f"self={object.__repr__(self)} index={index}")
        section = self._cursor_section()
        source = self._store_for_section(section)
        store_index = self._store_index(index)
        result = source.remove_at(store_index)
        print("result=<private>")
        return result

    def _cleanup_deleted_session(self, note_id: str) -> None:
        """Queue cleanup for an agent session owned by a deleted note.

        Parameters: self - controller; note_id - stable note identifier.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_id=<private>")
        self.log_entry("notes_mode.py:delete_session_cleanup", note_id=note_id)
        self._deactivate_linked_session(note_id)
        print(None)

    def _move_section_at(self, index: int, target: str) -> None:
        """Move the note under ``index`` into another active block/store.

        Parameters: self - controller; index - unified row; target - destination section.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} index={index} target={target}")
        source_section = self._cursor_section()
        if source_section == target:
            print(None)
            return
        source = self._store_for_section(source_section)
        store_index = self._store_index(index)
        # The todo block is backed by ``store`` (current_notes), which always
        # exists, so only the in_progress/blocked destinations check for a store.
        if target == "todo":
            dest = "todo"
        else:
            dest = target if getattr(self, f"{target}_store") is not None else "todo"
        dest_collection = {
            "in_progress": "in_progress_notes",
            "scheduled": "scheduled_notes",
            "todo": "current_notes",
            "blocked": "blocked_notes",
        }[dest]
        source.move_at_to(store_index, dest_collection)
        print(None)

    def _move_marked_to_section(self, target: str) -> int:
        """Move every marked active note into one active-list section.

        Parameters: self - controller; target - destination section.
        Returns: number of affected notes.
        """
        print(f"self={object.__repr__(self)} target={target}")
        note_ids = self._marked_note_ids()
        if not note_ids:
            result = 0
            print(result)
            return result
        destination = target
        if destination == "blocked" and self.blocked_store is None:
            destination = "todo"
        destination_collection = {
            "todo": "current_notes",
            "blocked": "blocked_notes",
        }[destination]
        moved = 0
        for note_id in note_ids:
            source = self._store_for_note_id(note_id)
            if source is None or source.collection == destination_collection:
                continue
            store_index = next(
                (
                    index
                    for index, entry in enumerate(source.read_entries_sorted())
                    if entry.id == note_id
                ),
                None,
            )
            if store_index is not None and source.move_at_to(
                store_index, destination_collection
            ) is not None:
                moved += 1
        if moved:
            self.log_entry(
                "notes_mode.py__move_marked_section",
                count=moved,
                target=destination,
            )
        result = moved
        print(result)
        return result

    def _promote_todo_to_in_progress(self) -> str | None:
        """Move the selected todo (or blocked) note into in progress.

        Parameters: self - controller.
        Returns: promoted note identifier or None.
        """
        print(f"self={object.__repr__(self)}")
        section = self._cursor_section()
        if section == "in_progress":
            result = None
            print(result)
            return result
        if section == "todo":
            entries, source_store = self.entries, self.store
        elif section == "scheduled":
            entries, source_store = self.scheduled_entries, self.scheduled_store
        else:
            entries, source_store = self.blocked_entries, self.blocked_store
        if not entries or source_store is None or self.in_progress_store is None:
            result = None
            print(result)
            return result
        local = self._section_local_index()
        note_id = entries[local].id
        self.log_entry(
            "notes_mode.py__promote_todo_to_in_progress",
            note_id=note_id,
            local_index=local,
            from_section=section,
        )
        source_store.move_at_to(
            self._store_index_for_section(section, local),
            "in_progress_notes",
        )
        self._reload_active_lists()
        for index, entry in enumerate(self.in_progress_entries):
            if entry.id == note_id:
                self.cursor = index
                self._notify_in_progress(entry)
                break
        result = note_id
        print("result=<private>")
        return result

    def _promote_todo_to_in_progress_route(self) -> RouteDecision:
        """Move the selected todo into in progress and refresh the browse view.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        if self._marked_ids:
            note_ids = self._marked_note_ids()
            self._promote_marked_to_in_progress(note_ids)
            self._clear_multi_select()
            self.expanded = False
            self.overlay.update(self._render_view())
            result = False, None, None
            print(result)
            return result
        if self._promote_todo_to_in_progress() is None:
            result = False, None, None
            print(result)
            return result
        self.expanded = False
        self.overlay.update(self._render_view())
        result = False, None, None
        print(result)
        return result

    def _unblock_to_todo_route(self) -> RouteDecision:
        """Move the selected blocked note back into the todo list and redraw.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        if not self.blocked_entries or self.blocked_store is None:
            result = False, None, None
            print(result)
            return result
        local = self._section_local_index()
        note_id = self.blocked_entries[local].id
        self.log_entry(
            "notes_mode.py__unblock_note_route",
            note_id=note_id,
            local_index=local,
        )
        self.blocked_store.move_at_to(
            self._store_index_for_section("blocked", local),
            "current_notes",
        )
        self._reload_active_lists()
        # Keep the cursor on its row slot in the Blocked block; the note
        # travels to todo without dragging the selection along.
        self._keep_cursor_in_section("blocked", local)
        self.expanded = False
        self.overlay.update(self._render_view())
        result = False, None, None
        print(result)
        return result

    def _demote_marked_to_todo(self) -> RouteDecision:
        """Demote every marked In Progress or Blocked note back to Todo.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        moved = self._move_marked_to_section("todo")
        if not moved:
            result = False, None, None
            print(result)
            return result
        self._clear_multi_select()
        self._reload_active_lists()
        self.cursor = min(self.cursor, max(len(self.notes) - 1, 0))
        self.expanded = False
        self.overlay.update(self._render_view())
        result = False, None, None
        print(result)
        return result

    def _promote_marked_to_in_progress(self, note_ids: list[str]) -> None:
        """Move every selected todo/blocked note into the In Progress block.

        Parameters: self - controller; note_ids - selected note identities.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_ids=<private>")
        if self.in_progress_store is None:
            print(None)
            return
        promoted: list[str] = []
        for note_id in note_ids:
            source = self._store_for_note_id(note_id)
            if source is None or source is self.in_progress_store:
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
            if source.move_at_to(store_index, "in_progress_notes") is not None:
                promoted.append(note_id)
        self._reload_active_lists()
        for note_id in promoted:
            for entry in self.in_progress_entries:
                if entry.id == note_id:
                    self._notify_in_progress(entry)
                    break
        if promoted:
            self.log_entry(
                "notes_mode.py__promote_marked_to_in_progress",
                count=len(promoted),
            )
        print(None)


    def _demote_in_progress_to_todo(self) -> RouteDecision:
        """Move the selected in-progress task back to the todo list.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        if not self.in_progress_entries or self.in_progress_store is None:
            result = False, None, None
            print(result)
            return result
        local = self._section_local_index()
        note_id = self.in_progress_entries[local].id
        self.log_entry(
            "notes_mode.py__demote_in_progress_to_todo",
            note_id=note_id,
            local_index=local,
        )
        self.in_progress_store.move_at_to(
            self._store_index_for_section("in_progress", local),
            "current_notes",
        )
        self._reload_active_lists()
        # Keep the cursor on its row slot in the In Progress block; the note
        # travels to todo without dragging the selection along.
        self._keep_cursor_in_section("in_progress", local)
        self.expanded = False
        self.overlay.update(self._render_view())
        result = False, None, None
        print(result)
        return result

    def _toggle_blocked(self) -> RouteDecision:
        """Move the selected active note into or out of the Blocked tab.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        if not self.notes:
            result = False, None, None
            print(result)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        section = self._cursor_section()
        local_index = self._section_local_index()
        if self._marked_ids and section in ("in_progress", "todo", "blocked"):
            target = "todo" if section == "blocked" else "blocked"
            moved = self._move_marked_to_section(target)
            if moved:
                self._clear_multi_select()
                self._reload_active_lists()
                self.cursor = min(self.cursor, max(len(self.notes) - 1, 0))
                self.expanded = False
                self.overlay.update(self._render_view())
            result = False, None, None
            print(result)
            return result
        note_id = (
            self._entry_at_unified_index(index).id
            if self._entry_at_unified_index(index) is not None
            else None
        )
        if section == "blocked":
            self._move_section_at(index, "todo")
            self.log_entry("notes_mode.py__unblock_note", note_id=note_id)
        else:
            self._move_section_at(index, "blocked")
            self.log_entry("notes_mode.py__block_note", note_id=note_id, from_section=section)
        self._reload_active_lists()
        # Keep the cursor where it was: same block, same row slot (clamped to
        # the block's new length). Only when the block emptied does the cursor
        # fall back to the nearest remaining row in the unified list.
        self._keep_cursor_in_section(section, local_index)
        self.expanded = False
        self.overlay.update(self._render_view())
        result = False, None, None
        print(result)
        return result

    def _notify_in_progress(self, entry: NoteEntry) -> None:
        """Show the yellow in-progress toast for one promoted note.

        Parameters: self - controller; entry - candidate note.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} entry=<private>")
        notifier = self.workflow_notifier
        if notifier is None:
            print(None)
            return
        notifier.show_in_progress(entry)
        print(None)

    def _notify_done(self, entry: NoteEntry) -> None:
        """Show the green done toast with post-move project completion stats.

        Parameters: self - controller; entry - candidate note.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} entry=<private>")
        notifier = self.workflow_notifier
        if notifier is None or self.done_store is None:
            print(None)
            return
        notifier.show_done(entry, self.store)
        print(None)

    def _mark_done(self) -> RouteDecision:
        """Mark the highlighted note (or every marked note) done without pasting.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        if not self.notes:
            result = False, None, None
            print(result)
            return result
        marked = self._marked_display_indices()
        if marked:
            done_entries = [
                entry
                for i in marked
                if (entry := self._entry_at_unified_index(i)) is not None
            ]
            if self.in_progress_store is not None:
                in_progress_ids = {
                    entry.id
                    for entry in self.in_progress_store.read_entries_sorted()
                }
                for entry in done_entries:
                    if entry.id in in_progress_ids:
                        review = self._open_completion_review(entry)
                        if review is not None:
                            result = review
                            print(result)
                            return result
            note_ids = [entry.id for entry in done_entries]
            self.log_entry("notes_mode.py__mark_done_multi", count=len(note_ids))
            self._consume_marked(note_ids, keep=False)
            for entry in done_entries:
                self._notify_done(entry)
            self._clear_multi_select()
            self._refresh_after_mutation(is_history=False)
            if not self.notes:
                self.reset()
            result = False, None, None
            print(result)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        text = self.notes[index]
        section = self._cursor_section()
        source = self._store_for_section(section)
        done_entry = self._entry_at_unified_index(index)
        # Mirrored Trello cards live on the board, not in any store: completing
        # one moves it to the board's Done list and the list rebuilds itself.
        if done_entry is not None and self._trello_complete_note(done_entry):
            self.log_entry("notes_mode.py__mark_done_trello", index=index)
            self._refresh_after_mutation(is_history=False)
            result = False, None, None
            print(result)
            return result
        if section == "in_progress" and done_entry is not None:
            review = self._open_completion_review(done_entry)
            if review is not None:
                result = review
                print(result)
                return result
        self.log_entry(
            "notes_mode.py__mark_done",
            index=index,
            section=section,
            text=text,
        )
        # Transferred notes go to the archive (used_notes), not the done list.
        target_collection = completion_collection_for_note(
            transferred=bool(
                done_entry is not None
                and getattr(done_entry, "agent_transferred", False)
            )
        )
        if target_collection == "used_notes":
            moved = self._archive_active_at(index)
        elif self.done_store is not None:
            moved = source.move_at_to(
                self._store_index(index),
                "done_notes",
                target_cap=self.done_store.max_entries,
            )
        else:
            moved = self._archive_active_at(index)
        if done_entry is not None:
            if moved is not None:
                self._deactivate_linked_session(done_entry.id)
            self._notify_done(done_entry)
        # Re-read the active list so the marked note disappears; close the
        # overlay once nothing is left to browse.
        self._refresh_after_mutation(is_history=False)
        if not self.notes:
            self.reset()
        result = False, None, None
        print(result)
        return result
    def _open_completion_review(
        self, entry: NoteEntry
    ) -> RouteDecision | None:
        """Open the shared reviewer before a review-required In Progress close.

        Parameters: self - Notes controller; entry - selected In Progress note.
        Returns: the review decision, or None when review does not apply.
        """
        print(f"self={object.__repr__(self)} entry=<private>")
        project = self._project_for_entry(entry, refresh=True)
        required = project is not None and native.call("stack_known", text=str(project.path))
        if project is not None and project.vibe and not required:
            self.log_entry(
                "notes_mode.py__completion_review_skipped_vibe",
                note_id=entry.id,
                project=project.name,
            )
            print(None)
            return None
        reviewer = self.review_controller
        if reviewer is None:
            self.log_entry(
                "notes_mode.py:completion_review_unavailable",
                note_id=entry.id,
            )
            result = (False, None, None) if required else None
            if required:
                self.overlay.update("Review is unavailable. Reopen review before closing this stack session.")
            print(result)
            return result
        self.log_entry(
            "notes_mode.py__completion_review_open",
            note_id=entry.id,
            project=(project.name if project is not None else ""),
        )
        result = reviewer.open_for_note(
            entry.id,
            on_close=self._return_from_completion_review,
        )
        print(result)
        return result

    def _return_from_completion_review(self) -> None:
        """Restore and refresh the notes list after the reviewer closes.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if not self.active:
            print(None)
            return
        self._resume_browse_overlay()
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.show("", centered=True)
        self._refresh_after_mutation(is_history=False)
        self.log_entry("notes_mode.py__completion_review_return")
        print(None)
