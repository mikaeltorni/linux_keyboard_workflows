"""Browse-list keys that advance a note, send it to an agent, or leave the list.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in the browse-list order try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def advance_note(self, key):
    """Chain, promote, finish, or transfer the selected note.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # a picks the selected note up for chaining ("after"): it hovers with
    # the cursor until Enter chains it behind the highlighted note or Esc
    # cancels. Only the main active list supports chaining — the daily and
    # drill-in views don't show the blocked tab the child lands in.
    if key.is_active and key.code == _facade().ecodes.KEY_A and not key.alt_down and not key.ctrl_down:
        return self._chain_pick_up()
    if key.code == _facade().ecodes.KEY_RIGHT:
        if key.is_history:
            return self._select_history()
        if self._cursor_section() == "in_progress":
            return self._mark_done()
        # The todo and blocked tabs behave identically under the paste key:
        # Right promotes the note into in progress (from blocked a note that
        # becomes actionable first returns to todo, then into in progress on
        # a following Right, exactly like any todo).
        if self._cursor_section() in ("todo", "blocked"):
            return self._promote_todo_to_in_progress_route()
        return False, None, None
    if not key.is_history and key.code == _facade().TODO_DONE_KEYCODE:
        # The todo and blocked tabs share the same "mark done" hotkey.
        if self._cursor_section() in ("todo", "blocked"):
            return self._mark_done()
        return False, None, None
    if (not key.is_history and key.shift_down and not key.ctrl_down and not key.alt_down
            and (key.code == _facade().TRANSFER_CONTINUE_KEYCODE
                 or (_facade().TRANSFER_CONTINUE_KEYCODE == _facade().ecodes.KEY_ENTER
                     and key.code == _facade().ecodes.KEY_KPENTER))):
        if key.is_active:
            return self._enter_transfer_mode()
        return False, None, None
    return UNHANDLED


def send_note_with_enter(self, key):
    """Send, promote, or reopen notes with an Enter chord.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        if key.is_history:
            return self._select_history()
        if key.ctrl_down and key.alt_down:
            # Ctrl+Alt+Enter is reserved for handing one in-progress chat
            # to another model. Requiring the exact chord keeps the
            # established Alt+Enter todo/blocked send behavior unchanged.
            if key.is_active and self._cursor_section() == "in_progress":
                index = min(self.cursor, max(len(self.notes) - 1, 0))
                return self._handoff_chat_to_agent(index)
            return False, None, None
        if key.shift_down and not key.ctrl_down and not key.alt_down:
            # A former transfer chord must not send a task accidentally.
            return False, None, None
        if key.alt_down:
            # Alt+Enter retains its established promotion and agent-send
            # behavior for todo and blocked rows. In-progress and other
            # browse rows stay a swallowed no-op.
            if key.is_active:
                if self._marked_ids:
                    return self._send_marked_to_agent()
                index = min(self.cursor, max(len(self.notes) - 1, 0))
                section = self._cursor_section()
                if section in ("todo", "blocked"):
                    return self._promote_todo_to_in_progress_and_agent()
            return False, None, None
        if key.ctrl_down:
            return self._select(keep=True)
        if key.is_active:
            # With a multi-selection Enter fans the whole selection out to
            # coding agents instead of acting on the highlighted row only.
            if self._marked_ids:
                return self._send_marked_to_agent()
            index = min(self.cursor, max(len(self.notes) - 1, 0))
            section = self._cursor_section()
            # In-progress rows reopen only their monitor-confirmed ACC
            # session. Without a live tmux equivalent Enter is a no-op,
            # never a duplicate prompt launch.
            if section == "in_progress":
                return self._open_agent_session(index)
            # Todo and blocked rows still promote into a new agent flow.
            # Never reaches _select, so paste-blocked forward=True cannot
            # beep or type into the app.
            if section in ("todo", "blocked"):
                return self._promote_todo_to_in_progress_and_agent()
        return False, None, None
    return UNHANDLED


def retreat_or_leave_view(self, key):
    """Step a note back with Left, or leave the list.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code == _facade().ecodes.KEY_LEFT:
        # In a drill-in (history/done/daily) Left backs out to the active
        # list; in the active list it switches to composing (or a held draft).
        # Shift+Left demotes in-progress or blocked rows back to todo.
        if not key.is_active:
            return self.enter_view(from_top=True, paginated=self._return_paginated)
        if key.shift_down and self._marked_ids and self._cursor_section() in (
            "in_progress",
            "blocked",
        ):
            return self._demote_marked_to_todo()
        if key.shift_down and self._cursor_section() == "in_progress":
            return self._demote_in_progress_to_todo()
        if key.shift_down and self._cursor_section() == "blocked":
            return self._unblock_to_todo_route()
        return self.enter_compose(preserve=self._draft_pending)
    if key.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        # A drill-in view (history/done/daily) is entered from the active
        # list, so Esc steps back to it rather than closing outright.
        if not key.is_active:
            return self.enter_view(from_top=True, paginated=self._return_paginated)
        # First Esc with a multi-selection only clears it; a second Esc
        # then closes the list as usual.
        if self._marked_ids:
            self._clear_multi_select()
            self.overlay.update(self._render_view())
            return False, None, None
        return self._esc_close_active_browse()
    return UNHANDLED
