"""Overlay chrome text composition for the notes overlay.

Everything the controller renders *around* the note rows lives here: the mode
hint line, the pinned-top headers (in-progress, todo, scheduled, blocked, chain
preview, inline-edit help), the per-view footers, the delete/restore
confirmation popups, and :meth:`NotesHintsMixin._viewport`, which decides which
slice of the list is visible once those pinned blocks have claimed their rows.

The overlay is full-height and top-anchored with no vertical scrolling, so a
pinned block that does not reserve its rows in ``_viewport`` silently clips off
the top of the screen. Keep the row accounting in ``_viewport`` in sync with any
new pinned block added to ``_pinned_top_lines``.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

from ..native import review_module
from ..notes.notes_store import (
    NoteEntry,
    recurrence_label,
)
from ..overlay.notes_display import (
    build_agent_config_badge,
    note_first_line,
    pack_display_columns,
    text_display_width,
    timeline_line_count,
)
from .notes_help import (
    HELP_HINT,
    INLINE_EDIT_HELP_MODES,
    render_inline_edit_help_lines,
)
from ..notes.xrandr_current import xrandr_current_argv
from .notes_mode_constants import (
    CONFIRM_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    _CHAIN_PREVIEW_MAX_CHARS,
    _join_hint_segments,
)


# Keep the existing overlay callbacks and process-wide width cache patchable.
_API = sys.modules[__name__]
_COMPLETION_MAX_LINE_CACHE: int | None = None


class NotesHintsMixin:
    """Compose the overlay's hint line, pinned headers, footers, and viewport."""

    def _compose_hint(self) -> str:
        """Return only the compose hotkeys available for the current state.
        Parameters: self - Notes controller.
        Returns: hint text.
        """
        return review_module().notes_compose_hint(_API, self)

    def _in_progress_header(self, local_cursor: int, total: int) -> str:
        """Return the In Progress block header for the active browse list.

        Parameters: self - notes controller; local_cursor - selected block offset; total - number of rows.
        Returns: formatted text.
        """
        return review_module().notes_block_header(self, local_cursor, total, 'in_progress_header')

    def _todo_header(self, local_cursor: int, total: int) -> str:
        """Return the compact Todo block header for the active browse list.

        The active filter still controls which notes appear, but its project
        summary is intentionally omitted here to keep the main menu compact.

        Parameters: self - notes controller; local_cursor - selected block offset; total - number of rows.
        Returns: formatted text.
        """
        return review_module().notes_block_header(self, local_cursor, total, 'todo_header')

    def _agent_config_badge(self, entry: NoteEntry | None) -> str:
        """Return a short agent-config badge for a pre-configured note.

        Parameters: self - notes controller; entry - optional note.
        Returns: formatted text.
        """
        return review_module().notes_agent_config_badge(_API, self, entry)

    def _scheduled_header(self, local_cursor: int, total: int) -> str:
        """Return the Scheduled block header for the active browse list.

        Parameters: self - notes controller; local_cursor - selected block offset; total - number of rows.
        Returns: formatted text.
        """
        return review_module().notes_block_header(self, local_cursor, total, 'scheduled_header')

    def _blocked_header(self, local_cursor: int, total: int) -> str:
        """Return the Blocked block header for the active browse list.

        Parameters: self - notes controller; local_cursor - selected block offset; total - number of rows.
        Returns: formatted text.
        """
        return review_module().notes_block_header(self, local_cursor, total, 'blocked_header')

    @staticmethod
    def _truncate_column_cell(text: str, width: int) -> str:
        """Fit plain note text inside one half of a dependency table row.

        Parameters: text - plain label; width - cell budget.
        Returns: formatted text.
        """
        return review_module().notes_truncate_column_cell(_API, text, width)

    def _blocked_relation_table(self) -> list[str]:
        """Render blocked tasks as aligned task/dependency columns.

        Chained entries remain in the blocked store until their parent is
        released. When at least one chain exists, show the full blocked section
        in a flat table so each dependency is explicit and no row is nested
        under another task. The selected row uses the regular renderer while
        editing so its live caret and editable metadata remain visible.

        Parameters: self - notes controller.
        Returns: formatted rows.
        """
        return review_module().notes_blocked_relation_table(_API, self)

    def _chain_marked_row(self, index: int) -> str:
        """Return the active-view row at ``index``, tagging the picked-up note.

        Parameters: self - notes controller; index - unified row index.
        Returns: formatted text.
        """
        return review_module().notes_chain_marked_row(self, index)

    def _append_chain_preview(self, lines: list[str], index: int) -> None:
        """Append the hovering picked-up note preview under the cursor row.

        The preview is the temporary chain-mode affordance: an echo of the
        picked note follows the highlighted row so Enter's drop target is clear.

        Parameters: self - notes controller; lines - output row list; index - unified row index.
        Returns: None.
        """
        return review_module().notes_append_chain_preview(_API, self, lines, index)

    def _append_event_edit_help_panel(self, lines: list[str], index: int) -> None:
        """Append the F4 inline-edit hotkey panel under the edited note row.

        Draws for event / deadline / notify-before / schedule when the F4 panel
        is toggled on and ``index`` is the selected note so the list stays
        non-intrusive (not a full-screen F1 sheet).

        Parameters: self - notes controller; lines - output row list; index - unified row index.
        Returns: None.
        """
        return review_module().notes_append_event_edit_help_panel(_API, self, lines, index)

    @staticmethod
    def _chain_pick_hint() -> str:
        """Return the temporary hint row shown while a note hovers for chaining.

        Parameters: none.
        Returns: formatted text.
        """
        return review_module().notes_editor_hint(_API, 'chain_pick_hint')

    def _pinned_top_lines(self) -> list[str]:
        """Return the full pinned top block: shutdown banner then event timeline.

        The armed auto-shutdown countdown (when any) sits above the next-24h
        event timeline so the most urgent, time-critical indicator is at the very
        top of the notes menu. Either part may be empty.

        Parameters: self - notes controller.
        Returns: formatted rows.
        """
        return review_module().notes_pinned_top_lines(self)

    def _event_timeline_line_count(self) -> int:
        """Return how many rows the pinned top block occupies (0 when empty).

        Covers both the auto-shutdown banner and the event timeline so the
        viewport reserves the exact rows the pinned block draws and the list
        never scrolls off the top under it (see the notes-overlay top-anchor
        constraint). The banner ships as literal lines, so it is counted
        directly; the timeline ships as a single payload line that the overlay
        helper expands, so its on-screen height comes from the item count (or
        the empty titled frame when the user has cycled to a window with no
        items) rather than the payload's own line count.

        Parameters: self - notes controller.
        Returns: row count.
        """
        return review_module().notes_event_timeline_line_count(_API, self)

    def _with_event_timeline(self, body: str) -> str:
        """Prefix the active-list body with the pinned top block.

        The pinned block (armed-shutdown countdown banner, then the cached
        rolling event timeline — see :meth:`_pinned_top_lines` and
        :meth:`_refresh_event_timeline`) is drawn as the first lines of the notes
        overlay itself so it stays fixed at the very top of the menu across
        navigation, rather than a separate top-center window that the tall
        centred list would occlude. Returns ``body`` unchanged when the pinned
        block is empty.

        Parameters: self - notes controller; body - overlay text.
        Returns: formatted text.
        """
        return review_module().notes_with_event_timeline(self, body)

    @staticmethod
    def _text_edit_hint() -> str:
        """Return the hint row shown while editing a note's text inline in the list.
        Parameters: none.
        Returns: hint text.
        """
        return review_module().notes_editor_hint(_API, 'text_edit_hint')

    @staticmethod
    def _time_edit_hint() -> str:
        """Return the compatibility hint for a deadline editor state.

        Parameters: none.
        Returns: formatted text.
        """
        return review_module().notes_editor_hint(_API, 'time_edit_hint')

    @staticmethod
    def _notify_before_edit_hint() -> str:
        """Return the compatibility hint for a notify-before editor state.

        Parameters: none.
        Returns: formatted text.
        """
        return review_module().notes_editor_hint(_API, 'notify_before_edit_hint')

    def _event_edit_hint(self) -> str:
        """Return the compatibility hint shown while editing an event.

        Surfaces the current start and end times and which one arrows adjust, so
        the user can set an event's duration without leaving the browse list.

        Parameters: self - notes controller.
        Returns: formatted text.
        """
        return review_module().notes_event_edit_hint(_API, self)

    @staticmethod
    def _schedule_edit_hint() -> str:
        """Return the compatibility hint for a schedule editor state.

        Parameters: none.
        Returns: formatted text.
        """
        return review_module().notes_editor_hint(_API, 'schedule_edit_hint')

    def _completion_max_line_chars(self) -> int:
        """Return the character budget for the completion footer rows.

        Mirrors the GTK overlay's own wrap budget: the overlay monitor width
        minus its edge margins, divided by the estimated monospace cell width.
        Cached for the process lifetime like :func:`visible_rows_for_primary_monitor`
        so the footer wraps exactly where the rest of the list wraps. Falls back
        to a generous fixed budget when the geometry cannot be determined (tests
        or headless renders), so every bar still fits on one line in practice.

        Parameters: self - notes controller.
        Returns: character budget.
        """
        return review_module().notes_completion_max_line_chars(_API)

    def _empty_text(self, is_history: bool) -> str:
        """Return the placeholder text for an empty list.

        Parameters: self - notes controller; is_history - history view flag.
        Returns: formatted text.
        """
        return review_module().notes_empty_text(self, is_history)

    def _header(self, total: int, is_history: bool) -> str:
        """Return the list header showing the selection position.

        Parameters: self - notes controller; total - number of rows; is_history - history view flag.
        Returns: formatted text.
        """
        return review_module().notes_header(self, total, is_history)

    def _append_view_footer(self, lines: list[str], is_history: bool) -> None:
        """Append the browse hint or a pending confirmation prompt to ``lines``.

        When a dedicated confirmation popup overlay is wired, delete and
        clipboard-import confirmations are shown there (centred, as a popup
        window) instead of as footer lines at the bottom of the notes list, so
        the main window keeps its normal browse hints while the prompt stands
        alone. Inline prompts are only used as a fallback when no popup overlay
        is configured.

        Parameters: self - notes controller; lines - output row list; is_history - history view flag.
        Returns: None.
        """
        return review_module().notes_append_view_footer(self, lines, is_history)

    def _delete_confirmation_line(self) -> str:
        """Return the in-overlay prompt for a pending permanent delete.

        Parameters: self - notes controller.
        Returns: formatted text.
        """
        return review_module().notes_delete_confirmation_line(_API, self)

    def _show_confirm_popup(self) -> None:
        """Render the pending permanent-delete prompt in the centred popup overlay.

        No-op when no confirmation popup overlay is wired (the inline footer
        prompt is used instead). The popup is colour-coded as a danger
        confirmation and the notes list behind it keeps its normal browse hint.

        Parameters: self - notes controller.
        Returns: None.
        """
        return review_module().notes_show_confirm_popup(self)

    def _show_confirmation_popup(
        self, body: str, *, color: str | None = None
    ) -> None:
        """Show a centered confirmation/info popup in the shared overlay.

        Parameters: self - notes controller; body - overlay text; color - optional popup background.
        Returns: None.
        """
        return review_module().notes_confirmation_popup(_API, self, body, color)

    def _hide_confirm_popup(self) -> None:
        """Hide the confirmation popup overlay if it is currently shown.

        Parameters: self - notes controller.
        Returns: None.
        """
        return review_module().notes_confirmation_popup(_API, self, None, None)

    def _hint(self, is_history: bool) -> str:
        """Return the trailing key-hint line for the current view.

        The full binding catalog lives on the F1 help screen
        (:mod:`.notes_help`), so this line stays a short pointer plus the few
        hints whose text depends on live state (a pending draft, an active
        filter, a selection, the expand toggle, and where Home/Del lead).

        Parameters: self - notes controller; is_history - history view flag.
        Returns: formatted text.
        """
        return review_module().notes_hint(_API, self, is_history)

    def _viewport(self) -> tuple[int, int]:
        """Return the ``[start, end)`` slice of revealed notes to render.

        The window holds as many rows as fit the overlay monitor's height and
        is scrolled to keep the selected note visible. When the next-24h event
        timeline is pinned above the list, its lines are reserved out of the row
        budget so the total render still fits the monitor and the timeline stays
        visible at the very top instead of scrolling the list off under it.

        Parameters: self - notes controller.
        Returns: start and exclusive end indices.
        """
        return review_module().notes_viewport(self)

    def _resolve_char(
        self, keycode: int, shift_down: set[int], caps_lock: bool = False
    ) -> str | None:
        """Translate a key using the command editor's Shift and Caps Lock rules.
        Parameters: self - notes controller; keycode - key; shift_down - held shifts; caps_lock - Caps Lock flag.
        Returns: text ready for insertion or None.
        """
        # This runs on the grabbed input thread. The native operation traces metadata only.
        return review_module().command_character(self.translator, keycode, bool(shift_down), caps_lock)
