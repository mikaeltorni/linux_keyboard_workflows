"""Active-list section geometry for the notes overlay.

Owns the ordered registry of active-list blocks (in-progress, scheduled,
todo, blocked), the store collection backing each block, the row counts other
subsystems use to translate unified indices, and the on-screen visibility rule
for deadline-notifier toasts.
"""

from __future__ import annotations

from datetime import datetime

from ..notes.notes_store import NoteEntry, NOTIFICATION_COLLECTIONS


class NotesSectionsMixin:
    """Section registry, row counts and notification visibility."""

    # Ordered registry of the active-list blocks. This is the single source
    # of truth for section order: every unified-index <-> section translation
    # below derives from it, so adding a new block only requires appending its
    # name here and teaching :meth:`_section_entries` where its rows live.
    _SECTION_ORDER: tuple[str, ...] = ("in_progress", "scheduled", "todo", "blocked")

    # Store collection backing each active-list block. The deadline notifier
    # only polls :data:`NOTIFICATION_COLLECTIONS`, so mapping section ->
    # collection here keeps the on-screen row wash in step with what the
    # notifier can actually put on screen instead of hardcoding block names.
    _SECTION_COLLECTIONS: dict[str, str] = {
        "in_progress": "in_progress_notes",
        "scheduled": "scheduled_notes",
        "todo": "current_notes",
        "blocked": "blocked_notes",
    }

    def _in_progress_count(self) -> int:
        """Return how many in-progress rows are currently shown."""
        return len(self.in_progress_entries)

    def _blocked_count(self) -> int:
        """Return how many blocked rows are currently shown."""
        return len(self.blocked_entries)

    def _notification_is_on_screen(self, entry: NoteEntry, index: int) -> bool:
        """Return whether this row's note has a notification toast up right now.

        The notifier polls in its own loop and keeps every due, unacknowledged
        alert on screen until it is acknowledged, but the browse list holds no
        handle on that object. Visibility is therefore recomputed from the same
        rule the notifier uses (:meth:`NoteEntry.notification_is_due`),
        restricted to the collections it actually polls
        (:data:`NOTIFICATION_COLLECTIONS`).

        Args:
            entry: Note rendered on this row.
            index: Unified active-list index of the row, used to resolve which
                block — and therefore which store collection — it belongs to.

        Returns:
            True when the deadline notifier is showing this note's alert.
        """
        if self.list_kind != "active":
            return False
        collection = self._SECTION_COLLECTIONS.get(self._section_for_index(index))
        if collection not in NOTIFICATION_COLLECTIONS:
            return False
        return entry.notification_is_due(datetime.now().astimezone())
