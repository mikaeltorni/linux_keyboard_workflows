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

from .. import native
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

    def _enqueue_note_copy(self, text: str, *, handoff: bool) -> None:
        """Run clipboard I/O off the hotkey thread.

        Parameters: self - controller; text - private content; handoff - label outside-harness copies.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} text=<private> handoff={handoff}")
        threading.Thread(
            target=self._copy_selected_worker,
            args=(text,),
            name="phrase-automation-note-copy" + ("-handoff" if handoff else ""),
            daemon=True,
        ).start()
        print(None)

    def _enqueue_prompt_copy(self, pending: dict[str, str]) -> None:
        """Schedule the confirmed snapshot on the configured handoff runner.

        Parameters: self - controller; pending - confirmed prompt details.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} pending=<private>")
        worker = lambda: self._copy_selected_prompt_worker(pending)
        runner = getattr(self, "_handoff_thread_runner", None)
        if runner is not None:
            runner(worker)
        else:
            threading.Thread(
                target=worker, name="phrase-automation-prompt-copy", daemon=True
            ).start()
        print(None)

    def _copy_selected(self, is_history: bool) -> RouteDecision:
        """Copy the selected note's full text to the clipboard.

        Parameters: self - controller; is_history - use the archive view.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history}")
        text = native.review_module().copy_selection(self, is_history, False)
        if text is not None:
            self._enqueue_note_copy(text, handoff=False)
        print((False, None, None))
        return False, None, None

    @staticmethod
    def _cursor_ready_prompt(text: str) -> str:
        """Return one note as a goal prompt suitable for an external client.

        Parameters: text - private note content.
        Returns: goal command.
        """
        print("text=<private>")
        result = native.review_module().goal_prompt(text)
        print("result=<private>")
        return result

    def _copy_selected_prompt(self, is_history: bool) -> RouteDecision:
        """Arm an Enter-confirmed, non-mutating prompt copy for Shift+C.

        Parameters: self - controller; is_history - use the archive view.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history}")
        native.review_module().copy_selection(self, is_history, True)
        print((False, None, None))
        return False, None, None

    def _prompt_copy_confirmation_line(self) -> str:
        """Return the inline fallback prompt for selected-note copy.

        Parameters: self - controller.
        Returns: copy confirmation.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().clipboard_hint(self, _join_hint_segments, False)
        print("result=<private>")
        return result

    def _show_prompt_copy_popup(self) -> None:
        """Show the centered selected-note prompt-copy confirmation.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().clipboard_popup(self, False)
        print(None)

    def _handle_prompt_copy_confirmation(self, event: InputEvent) -> RouteDecision:
        """Confirm or cancel Shift+C without changing the selected note.

        Parameters: self - controller; event - confirmation key.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)} event=<private>")
        if event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            native.review_module().confirm_prompt(self, True, self._enqueue_prompt_copy)
        elif event.code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            native.review_module().confirm_prompt(self, False, self._enqueue_prompt_copy)
        print((False, None, None))
        return False, None, None

    def _copy_selected_prompt_worker(self, pending: dict[str, str]) -> None:
        """Export a linked session using ACC's F6 builder, off the evdev loop.

        Parameters: self - controller; pending - confirmed prompt details.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} pending=<private>")
        native.review_module().export_prompt(
            self, pending, build_acc_transfer_argv, invoke_acc_transfer
        )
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
        native.review_module().copy_handoff(
            self, is_history, lambda text: self._enqueue_note_copy(text, handoff=True)
        )
        print((False, None, None))
        return False, None, None

    def _queue_handoff_note(self, entry, text: str, *, is_history: bool) -> str:
        """Put ``entry`` (or a fresh copy of ``text``) in the marked todo queue.

        Parameters: self - controller; entry - selected note or None; text - private note content; is_history - use the archive view.
        Returns: added, moved or marked.
        """
        print(f"self={object.__repr__(self)} entry=<private> text=<private> is_history={is_history}")
        result = native.review_module().queue_handoff(self, entry, text, is_history)
        print(result)
        return result

    def _store_index_of_id_in(self, store: NotesStore, note_id: str) -> int | None:
        """Return ``note_id``'s sorted index inside ``store``, or ``None``.

        Parameters: self - controller; store - collection to search; note_id - stable note identity.
        Returns: matching index or None.
        """
        print(f"self={object.__repr__(self)} store=<private> note_id=<private>")
        result = native.review_module().clipboard_index(store, note_id)
        print(result)
        return result

    def _flash_todo_handoff_popup(self, text: str, outcome: str) -> None:
        """Confirm the Ctrl+Alt+C hand-off in a self-dismissing popup.

        Parameters: self - controller; text - private note content; outcome - handoff result.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} text=<private> outcome={outcome}")
        if not native.review_module().flash_handoff(
            self, text, outcome, CANNOT_ONE_AGENT_MARKER, TODO_HANDOFF_OVERLAY_COLOR
        ):
            print(None)
            return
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
        native.review_module().open_images(self, False, is_history, paste_clipboard)
        print((False, None, None))
        return False, None, None

    def _open_images_for_compose(self) -> RouteDecision:
        """Open the image manager for the in-memory compose draft.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().open_images(self, True, False, False)
        print((False, None, None))
        return False, None, None



    def _leave_images(self) -> RouteDecision:
        """Return from the image manager to its card or compose editor.

        Parameters: self - controller.
        Returns: the triggering key decision.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().leave_images(self)
        print((False, None, None))
        return False, None, None

    def _image_names(self) -> list[str]:
        """Return the attachments currently shown by the image manager.

        Parameters: self - controller.
        Returns: attached image names.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().image_names(self, NotesStore)
        print("result=<private>")
        return result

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
                names = native.review_module().import_images(
                    self, context, NotesStore, clipboard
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
            removed = native.review_module().remove_image(self, context, NotesStore, name)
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
        native.review_module().drain_images(self, result)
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
        native.review_module().arm_paste(self, text)
        print(None)



    def _paste_blocked(self) -> bool:
        """Return True (and show a warning popup) when pasting is unsafe.

        Parameters: self - controller.
        Returns: whether paste must be blocked.
        """
        print(f"self={object.__repr__(self)}")
        focused = None
        if self.focus_probe is not None:
            try:
                focused = self.focus_probe.editable_text_focused()
            except Exception:
                pass
        result = native.review_module().paste_blocked(self, focused, NOTES_OVERLAY_COLOR)
        print(result)
        return result

    def _paste_confirmation_line(self) -> str:
        """Return the in-overlay prompt for a pending clipboard paste.

        Parameters: self - controller.
        Returns: paste confirmation.
        """
        print(f"self={object.__repr__(self)}")
        result = native.review_module().clipboard_hint(self, _join_hint_segments, True)
        print("result=<private>")
        return result

    def _show_paste_confirm_popup(self) -> None:
        """Render the pending clipboard-import prompt in the centered popup.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        native.review_module().clipboard_popup(self, True)
        print(None)
