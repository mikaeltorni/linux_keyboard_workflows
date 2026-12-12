"""Backup and move one linked in-progress note after a window-scoped confirm.

Owns every store mutation reachable from the focused-console hotkeys:
``§ + 0`` completes a task, ``§ + Backspace`` archives it, ``§ + Delete``
removes it for good, and ``§ + Home`` sends it back to the todo list. Each
path makes a timestamped JSON backup immediately
before the mutation and then tears down the task's ACC tmux session and Kitty
window through the shared deactivate hook.
"""

from __future__ import annotations

import os
from pathlib import Path
from collections.abc import Callable

from ..notes.backup import create_notes_backup, default_notes_backup_dir
from ..notes.notes_store import NoteEntry, NotesStore


class NotesCompletionService:
    """Move a linked task out of In Progress after a timestamped JSON backup."""

    def __init__(
        self,
        *,
        in_progress_store: NotesStore,
        done_store: NotesStore,
        history_store: NotesStore | None = None,
        todo_store: NotesStore | None = None,
        backup_dir: str | os.PathLike[str] | None = None,
        deactivate_linked_session: Callable[[str], object] | None = None,
        logger=None,
    ):
        """Bind the stores and cleanup hook shared by every window-scoped move.

        Args:
            in_progress_store: Source store (``in_progress_notes``).
            done_store: Destination for :meth:`complete` (``done_notes``).
            history_store: Destination for :meth:`archive` (``used_notes``).
                ``None`` disables archiving rather than silently completing.
            todo_store: Destination for :meth:`move_to_todo` (``current_notes``).
                ``None`` disables the demotion rather than picking another list.
            backup_dir: Override for the timestamped backup directory.
            deactivate_linked_session: Callback killing the note's ACC tmux
                session and closing its Kitty window after a successful move.
            logger: Centralized project logger.
        """
        self.in_progress_store = in_progress_store
        self.done_store = done_store
        self.history_store = history_store
        self.todo_store = todo_store
        self.backup_dir = Path(backup_dir) if backup_dir is not None else default_notes_backup_dir()
        self.deactivate_linked_session = deactivate_linked_session
        self.logger = logger

    def complete(self, note_id: str) -> NoteEntry | None:
        """Backup notes and move ``note_id`` from in-progress to done."""
        return self._move(
            note_id,
            target_collection="done_notes",
            target_cap=self.done_store.max_entries,
            action="complete",
        )

    def archive(self, note_id: str) -> NoteEntry | None:
        """Backup notes and move ``note_id`` from in-progress to the archive.

        The archive is the ``used_notes`` history shown on the § + Home view.
        The full entry (deadline, priority, project, timestamps) is preserved
        and its notification bell is switched off by the store move, matching
        the browse list's own archive action.

        Args:
            note_id: Stable id of the in-progress note to archive.

        Returns:
            The moved entry, or ``None`` when the note is not in progress or no
            history store is configured.
        """
        if self.history_store is None:
            if self.logger is not None:
                self.logger.warning(
                    "code_review/notes_completion.py:archive_unavailable",
                    note_id=(note_id or "").strip(),
                )
            return None
        return self._move(
            note_id,
            target_collection="used_notes",
            target_cap=self.history_store.max_entries,
            action="archive",
        )

    def move_to_todo(self, note_id: str) -> NoteEntry | None:
        """Backup notes and send ``note_id`` from in-progress back to the todo list.

        The task stays fully in play: the entry keeps its deadline, priority,
        project, tags, and notification bell, and simply stops being *in
        progress*. It is the store-level inverse of promoting a todo.

        Args:
            note_id: Stable id of the in-progress note to demote.

        Returns:
            The moved entry, or ``None`` when the note is not in progress or no
            todo store is configured.
        """
        if self.todo_store is None:
            if self.logger is not None:
                self.logger.warning(
                    "code_review/notes_completion.py:todo_unavailable",
                    note_id=(note_id or "").strip(),
                )
            return None
        return self._move(
            note_id,
            target_collection="current_notes",
            target_cap=self.todo_store.max_entries,
            action="move_to_todo",
        )

    def delete(self, note_id: str) -> NoteEntry | None:
        """Backup notes and remove ``note_id`` from in-progress for good.

        Unlike :meth:`archive` the note is not recorded anywhere afterwards:
        only the timestamped backup taken immediately before the removal can
        recover it. Blocked notes chained onto it are freed by the store, as on
        every other removal path.

        Args:
            note_id: Stable id of the in-progress note to delete.

        Returns:
            The removed entry, or ``None`` when the note is not in progress.
        """
        return self._apply(note_id, action="delete", operation=self._remove_at)

    def _remove_at(self, index: int, entry: NoteEntry) -> NoteEntry | None:
        """Delete the in-progress note at ``index`` (store lock held).

        Args:
            index: Display-sorted index inside ``in_progress_notes``.
            entry: The entry read at that index, returned on success so every
                action reports the same ``NoteEntry`` shape.

        Returns:
            ``entry`` when the store removed it, else ``None``.
        """
        removed = self.in_progress_store.remove_at(index)
        return entry if removed is not None else None

    def _move(
        self,
        note_id: str,
        *,
        target_collection: str,
        target_cap: int | None,
        action: str,
    ) -> NoteEntry | None:
        """Backup, move one in-progress note, then tear down its session.

        Args:
            note_id: Stable id of the note to move.
            target_collection: Destination collection in the shared document.
            target_cap: Entry cap applied to the destination collection.
            action: Log label identifying the caller's intent.

        Returns:
            The moved entry, or ``None`` when the note is not in progress.
        """
        return self._apply(
            note_id,
            action=action,
            operation=lambda index, _entry: self.in_progress_store.move_at_to(
                index,
                target_collection,
                target_cap=target_cap,
            ),
        )

    def _apply(
        self,
        note_id: str,
        *,
        action: str,
        operation: Callable[[int, NoteEntry], NoteEntry | None],
    ) -> NoteEntry | None:
        """Backup, mutate one in-progress note, then tear down its session.

        Args:
            note_id: Stable id of the note to act on.
            action: Log label identifying the caller's intent.
            operation: Store mutation receiving the note's display-sorted index
                and the entry found there, run under the store lock.

        Returns:
            The affected entry, or ``None`` when the note is not in progress.
        """
        normalized = (note_id or "").strip()
        if not normalized:
            return None
        self.in_progress_store.begin_sync_batch()
        try:
            with self.in_progress_store._lock:  # shared path RLock; keeps backup immediately before mutation
                entries = self.in_progress_store.read_entries_sorted()
                index = next((i for i, entry in enumerate(entries) if entry.id == normalized), None)
                if index is None:
                    return None
                self._backup()
                moved = operation(index, entries[index])
        finally:
            self.in_progress_store.end_sync_batch()
        if self.logger is not None:
            self.logger.info(
                f"code_review/notes_completion.py:{action}",
                note_id=normalized,
                moved=bool(moved),
            )
        # Shared deactivate path kills the linked ACC tmux session and closes
        # its Kitty OS window (resolve window id before kill). Soft-fails.
        if moved is not None and self.deactivate_linked_session is not None:
            try:
                self.deactivate_linked_session(normalized)
            except Exception as error:  # pragma: no cover - cleanup boundary
                if self.logger is not None:
                    self.logger.warning(
                        "code_review/notes_completion.py:session_cleanup_failed",
                        note_id=normalized,
                        error=str(error),
                    )
        return moved

    def _backup(self) -> Path:
        """Copy the current shared notes document to a timestamped private file."""
        return create_notes_backup(
            self.in_progress_store.path,
            backup_dir=self.backup_dir,
        )
