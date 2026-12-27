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

        Parameters: self - controller; is_history - use the archive view.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history}")
        if not self.notes or self.clipboard_manager is None:
            print((False, None, None))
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
        print((False, None, None))
        return False, None, None

    @staticmethod
    def _cursor_ready_prompt(text: str) -> str:
        """Return one note as a goal prompt suitable for an external client.

        Parameters: text - private note content.
        Returns: goal command.
        """
        print(f"text=<private>")
        clean = (text or "").strip()
        if clean == "/goal" or clean.startswith("/goal "):
            print("result=<private>")
            return clean
        print("result=<private>")
        return f"/goal {clean}"

    def _copy_selected_prompt(self, is_history: bool) -> RouteDecision:
        """Arm an Enter-confirmed, non-mutating prompt copy for Shift+C.

        Parameters: self - controller; is_history - use the archive view.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history}")
        if not self.notes or self.clipboard_manager is None:
            print((False, None, None))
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
        print((False, None, None))
        return False, None, None

    def _prompt_copy_confirmation_line(self) -> str:
        """Return the inline fallback prompt for selected-note copy.

        Parameters: self - controller.
        Returns: copy confirmation.
        """
        print(f"self={object.__repr__(self)}")
        preview = self._pending_prompt_copy["preview"]
        print("result=<private>")
        return _join_hint_segments(
            f"📋 copy prompt «{preview}»?",
            "enter-confirm",
            "esc-cancel",
        )

    def _show_prompt_copy_popup(self) -> None:
        """Show the centered selected-note prompt-copy confirmation.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self._pending_prompt_copy is None or self.confirm_overlay is None:
            print(None)
            return
        preview = self._pending_prompt_copy["preview"]
        self._show_confirmation_popup(
            _join_hint_segments(
                f"📋 copy prompt «{preview}»?",
                "enter-confirm",
                "esc-cancel",
            )
        )
        print(None)

    def _handle_prompt_copy_confirmation(self, event: InputEvent) -> RouteDecision:
        """Confirm or cancel Shift+C without changing the selected note.

        Parameters: self - controller; event - confirmation key.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} event=<private>")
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
            print((False, None, None))
            return False, None, None
        if event.code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry("notes_mode.py__cancel_prompt_copy")
            self._pending_prompt_copy = None
            self._hide_confirm_popup()
            self.overlay.update(self._render_view())
            print((False, None, None))
            return False, None, None
        return False, None, None

    def _copy_selected_prompt_worker(self, pending: dict[str, str]) -> None:
        """Export a linked session using ACC's F6 builder, off the evdev loop.

        Parameters: self - controller; pending - confirmed prompt details.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} pending=<private>")
        note_id = pending.get("note_id", "")
        provider = self._agent_session_provider
        session_id = provider(note_id) if provider is not None and note_id else None
        if not session_id and pending.get("section") != "in_progress":
            self._copy_selected_worker(pending["text"])
            print(None)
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
        print(None)

    def _copy_selected_worker(self, text: str) -> None:
        """Write ``text`` to the clipboard and surface the result toast.

        Parameters: self - controller; text - private note content.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} text=<private>")
        success = False
        try:
            success = bool(self.clipboard_manager.write_text(text))
        except Exception as error:  # pragma: no cover - defensive boundary
            self.logger.warn("notes_mode.py:copy_selected", error=str(error))
        self.log_entry("notes_mode.py__copy_selected_result", success=success)
        notifier = self.copy_notifier
        if notifier is not None:
            notifier.show_copy(text, success=success)
        print(None)

    def _copy_selected_to_todo(self, is_history: bool) -> RouteDecision:
        """Copy the selected note and queue it as an outside-harness todo.

        Parameters: self - controller; is_history - use the archive view.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history}")
        if not self.notes:
            print((False, None, None))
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
        print((False, None, None))
        return False, None, None

    def _queue_handoff_note(self, entry, text: str, *, is_history: bool) -> str:
        """Put ``entry`` (or a fresh copy of ``text``) in the marked todo queue.

        Parameters: self - controller; entry - selected note or None; text - private note content; is_history - use the archive view.
        Returns: added, moved or marked.
        """
        print(f"self={object.__repr__(self)} entry=<private> text=<private> is_history={is_history}")
        if entry is None:
            self.store.add(text, cannot_one_agent=True, detect_duplicates=False)
            self._refresh_after_mutation(is_history=is_history)
            print('added')
            return "added"
        source = self._store_for_note_id(entry.id)
        if source is None:  # pragma: no cover - defensive boundary
            print('marked')
            return "marked"
        store_index = self._store_index_of_id_in(source, entry.id)
        if store_index is None:  # pragma: no cover - defensive boundary
            print('marked')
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
        print("moved" if moved else "marked")
        return "moved" if moved else "marked"

    def _store_index_of_id_in(self, store: NotesStore, note_id: str) -> int | None:
        """Return ``note_id``'s sorted index inside ``store``, or ``None``.

        Parameters: self - controller; store - collection to search; note_id - stable note identity.
        Returns: matching index or None.
        """
        print(f"self={object.__repr__(self)} store=<private> note_id=<private>")
        result = next(
            (
                index
                for index, candidate in enumerate(store.read_entries_sorted())
                if candidate.id == note_id
            ),
            None,
        )
        print(result)
        return result

    def _flash_todo_handoff_popup(self, text: str, outcome: str) -> None:
        """Confirm the Ctrl+Alt+C hand-off in a self-dismissing popup.

        Parameters: self - controller; text - private note content; outcome - handoff result.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} text=<private> outcome={outcome}")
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
            print(None)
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
        print(None)

    def _cancel_todo_handoff_timer(self) -> None:
        """Cancel a pending auto-hide tick for the hand-off popup.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        timer = getattr(self, "_todo_handoff_timer", None)
        self._todo_handoff_timer = None
        if timer is not None:
            timer.cancel()
        print(None)

    def _dismiss_todo_handoff_popup(self, generation: int) -> None:
        """Hide the hand-off popup once its few seconds are up.

        Parameters: self - controller; generation - popup generation.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} generation={generation}")
        self._todo_handoff_timer = None
        if self._confirm_popup_generation != generation:
            print(None)
            return
        self.log_entry(
            "notes_mode.py__dismiss_todo_handoff_popup", generation=generation
        )
        self._hide_confirm_popup()
        print(None)

    def _open_images_for_selected(
        self, is_history: bool, *, paste_clipboard: bool = False
    ) -> RouteDecision:
        """Open the selected card's image manager and optionally queue paste.

        Parameters: self - controller; is_history - use the archive view; paste_clipboard - attach clipboard image.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history} paste_clipboard={paste_clipboard}")
        if not self.notes:
            print((False, None, None))
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        if is_history:
            source = self._aux_store()
            entry = self.entries[index]
        else:
            source = self._store_for_section(self._cursor_section())
            entry = self._entry_at_unified_index(index)
            if entry is None:
                print((False, None, None))
                return False, None, None
        self._image_context = {"kind": "note", "store": source, "note_id": entry.id}
        self._image_cursor = min(self._image_cursor, max(len(entry.images) - 1, 0))
        self.mode = "images"
        self.overlay.update(self._render_images())
        if paste_clipboard:
            self._queue_image_import(clipboard=True)
        print((False, None, None))
        return False, None, None

    def _open_images_for_compose(self) -> RouteDecision:
        """Open the image manager for the in-memory compose draft.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        self._image_context = {"kind": "compose"}
        self._image_cursor = min(self._image_cursor, max(len(self._compose_images) - 1, 0))
        self.mode = "images"
        self.overlay.update(self._render_images())
        print((False, None, None))
        return False, None, None



    def _leave_images(self) -> RouteDecision:
        """Return from the image manager to its card or compose editor.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        context = self._image_context or {}
        self._image_context = None
        self._pending_image_delete = None
        self.mode = "compose" if context.get("kind") == "compose" else "view"
        self.overlay.update(
            self._render_compose() if self.mode == "compose" else self._render_view()
        )
        print((False, None, None))
        return False, None, None

    def _image_names(self) -> list[str]:
        """Return the attachments currently shown by the image manager.

        Parameters: self - controller.
        Returns: attached image names.
        """
        print(f"self={object.__repr__(self)}")
        context = self._image_context or {}
        if context.get("kind") == "compose":
            print("result=<private>")
            return self._compose_images
        store = context.get("store")
        note_id = context.get("note_id")
        if not isinstance(store, NotesStore) or not isinstance(note_id, str):
            print("result=<private>")
            return []
        print("result=<private>")
        return next((entry.images for entry in store.read_entries_sorted() if entry.id == note_id), [])

    def _queue_image_import(self, *, clipboard: bool) -> None:
        """Run picker/clipboard import in a worker and wake the event loop.

        Parameters: self - controller; clipboard - import from clipboard.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} clipboard={clipboard}")
        context = dict(self._image_context or {})
        if not context:
            print(None)
            return

        def _worker() -> None:
            """Import attachments and wake the input loop.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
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
            print(None)

        threading.Thread(
            target=_worker, name="phrase-card-image-import", daemon=True
        ).start()
        print(None)

    def _queue_image_remove(self, name: str) -> None:
        """Detach and delete a copied image off the grabbed hotkey thread.

        Parameters: self - controller; name - attachment name.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} name=<private>")
        context = dict(self._image_context or {})

        def _worker() -> None:
            """Remove an attachment and wake the input loop.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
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
            print(None)

        threading.Thread(
            target=_worker, name="phrase-card-image-remove", daemon=True
        ).start()
        print(None)

    def _drain_image_action(self) -> None:
        """Apply worker completion on the hotkey thread and redraw safely.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        with self._image_action_lock:
            result, self._image_action_result = self._image_action_result, None
        if result is None:
            print(None)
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
        print(None)


    def _show_image_confirm_popup(self) -> None:
        """Show a dedicated confirmation before deleting a copied attachment.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self.confirm_overlay is None or self._pending_image_delete is None:
            print(None)
            return
        name = Path(str(self._pending_image_delete["name"])).name
        self.confirm_overlay.set_color(CONFIRM_OVERLAY_COLOR)
        self.confirm_overlay.show("", centered=True)
        self.confirm_overlay.update(
            _join_hint_segments(
                f"⚠ remove image «{name}»?", "enter-confirm", "esc-cancel"
            )
        )
        print(None)

    def _paste_from_clipboard(self) -> RouteDecision:
        """Start the Ctrl+V add-note-from-clipboard flow.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        if self.clipboard_manager is None:
            print((False, None, None))
            return False, None, None
        self.log_entry("notes_mode.py__paste_from_clipboard")
        threading.Thread(
            target=self._paste_read_worker,
            name="phrase-automation-note-paste-read",
            daemon=True,
        ).start()
        print((False, None, None))
        return False, None, None

    def _paste_read_worker(self) -> None:
        """Read the clipboard and arm the paste confirmation prompt.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        text = None
        try:
            text = self.clipboard_manager.read_text()
        except Exception as error:  # pragma: no cover - defensive boundary
            self.logger.warn("notes_mode.py:paste_from_clipboard", error=str(error))
        text = (text or "").strip()
        if not text or not self.active or self.mode != "view":
            self.log_entry("notes_mode.py__paste_read_result", armed=False)
            print(None)
            return
        preview = text if len(text) <= 60 else text[:57] + "…"
        self._pending_paste = {"text": text, "preview": preview}
        self.log_entry("notes_mode.py__paste_read_result", armed=True)
        self._show_paste_confirm_popup()
        self.overlay.update(self._render_view())
        print(None)



    def _paste_blocked(self) -> bool:
        """Return True (and show a warning popup) when pasting is unsafe.

        Parameters: self - controller.
        Returns: whether paste must be blocked.
        """
        print(f"self={object.__repr__(self)}")
        probe = self.focus_probe
        if probe is None:
            print(False)
            return False
        try:
            focused = probe.editable_text_focused()
        except Exception:
            print(False)
            return False
        if focused is not False:
            print(False)
            return False
        self.log_entry("notes_mode.py__paste_blocked")
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self.overlay.show(
            "⚠ Can't paste: no text field is focused",
            centered=True,
        )
        print(True)
        return True

    def _paste_confirmation_line(self) -> str:
        """Return the in-overlay prompt for a pending clipboard paste.

        Parameters: self - controller.
        Returns: paste confirmation.
        """
        print(f"self={object.__repr__(self)}")
        preview = self._pending_paste["preview"]
        print("result=<private>")
        return _join_hint_segments(
            f"📋 paste text from clipboard «{preview}»?",
            "enter-confirm",
            "esc-cancel",
        )

    def _show_paste_confirm_popup(self) -> None:
        """Render the pending clipboard-import prompt in the centered popup.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self.confirm_overlay is None or self._pending_paste is None:
            print(None)
            return
        preview = self._pending_paste["preview"]
        body = _join_hint_segments(
            f"📋 paste text from clipboard «{preview}»?",
            "enter-confirm",
            "esc-cancel",
        )
        self._show_confirmation_popup(body)
        print(None)
