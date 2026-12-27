"""Note lifecycle mutations for the notes overlay.

Covers duplication, deletion (single, marked, and confirmation flow), archive
and pin toggles, section moves, and todo/in-progress/blocked/done state
transitions. Mixed into :class:`NotesModeController`.
"""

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
        native.review_module().duplicate_selected(self)
        result = False, None, None
        print(result)
        return result

    def _duplicate_marked(self, note_ids: list[str]) -> RouteDecision:
        """Clone every marked note, resolving stable ids one at a time.

        Parameters: self - controller; note_ids - selected note identities.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} note_ids=<private>")
        native.review_module().duplicate_marked(self, note_ids)
        result = False, None, None
        print(result)
        return result

    def _toggle_used_archive(self, in_used_archive: bool) -> RouteDecision:
        """Switch between the active list and the used-notes archive.

        Parameters: self - controller; in_used_archive - used archive is visible.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} in_used_archive={in_used_archive}")
        result = native.review_module().toggle_archive(self, in_used_archive) or (False, None, None)
        print("result=<private>")
        return result

    def _delete_selected(self, is_history: bool, shift_down: set[int]) -> RouteDecision:
        """Delete the highlighted note without leaving the list.

        Parameters: self - controller; is_history - secondary list is visible; shift_down - held Shift keys.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history} shift_down={shift_down}")
        native.review_module().delete_selected(self, is_history, shift_down)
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
        result = native.review_module().delete_preview(count)
        print(result)
        return result

    def _delete_marked(self, note_ids: list[str], permanent: bool) -> int:
        """Archive or permanently drop every marked active note.

        Parameters: self - controller; note_ids - selected note identities; permanent - remove without archiving.
        Returns: number of affected notes.
        """
        print(f"self={object.__repr__(self)} note_ids=<private> permanent={permanent}")
        result = native.review_module().delete_marked(self, note_ids, permanent)
        print(result)
        return result

    def _execute_pending_delete(self) -> None:
        """Permanently remove the note named by :attr:`_pending_delete`.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().confirm_delete(self)
        print(None)

    def _toggle_selected_pin(
        self, sweep_code: int | None = None
    ) -> RouteDecision:
        """Toggle pin on the selected active note and re-render.

        Parameters: self - controller; sweep_code - held pin key.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} sweep_code={sweep_code}")
        native.review_module().pin_selected(self, sweep_code)
        result = False, None, None
        print(result)
        return result

    def _archive_active_at(self, index: int) -> NoteEntry | str | None:
        """Move an active note into the used-notes history with all metadata.

        Parameters: self - controller; index - unified row.
        Returns: archived entry or removed text, if found.
        """
        print(f"self={object.__repr__(self)} index={index}")
        result = native.review_module().remove_active(self, index, False)
        print("result=<private>")
        return result

    def _permanently_delete_active_at(self, index: int) -> str | None:
        """Remove an active note without recording it in the used archive.

        Parameters: self - controller; index - unified row.
        Returns: removed text or None.
        """
        print(f"self={object.__repr__(self)} index={index}")
        result = native.review_module().remove_active(self, index, True)
        print("result=<private>")
        return result

    def _cleanup_deleted_session(self, note_id: str) -> None:
        """Queue cleanup for an agent session owned by a deleted note.

        Parameters: self - controller; note_id - stable note identifier.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_id=<private>")
        native.review_module().cleanup_deleted(self, note_id)
        print(None)

    def _move_section_at(self, index: int, target: str) -> None:
        """Move the note under ``index`` into another active block/store.

        Parameters: self - controller; index - unified row; target - destination section.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} index={index} target={target}")
        native.review_module().move_section(self, index, target)
        print(None)

    def _move_marked_to_section(self, target: str) -> int:
        """Move every marked active note into one active-list section.

        Parameters: self - controller; target - destination section.
        Returns: number of affected notes.
        """
        print(f"self={object.__repr__(self)} target={target}")
        result = native.review_module().move_marked(self, target)
        print(result)
        return result

    def _promote_todo_to_in_progress(self) -> str | None:
        """Move the selected todo (or blocked) note into in progress.

        Parameters: self - controller.
        Returns: promoted note identifier or None.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().transition(self, "")
        print("result=<private>")
        return result

    def _promote_todo_to_in_progress_route(self) -> RouteDecision:
        """Move the selected todo into in progress and refresh the browse view.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().promote_route(self)
        result = False, None, None
        print(result)
        return result

    def _unblock_to_todo_route(self) -> RouteDecision:
        """Move the selected blocked note back into the todo list and redraw.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().transition(self, "blocked")
        result = False, None, None
        print(result)
        return result

    def _demote_marked_to_todo(self) -> RouteDecision:
        """Demote every marked In Progress or Blocked note back to Todo.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().relocate(self, "todo")
        result = False, None, None
        print(result)
        return result

    def _promote_marked_to_in_progress(self, note_ids: list[str]) -> None:
        """Move every selected todo/blocked note into the In Progress block.

        Parameters: self - controller; note_ids - selected note identities.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_ids=<private>")
        native.review_module().promote_marked(self, note_ids)
        print(None)


    def _demote_in_progress_to_todo(self) -> RouteDecision:
        """Move the selected in-progress task back to the todo list.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().transition(self, "in_progress")
        result = False, None, None
        print(result)
        return result

    def _toggle_blocked(self) -> RouteDecision:
        """Move the selected active note into or out of the Blocked tab.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().toggle_blocked(self)
        result = False, None, None
        print(result)
        return result

    def _notify_in_progress(self, entry: NoteEntry) -> None:
        """Show the yellow in-progress toast for one promoted note.

        Parameters: self - controller; entry - candidate note.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} entry=<private>")
        native.review_module().notify_workflow(self, entry, False)
        print(None)

    def _notify_done(self, entry: NoteEntry) -> None:
        """Show the green done toast with post-move project completion stats.

        Parameters: self - controller; entry - candidate note.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} entry=<private>")
        native.review_module().notify_workflow(self, entry, True)
        print(None)

    def _mark_done(self) -> RouteDecision:
        """Mark the highlighted note (or every marked note) done without pasting.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().mark_done(self, completion_collection_for_note) or (False, None, None)
        print("result=<private>")
        return result
    def _open_completion_review(
        self, entry: NoteEntry
    ) -> RouteDecision | None:
        """Open the shared reviewer before a review-required In Progress close.

        Parameters: self - Notes controller; entry - selected In Progress note.
        Returns: the review decision, or None when review does not apply.
        """
        print(f"self={object.__repr__(self)} entry=<private>")
        result = native.review_module().completion_review(self, entry, native.call)
        print("result=<private>")
        return result

    def _return_from_completion_review(self) -> None:
        """Restore and refresh the notes list after the reviewer closes.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().review_closed(self, NOTES_OVERLAY_COLOR)
        print(None)
