"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): handle3.

The facade notes_mode_input.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import random
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import cast
from evdev import InputEvent, ecodes
from ..notes.project_unpushed import UnpushedPushCandidate
from .notes_keymap import (
    _ALT_DIGIT_SLOTS,
    _DAILY_NUMPAD_SLOTS,
    _MONITOR_DIGIT_SLOTS,
    _PROJECT_DIGIT_SLOTS,
    _SLOT_PAGE_SIZE,
    _TILE_MODE_KEYS,
    _slot_page_count,
    _slot_page_for_index,
    BENCH_REVEAL_KEYCODE,
    BENCH_TOGGLE_KEYCODE,
    BRAIN_DUMP_KEYCODE,
    CANNOT_ONE_AGENT_KEYCODE,
    COMPOSE_PIN_KEYCODE,
    CHRONOTYPE_KEYCODE,
    CHRONOTYPE_SORT_KEYCODE,
    CLONE_MENU_KEYCODE,
    CODEX_INSTANCE_KEYCODE,
    CODEX_INSTANCE_QUICK_DIGITS,
    PROJECT_CODEX_INSTANCE_KEYCODE,
    PROJECT_REORDER_DIRECTIONS,
    PROJECT_ACTIVITY_LOG_KEYCODE,
    DATE_EDITOR_POPUP_KEYCODE,
    GOAL_REFINEMENT_KEYCODE,
    TASK_SPLIT_KEYCODE,
    BACKLOG_REVIEW_KEYCODE,
    TASK_SPLIT_REPROMPT_KEYCODE,
    TRANSFER_COMPACT_TOGGLE_KEYCODE,
    TRANSFER_CONTINUE_KEYCODE,
    HELP_KEYCODE,
    HELP_SEARCH_KEYCODE,
    INLINE_EDIT_HELP_KEYCODE,
    LAST_EDITED_KEYCODE,
    MERGE_PROJECT_KEYCODE,
    MODEL_CLEAR_KEYCODE,
    MODEL_CYCLE_BACK_KEYCODE,
    MODEL_CYCLE_FWD_KEYCODE,
    MODEL_PROVIDER_BACK_KEYCODE,
    MODEL_PROVIDER_FWD_KEYCODE,
    NOTE_EDIT_KEYCODE,
    ORIGINAL_RESTORE_KEYCODE,
    PRIORITY_KEYS,
    PROMPT_COPY_KEYCODE,
    PROJECT_CYCLE_NEXT_KEYCODE,
    PROJECT_CYCLE_PREV_KEYCODE,
    PROJECT_TRELLO_KEYCODE,
    PROJECT_VIBE_KEYCODE,
    project_quick_assign_slot,
    REASONING_EFFORT_DOWN_KEYCODE,
    REASONING_EFFORT_UP_KEYCODE,
    RENAME_PROJECT_KEYCODE,
    RECURRING_TAB_KEYCODE,
    TIMELINE_CYCLE_NEXT_KEYCODE,
    TIMELINE_CYCLE_PAST_KEYCODE,
    TODO_DONE_KEYCODE,
    UNPUSHED_PUSH_KEYCODE,
    UNPUSHED_OVERVIEW_KEYCODE,
    WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE,
    WORKTREE_MERGE_KEYCODE,
    WORKSPACE_FILTER_KEYCODE,
)
from .notes_mode_datephrase import (
    DATE_PHRASE_KEYCODE,
)
from .notes_mode_constants import (
    _color_hex,
    _EVENT_WEEKDAY_KEYCODES,
    _FILTER_CATEGORY_LABELS,
    _PROJECT_CONFIG_FIELDS,
    _PROJECT_CONFIG_FIELDS_WITH_LABEL,
    CONFIRM_OVERLAY_COLOR,
    NOTES_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    RouteDecision,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_input (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_input module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_input')


def _impl_NotesInputMixin__handle_text_edit(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, meta_down: bool, caps_lock: bool, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Route a key while editing the selected note's text inline in the list.

    Args:
        event: The pressed/autorepeated key event.
        shift_down: Shift keycodes currently held (Shift+Enter = newline;
            Shift+digit still types the shifted symbol into the note).
        ctrl_down: Whether Ctrl is held (priority, project slot, word/line
            editing shortcuts).
        alt_down: Whether Alt is held (tag slot, model/provider/effort).
        meta_down: Whether Super/Meta is held (agent-preset/model slot).
        caps_lock: Whether Caps Lock is toggled on.
        left_ctrl_down: Whether Left Ctrl is held (project bank 1–10);
            omitted callers infer it from Ctrl/Right Ctrl.
        right_ctrl_down: Whether Right Ctrl is held (project bank 11–20).

    Returns:
        A swallowed route decision; the list re-renders after every edit.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        # Shift+Enter breaks the line; plain Enter saves and stops editing.
        if shift_down and not alt_down:
            self._editor.insert("\n")
            self.logger.info("notes_mode.py:text_edit_newline")
            self.overlay.update(self._render_view())
            return False, None, None
        return self._exit_text_edit(save=True)
    # Esc saves too, matching the compose editor: editing a note never
    # discards the text, it just stops the edit.
    if code == _facade().ecodes.KEY_ESC:
        return self._exit_text_edit(save=True)
    # Metadata hotkeys: only for editable active notes (not the archived
    # used/done views), and always under a modifier so plain typing is never
    # intercepted. Each delegates to the same instant in-place operation the
    # browse list uses, then re-selects the edited note by id (its row can
    # move when a change re-sorts the list) and re-renders.
    is_history = self.list_kind not in ("active", "daily")
    if not is_history:
        handled = self._apply_text_edit_metadata_key(
            code,
            ctrl_down,
            alt_down,
            meta_down,
            left_ctrl_down=left_ctrl_down,
            right_ctrl_down=right_ctrl_down,
        )
        if handled is not None:
            # Some browse helpers (e.g. agent-preset apply) force mode back
            # to "view"; restore text_edit so editing continues in place,
            # then re-select the note (its row may have moved) and re-render.
            self.mode = "text_edit"
            self._reselect_editing_note()
            return handled
    if self._editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_view())
        return False, None, None
    # Never type while a metadata modifier is held (e.g. Super+1 must not
    # fall through and insert "1"; Alt+k must not insert "k").
    if not ctrl_down and not alt_down and not meta_down:
        char = self._resolve_char(code, shift_down, caps_lock)
        if char:
            self._editor.insert(char)
            self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesInputMixin__handle_images(self, event: InputEvent, ctrl_down: bool, shift_down: set[int]):
    """Route image-manager navigation, picker, paste, and removal controls."""
    code = event.code
    names = self._image_names()
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
        return self._leave_images()
    if code == _facade().ecodes.KEY_UP and names:
        self._image_cursor = max(0, self._image_cursor - 1)
    elif code == _facade().ecodes.KEY_DOWN and names:
        self._image_cursor = min(len(names) - 1, self._image_cursor + 1)
    elif code == _facade().ecodes.KEY_A:
        self._queue_image_import(clipboard=False)
    elif ctrl_down and shift_down and code == _facade().ecodes.KEY_V:
        self._queue_image_import(clipboard=True)
    elif code == _facade().ecodes.KEY_DELETE and names:
        self._pending_image_delete = {"name": names[self._image_cursor]}
        self.mode = "image_confirm"
        self._show_image_confirm_popup()
    self.overlay.update(self._render_images())
    return False, None, None


def _impl_NotesInputMixin__handle_image_confirmation(self, event: InputEvent):
    """Confirm or cancel removal of the selected copied image attachment."""
    if event.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT):
        self._pending_image_delete = None
        self.mode = "images"
        self._hide_confirm_popup()
    elif event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        pending = self._pending_image_delete
        self._pending_image_delete = None
        self.mode = "images"
        self._hide_confirm_popup()
        if pending is not None:
            self._queue_image_remove(str(pending["name"]))
    self.overlay.update(self._render_images())
    return False, None, None


def _impl_NotesInputMixin__handle_paste_confirmation(self, event):
    """Resolve or cancel a pending paste-from-clipboard confirmation.

    Args:
        event: The pressed key while the confirmation prompt is shown.

    Returns:
        A swallow decision; Enter stores the clipboard text as a new
        note, Esc restores the list unchanged. Every other key is
        swallowed until the prompt resolves.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        pending = self._pending_paste
        self._pending_paste = None
        note_id: str | None = None
        if pending is not None:
            # Pre-generate the stable id so the browse cursor can land on
            # the pasted note once the list reloads: pasted text is almost
            # always a rough capture the user wants to edit/tag right away,
            # and add() only reports success, not the entry it wrote.
            note_id = str(_facade().uuid.uuid4())
            self.log_entry("notes_mode.py__confirm_paste_note")
            if not self.store.add(pending["text"], note_id=note_id):
                note_id = None
        self._hide_confirm_popup()
        self._refresh_after_mutation(False)
        if note_id is not None and self._focus_note_id(note_id):
            self.log_entry("notes_mode.py__focus_pasted_note", note_id=note_id)
            self.overlay.update(self._render_view())
        return False, None, None
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.log_entry("notes_mode.py__cancel_paste_confirmation")
        self._pending_paste = None
        self._hide_confirm_popup()
        self.overlay.update(self._render_view())
        return False, None, None
    return False, None, None


def _impl_NotesInputMixin__handle_delete_confirmation(self, event):
    """Resolve or cancel a pending permanent-delete confirmation.

    Args:
        event: The pressed key while the confirmation prompt is shown.

    Returns:
        A swallow decision; Enter executes the delete, Esc restores the list.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        self._execute_pending_delete()
        self._pending_delete = None
        self._hide_confirm_popup()
        is_history = self.list_kind not in ("active", "daily")
        self._refresh_after_mutation(is_history)
        return False, None, None
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.log_entry("notes_mode.py__cancel_delete_confirmation")
        self._pending_delete = None
        self._hide_confirm_popup()
        # Cancelling the prompt is explicit user intent, so the single-fire
        # latch/cooldown for Delete is reset: the next deliberate Delete
        # press must be able to re-arm the confirmation immediately instead
        # of being swallowed as hold spam from the press that armed it.
        self._clear_browse_move_hold_state()
        self.overlay.update(self._render_view())
        return False, None, None
    return False, None, None


def _impl_NotesInputMixin__handle_cannot_one_agent_confirmation(self, event):
    """Resolve or cancel a pending cannot-one-agent send confirmation.

    Enter sets the one-shot bypass and resumes the original send path.
    Esc cancels without launching an agent.

    Args:
        event: The pressed key while the confirmation prompt is shown.

    Returns:
        A swallow decision; resume path's decision when Enter confirms.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        pending = self._pending_cannot_one_agent
        self._pending_cannot_one_agent = None
        self._hide_confirm_popup()
        resume = pending.get("resume") if pending is not None else None
        note_id = pending.get("note_id") if pending is not None else None
        self.log_entry(
            "notes_mode.py__confirm_cannot_one_agent_send",
            resume=resume or "",
            note_id=note_id or "",
        )
        # Bypass must be set before the resume call re-enters the gate.
        self._cannot_one_agent_bypass = True
        if resume == "send_marked":
            return self._send_marked_to_agent()
        if resume == "send_saved" and note_id:
            return self._send_saved_note_to_agent(str(note_id))
        return self._promote_todo_to_in_progress_and_agent()
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.log_entry("notes_mode.py__cancel_cannot_one_agent_send")
        self._pending_cannot_one_agent = None
        self._cannot_one_agent_bypass = False
        self._hide_confirm_popup()
        if self.active:
            self.overlay.update(self._render_view())
        return False, None, None
    return False, None, None


def _impl_NotesInputMixin__handle_unpushed_push_confirmation(self, event):
    """Resolve or cancel a pending public unpushed-push confirmation.

    Args:
        event: The pressed key while the confirmation prompt is shown.

    Returns:
        A swallow decision; Enter schedules the push worker, Esc cancels
        without pushing.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        pending = self._pending_unpushed_push
        self._pending_unpushed_push = None
        self._hide_confirm_popup()
        candidates: tuple[_facade().UnpushedPushCandidate, ...] = ()
        if pending is not None:
            raw = pending.get("candidates")
            if isinstance(raw, tuple):
                candidates = raw
            elif isinstance(raw, list):
                candidates = tuple(raw)
        self.log_entry(
            "notes_mode.py__confirm_unpushed_push",
            count=len(candidates),
        )
        if len(candidates) == 1:
            # Push stays off the hotkey thread even after Enter.
            captured = candidates[0]
            self._unpushed_push_thread_runner(
                lambda: self._execute_unpushed_push(captured)
            )
        elif candidates:
            self.log_entry(
                "notes_mode.py:multi_candidate_push_confirmation_rejected",
                count=len(candidates),
            )
        if self.active:
            self.overlay.update(self._render_view())
        return False, None, None
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.log_entry("notes_mode.py__cancel_unpushed_push")
        self._pending_unpushed_push = None
        self._hide_confirm_popup()
        if self.active:
            self.overlay.update(self._render_view())
        return False, None, None
    return False, None, None


def _impl_NotesInputMixin__handle_deadline(self, event: InputEvent, alt_down: bool):
    """Compatibility fallback for the selected note's date/time popup.

    Normal routing reaches :meth:`_handle_date_editor_popup` before this
    legacy mode handler. Keeping the fallback allows older direct callers
    to finish safely without restoring modifier-dependent date controls.
    """
    code = event.code
    if code == _facade().INLINE_EDIT_HELP_KEYCODE and not alt_down:
        return self._toggle_inline_edit_help()
    if alt_down and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        direction = -1 if code == _facade().ecodes.KEY_LEFT else 1
        self._deadline_field = (
            self._deadline_field + direction
        ) % len(self._deadline_fields)
        self.overlay.update(self._render_view())
        return False, None, None
    if alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self._adjust_deadline(1 if code == _facade().ecodes.KEY_UP else -1)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_DELETE:
        entry = self._entry_at_unified_index(self.cursor)
        if entry is not None:
            self._active_store_for_cursor().update_deadline_at(
                self._store_index(self.cursor), None
            )
            self._reload_active_selection(entry.id)
        return self._exit_deadline_editor()
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        # Plain arrows leave time editing and resume list navigation, so a
        # different note can be selected before pressing T again.
        self.mode = "view"
        self._deadline_value = None
        self._deadline_field = 0
        self._inline_edit_help_visible = False
        if code == _facade().ecodes.KEY_UP:
            self._move_up()
        else:
            self._move_down()
        self.expanded = False
        self.overlay.update(self._render_view())
        return False, None, None
    if code in (
        _facade().ecodes.KEY_T,
        _facade().ecodes.KEY_ENTER,
        _facade().ecodes.KEY_KPENTER,
        _facade().ecodes.KEY_ESC,
        _facade().ecodes.KEY_BACKSPACE,
    ):
        return self._exit_deadline_editor()
    # Swallow any other key so the temporary editor stays put.
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesInputMixin__handle_notify_before(self, event: InputEvent, alt_down: bool):
    """Edit an event note's notify-before offset inline.

    F4 toggles a compact notify-before key panel under the note.
    """
    code = event.code
    if code == _facade().INLINE_EDIT_HELP_KEYCODE and not alt_down:
        return self._toggle_inline_edit_help()
    if alt_down and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        direction = -1 if code == _facade().ecodes.KEY_LEFT else 1
        self._notify_before_field = (
            self._notify_before_field + direction
        ) % len(self._notify_before_fields)
        self.overlay.update(self._render_view())
        return False, None, None
    if alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self._adjust_notify_before(1 if code == _facade().ecodes.KEY_UP else -1)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_DELETE:
        entry = self._entry_at_unified_index(self.cursor)
        if entry is not None:
            self._active_store_for_cursor().update_notify_before_at(
                self._store_index(self.cursor), None
            )
            self._reload_active_selection(entry.id)
        return self._exit_notify_before_editor()
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self.mode = "view"
        self._notify_before_value = None
        self._notify_before_field = 0
        self._inline_edit_help_visible = False
        if code == _facade().ecodes.KEY_UP:
            self._move_up()
        else:
            self._move_down()
        self.expanded = False
        self.overlay.update(self._render_view())
        return False, None, None
    if code in (
        _facade().ecodes.KEY_T,
        _facade().ecodes.KEY_ENTER,
        _facade().ecodes.KEY_KPENTER,
        _facade().ecodes.KEY_ESC,
        _facade().ecodes.KEY_BACKSPACE,
    ):
        return self._exit_notify_before_editor()
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesInputMixin__handle_recurrence_window(self, event: InputEvent):
    """Route one key inside the optional recurrence-window popup.

    Args:
        event: The key press to interpret.

    Returns:
        The standard route decision (every key is swallowed).
    """
    draft = self._recurrence_window
    if draft is None:
        return self._close_recurrence_window()
    code = event.code
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.logger.info("notes_mode.py:recurrence_window_skipped")
        return self._close_recurrence_window()
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._save_recurrence_window()
    if code == _facade().ecodes.KEY_TAB:
        draft["editing_end"] = not draft.get("editing_end", False)
        draft["field"] = 0
        draft["error"] = None
    elif code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        direction = -1 if code == _facade().ecodes.KEY_LEFT else 1
        draft["field"] = (int(draft.get("field", 0)) + direction) % len(
            self._recurrence_window_fields
        )
    elif code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self._adjust_recurrence_window(1 if code == _facade().ecodes.KEY_UP else -1)
    elif code == _facade().ecodes.KEY_DELETE:
        draft["end" if draft.get("editing_end") else "start"] = None
        draft["error"] = None
    self._show_recurrence_window_popup()
    return False, None, None


def _impl_NotesInputMixin__handle_event_editor(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False, shift_down: set[int] | None=None):
    """Edit the selected note's event date inline, writing each change immediately.

    Plain arrows pick and adjust a date field; Delete clears the event date;
    1-7 pick weekly repeat days while M/Y repeat monthly on the event's
    day or yearly on its date; Ctrl+E removes the event (and its
    notify-before offset) and exits
    to the browse view, mirroring the view-mode Ctrl+E shortcut; plain ↑/↓
    leave editing to move the selection; V/Enter/Esc finish. F4 toggles a
    compact event-edit key panel under the note (browse F3 stays recurring).
    """
    if shift_down is None:
        shift_down = set()
    code = event.code
    # F4 toggles the non-intrusive inline-edit hotkey panel under the note.
    # Browse-list F3 keeps the recurring tab; F4 is editor-only so the two
    # never steal each other's meaning.
    if code == _facade().INLINE_EDIT_HELP_KEYCODE and not ctrl_down and not alt_down:
        return self._toggle_inline_edit_help()
    # Ctrl+E inside the editor removes the event outright (matching the
    # view-mode Ctrl+E "cancel event" shortcut). Ctrl+Shift+E is reserved
    # for the external editor, so it is forwarded to that path instead.
    # After removal the inline editor closes back to the browse view,
    # mirroring the schedule editor's Ctrl+Y-while-editing exit.
    if ctrl_down and code == _facade().ecodes.KEY_E:
        if shift_down:
            return self._external_edit_selected(
                self.list_kind not in ("active", "daily")
            )
        self._remove_event()
        return self._exit_event_editor()
    # ``e`` (no modifiers) toggles between editing the event's start and its
    # end time. Enabling the end for the first time seeds it at start + 1h so
    # Alt+↑/↓ have something to adjust; toggling back returns to the start.
    if code == _facade().ecodes.KEY_E and not ctrl_down and not alt_down and not shift_down:
        self._toggle_event_end_editing()
        self.overlay.update(self._render_view())
        return False, None, None
    # ``w`` reopens the optional "repeat from/until day" popup on demand, so
    # bounds can be revisited later without deleting and recreating the
    # rule. It is a no-op on a note that does not repeat.
    if code == _facade().ecodes.KEY_W and not ctrl_down and not alt_down and not shift_down:
        entry = self._entry_at_unified_index(self.cursor)
        if entry is not None and entry.is_recurring():
            self._recurrence_window_pending = False
            self._reset_event_editor_state()
            return self._open_recurrence_window_prompt(entry)
        return False, None, None
    if alt_down and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        direction = -1 if code == _facade().ecodes.KEY_LEFT else 1
        self._event_field = (self._event_field + direction) % len(self._event_fields)
        self.overlay.update(self._render_view())
        return False, None, None
    if alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self._adjust_event_date(1 if code == _facade().ecodes.KEY_UP else -1)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_DELETE:
        # While editing the end, Delete clears just the end and drops back to
        # the start; on the start it removes the whole event and exits.
        if self._event_editing_end:
            self._active_store_for_cursor().update_event_end_at(
                self._store_index(self.cursor), None
            )
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None:
                self._reload_active_selection(entry.id)
            self._event_end_value = None
            self._event_editing_end = False
            self._event_field = 0
            self.overlay.update(self._render_view())
            return False, None, None
        entry = self._entry_at_unified_index(self.cursor)
        if entry is not None:
            self._remove_event()
        return self._exit_event_editor()
    # 1-7 toggle the weekly repeat weekdays, 0 clears the rule. The editor
    # stays open so several weekdays can be picked in one visit.
    if not ctrl_down and not alt_down and not shift_down:
        if code in _facade()._EVENT_WEEKDAY_KEYCODES:
            self._toggle_event_weekday(_facade()._EVENT_WEEKDAY_KEYCODES[code])
            self.overlay.update(self._render_view())
            return False, None, None
        if code == _facade().ecodes.KEY_0:
            self._clear_event_recurrence()
            self.overlay.update(self._render_view())
            return False, None, None
        # ``m``/``y`` repeat the event monthly on its day, or yearly on its
        # month and day. Both derive everything from the event's own date,
        # so they toggle in one press like the weekday digits do.
        if code in (_facade().ecodes.KEY_M, _facade().ecodes.KEY_Y):
            self._toggle_event_frequency(
                "monthly" if code == _facade().ecodes.KEY_M else "yearly"
            )
            self.overlay.update(self._render_view())
            return False, None, None
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self.mode = "view"
        self._reset_event_editor_state()
        if code == _facade().ecodes.KEY_UP:
            self._move_up()
        else:
            self._move_down()
        self.expanded = False
        self.overlay.update(self._render_view())
        return False, None, None
    if code in (
        _facade().ecodes.KEY_ENTER,
        _facade().ecodes.KEY_KPENTER,
        _facade().ecodes.KEY_ESC,
        _facade().ecodes.KEY_BACKSPACE,
    ):
        return self._exit_event_editor()
    # Swallow any other key so the temporary editor stays put.
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesInputMixin__handle_schedule_editor(self, event: InputEvent, alt_down: bool, ctrl_down: bool=False):
    """Edit the selected note's relative schedule inline, writing each change.

    Plain arrows pick and adjust a duration field (hour/minute/second);
    Delete or Ctrl+Y clears the schedule;
    plain ↑/↓ leave schedule editing to move the selection so a different
    note can be selected before pressing Y again; Y/Enter/Esc finish.
    F4 toggles a compact schedule-edit key panel under the note.
    """
    code = event.code
    if code == _facade().INLINE_EDIT_HELP_KEYCODE and not alt_down and not ctrl_down:
        return self._toggle_inline_edit_help()
    if alt_down and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        direction = -1 if code == _facade().ecodes.KEY_LEFT else 1
        self._schedule_field = (
            self._schedule_field + direction
        ) % len(self._schedule_fields)
        self.overlay.update(self._render_view())
        return False, None, None
    if alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self._adjust_schedule(1 if code == _facade().ecodes.KEY_UP else -1)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_DELETE:
        entry = self._entry_at_unified_index(self.cursor)
        if entry is not None:
            self._active_store_for_cursor().update_schedule_at(
                self._store_index(self.cursor), None
            )
            self._sync_schedule_collection(entry.id)
            self._reload_active_selection(entry.id)
        return self._exit_schedule_editor()
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        # Plain arrows leave schedule editing and resume list navigation so
        # a different note can be selected before pressing Y again.
        self.mode = "view"
        self._schedule_value = None
        self._schedule_field = 0
        self._inline_edit_help_visible = False
        if code == _facade().ecodes.KEY_UP:
            self._move_up()
        else:
            self._move_down()
        self.expanded = False
        self.overlay.update(self._render_view())
        return False, None, None
    if ctrl_down and code == _facade().ecodes.KEY_Y:
        # Ctrl+Y again inside the editor clears the schedule, matching the
        # toggle behaviour from the plain list and the compose editor.
        entry = self._entry_at_unified_index(self.cursor)
        if entry is not None:
            self._active_store_for_cursor().update_schedule_at(
                self._store_index(self.cursor), None
            )
            self._sync_schedule_collection(entry.id)
            self._reload_active_selection(entry.id)
        return self._exit_schedule_editor()
    if code in (
        _facade().ecodes.KEY_Y,
        _facade().ecodes.KEY_ENTER,
        _facade().ecodes.KEY_KPENTER,
        _facade().ecodes.KEY_ESC,
        _facade().ecodes.KEY_BACKSPACE,
    ):
        return self._exit_schedule_editor()
    # Swallow any other key so the temporary editor stays put.
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesInputMixin__handle_help(self, event: InputEvent, shift_down: set[int] | None=None, ctrl_down: bool=False, caps_lock: bool=False):
    """Navigate or close help without waiting for the renderer.

    Parameters: self - controller; event - key event; shift_down - held Shift keys; ctrl_down - Ctrl state; caps_lock - Caps Lock state.
    Returns: the swallowed input decision.
    """
    code = event.code
    if ctrl_down and code == _facade().HELP_SEARCH_KEYCODE:
        result = self._toggle_help_search()
    elif self._help_search_active:
        result = self._handle_help_search(event, shift_down or set(), caps_lock)
    elif code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE, _facade().ecodes.KEY_Q, _facade().HELP_KEYCODE):
        if code != _facade().HELP_KEYCODE and self._help_search_query:
            self._help_search_query = ""
            self._help_page = 0
            self._queue_help_update()
            result = (False, None, None)
        else:
            result = self._exit_help()
    elif code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
        delta = 1 if code == _facade().ecodes.KEY_RIGHT else -1
        view = getattr(self, "_async_help_view", None)
        if view is not None and not view._running and view.pages:
            self._help_page = view.page
        self._help_page = max(0, self._help_page + delta)
        if view is not None and view.pages:
            self._help_page = min(self._help_page, view.pages - 1)
        self._queue_help_update()
        result = (False, None, None)
    else:
        result = (False, None, None)
    return result


