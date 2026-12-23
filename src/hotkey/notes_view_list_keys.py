"""Browse-list keys that move, filter, sort, and maintain rows.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in the browse-list order try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def filter_or_mark_notes(self, key):
    """Toggle auto-shutdown, filter, mark, or edit a row externally.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Alt+S arms/disarms the idle-agent auto-shutdown from the active list.
    # Plain S remains the filter action (the branch below requires no Alt),
    # so the Alt requirement here is explicit and non-overlapping.
    if (
        key.is_active
        and key.code == _facade().ecodes.KEY_S
        and key.alt_down
        and not key.ctrl_down
        and not key.shift_down
        and self._auto_shutdown is not None
    ):
        return self._toggle_auto_shutdown()
    if not key.is_history and key.code == _facade().ecodes.KEY_S and not key.alt_down:
        return self._enter_filter()
    if not key.is_history and key.code == _facade().ecodes.KEY_SPACE:
        return self._toggle_mark()
    if key.ctrl_down and key.code == _facade().ecodes.KEY_E:
        if key.shift_down:
            return self._external_edit_selected(key.is_history)
        if not key.is_history:
            target = self._entry_at_unified_index(
                min(self.cursor, max(len(self.notes) - 1, 0))
            )
            if target is not None and target.event_date_datetime() is not None:
                return self._remove_event()
        self.logger.info(
            "notes_mode.py:ctrl_e_noop",
            is_history=key.is_history,
        )
        return False, None, None
    return UNHANDLED


def move_view_selection(self, key):
    """Move or extend the selection with Up and Down.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code == _facade().ecodes.KEY_UP:
        if key.is_active and key.shift_down and not key.ctrl_down and not key.alt_down:
            return self._shift_select_move(-1)
        if key.ctrl_down:
            # Ctrl+Shift+Up jumps to the top of the current section
            # (then across into the previous one); plain Ctrl+Up keeps
            # the fixed-size row jump.
            if key.shift_down and key.is_active:
                self._jump_to_section_edge(-1)
            else:
                self._jump(-1)
        else:
            self._move_up()
        # A plain move commits any Shift-range: the marks stay but the
        # anchor drops, so the next Shift+arrow starts a fresh range.
        self._shift_select_anchor = None
        self._shift_range_ids = set()
        self.expanded = False
        self.multiline_expanded = False
        self._apply_sweep(key.is_history)
        self._apply_tag_sweep(key.is_history)
        self.overlay.update(self._render_view(reuse_footer=key.event.value == 2))
        return False, None, None
    if key.code == _facade().ecodes.KEY_DOWN:
        if key.is_active and key.shift_down and not key.ctrl_down and not key.alt_down:
            return self._shift_select_move(1)
        if key.ctrl_down:
            # Ctrl+Shift+Down jumps to the bottom of the current section
            # (then across into the next one); plain Ctrl+Down keeps the
            # fixed-size row jump.
            if key.shift_down and key.is_active:
                self._jump_to_section_edge(1)
            else:
                self._jump(1)
        else:
            self._move_down()
        self._shift_select_anchor = None
        self._shift_range_ids = set()
        self.expanded = False
        self.multiline_expanded = False
        self._apply_sweep(key.is_history)
        self._apply_tag_sweep(key.is_history)
        self.overlay.update(self._render_view(reuse_footer=key.event.value == 2))
        return False, None, None
    return UNHANDLED


def edit_or_expand_note(self, key):
    """Edit, assign, or expand the note, or switch the list ordering.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code == _facade().NOTE_EDIT_KEYCODE:
        return self._edit_selected(key.is_history)
    if key.code == _facade().ecodes.KEY_W:
        # Shift+W: assign a work-in-progress worktree to the note so a
        # fresh agent launch continues the attempt. Plain W on the active
        # list cycles the timeline (handled above); elsewhere it is a
        # swallow so it does not fall through as an unbound key. Multiline
        # expand is X only (plain W used to duplicate that).
        if key.shift_down and not key.ctrl_down and not key.alt_down and not key.is_history:
            return self._enter_note_worktree()
        return False, None, None
    # Plain X expands/collapses the selected note. Ctrl+X is the
    # cannot-one-agent mark (handled above); never steal that chord here.
    if key.code == _facade().ecodes.KEY_X and not key.ctrl_down and not key.alt_down:
        if self._selected_note_extra_lines() > 0:
            self.multiline_expanded = not self.multiline_expanded
        else:
            self.expanded = not self.expanded
        self.overlay.update(self._render_view())
        return False, None, None
    if key.code == _facade().ecodes.KEY_HOME:
        return self._toggle_history(key.is_history)
    if key.code == _facade().LAST_EDITED_KEYCODE:
        return self._toggle_last_edited()
    return UNHANDLED


