"""Clipboard copy, card-image management, and clipboard paste for notes mode.

Splits the clipboard/image subsystem out of :mod:`notes_mode`: the ``Ctrl+C``
copy path (and its worker thread), the ``Ctrl+Alt+C`` copy-and-queue hand-off
for a task that will be pasted into another harness, the card-image viewer
plus its queued
attach/remove actions and confirmation popup, and the clipboard paste flow
that turns copied text into new notes.  :class:`NotesClipboardMixin` carries
no state of its own — it is mixed into ``NotesModeController``, which owns
every attribute it reads.
"""

from __future__ import annotations

import threading
from pathlib import Path

from evdev import InputEvent, ecodes

from ..notes.notes_store import NotesStore
from ..notes.worktree_transfer import build_acc_transfer_argv, invoke_acc_transfer
from ..overlay.notes_display import CANNOT_ONE_AGENT_MARKER
from .notes_mode_constants import (
    CONFIRM_OVERLAY_COLOR,
    NOTES_OVERLAY_COLOR,
    TODO_HANDOFF_FLASH_SECONDS,
    TODO_HANDOFF_OVERLAY_COLOR,
    RouteDecision,
    _join_hint_segments,
)


class NotesClipboardMixin:
    """Clipboard copy/paste and card-image handling for the notes overlay."""

    def _copy_selected(self, is_history: bool) -> RouteDecision:
        """Copy the selected note's full text to the clipboard.

        Used by ``Ctrl+C`` while browsing (active, used, done, or daily
        views): the note's stored text is written to the system clipboard and
        a corner toast confirms the copy so the user gets clear feedback. The
        note stays in the list — copying does not paste, archive, or delete
        it. When no clipboard helper is wired in the copy is a silent no-op
        (the key is still swallowed so nothing leaks to the focused window).

        Args:
            is_history: Whether the copy target is a drill-in (used/done) view.

        Returns:
            A swallow decision; the browse list is re-rendered so the cursor
            and any expanded content stay consistent.
        """
        if not self.notes or self.clipboard_manager is None:
            return False, None, None
        marked_texts = [] if is_history else self._marked_texts()
        if marked_texts:
            # Multi-selection: copy every marked note as one blank-line
            # separated block, matching the multi-note paste format. The marks
            # stay put -- copying consumes nothing.
            text = "\n\n".join(marked_texts)
            self.log_entry(
                "notes_mode.py__copy_selected_multi", count=len(marked_texts)
            )
        else:
            index = min(self.cursor, len(self.notes) - 1)
            text = self.notes[index]
            self.log_entry(
                "notes_mode.py__copy_selected", index=index, is_history=is_history
            )
        # Clipboard I/O is offloaded to a worker thread so a (possibly slow
        # or blocking) wl-copy/xclip call cannot stall the evdev loop and
        # freeze keyboard/pointer input; the confirmation toast then fires
        # on the worker once the write result is known.
        threading.Thread(
            target=self._copy_selected_worker,
            args=(text,),
            name="phrase-automation-note-copy",
            daemon=True,
        ).start()
        return False, None, None

    @staticmethod
    def _cursor_ready_prompt(text: str) -> str:
        """Return one note as a goal prompt suitable for an external client."""
        clean = (text or "").strip()
        if clean == "/goal" or clean.startswith("/goal "):
            return clean
        return f"/goal {clean}"

    def _copy_selected_prompt(self, is_history: bool) -> RouteDecision:
        """Arm an Enter-confirmed, non-mutating prompt copy for Shift+C."""
        if not self.notes or self.clipboard_manager is None:
            return False, None, None
        marked_texts = [] if is_history else self._marked_texts()
        if marked_texts:
            text = "\n\n".join(marked_texts)
        else:
            index = min(self.cursor, len(self.notes) - 1)
            text = self.notes[index]
        prompt = self._cursor_ready_prompt(text)
        preview = prompt.splitlines()[0] if prompt else "/goal"
        if len(preview) > 60:
            preview = preview[:57] + "…"
        self._pending_prompt_copy = {"text": prompt, "preview": preview}
        if not marked_texts and not is_history and self.list_kind == "active":
            entry = self._entry_at_unified_index(min(self.cursor, len(self.notes) - 1))
            if entry is not None:
                self._pending_prompt_copy.update(
                    note_id=entry.id,
                    note_text=entry.text,
                    harness=entry.agent_harness or "ca",
                    section=self._cursor_section(),
                )
        self.log_entry(
            "notes_mode.py__arm_prompt_copy",
            is_history=is_history,
            marked_count=len(marked_texts),
        )
        self._show_prompt_copy_popup()
        self.overlay.update(self._render_view())
        return False, None, None

    def _prompt_copy_confirmation_line(self) -> str:
        """Return the inline fallback prompt for selected-note copy."""
        preview = self._pending_prompt_copy["preview"]
        return _join_hint_segments(
            f"📋 copy prompt «{preview}»?",
            "enter-confirm",
            "esc-cancel",
        )

    def _show_prompt_copy_popup(self) -> None:
        """Show the centered selected-note prompt-copy confirmation."""
        if self._pending_prompt_copy is None or self.confirm_overlay is None:
            return
        preview = self._pending_prompt_copy["preview"]
        self._show_confirmation_popup(
            _join_hint_segments(
                f"📋 copy prompt «{preview}»?",
                "enter-confirm",
                "esc-cancel",
            )
        )

    def _handle_prompt_copy_confirmation(self, event: InputEvent) -> RouteDecision:
        """Confirm or cancel Shift+C without changing the selected note."""
        if event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            pending = self._pending_prompt_copy
            self._pending_prompt_copy = None
            self._hide_confirm_popup()
            if pending is not None:
                self.log_entry("notes_mode.py__confirm_prompt_copy")
                worker = lambda: self._copy_selected_prompt_worker(pending)
                runner = getattr(self, "_handoff_thread_runner", None)
                if runner is not None:
                    runner(worker)
                else:
                    threading.Thread(
                        target=worker,
                        name="phrase-automation-prompt-copy",
                        daemon=True,
                    ).start()
            self.overlay.update(self._render_view())
            return False, None, None
        if event.code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry("notes_mode.py__cancel_prompt_copy")
            self._pending_prompt_copy = None
            self._hide_confirm_popup()
            self.overlay.update(self._render_view())
            return False, None, None
        return False, None, None

    def _copy_selected_prompt_worker(self, pending: dict[str, str]) -> None:
        """Export a linked session using ACC's F6 builder, off the evdev loop.

        ``pending`` freezes the confirmed note identity. Unstarted notes retain
        plain goal-copy behavior; an in-progress note without a linked session
        fails instead of silently exporting incomplete context. No store writes.
        """
        note_id = pending.get("note_id", "")
        provider = self._agent_session_provider
        session_id = provider(note_id) if provider is not None and note_id else None
        if not session_id and pending.get("section") != "in_progress":
            self._copy_selected_worker(pending["text"])
            return
        success = False
        if session_id:
            argv = build_acc_transfer_argv(
                worktree="", source_session=session_id, copy_only=True,
                harness=pending.get("harness"), note_text=pending.get("note_text", ""),
            )
            result = invoke_acc_transfer(argv)
            success = result.ok
        self.log_entry("notes_mode.py__copy_handoff_result", success=success, linked=bool(session_id))
        # ACC shows the success notification only after its clipboard write.
        if not success and self.copy_notifier is not None:
            self.copy_notifier.show_copy("Handoff prompt unavailable", success=False)

    def _copy_selected_worker(self, text: str) -> None:
        """Write ``text`` to the clipboard and surface the result toast.

        Runs on a worker thread (see :meth:`_copy_selected`) so clipboard
        subprocess calls never block the hotkey/evdev loop. The notebook UI
        is not touched here — only the dedicated corner-notifier overlay, which
        has its own GTK process.

        Args:
            text: The note text to copy.
        """
        success = False
        try:
            success = bool(self.clipboard_manager.write_text(text))
        except Exception as error:  # pragma: no cover - defensive boundary
            self.logger.warn("notes_mode.py:copy_selected", error=str(error))
        self.log_entry("notes_mode.py__copy_selected_result", success=success)
        notifier = self.copy_notifier
        if notifier is not None:
            notifier.show_copy(text, success=success)

    def _copy_selected_to_todo(self, is_history: bool) -> RouteDecision:
        """Copy the selected note and queue it as an outside-harness todo.

        The ``Ctrl+Alt+C`` hand-off: the note's text goes to the clipboard
        exactly as plain ``Ctrl+C`` writes it, and in the same press the note
        lands in the todo queue carrying the robot+stop "cannot be done with
        one agent" mark, so no send-to-agent path ever launches an instance
        for it. That is the point of the binding — the work is about to be
        pasted into another harness (Cursor and friends), so the queue entry
        exists to track it, never to start it here.

        Where the note is decides how it is queued:

        * Active list (todo / in-progress / blocked / scheduled): the note
          itself is marked and moved into ``current_notes``. Nothing is
          duplicated — the task the user is looking at *is* the queued task.
        * Daily view: the note already lives in the todo collection, so it is
          only marked; moving it would be a no-op that loses the daily slice.
        * Used/done history: archived text is never resurrected in place, so a
          fresh todo note is added with the same text and the mark set.

        A project-level cannot-one-agent default already covers the note, so
        the per-note flag is left alone in that case (matching Ctrl+X, which
        refuses to fight the project default).

        Args:
            is_history: Whether the selection sits in a drill-in (used/done)
                view.

        Returns:
            A swallow decision; the popup and clipboard write are surfaced
            here and asynchronously, and the browse list is re-rendered.
        """
        if not self.notes:
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        entry = None
        if not is_history:
            if self.list_kind == "daily":
                entry = self.entries[index] if index < len(self.entries) else None
            elif self.list_kind == "active":
                entry = self._entry_at_unified_index(index)
        text = entry.text if entry is not None else self.notes[index]
        outcome = self._queue_handoff_note(entry, text, is_history=is_history)
        # Clipboard I/O is offloaded exactly like the plain Ctrl+C copy so a
        # slow wl-copy/xclip call can never stall the evdev loop.
        if self.clipboard_manager is not None:
            threading.Thread(
                target=self._copy_selected_worker,
                args=(text,),
                name="phrase-automation-note-copy-handoff",
                daemon=True,
            ).start()
        self.log_entry(
            "notes_mode.py__copy_selected_to_todo",
            index=index,
            is_history=is_history,
            outcome=outcome,
            note_id=entry.id if entry is not None else None,
        )
        self._flash_todo_handoff_popup(text, outcome)
        return False, None, None

    def _queue_handoff_note(self, entry, text: str, *, is_history: bool) -> str:
        """Put ``entry`` (or a fresh copy of ``text``) in the marked todo queue.

        Args:
            entry: The selected :class:`NoteEntry`, or ``None`` when the
                selection cannot be edited in place (history views).
            text: Note text, used when a fresh todo note has to be added.
            is_history: Whether the selection sits in a used/done view.

        Returns:
            ``"added"`` when a new todo note was created, ``"moved"`` when the
            existing note was moved into the todo list, or ``"marked"`` when it
            was already there and only picked up the mark.
        """
        if entry is None:
            self.store.add(text, cannot_one_agent=True, detect_duplicates=False)
            self._refresh_after_mutation(is_history=is_history)
            return "added"
        source = self._store_for_note_id(entry.id)
        if source is None:  # pragma: no cover - defensive boundary
            return "marked"
        store_index = self._store_index_of_id_in(source, entry.id)
        if store_index is None:  # pragma: no cover - defensive boundary
            return "marked"
        if not self._effective_cannot_one_agent(entry):
            source.toggle_cannot_one_agent_at(store_index)
        moved = False
        if source.collection != "current_notes":
            # Re-resolve: the mark rewrote the entry, so its sorted position
            # must be read again before the move touches an index.
            store_index = self._store_index_of_id_in(source, entry.id)
            if store_index is not None:
                source.move_at_to(store_index, "current_notes")
                moved = True
        if self.list_kind == "daily":
            # The daily view is a filtered slice of the active stash; re-apply
            # the filter so the marked note keeps its row (same as Ctrl+D).
            self.entries = [
                item for item in self.store.read_entries_sorted() if item.daily
            ]
            self.notes = [item.text for item in self.entries]
            self.cursor = min(self.cursor, max(len(self.notes) - 1, 0))
            self.revealed = len(self.notes)
            self.overlay.update(self._render_view())
        else:
            self._reload_active_selection(entry.id)
            self.overlay.update(self._render_view())
        return "moved" if moved else "marked"

    def _store_index_of_id_in(self, store: NotesStore, note_id: str) -> int | None:
        """Return ``note_id``'s sorted index inside ``store``, or ``None``.

        Args:
            store: Collection-backed store to search.
            note_id: Stable note id to locate.
        """
        return next(
            (
                index
                for index, candidate in enumerate(store.read_entries_sorted())
                if candidate.id == note_id
            ),
            None,
        )

    def _flash_todo_handoff_popup(self, text: str, outcome: str) -> None:
        """Confirm the Ctrl+Alt+C hand-off in a self-dismissing popup.

        The user's next move is pasting into the other harness, so the popup
        must never demand a keypress: it dismisses itself after
        :data:`TODO_HANDOFF_FLASH_SECONDS`. When no popup overlay is wired the
        confirmation is prepended to the notes list instead, so the binding is
        never silent.

        Args:
            text: The note text that was copied (shown truncated).
            outcome: Result of :meth:`_queue_handoff_note`.
        """
        preview = text.splitlines()[0] if text else ""
        if len(preview) > 60:
            preview = preview[:57] + "…"
        what = {
            "added": "queued a copy in todo",
            "moved": "moved to todo",
            "marked": "kept in todo",
        }.get(outcome, "queued in todo")
        body = (
            f"📋 copied → {what} {CANNOT_ONE_AGENT_MARKER} never auto-started\n"
            f"{preview}"
        )
        if self.confirm_overlay is None:
            if self.active:
                self.overlay.update(f"{body}\n" + self._render_view())
            return
        self._cancel_todo_handoff_timer()
        self._show_confirmation_popup(body, color=TODO_HANDOFF_OVERLAY_COLOR)
        timer = threading.Timer(
            TODO_HANDOFF_FLASH_SECONDS,
            self._dismiss_todo_handoff_popup,
            args=(self._confirm_popup_generation,),
        )
        timer.daemon = True
        self._todo_handoff_timer = timer
        timer.start()

    def _cancel_todo_handoff_timer(self) -> None:
        """Cancel a pending auto-hide tick for the hand-off popup."""
        timer = getattr(self, "_todo_handoff_timer", None)
        self._todo_handoff_timer = None
        if timer is not None:
            timer.cancel()

    def _dismiss_todo_handoff_popup(self, generation: int) -> None:
        """Hide the hand-off popup once its few seconds are up.

        Runs on a timer thread, so it must never close a popup it does not
        own: any newer popup bumps the generation and this tick then does
        nothing.

        Args:
            generation: Popup generation captured when the popup was shown.
        """
        self._todo_handoff_timer = None
        if self._confirm_popup_generation != generation:
            return
        self.log_entry(
            "notes_mode.py__dismiss_todo_handoff_popup", generation=generation
        )
        self._hide_confirm_popup()

    def _open_images_for_selected(
        self, is_history: bool, *, paste_clipboard: bool = False
    ) -> RouteDecision:
        """Open the selected card's image manager and optionally queue paste."""
        if not self.notes:
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        if is_history:
            source = self._aux_store()
            entry = self.entries[index]
        else:
            source = self._store_for_section(self._cursor_section())
            entry = self._entry_at_unified_index(index)
            if entry is None:
                return False, None, None
        self._image_context = {"kind": "note", "store": source, "note_id": entry.id}
        self._image_cursor = min(self._image_cursor, max(len(entry.images) - 1, 0))
        self.mode = "images"
        self.overlay.update(self._render_images())
        if paste_clipboard:
            self._queue_image_import(clipboard=True)
        return False, None, None

    def _open_images_for_compose(self) -> RouteDecision:
        """Open the image manager for the in-memory compose draft."""
        self._image_context = {"kind": "compose"}
        self._image_cursor = min(self._image_cursor, max(len(self._compose_images) - 1, 0))
        self.mode = "images"
        self.overlay.update(self._render_images())
        return False, None, None



    def _leave_images(self) -> RouteDecision:
        """Return from the image manager to its card or compose editor."""
        context = self._image_context or {}
        self._image_context = None
        self._pending_image_delete = None
        self.mode = "compose" if context.get("kind") == "compose" else "view"
        self.overlay.update(
            self._render_compose() if self.mode == "compose" else self._render_view()
        )
        return False, None, None

    def _image_names(self) -> list[str]:
        """Return the attachments currently shown by the image manager."""
        context = self._image_context or {}
        if context.get("kind") == "compose":
            return self._compose_images
        store = context.get("store")
        note_id = context.get("note_id")
        if not isinstance(store, NotesStore) or not isinstance(note_id, str):
            return []
        return next((entry.images for entry in store.read_entries_sorted() if entry.id == note_id), [])

    def _queue_image_import(self, *, clipboard: bool) -> None:
        """Run picker/clipboard import in a worker and wake the event loop."""
        context = dict(self._image_context or {})
        if not context:
            return

        def _worker() -> None:
            names: list[str] = []
            try:
                if context.get("kind") == "compose":
                    names = (
                        self.image_manager.import_clipboard()
                        if clipboard
                        else self.image_manager.import_files(self.image_manager.pick_files())
                    )
                else:
                    store, note_id = context.get("store"), context.get("note_id")
                    if isinstance(store, NotesStore) and isinstance(note_id, str):
                        names = (
                            self.image_manager.attach_clipboard(store, note_id)
                            if clipboard
                            else self.image_manager.attach_files(
                                store, note_id, self.image_manager.pick_files()
                            )
                        )
            except Exception as error:  # pragma: no cover - defensive worker boundary
                self.logger.warn("notes_mode.py:image_import_failed", error=str(error))
            with self._image_action_lock:
                self._image_action_result = ("import", names)
            if self._external_edit_wakeup is not None:
                self._external_edit_wakeup()

        threading.Thread(
            target=_worker, name="phrase-card-image-import", daemon=True
        ).start()

    def _queue_image_remove(self, name: str) -> None:
        """Detach and delete a copied image off the grabbed hotkey thread."""
        context = dict(self._image_context or {})

        def _worker() -> None:
            removed = False
            if context.get("kind") == "compose":
                removed = name in self._compose_images
                if removed:
                    self.image_manager.discard_draft_images([name])
            else:
                store, note_id = context.get("store"), context.get("note_id")
                if isinstance(store, NotesStore) and isinstance(note_id, str):
                    removed = self.image_manager.remove_attachment(store, note_id, name)
            with self._image_action_lock:
                self._image_action_result = (
                    "remove" if removed else "error",
                    [name] if removed else [],
                )
            if self._external_edit_wakeup is not None:
                self._external_edit_wakeup()

        threading.Thread(
            target=_worker, name="phrase-card-image-remove", daemon=True
        ).start()

    def _drain_image_action(self) -> None:
        """Apply worker completion on the hotkey thread and redraw safely."""
        with self._image_action_lock:
            result, self._image_action_result = self._image_action_result, None
        if result is None:
            return
        action, names = result
        context = self._image_context or {}
        if context.get("kind") == "compose":
            if action == "import":
                self._compose_images.extend(
                    name for name in names if name not in self._compose_images
                )
            elif action == "remove":
                self._compose_images = [
                    value for value in self._compose_images if value not in names
                ]
        self._image_cursor = min(self._image_cursor, max(len(self._image_names()) - 1, 0))
        if self.active and self.mode == "images":
            self.overlay.update(self._render_images())
        elif self.active and self.mode == "view":
            self._reload_active_lists()
            self.overlay.update(self._render_view())


    def _show_image_confirm_popup(self) -> None:
        """Show a dedicated confirmation before deleting a copied attachment."""
        if self.confirm_overlay is None or self._pending_image_delete is None:
            return
        name = Path(str(self._pending_image_delete["name"])).name
        self.confirm_overlay.set_color(CONFIRM_OVERLAY_COLOR)
        self.confirm_overlay.show("", centered=True)
        self.confirm_overlay.update(
            _join_hint_segments(
                f"⚠ remove image «{name}»?", "enter-confirm", "esc-cancel"
            )
        )

    def _paste_from_clipboard(self) -> RouteDecision:
        """Start the Ctrl+V add-note-from-clipboard flow.

        The clipboard read is offloaded to a worker thread so a (possibly
        slow or blocking) wl-paste/xclip call cannot stall the evdev loop and
        freeze keyboard/pointer input. Once the worker has the text it arms
        :attr:`_pending_paste`, shows the dedicated centered confirmation
        popup when available, and re-renders the list with an inline fallback
        prompt otherwise. When no clipboard helper is wired in the key is a
        silent no-op (still swallowed so nothing leaks to the focused window).

        Returns:
            A swallow decision; the confirmation appears asynchronously.
        """
        if self.clipboard_manager is None:
            return False, None, None
        self.log_entry("notes_mode.py__paste_from_clipboard")
        threading.Thread(
            target=self._paste_read_worker,
            name="phrase-automation-note-paste-read",
            daemon=True,
        ).start()
        return False, None, None

    def _paste_read_worker(self) -> None:
        """Read the clipboard and arm the paste confirmation prompt.

        Runs on a worker thread (see :meth:`_paste_from_clipboard`) so
        clipboard subprocess calls never block the hotkey/evdev loop. A blank
        or unreadable clipboard leaves the list untouched; if notes mode was
        closed or left the browse view while the read was in flight the
        result is dropped so a stale prompt can never appear.
        """
        text = None
        try:
            text = self.clipboard_manager.read_text()
        except Exception as error:  # pragma: no cover - defensive boundary
            self.logger.warn("notes_mode.py:paste_from_clipboard", error=str(error))
        text = (text or "").strip()
        if not text or not self.active or self.mode != "view":
            self.log_entry("notes_mode.py__paste_read_result", armed=False)
            return
        preview = text if len(text) <= 60 else text[:57] + "…"
        self._pending_paste = {"text": text, "preview": preview}
        self.log_entry("notes_mode.py__paste_read_result", armed=True)
        self._show_paste_confirm_popup()
        self.overlay.update(self._render_view())



    def _paste_blocked(self) -> bool:
        """Return True (and show a warning popup) when pasting is unsafe.

        The focus probe is consulted before emitting the synthetic
        ``paste_command`` keystrokes: when it definitively reports that no
        editable text field has focus, the note text would be typed into
        whatever window is focused (triggering random shortcuts), so the
        paste is blocked and a warning is flashed on the overlay instead.
        Unknown probe results (``None``) do not block.

        Returns:
            True when the paste must be blocked, False when it may proceed.
        """
        probe = self.focus_probe
        if probe is None:
            return False
        try:
            focused = probe.editable_text_focused()
        except Exception:
            return False
        if focused is not False:
            return False
        self.log_entry("notes_mode.py__paste_blocked")
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.show(
            "⚠ Can't paste: no text field is focused",
            centered=True,
        )
        return True

    def _paste_confirmation_line(self) -> str:
        """Return the in-overlay prompt for a pending clipboard paste."""
        preview = self._pending_paste["preview"]
        return _join_hint_segments(
            f"📋 paste text from clipboard «{preview}»?",
            "enter-confirm",
            "esc-cancel",
        )

    def _show_paste_confirm_popup(self) -> None:
        """Render the pending clipboard-import prompt in the centered popup.

        Clipboard imports use the same confirmation window and dark warning
        color as permanent deletion when the dedicated overlay is configured;
        otherwise the normal notes footer remains the fallback prompt.
        """
        if self.confirm_overlay is None or self._pending_paste is None:
            return
        preview = self._pending_paste["preview"]
        body = _join_hint_segments(
            f"📋 paste text from clipboard «{preview}»?",
            "enter-confirm",
            "esc-cancel",
        )
        self._show_confirmation_popup(body)
