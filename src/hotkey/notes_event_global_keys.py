"""Shortcuts and confirmations that apply across the notes screens.

Each handler either returns the routing decision for the key event or
``UNHANDLED``, which lets the next handler in ``NOTES_EVENT_HANDLERS`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def use_date_popup_or_suspend(self, key):
    """Give the date popup its keys, or park the session on Ctrl+Esc.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # The centered date/time popup is modal: plain arrows and function keys
    # belong to it, even when the underlying screen is compose or browse.
    # Keeping this gate before the global opener rules prevents Ctrl+Left,
    # F1, or a menu shortcut from leaking through while a date is being set.
    if self._date_editor_popup is not None:
        return self._handle_date_editor_popup(
            key.event,
            ctrl_down=key.ctrl_down,
            shift_down=key.shift_down,
            caps_lock=key.caps_lock,
        )
    # Ctrl+Esc parks the whole session instead of closing it, from any menu,
    # picker, or text editor: the next §+↑/↓/Home or §+wheel returns to this
    # exact screen (half-typed note included), while a later plain Esc closes
    # it normally. It sits with the other global shortcuts — before any mode
    # handler sees the key — so no mode can swallow Esc first.
    if key.event.value == 1 and key.ctrl_down and key.event.code == _facade().ecodes.KEY_ESC:
        return self.suspend_session()
    return UNHANDLED


def cycle_project(self, key):
    """Step the project tag with the Ctrl+Alt cycle chord.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # Ctrl+Alt+←/→ step the project tag one entry at a time instead of
    # requiring the exact Ctrl+digit slot. While a workspace-filter view is
    # on the cycle only visits that workspace's projects; otherwise it
    # visits all of them. Both ends wrap.
    #
    # This must sit above the Ctrl+Left quick-todo and Alt+Left brain-dump
    # gates below, because neither of those excludes the other modifier and
    # would otherwise claim the chord first. Only "compose" and browse
    # ("view") participate: every other mode owns ←/→ for its own paging,
    # and repeats (value 2) are allowed so holding the chord spins through
    # a long project list.
    if (
        key.event.value in (1, 2)
        and key.ctrl_down
        and key.alt_down
        and key.event.code in (_facade().PROJECT_CYCLE_PREV_KEYCODE, _facade().PROJECT_CYCLE_NEXT_KEYCODE)
        and self.mode in ("compose", "view")
        and not self._external_edit_in_progress
        and self._pending_delete is None
        and self._pending_project_delete is None
        and self._pending_project_merge is None
        and self._pending_paste is None
    ):
        direction = 1 if key.event.code == _facade().PROJECT_CYCLE_NEXT_KEYCODE else -1
        if self.mode == "compose":
            return self._cycle_compose_project(direction)
        # Browse-list retag. History rows are read-only, so leave the key
        # alone there rather than mutating an archived entry.
        if self.list_kind in ("active", "daily"):
            return self._cycle_selected_project(direction, key.event.code)
        return False, None, None
    return UNHANDLED


def open_quick_capture(self, key):
    """Open the quick composer or the brain-dump editor.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # Ctrl+Left is the quick-add-straight-to-In-Progress opener at any
    # point in the notes menu (browse, the deadline/event/project/tag
    # pickers, calendar, or the agent flow). It switches into the amber
    # quick-compose editor, preserving an in-progress compose draft so the
    # user never loses the text they already typed. Skipped while a Ctrl+Shift+E
    # external edit owns the session or a permanent-delete confirmation is
    # pending, where input is locked until the prompted state resolves, and
    # while a text-entry editor is focused (compose, the F2 inline note
    # editor, or a name field), where Ctrl+Left must keep its word-left
    # cursor motion for fast editing (and an F2 edit must not be dropped).
    if (
        key.event.value == 1
        and key.ctrl_down
        and key.event.code == _facade().ecodes.KEY_LEFT
        and self.mode not in ("project", "tag")
        and not self._external_edit_in_progress
        and self._pending_delete is None
        and self._pending_project_delete is None
        and self._pending_project_merge is None
        and self._pending_paste is None
        and not self._text_entry_active()
    ):
        return self.enter_todo_quick_compose(
            preserve=self._compose_draft_in_flight()
        )
    # Alt+Left opens the brain-dump capture editor — the multi-line sibling
    # of the Ctrl+Left quick-compose above. Every non-blank line becomes its
    # own note and Qwen Flash tags each one to a project on save, so this is
    # the "empty my head, sort it later" path.
    #
    # The exclusions mirror the Ctrl+Left gate, plus "deadline": that mode
    # The date popup owns plain-arrow editing, while ``_text_entry_active``
    # keeps this unrelated capture chord out of text entry. Without that
    # guard this would silently eat typed compose input.
    if (
        key.event.value == 1
        and key.alt_down
        and not key.ctrl_down
        and key.event.code == _facade().BRAIN_DUMP_KEYCODE
        and self.mode not in ("project", "tag", "deadline")
        and not self._external_edit_in_progress
        and self._pending_delete is None
        and self._pending_project_delete is None
        and self._pending_project_merge is None
        and self._pending_paste is None
        and not self._text_entry_active()
    ):
        return self.enter_brain_dump_compose(
            preserve=self._compose_draft_in_flight()
        )
    return UNHANDLED


