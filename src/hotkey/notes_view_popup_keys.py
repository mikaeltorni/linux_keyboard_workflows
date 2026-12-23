"""Browse-list keys for open popups, repository actions, and the empty list.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in the browse-list order try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def answer_view_popup(self, key):
    """Dismiss or answer the open popup, or mark a shown daily box.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Transient info/warning popups are dismissed by the next key press,
    # which is otherwise swallowed so it never also acts on the list beneath.
    if self._pending_reset_warning is not None:
        self._pending_reset_warning = None
        self._hide_confirm_popup()
        self.overlay.update(self._render_view())
        return False, None, None
    if self._pending_push_result is not None:
        self.log_entry("notes_mode.py__dismiss_push_result")
        self._pending_push_result = None
        self._hide_confirm_popup()
        if self.confirm_overlay is not None:
            # Restore the danger-red default so the next confirm is red.
            self.confirm_overlay.set_color(_facade().CONFIRM_OVERLAY_COLOR)
        self.overlay.update(self._render_view())
        return False, None, None
    if self._pending_delete is not None:
        return self._handle_delete_confirmation(key.event)
    if self._pending_paste is not None:
        return self._handle_paste_confirmation(key.event)
    if self._pending_prompt_copy is not None:
        return self._handle_prompt_copy_confirmation(key.event)
    if self._pending_agent_untagged is not None:
        return self._handle_agent_untagged_confirmation(key.event, key.alt_down)
    if self._pending_cannot_one_agent is not None:
        return self._handle_cannot_one_agent_confirmation(key.event)
    if self._pending_original_restore is not None:
        return self._handle_original_restore_confirmation(key.event)
    if self._pending_unpushed_push is not None:
        return self._handle_unpushed_push_confirmation(key.event)
    # While a note is picked up for chaining it hovers with the cursor:
    # ↑/↓ (and the wheel, which synthesizes arrow presses) move it, Enter
    # drops it behind the highlighted parent, Esc puts it back untouched.
    # Every other key is swallowed so the half-built chain cannot be
    # mutated mid-flight.
    if self._chain_pick is not None:
        return self._handle_chain_pick(key.code)
    # Numpad digits mark the matching daily-box task done regardless of which
    # list is shown, as long as the box is up. Handled before the empty-list
    # dismissal so it works even when the shown list itself is empty.
    if key.code in _facade()._DAILY_NUMPAD_SLOTS and self._daily_box_shown:
        return self._mark_daily_slot(_facade()._DAILY_NUMPAD_SLOTS[key.code])
    return UNHANDLED


def run_repository_action(self, key):
    """Push, inspect, or merge the repositories behind the notes.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Ctrl+Shift+P immediately queues current branches of visible primary
    # projects, independent of the selected note. Handle it before the
    # empty-list dismissal so projects with no notes still have the path.
    if (
        not key.is_history
        and key.ctrl_down
        and key.shift_down
        and key.code == _facade().UNPUSHED_PUSH_KEYCODE
        and not key.alt_down
    ):
        return self._start_unpushed_push()
    # Ctrl+Alt+P directly queues the verified-private subset.
    if (
        not key.is_history
        and key.ctrl_down
        and key.alt_down
        and key.code == _facade().UNPUSHED_PUSH_KEYCODE
        and not key.shift_down
    ):
        return self._start_unpushed_push(private_only=True)
    if (
        not key.is_history and key.ctrl_down and key.shift_down and not key.alt_down
        and key.code == _facade().UNPUSHED_OVERVIEW_KEYCODE
    ):
        return self._open_unpushed_overview()
    # Unmodified O merges the primary branch into the highlighted
    # in-progress worktree; Shift+O does every in-progress checkout.
    # Git is scheduled off this thread (see notes_mode_merge).
    if (
        not key.is_history
        and key.code == _facade().WORKTREE_MERGE_KEYCODE
        and not key.ctrl_down
        and not key.alt_down
    ):
        return self._start_worktree_master_merge(
            all_in_progress=bool(key.shift_down)
        )
    return UNHANDLED


def pick_instance_or_leave_empty_list(self, key):
    """Choose a Codex instance, or dismiss an empty list.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if (not key.is_history and key.code in _facade().CODEX_INSTANCE_QUICK_DIGITS
            and key.ctrl_down and key.shift_down and not key.alt_down and not key.meta_down):
        return self._quick_assign_codex_instance(_facade().CODEX_INSTANCE_QUICK_DIGITS[key.code])
    # Bare ¨ is a Nordic-layout-friendly account override for the selected
    # active note. The shared picker validates digits against the currently
    # published Codex rows, and 0 clears the override.
    if (
        not key.is_history
        and self.notes
        and key.code == _facade().CODEX_INSTANCE_KEYCODE
        and not key.shift_down
        and not key.ctrl_down
        and not key.alt_down
        and not key.meta_down
    ):
        return self.open_codex_instance_override_menu()
    # An empty list keeps the overlay open only for keys that switch views or
    # (in the active list) start composing; every other key closes it, which
    # is the historical "any key dismisses the empty list" behavior.
    if not self.notes and key.code not in self._empty_keep_keys():
        self.log_entry("notes_mode.py__handle_empty_view", keycode=key.code)
        self.reset()
        return False, None, None
    return UNHANDLED