def _impl_NotesInputMixin__handle_help_search(self, event: InputEvent, shift_down: set[int], caps_lock: bool):
    """Edit the help filter and queue the newest matching page.

    Parameters: self - controller; event - key event; shift_down - held Shift keys; caps_lock - Caps Lock state.
    Returns: the swallowed input decision.
    """
    code = event.code
    if code == _facade().HELP_KEYCODE:
        result = self._exit_help()
    elif code == _facade().ecodes.KEY_ESC and not self._help_search_query:
        result = self._toggle_help_search()
    else:
        if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            self._help_search_active = False
        elif code == _facade().ecodes.KEY_ESC:
            self._help_search_query = ""
        elif code == _facade().ecodes.KEY_BACKSPACE:
            self._help_search_query = self._help_search_query[:-1]
        else:
            char = " " if code == _facade().ecodes.KEY_SPACE else self._resolve_char(code, shift_down, caps_lock)
            if char:
                self._help_search_query += char
        self._help_page = 0
        self._queue_help_update()
        result = (False, None, None)
    return result


def _impl_NotesInputMixin__handle_calendar(self, event: InputEvent):
    """Navigate the calendar: arrows move month/year, c/Esc close."""
    code = event.code
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE, _facade().ecodes.KEY_C):
        return self._exit_calendar()
    if code == _facade().ecodes.KEY_LEFT:
        self._shift_calendar_month(-1)
    elif code == _facade().ecodes.KEY_RIGHT:
        self._shift_calendar_month(1)
    elif code == _facade().ecodes.KEY_UP:
        self._calendar_year -= 1
    elif code == _facade().ecodes.KEY_DOWN:
        self._calendar_year += 1
    else:
        return False, None, None
    self.overlay.update(self._render_calendar())
    return False, None, None