def toggle_help_or_search(self, key):
    """Toggle the hotkey sheet or the search box.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # F1 opens the same categorized hotkey sheet from every notes menu and
    # submenu that is not a free-text typing field, and closes it again when
    # it is already open. Closing restores the menu/mode it was opened from.
    # Text-entry editors (compose, F2 inline edit, name fields, …) keep F1
    # free so typing is never stolen. Project delete/merge confirms and
    # destination-pick also block F1 so Esc cannot leave mode/overlay
    # desynced (help mode with the projects menu painted).
    if (
        key.event.value == 1
        and key.event.code == _facade().HELP_KEYCODE
        and not self._external_edit_in_progress
        and self._pending_delete is None
        and self._pending_project_delete is None
        and self._pending_project_merge is None
        and self._pending_paste is None
        and not self._text_entry_active()
    ):
        if self.mode == "help":
            return self._exit_help()
        return self._enter_help()
    # Ctrl+F opens the temporary search box while any list is open. It is a
    # soft, additive filter: it narrows whatever the active S browse filter
    # already shows and restores that filter the moment the box is cleared,
    # so the two never fight over the visible set. Pressing Ctrl+F again, or
    # Esc with an empty query, closes the box back to the normal list.
    if key.event.value == 1 and key.ctrl_down and (
        (self.mode == "help" and key.event.code == _facade().HELP_SEARCH_KEYCODE)
        or (self.mode != "help" and key.event.code == _facade().ecodes.KEY_F)
    ):
        # Only the browse list supports the temporary search box; in
        # compose or any submenu Ctrl+F keeps its existing meaning.
        if self.mode in ("view", "search"):
            return self._toggle_search()
        # On the help sheet the configured chord searches the catalog instead.
        if self.mode == "help":
            return self._toggle_help_search()
        return False, None, None
    return UNHANDLED


def filter_workspace_or_show_worktrees(self, key):
    """Toggle the workspace filter, or open the worktree breakdown.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # Left Ctrl+W toggles the project-only workspace filter. Left
    # Ctrl+Shift+W is the compatibility view that also includes notes with
    # no project tag. Both use the current desktop workspace and both can
    # switch the active workspace-filter view or turn it off.
    # Right Ctrl is excluded so the chord matches the workspace-assignment
    # convention.
    if (
        key.event.value == 1
        and key.event.code in (
            _facade().WORKSPACE_FILTER_KEYCODE,
            _facade().WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE,
        )
        and self.mode == "view"
    ):
        left_ctrl = (
            key.ctrl_down and not key.right_ctrl_down
            if key.left_ctrl_down is None
            else key.left_ctrl_down
        )
        if left_ctrl and not key.alt_down and not key.meta_down:
            return self._toggle_workspace_filter(
                include_unprojected=bool(key.shift_down),
            )
        # Alt+W opens the per-checkout breakdown of the summed [N] +A/-R
        # indicator the footer and projects menu show. Alt is free here:
        # Ctrl+W is the workspace filter and Shift+W assigns a worktree.
        if key.alt_down and not key.ctrl_down and not key.shift_down and not key.meta_down:
            return self._enter_worktree_diff_menu()
    return UNHANDLED


def answer_project_confirmation(self, key):
    """Dismiss a reset warning or answer a project confirmation.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # Transient info/warning popups (reset-schedule warn, cannot-one
    # project-default override) dismiss on the next key from any mode.
    if self._pending_reset_warning is not None and key.event.value == 1:
        self._pending_reset_warning = None
        self._hide_confirm_popup()
        if self.mode == "compose":
            self.overlay.update(self._render_compose())
        elif self.mode == "project":
            self.overlay.update(self._render_project_menu())
        elif self.active:
            self.overlay.update(self._render_view())
        return False, None, None
    # Project type-name delete confirm is armed from the projects menu but
    # must intercept keys before mode routing so typed characters reach the
    # confirm buffer instead of project-menu shortcuts (1-9 assign, etc.).
    if self._pending_project_delete is not None:
        return self._handle_project_delete_confirmation(
            key.event, key.shift_down, key.ctrl_down, key.caps_lock
        )
    # Project merge confirm popup: Enter/Esc only, before mode routing so
    # project-menu assign/delete keys cannot fire under the red dialog.
    if (
        self._pending_project_merge is not None
        and self._pending_project_merge.get("stage") == "confirm"
    ):
        return self._handle_project_merge_confirmation(key.event)
    return UNHANDLED


def open_event_popup(self, key):
    """Open the event popup, or edit the selected event.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    # F4 is the reusable popup opener. In browse it edits the selected
    # event; in compose it edits whichever date/time block currently owns
    # focus (or creates an event draft when none exists yet).
    if (
        key.event.value == 1
        and key.event.code == _facade().DATE_EDITOR_POPUP_KEYCODE
        and not key.ctrl_down
        and not key.alt_down
        and not key.shift_down
        and self.mode in ("view", "compose")
    ):
        if self.mode == "compose":
            return self._open_compose_date_editor_popup()
        if self.list_kind in ("active", "daily"):
            return self._enter_event_editor()
        return False, None, None
    return UNHANDLED
