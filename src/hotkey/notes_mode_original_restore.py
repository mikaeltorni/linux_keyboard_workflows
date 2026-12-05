"""Original-text restore (F9) and the missing-original warning banner.

Owns the "restore the note's pre-refinement text" flow: arming the confirmation
popup, rendering its confirmation line, and the transient red warning shown when
the highlighted note has no saved original form.  Mixed into
``NotesModeController``; it reads controller state (``notes``, ``cursor``,
overlay/popup helpers) rather than owning it.
"""

from __future__ import annotations

import threading

from typing import (
    cast,
)
from .notes_mode_constants import (
    CONFIRM_OVERLAY_COLOR,
    MISSING_ORIGINAL_FLASH_SECONDS,
    NO_ORIGINAL_TEXT_MESSAGE,
    RESTORE_ORIGINAL_OVERLAY_COLOR,
    RouteDecision,
    _join_hint_segments,
)


class NotesOriginalRestoreMixin:
    """Arm, render, and dismiss the original-text restore affordances."""

    def _arm_original_restore(self) -> RouteDecision:
        """Show the highlighted note's pre-refinement text for restoring (F9).

        Works on a note in any phase — todo, in progress, scheduled, blocked,
        done, or the used-notes history — because the saved form travels with
        the note as it moves between stores. Notes that never had their text
        rewritten (or whose saved form was already consumed by a restore) keep
        the key swallowed so it never leaks to the focused window, but say so
        with a brief red warning popup: a silent no-op is indistinguishable
        from a broken key.

        Returns:
            A swallow decision; the confirmation popup appears when a saved
            original form exists.
        """
        if not self.notes:
            return False, None, None
        entry = self._entry_at_unified_index(min(self.cursor, len(self.notes) - 1))
        if entry is None or entry.original_text is None:
            self._flash_missing_original_warning()
            return False, None, None
        store = self._store_for_any_note_id(entry.id)
        if store is None:
            self._flash_missing_original_warning()
            return False, None, None
        self._pending_original_restore = {
            "id": entry.id,
            "store": store,
            "original_text": entry.original_text,
        }
        self.log_entry("notes_mode.py__arm_original_restore", note_id=entry.id)
        self._show_original_restore_popup()
        self.overlay.update(self._render_view())
        return False, None, None

    def _original_restore_confirmation_line(self) -> str:
        """Return the prompt showing the saved original text for a restore."""
        pending = self._pending_original_restore
        original = cast(str, pending["original_text"]) if pending is not None else ""
        preview = " ".join(original.split())
        if len(preview) > 220:
            preview = preview[:217] + "…"
        return _join_hint_segments(
            f"↩ restore original form «{preview}»?",
            "enter-restore",
            "esc-cancel",
        )

    def _show_original_restore_popup(self) -> None:
        """Render the pending restore-original prompt in the centred popup.

        Falls back to the inline notes footer when no popup overlay is wired,
        matching every other browse-list confirmation. Uses the purple restore
        color so a recovery prompt never reads as a destructive red one.
        """
        if self.confirm_overlay is None or self._pending_original_restore is None:
            return
        self._show_confirmation_popup(
            self._original_restore_confirmation_line(),
            color=RESTORE_ORIGINAL_OVERLAY_COLOR,
        )

    def _flash_missing_original_warning(self) -> None:
        """Warn in red, for a few seconds, that this note has no saved form.

        F9 is swallowed whether or not a pre-refinement text exists, so without
        feedback the key reads as dead. Nothing is restored here, so the
        warning uses the danger-red confirmation surface rather than the purple
        restore one, and it dismisses itself after
        :data:`MISSING_ORIGINAL_FLASH_SECONDS` — the user never has to press a
        key to clear it. Falls back to the inline notes footer when no popup
        overlay is wired.
        """
        self.log_entry("notes_mode.py__flash_missing_original_warning")
        if self.confirm_overlay is None:
            self.overlay.update(
                f"⚠ {NO_ORIGINAL_TEXT_MESSAGE}\n" + self._render_view()
            )
            return
        self._cancel_missing_original_timer()
        self._show_confirmation_popup(
            f"⚠ {NO_ORIGINAL_TEXT_MESSAGE}", color=CONFIRM_OVERLAY_COLOR
        )
        timer = threading.Timer(
            MISSING_ORIGINAL_FLASH_SECONDS,
            self._dismiss_missing_original_warning,
            args=(self._confirm_popup_generation,),
        )
        timer.daemon = True
        self._missing_original_timer = timer
        timer.start()

    def _cancel_missing_original_timer(self) -> None:
        """Cancel a pending auto-hide tick for the red no-original warning."""
        timer = self._missing_original_timer
        self._missing_original_timer = None
        if timer is not None:
            timer.cancel()

    def _dismiss_missing_original_warning(self, generation: int) -> None:
        """Hide the red no-original warning once its few seconds are up.

        Runs on a timer thread, so it must never close a popup it does not own:
        any newer ``_show_confirmation_popup``/``_hide_confirm_popup`` call
        bumps the popup generation and this tick then does nothing.

        Args:
            generation: Popup generation captured when the warning was shown.
        """
        self._missing_original_timer = None
        if self._confirm_popup_generation != generation:
            return
        self.log_entry(
            "notes_mode.py__dismiss_missing_original_warning", generation=generation
        )
        self._hide_confirm_popup()
