"""Chain pick-up / drop behavior for the notes overlay.

Chaining lets the user pick a note up so it hovers under the cursor and then
drop it behind a highlighted parent note, which links the two and moves the
child into the blocked section until the parent completes.  The mixin owns
only the two interaction steps; list reloading, rendering, and cursor state
stay on the controller.
"""

from __future__ import annotations

from ..notes.notes_store import chain_note_after
from .notes_mode_constants import RouteDecision


class NotesChainMixin:
    """Pick-up and confirm steps of the note chaining interaction."""

    def _chain_pick_up(self) -> RouteDecision:
        """Pick the selected note up so it hovers for chaining.

        Nothing is written yet: the note stays in its section (marked as
        picked up) and a small preview row follows the cursor until Enter
        chains it behind the highlighted parent or Esc cancels.

        Returns:
            A route decision swallowing the key.
        """
        entry = self._entry_at_unified_index(self.cursor)
        if entry is None:
            return False, None, None
        self._chain_pick = entry
        self.expanded = False
        self.multiline_expanded = False
        self.log_entry("notes_mode.py__chain_pick_up", note_id=entry.id)
        self.overlay.update(self._render_view())
        return False, None, None

    def _chain_confirm(self) -> RouteDecision:
        """Chain the picked-up note behind the highlighted parent and save.

        Dropping the note onto itself keeps it hovering (Esc cancels); any
        other target writes the link via :func:`chain_note_after`, which moves
        the child into the blocked tab until the parent completes.

        Returns:
            A route decision swallowing the key.
        """
        picked = self._chain_pick
        parent = self._entry_at_unified_index(self.cursor)
        if picked is None or parent is None or parent.id == picked.id:
            return False, None, None
        linked = chain_note_after(
            picked.id,
            parent.id,
            notes_path=self.store.path,
            logger=self.logger,
        )
        self.log_entry(
            "notes_mode.py__chain_confirm",
            child_id=picked.id,
            parent_id=parent.id,
            linked=linked,
        )
        self._chain_pick = None
        if linked:
            self._reload_active_lists()
            # Keep the selection on the parent so the drop point stays visible
            # even though the child just moved into the blocked section.
            for index in range(len(self.notes)):
                entry = self._entry_at_unified_index(index)
                if entry is not None and entry.id == parent.id:
                    self.cursor = index
                    break
            else:
                self.cursor = min(self.cursor, max(len(self.notes) - 1, 0))
        self.expanded = False
        self.multiline_expanded = False
        self.overlay.update(self._render_view())
        return False, None, None