def sort_or_page_view(self, key):
    """Sort by energy, use the bench, or switch the drill-in list.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # F11 orders the list by energy band. Like F5 it only means something
    # on the active list: history and done notes are finished, so there is
    # no "which band suits this now" question left to answer.
    if key.is_active and key.code == _facade().CHRONOTYPE_SORT_KEYCODE:
        return self._toggle_chronotype_sort()
    # The Bench is an active-list-only affordance: F6 sidelines the selected
    # task, F7 reveals or re-hides the ones already benched. Both are inert
    # in the history and done views, where there is nothing to sideline.
    # F5 tags the selected active task with the part of the day it suits.
    # Like the bench keys it is active-list-only: history and done notes are
    # finished, so their energy band no longer decides anything.
    if key.is_active and key.code == _facade().CHRONOTYPE_KEYCODE:
        return self._cycle_selected_chronotype()
    if key.is_active and key.code == _facade().BENCH_TOGGLE_KEYCODE:
        return self._toggle_selected_bench()
    if key.is_active and key.code == _facade().BENCH_REVEAL_KEYCODE:
        return self._toggle_bench_reveal()
    if key.code == _facade().ecodes.KEY_PAGEDOWN:
        if self.list_kind == "history":
            return self._toggle_used_archive(True)
        if self.list_kind in ("active", "done"):
            return self._toggle_used_archive(False)
    if key.code == _facade().ecodes.KEY_D:
        return self._toggle_daily_view(key.is_active)
    return UNHANDLED


def manage_or_dispatch_note(self, key):
    """Delete, recover, dispatch, or block the selected note.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code == _facade().ecodes.KEY_DELETE:
        return self._delete_selected(key.is_history, key.shift_down)
    # Shift+R on a Done note arms *continue-resume*: when that note's agent
    # CLI next resets its rate limit the scheduler types `continue` into the
    # tmux window the note already owns instead of launching a fresh agent.
    # Plain R keeps its long-standing "recover" meaning in every history view.
    if self.list_kind == "done" and key.shift_down and key.code == _facade().ecodes.KEY_R:
        return self._toggle_continue_schedule()
    if key.is_history and key.code == _facade().ecodes.KEY_R:
        return self._recover_selected()
    if key.shift_down and key.code == _facade().ecodes.KEY_Z:
        # Shift+Z runs skills as the task itself — no note required: pick
        # skills, pick the projects to run them against, add optional
        # context, and every project gets its own agent. Available from
        # every list (including history) because it never touches a note.
        return self._enter_dispatch_prompt()
    if not key.is_history and key.code == _facade().ecodes.KEY_Z:
        # z opens the dispatchable-skill picker for the selected note: the
        # skills chosen there lead the prompt of every agent launch the
        # note starts (see _agent_launch_argv). The mnemonic key (l for
        # "skills") is unavailable because PRIORITY_KEYS owns h/m/l above
        # with no modifier guard, so z is the free key closest at hand.
        return self._enter_dispatch_skills()
    if not key.is_history and key.code == _facade().ecodes.KEY_B:
        # Blocked is a third active-list tab: b toggles the selected note
        # into/out of the Blocked tab, mirroring how Right promotes a todo
        # into in progress. From the Blocked tab b moves the note back to
        # todo; from todo/in-progress it moves the note to blocked.
        return self._toggle_blocked()
    return UNHANDLED