def _impl_NotesInputMixin__handle_recurring(self, event: InputEvent):
    """Navigate the recurring tab: ←/→ move a week, F3/Esc close.

    Args:
        event: The key press delivered while the recurring tab is open.

    Returns:
        A route decision; the tab always swallows the key.
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE, _facade().RECURRING_TAB_KEYCODE):
        return self._exit_recurring()
    if code == _facade().ecodes.KEY_LEFT:
        self._recurring_week_offset -= 1
    elif code == _facade().ecodes.KEY_RIGHT:
        self._recurring_week_offset += 1
    elif code == _facade().ecodes.KEY_HOME:
        self._recurring_week_offset = 0
    else:
        return False, None, None
    self.logger.info(
        "notes_mode.py:_handle_recurring.week",
        offset=self._recurring_week_offset,
    )
    self.overlay.update(self._render_recurring())
    return False, None, None


def _impl_NotesInputMixin__handle_chain_pick(self, code: int):
    """Handle a key while a picked-up note hovers for chaining.

    Args:
        code: The pressed key code.

    Returns:
        A route decision; every key is swallowed while hovering.
    """
    if code == _facade().ecodes.KEY_UP:
        self._move_up()
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN:
        self._move_down()
        self.overlay.update(self._render_view())
        return False, None, None
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        picked = self._chain_pick
        # A re-chained task was already waiting on another parent before
        # pickup. Esc explicitly abandons that dependency instead of
        # silently restoring it, returning the task to the Todo list.
        if (
            picked is not None
            and picked.blocked_on is not None
            and self.blocked_store is not None
        ):
            for local_index, entry in enumerate(self.blocked_entries):
                if entry.id != picked.id:
                    continue
                self.blocked_store.move_at_to(
                    self._store_index_for_section("blocked", local_index),
                    "current_notes",
                )
                self._reload_active_lists()
                child_index = self._unified_index_for_note_id(picked.id)
                if child_index is not None:
                    self.cursor = child_index
                self.log_entry(
                    "notes_mode.py__chain_pick_cancel_unblock",
                    note_id=picked.id,
                )
                break
        self.log_entry(
            "notes_mode.py__chain_pick_cancel",
            note_id=picked.id if picked is not None else None,
        )
        self._chain_pick = None
        self.overlay.update(self._render_view())
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._chain_confirm()
    return False, None, None


def _impl_NotesInputMixin__handle_retry_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys while the Ctrl+R retry-context popup is open.

    Enter relaunches the note's stored agent with the original prompt plus
    the typed context (blank input retries unchanged), Esc cancels back to
    the browse list, and every other key edits the single context line via
    the shared :class:`LineEditor` shortcuts.

    Args:
        event: Incoming evdev key event (key-down/repeat).
        shift_down: Shift keycodes currently held (character resolution).
        ctrl_down: Whether Ctrl is held (word-wise editing variants).
        caps_lock: Whether Caps Lock is toggled on (character resolution).

    Returns:
        A swallow decision; the popup re-renders after every edit.
    """
    code = event.code
    if code == _facade().ecodes.KEY_ESC:
        self.log_entry(
            "notes_mode.py__retry_prompt_cancelled",
            note_id=self._retry_note_id,
        )
        self._retry_note_id = None
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._launch_retry()
    if self._retry_editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_retry_prompt())
        return False, None, None
    char = " " if code == _facade().ecodes.KEY_SPACE else self._resolve_char(
        code, shift_down, caps_lock
    )
    if char:
        self._retry_editor.insert(char)
        self.overlay.update(self._render_retry_prompt())
    return False, None, None


