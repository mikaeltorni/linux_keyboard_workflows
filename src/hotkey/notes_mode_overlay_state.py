"""Overlay presentation state for the notes overlay.

Owns the mode -> overlay color mapping used when the overlay is (re)drawn,
the text-entry/compose focus predicates that gate global key handling, and the
help-row budget the renderer reserves for the pinned help block.
"""

from __future__ import annotations

from .notes_mode_constants import (
    BRAIN_DUMP_OVERLAY_COLOR,
    CLONE_PROGRESS_OVERLAY_COLOR,
    GOAL_REFINEMENT_OVERLAY_COLOR,
    NOTES_OVERLAY_COLOR,
    PROJECT_EXPORT_OVERLAY_COLOR,
    PROJECT_PROMPT_OVERLAY_COLOR,
    TODO_QUICK_OVERLAY_COLOR,
)


class NotesOverlayStateMixin:
    """Overlay color selection, focus predicates and help-row budget."""

    def _resumed_overlay_color(self) -> str:
        """Return the overlay color the restored mode was drawn with.

        Returns:
            The CSS color string for :attr:`mode`, defaulting to the browse
            color for every list/menu screen.
        """
        if self.mode == "compose":
            return self._compose_overlay_color()
        if self.mode == "project_export":
            return PROJECT_EXPORT_OVERLAY_COLOR
        if self.mode == "project_prompt":
            return PROJECT_PROMPT_OVERLAY_COLOR
        if self.mode in ("clone_progress", "clone_setup"):
            return CLONE_PROGRESS_OVERLAY_COLOR
        if self.mode in (
            "goal_refinement",
            "task_split",
            "task_split_prompt",
            "backlog_review",
        ):
            return GOAL_REFINEMENT_OVERLAY_COLOR
        return NOTES_OVERLAY_COLOR

    def _text_entry_active(self) -> bool:
        """Return whether the focused UI element is a typable text editor.

        True in the compose editor (plain or quick-add), the F2 inline note
        editor, the group name editor, and the project/tag config submenus while
        their name field is selected. In these states the LineEditor owns
        Ctrl+Left/Ctrl+Right as word-wise cursor motion, so the global Ctrl+Left
        quick-add opener must not fire (an F2 edit would otherwise be silently
        abandoned and its unsaved text dropped the moment it opens).
        """
        if self.mode in ("compose", "text_edit", "group_config", "task_split_prompt"):
            return True
        # The F1 sheet's Ctrl+F search box is a typing field too, so global
        # single-key shortcuts must not steal the characters being typed.
        if self.mode == "help" and self._help_search_active:
            return True
        if self._pending_project_delete is not None:
            return True
        if (
            self.mode == "goal_refinement"
            and self._goal_refinement_result is not None
            and self._goal_refinement_result.status == "questions"
        ):
            return True
        if self.mode == "project_config":
            return self._project_field in (0, 1)
        if self.mode == "tag_config":
            return self._tag_field == 0
        return False

    def _compose_draft_in_flight(self) -> bool:
        """Return whether a compose draft should be kept when switching editors.

        True while the user is actively composing or has stepped into a compose
        submenu (tags, projects, deadlines) without saving, including when the
        draft is held while peeking at the browse list.
        """
        return (
            self.mode == "compose"
            or self._draft_pending
            or self._tag_return == "compose"
            or self._project_return == "compose"
            or self.mode in ("deadline", "notify_before", "event", "calendar")
        )

    def _compose_overlay_color(self) -> str:
        """Return the overlay color matching the armed compose variant.

        Brain dump wins over quick-add so an Alt+Left capture upgraded from a
        quick-add draft still reads as a brain dump.

        Returns:
            The CSS color string for the current compose variant.
        """
        if self._brain_dump:
            return BRAIN_DUMP_OVERLAY_COLOR
        if self._todo_quick:
            return TODO_QUICK_OVERLAY_COLOR
        return NOTES_OVERLAY_COLOR

    def _help_row_budget(self) -> int:
        """Return how many overlay rows one help page may use."""
        return max(self._max_visible_rows, 1)

    def _restore_overlay_for_mode(self) -> None:
        """Restore the current screen, queuing help rendering when needed.

        Parameters: self - notes controller.
        Returns: None.
        """
        mode = self.mode
        if mode == "help":
            self.overlay.update("Loading hotkey help…")
            self._queue_help_update()
        else:
            self.overlay.update(self._render_text_for_mode(mode))
        if mode == "image_confirm":
            self._show_image_confirm_popup()
        elif mode == "recurrence_window":
            self._show_recurrence_window_popup()
