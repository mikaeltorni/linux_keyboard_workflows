"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): handle2.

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


def _impl_NotesInputMixin__handle_view(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool=False, meta_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Handle a key while browsing the list.

    Parameters: self - controller; event - evdev event; shift_down - held Shift keys; ctrl_down - Ctrl state; alt_down - Alt state; meta_down - Super state; left_ctrl_down - left Ctrl state; right_ctrl_down - right Ctrl state.
    Returns: the input routing decision.
    """
    code, is_active, is_history = _handle_view_0(self, event, shift_down, ctrl_down, alt_down, meta_down, left_ctrl_down, right_ctrl_down)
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
        return self._handle_delete_confirmation(event)
    if self._pending_paste is not None:
        return self._handle_paste_confirmation(event)
    if self._pending_prompt_copy is not None:
        return self._handle_prompt_copy_confirmation(event)
    if self._pending_agent_untagged is not None:
        return self._handle_agent_untagged_confirmation(event, alt_down)
    if self._pending_cannot_one_agent is not None:
        return self._handle_cannot_one_agent_confirmation(event)
    if self._pending_original_restore is not None:
        return self._handle_original_restore_confirmation(event)
    if self._pending_unpushed_push is not None:
        return self._handle_unpushed_push_confirmation(event)
    # While a note is picked up for chaining it hovers with the cursor:
    # ↑/↓ (and the wheel, which synthesizes arrow presses) move it, Enter
    # drops it behind the highlighted parent, Esc puts it back untouched.
    # Every other key is swallowed so the half-built chain cannot be
    # mutated mid-flight.
    if self._chain_pick is not None:
        return self._handle_chain_pick(code)
    # Numpad digits mark the matching daily-box task done regardless of which
    # list is shown, as long as the box is up. Handled before the empty-list
    # dismissal so it works even when the shown list itself is empty.
    if code in _facade()._DAILY_NUMPAD_SLOTS and self._daily_box_shown:
        return self._mark_daily_slot(_facade()._DAILY_NUMPAD_SLOTS[code])
    # Ctrl+Shift+P immediately queues current branches of visible primary
    # projects, independent of the selected note. Handle it before the
    # empty-list dismissal so projects with no notes still have the path.
    if (
        not is_history
        and ctrl_down
        and shift_down
        and code == _facade().UNPUSHED_PUSH_KEYCODE
        and not alt_down
    ):
        return self._start_unpushed_push()
    # Ctrl+Alt+P directly queues the verified-private subset.
    if (
        not is_history
        and ctrl_down
        and alt_down
        and code == _facade().UNPUSHED_PUSH_KEYCODE
        and not shift_down
    ):
        return self._start_unpushed_push(private_only=True)
    if (
        not is_history and ctrl_down and shift_down and not alt_down
        and code == _facade().UNPUSHED_OVERVIEW_KEYCODE
    ):
        return self._open_unpushed_overview()
    # Unmodified O merges the primary branch into the highlighted
    # in-progress worktree; Shift+O does every in-progress checkout.
    # Git is scheduled off this thread (see notes_mode_merge).
    if (
        not is_history
        and code == _facade().WORKTREE_MERGE_KEYCODE
        and not ctrl_down
        and not alt_down
    ):
        return self._start_worktree_master_merge(
            all_in_progress=bool(shift_down)
        )
    if (not is_history and code in _facade().CODEX_INSTANCE_QUICK_DIGITS
            and ctrl_down and shift_down and not alt_down and not meta_down):
        return self._quick_assign_codex_instance(_facade().CODEX_INSTANCE_QUICK_DIGITS[code])
    # Bare ¨ is a Nordic-layout-friendly account override for the selected
    # active note. The shared picker validates digits against the currently
    # published Codex rows, and 0 clears the override.
    if (
        not is_history
        and self.notes
        and code == _facade().CODEX_INSTANCE_KEYCODE
        and not shift_down
        and not ctrl_down
        and not alt_down
        and not meta_down
    ):
        return self.open_codex_instance_override_menu()
    # An empty list keeps the overlay open only for keys that switch views or
    # (in the active list) start composing; every other key closes it, which
    # is the historical "any key dismisses the empty list" behavior.
    if not self.notes and code not in self._empty_keep_keys():
        self.log_entry("notes_mode.py__handle_empty_view", keycode=code)
        self.reset()
        return False, None, None
    # Image paste intentionally uses Ctrl+Shift+V so the existing Ctrl+V
    # text-note paste and the note editor remain intact. Plain V is
    # reserved for vibe mode (projects submenu) and no longer opens the
    # event editor here.
    if ctrl_down and shift_down and code == _facade().ecodes.KEY_V:
        return self._open_images_for_selected(is_history, paste_clipboard=True)
    # Main browse list: I / Ctrl+I export the selected note's project
    # (LLM compress / full raw history). Shift+I keeps the card image
    # manager. Untagged notes without a single project filter still use
    # plain I for images so the old path is not fully removed.
    if code == _facade().ecodes.KEY_I and not alt_down:
        if shift_down and not ctrl_down:
            return self._open_images_for_selected(is_history)
        export_project = self._resolve_export_project()
        if export_project is not None:
            self.logger.info(
                "notes_mode.py:view_export_project",
                project_id=export_project.id,
                project_name=export_project.name,
                compress=not ctrl_down,
                full_history=bool(ctrl_down),
            )
            return self._export_project_notes(
                export_project,
                compress=not ctrl_down,
                full_history=bool(ctrl_down),
            )
        if not ctrl_down:
            return self._open_images_for_selected(is_history)
    # Plain T opens the inline time editor (deadline or notify-before
    # offset); Ctrl+T removes the configured time again straight from the
    # list, mirroring the compose editor. Plain N is an additional shortcut
    # for entering a deadline on a note that has neither a deadline nor an
    # event date; timed notes retain N's notification-bell toggle.
    if not is_history and code == _facade().ecodes.KEY_T and not ctrl_down and not alt_down:
        return self._enter_time_editor()
    if not is_history and ctrl_down and code == _facade().ecodes.KEY_T:
        return self._remove_time()
    # Ctrl+V adds a new note from the current clipboard text after a
    # confirmation. It must run before the plain-KEY_V event-editor handler
    # so the modifier is honoured.
    if is_active and ctrl_down and code == _facade().ecodes.KEY_V:
        return self._paste_from_clipboard()
    if not is_history and code == _facade().ecodes.KEY_E and not ctrl_down and not alt_down:
        # Plain E opens the inline event editor. V is reserved for vibe
        # mode (projects submenu) and must not open the event editor, so
        # it is no longer a compatibility alias here.
        return self._enter_event_editor()
    # Plain Y toggles the inline schedule editor on the selected note. With
    # no schedule it starts one at 01:00:00 (matching the compose editor);
    # with a schedule it clears it. The editor itself handles Alt+arrow
    # field/value edits and Delete clears, mirroring the T/V inline editors.
    # Ctrl+Y removes a configured schedule straight from the list.
    if not is_history and code == _facade().ecodes.KEY_Y and not ctrl_down and not alt_down:
        return self._enter_schedule_editor()
    if not is_history and ctrl_down and code == _facade().ecodes.KEY_Y:
        # Ctrl+Y toggles: an unscheduled note gains a 01:00:00 timer (and
        # hops into the Scheduled tab via the editor); a scheduled note is
        # cleared straight from the list, mirroring the compose editor.
        toggle_target = self._entry_at_unified_index(
            min(self.cursor, max(len(self.notes) - 1, 0))
        )
        if (
            toggle_target is not None
            and toggle_target.schedule_duration_value() is None
        ):
            return self._enter_schedule_editor()
        return self._remove_schedule()
    # Ctrl+R re-tries an in-progress note's agent run: a small popup lets
    # the user type extra context, then Enter relaunches the note's stored
    # agent config with the original prompt plus that context. The model
    # can be retuned first via Alt+K/L (and effort via Alt+,/.), which now
    # work on in-progress rows precisely so the retry picks the change up.
    # Only meaningful on in-progress rows; elsewhere the chord is a silent
    # no-op swallow so it never leaks into the OS.
    if (
        is_active
        and not shift_down
        and ctrl_down
        and not alt_down
        and code == _facade().BACKLOG_REVIEW_KEYCODE
    ):
        return self._open_backlog_review()
    if (
        is_active
        and not shift_down
        and not ctrl_down
        and not alt_down
        and code == _facade().GOAL_REFINEMENT_KEYCODE
    ):
        return self._start_goal_refinement()
    if (
        is_active
        and not shift_down
        and not ctrl_down
        and not alt_down
        and code == _facade().TASK_SPLIT_KEYCODE
    ):
        return self._start_task_split()
    # F9 shows the highlighted note's pre-refinement text in a centred popup
    # and restores it on Enter. Unlike F8 it is allowed in every list
    # (including used/done history), because a rewrite can be undone long
    # after the note left the todo block.
    if (
        not shift_down
        and not ctrl_down
        and not alt_down
        and code == _facade().ORIGINAL_RESTORE_KEYCODE
    ):
        return self._arm_original_restore()
    # Ctrl+Shift+R reopens every in-progress session through the same
    # project-workspace placement path as Enter. It must run before the
    # plain Ctrl+R retry prompt so the Shift chord is honoured.
    if (
        is_active
        and ctrl_down
        and shift_down
        and not alt_down
        and code == _facade().ecodes.KEY_R
    ):
        return self._open_all_in_progress_sessions()
    if (
        not is_history
        and ctrl_down
        and not shift_down
        and not alt_down
        and code == _facade().ecodes.KEY_R
    ):
        return self._enter_retry_prompt()
    # Plain R arms the selected note to fire the minute after its coding
    # agent's rate-limit next resets (data read from the agentic-cli-status
    # taskbar snapshot); pressing R again disarms it. Only offered when the
    # reset-schedule provider is wired — otherwise R is inert and hidden.
    if (
        not is_history
        and code == _facade().ecodes.KEY_R
        and not shift_down
        and not ctrl_down
        and not alt_down
        and self.reset_scheduling_available
    ):
        return self._toggle_reset_schedule()
    # Ctrl+C copies the selected note's full text to the clipboard and
    # shows a clear confirmation toast, leaving the note in the list.
    # This must run before the plain-KEY_C calendar handler so the
    # modifier is honoured.
    # Ctrl+Alt+C copies the note *and* queues it in the todo list with the
    # robot+stop cannot-one-agent mark: the task is about to be pasted into
    # another harness (Cursor and friends), so it must be tracked here but
    # never launched here. Must run before the plain Ctrl+C copy below.
    if ctrl_down and alt_down and code == _facade().ecodes.KEY_C:
        return self._copy_selected_to_todo(is_history)
    if ctrl_down and not alt_down and code == _facade().ecodes.KEY_C:
        return self._copy_selected(is_history)
    if shift_down and not ctrl_down and not alt_down and code == _facade().PROMPT_COPY_KEYCODE:
        return self._copy_selected_prompt(is_history)
    # Ctrl+D duplicates the selected note as a fresh clone kept in the list
    # (active and daily views). It must run before the plain-D daily-view
    # toggle below so the modifier is honoured; in the used/done history
    # views duplication is unsupported and Ctrl+D is a silent no-op swallow.
    if ctrl_down and code == _facade().ecodes.KEY_D:
        return self._duplicate_selected()
    if code == _facade().ecodes.KEY_C:
        return self._enter_calendar()
    # F3 opens the recurring tab from any browse list: the weekly repeat
    # rules plus the instances they produce in the shown week.
    if code == _facade().RECURRING_TAB_KEYCODE:
        return self._enter_recurring()
    # Q / W cycle the pinned top event timeline's rolling past/next window
    # (24h steps). Adjacent plain letters, no modifiers — Nordic layouts can
    # press them unshifted. Shift+W / Ctrl+W / Ctrl+Shift+W keep their
    # worktree and workspace-filter chords. Only on the active browse list.
    if (
        is_active
        and not ctrl_down
        and not alt_down
        and not shift_down
        and code
        in (_facade().TIMELINE_CYCLE_PAST_KEYCODE, _facade().TIMELINE_CYCLE_NEXT_KEYCODE)
    ):
        side = (
            "past"
            if code == _facade().TIMELINE_CYCLE_PAST_KEYCODE
            else "next"
        )
        return self._cycle_timeline_window(side)
    # u opens the per-note agent configuration editor (harness/model/effort)
    # for the selected todo or in-progress note. It reuses the same selector
    # as the send flow but saves the picks back onto the note instead of
    # launching, so a later Enter can send it straight to that agent.
    if not is_history and ctrl_down and code == _facade().ecodes.KEY_U:
        return self._enter_agent_presets()
    # Ctrl+Shift+M configures which models remain visible to the shared
    # agent selector and Alt+K/L cycle. The Shift modifier is required so
    # plain Ctrl+M stays free to set medium priority in the main list,
    # mirroring the Ctrl+H/M/L priority chord used in the inline editor
    # (and matching Ctrl+H / Ctrl+L, which already set priority here).
    if not is_history and ctrl_down and shift_down and code == _facade().ecodes.KEY_M:
        return self._enter_model_catalog()
    if not is_history and code == _facade().ecodes.KEY_U:
        return self._enter_agent_config_menu()
    if (
        not is_history
        and code == _facade().ecodes.KEY_N
        and not ctrl_down
        and not alt_down
    ):
        selected = self._entry_at_unified_index(
            min(self.cursor, max(len(self.notes) - 1, 0))
        )
        if (
            selected is not None
            and selected.deadline_datetime() is None
            and selected.event_date_datetime() is None
        ):
            return self._enter_time_editor()
    if not is_history and code == _facade().ecodes.KEY_N:
        return self._toggle_selected_notification(sweep_code=code)
    # Plain K toggles autonomous night mode on the selected active note:
    # when on, the launched/handed-off agent finishes the work without
    # asking the user any architecture or approach questions. The flag is
    # additive metadata, so the shared notes document is never re-versioned
    # and other worktrees preserve it untouched (see AGENTS.md).
    if not is_history and code == _facade().ecodes.KEY_K and not ctrl_down and not alt_down:
        return self._toggle_selected_night_mode(sweep_code=code)
    # Ctrl+X toggles the durable "cannot be done with one agent" mark. When
    # set, send-to-agent paths first open a danger-red confirmation. X is
    # unshifted on Nordic ISO and is intentionally not Ctrl+O (easy to
    # confuse with Ctrl+0 = project slot 10 / IRL on this install).
    if (
        not is_history
        and ctrl_down
        and not alt_down
        and not shift_down
        and code == _facade().CANNOT_ONE_AGENT_KEYCODE
    ):
        return self._toggle_selected_cannot_one_agent(sweep_code=code)
    # Plain J toggles pin on the selected active note (todo / in-progress /
    # blocked / scheduled share the active sort key). Pinned notes lead
    # every unpinned note in the same collection; done and archive views
    # never enter this branch (is_history). Additive metadata only.
    if not is_history and code == _facade().ecodes.KEY_J and not ctrl_down and not alt_down:
        return self._toggle_selected_pin(sweep_code=code)
    # Alt+K / Alt+L fast-cycle the selected note's agent model across every
    # provider (see _MODEL_CYCLE). The keys are only meaningful under Alt,
    # so the Alt requirement is explicit: plain K toggles night mode and
    # plain L sets low priority, and neither must be swallowed here.
    if (
        not is_history
        and alt_down
        and code in (_facade().MODEL_CYCLE_BACK_KEYCODE, _facade().MODEL_CYCLE_FWD_KEYCODE)
    ):
        direction = (
            "back" if code == _facade().MODEL_CYCLE_BACK_KEYCODE else "forward"
        )
        return self._cycle_selected_model(direction)
    # Alt+Backspace instantly clears the selected note's agent model and
    # provider — the same cleared slot Alt+K wraps around to — so a long
    # model catalog does not have to be stepped through to reach "no
    # model". Plain Backspace closes the browse overlay, so the Alt
    # requirement is explicit and the close branch below never sees it.
    if (
        not is_history
        and alt_down
        and code == _facade().MODEL_CLEAR_KEYCODE
    ):
        return self._clear_selected_model()
    # Alt+I / Alt+O skip the rest of the current provider's models and land
    # on the adjacent provider. Plain I remains the card-image action and
    # plain O remains unbound, so the Alt requirement is explicit.
    if (
        not is_history
        and alt_down
        and code in (_facade().MODEL_PROVIDER_BACK_KEYCODE, _facade().MODEL_PROVIDER_FWD_KEYCODE)
    ):
        direction = (
            "back"
            if code == _facade().MODEL_PROVIDER_BACK_KEYCODE
            else "forward"
        )
        return self._skip_selected_provider(direction)
    if not is_history and code in _facade().PRIORITY_KEYS:
        return self._set_selected_priority(_facade().PRIORITY_KEYS[code], sweep_code=code)
    # Alt+, / Alt+. fast-nudge the selected note's reasoning effort up/down
    # the canonical ladder. The keys are only meaningful under Alt, so the
    # Alt requirement is explicit (comma/dot unmodified are not bound here
    # and would otherwise be swallowed by the trailing no-op return).
    if (
        not is_history
        and alt_down
        and code in (_facade().REASONING_EFFORT_DOWN_KEYCODE, _facade().REASONING_EFFORT_UP_KEYCODE)
    ):
        direction = (
            "down" if code == _facade().REASONING_EFFORT_DOWN_KEYCODE else "up"
        )
        return self._nudge_selected_reasoning_effort(direction)
    if not is_history and code == _facade().ecodes.KEY_P:
        return self._enter_project_menu("view")
    # Alt+digit quick-tags before the plain-digit project branch: both
    # share the number row, and a held Alt must not be swallowed into
    # a project slot assignment.
    if not is_history and code in _facade()._ALT_DIGIT_SLOTS and alt_down:
        return self._assign_tag_by_slot(_facade()._ALT_DIGIT_SLOTS[code], code)
    # Agent-preset/model slot: Super+digit only. Shift+digit is deliberately
    # left free (it does not select a model) so it can stay consistent with
    # the inline note editor, where Shift+digit must type "!" "@" … and can
    # never double as a model slot. A held Shift also falls through past the
    # plain-digit project branch below so it does nothing in the browse list.
    if (
        not is_history
        and code in _facade()._PROJECT_DIGIT_SLOTS
        and meta_down
        and not ctrl_down
        and not alt_down
    ):
        return self._apply_agent_preset_by_slot(_facade()._PROJECT_DIGIT_SLOTS[code])
    if (
        not is_history
        and code in _facade()._PROJECT_DIGIT_SLOTS
        and not shift_down
    ):
        # Plain digit and Left Ctrl+digit → projects 1–10; Right Ctrl alone
        # → projects 11–20. Both Ctrl held uses the Left bank.
        left_ctrl = (
            ctrl_down and not right_ctrl_down
            if left_ctrl_down is None
            else left_ctrl_down
        )
        slot = _facade().project_quick_assign_slot(
            _facade()._PROJECT_DIGIT_SLOTS[code],
            left_ctrl_down=left_ctrl,
            right_ctrl_down=right_ctrl_down,
        )
        self.logger.info(
            "notes_mode.py:view_project_slot_bank",
            digit_slot=_facade()._PROJECT_DIGIT_SLOTS[code],
            absolute_slot=slot,
            left_ctrl=left_ctrl,
            right_ctrl=right_ctrl_down,
        )
        return self._assign_project_by_slot(slot, code)
    if not is_history and code == _facade().ecodes.KEY_G:
        if ctrl_down:
            return self._enter_group_menu()
        if shift_down:
            return self._enter_tag_menu("view")
    # Alt+S arms/disarms the idle-agent auto-shutdown from the active list.
    # Plain S remains the filter action (the branch below requires no Alt),
    # so the Alt requirement here is explicit and non-overlapping.
    if (
        is_active
        and code == _facade().ecodes.KEY_S
        and alt_down
        and not ctrl_down
        and not shift_down
        and self._auto_shutdown is not None
    ):
        return self._toggle_auto_shutdown()
    if not is_history and code == _facade().ecodes.KEY_S and not alt_down:
        return self._enter_filter()
    if not is_history and code == _facade().ecodes.KEY_SPACE:
        return self._toggle_mark()
    if ctrl_down and code == _facade().ecodes.KEY_E:
        if shift_down:
            return self._external_edit_selected(is_history)
        if not is_history:
            target = self._entry_at_unified_index(
                min(self.cursor, max(len(self.notes) - 1, 0))
            )
            if target is not None and target.event_date_datetime() is not None:
                return self._remove_event()
        self.logger.info(
            "notes_mode.py:ctrl_e_noop",
            is_history=is_history,
        )
        return False, None, None
    if code == _facade().ecodes.KEY_UP:
        if is_active and shift_down and not ctrl_down and not alt_down:
            return self._shift_select_move(-1)
        if ctrl_down:
            # Ctrl+Shift+Up jumps to the top of the current section
            # (then across into the previous one); plain Ctrl+Up keeps
            # the fixed-size row jump.
            if shift_down and is_active:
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
        self._apply_sweep(is_history)
        self._apply_tag_sweep(is_history)
        self.overlay.update(self._render_view(reuse_footer=event.value == 2))
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN:
        if is_active and shift_down and not ctrl_down and not alt_down:
            return self._shift_select_move(1)
        if ctrl_down:
            # Ctrl+Shift+Down jumps to the bottom of the current section
            # (then across into the next one); plain Ctrl+Down keeps the
            # fixed-size row jump.
            if shift_down and is_active:
                self._jump_to_section_edge(1)
            else:
                self._jump(1)
        else:
            self._move_down()
        self._shift_select_anchor = None
        self._shift_range_ids = set()
        self.expanded = False
        self.multiline_expanded = False
        self._apply_sweep(is_history)
        self._apply_tag_sweep(is_history)
        self.overlay.update(self._render_view(reuse_footer=event.value == 2))
        return False, None, None
    if code == _facade().NOTE_EDIT_KEYCODE:
        return self._edit_selected(is_history)
    if code == _facade().ecodes.KEY_W:
        # Shift+W: assign a work-in-progress worktree to the note so a
        # fresh agent launch continues the attempt. Plain W on the active
        # list cycles the timeline (handled above); elsewhere it is a
        # swallow so it does not fall through as an unbound key. Multiline
        # expand is X only (plain W used to duplicate that).
        if shift_down and not ctrl_down and not alt_down and not is_history:
            return self._enter_note_worktree()
        return False, None, None
    # Plain X expands/collapses the selected note. Ctrl+X is the
    # cannot-one-agent mark (handled above); never steal that chord here.
    if code == _facade().ecodes.KEY_X and not ctrl_down and not alt_down:
        if self._selected_note_extra_lines() > 0:
            self.multiline_expanded = not self.multiline_expanded
        else:
            self.expanded = not self.expanded
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_HOME:
        return self._toggle_history(is_history)
    if code == _facade().LAST_EDITED_KEYCODE:
        return self._toggle_last_edited()
    # F11 orders the list by energy band. Like F5 it only means something
    # on the active list: history and done notes are finished, so there is
    # no "which band suits this now" question left to answer.
    if is_active and code == _facade().CHRONOTYPE_SORT_KEYCODE:
        return self._toggle_chronotype_sort()
    # The Bench is an active-list-only affordance: F6 sidelines the selected
    # task, F7 reveals or re-hides the ones already benched. Both are inert
    # in the history and done views, where there is nothing to sideline.
    # F5 tags the selected active task with the part of the day it suits.
    # Like the bench keys it is active-list-only: history and done notes are
    # finished, so their energy band no longer decides anything.
    if is_active and code == _facade().CHRONOTYPE_KEYCODE:
        return self._cycle_selected_chronotype()
    if is_active and code == _facade().BENCH_TOGGLE_KEYCODE:
        return self._toggle_selected_bench()
    if is_active and code == _facade().BENCH_REVEAL_KEYCODE:
        return self._toggle_bench_reveal()
    if code == _facade().ecodes.KEY_PAGEDOWN:
        if self.list_kind == "history":
            return self._toggle_used_archive(True)
        if self.list_kind in ("active", "done"):
            return self._toggle_used_archive(False)
    if code == _facade().ecodes.KEY_D:
        return self._toggle_daily_view(is_active)
    if code == _facade().ecodes.KEY_DELETE:
        return self._delete_selected(is_history, shift_down)
    # Shift+R on a Done note arms *continue-resume*: when that note's agent
    # CLI next resets its rate limit the scheduler types `continue` into the
    # tmux window the note already owns instead of launching a fresh agent.
    # Plain R keeps its long-standing "recover" meaning in every history view.
    if self.list_kind == "done" and shift_down and code == _facade().ecodes.KEY_R:
        return self._toggle_continue_schedule()
    if is_history and code == _facade().ecodes.KEY_R:
        return self._recover_selected()
    if shift_down and code == _facade().ecodes.KEY_Z:
        # Shift+Z runs skills as the task itself — no note required: pick
        # skills, pick the projects to run them against, add optional
        # context, and every project gets its own agent. Available from
        # every list (including history) because it never touches a note.
        return self._enter_dispatch_prompt()
    if not is_history and code == _facade().ecodes.KEY_Z:
        # z opens the dispatchable-skill picker for the selected note: the
        # skills chosen there lead the prompt of every agent launch the
        # note starts (see _agent_launch_argv). The mnemonic key (l for
        # "skills") is unavailable because PRIORITY_KEYS owns h/m/l above
        # with no modifier guard, so z is the free key closest at hand.
        return self._enter_dispatch_skills()
    if not is_history and code == _facade().ecodes.KEY_B:
        # Blocked is a third active-list tab: b toggles the selected note
        # into/out of the Blocked tab, mirroring how Right promotes a todo
        # into in progress. From the Blocked tab b moves the note back to
        # todo; from todo/in-progress it moves the note to blocked.
        return self._toggle_blocked()
    # a picks the selected note up for chaining ("after"): it hovers with
    # the cursor until Enter chains it behind the highlighted note or Esc
    # cancels. Only the main active list supports chaining — the daily and
    # drill-in views don't show the blocked tab the child lands in.
    if is_active and code == _facade().ecodes.KEY_A and not alt_down and not ctrl_down:
        return self._chain_pick_up()
    if code == _facade().ecodes.KEY_RIGHT:
        if is_history:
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
    if not is_history and code == _facade().TODO_DONE_KEYCODE:
        # The todo and blocked tabs share the same "mark done" hotkey.
        if self._cursor_section() in ("todo", "blocked"):
            return self._mark_done()
        return False, None, None
    if (not is_history and shift_down and not ctrl_down and not alt_down
            and (code == _facade().TRANSFER_CONTINUE_KEYCODE
                 or (_facade().TRANSFER_CONTINUE_KEYCODE == _facade().ecodes.KEY_ENTER
                     and code == _facade().ecodes.KEY_KPENTER))):
        if is_active:
            return self._enter_transfer_mode()
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        if is_history:
            return self._select_history()
        if ctrl_down and alt_down:
            # Ctrl+Alt+Enter is reserved for handing one in-progress chat
            # to another model. Requiring the exact chord keeps the
            # established Alt+Enter todo/blocked send behavior unchanged.
            if is_active and self._cursor_section() == "in_progress":
                index = min(self.cursor, max(len(self.notes) - 1, 0))
                return self._handoff_chat_to_agent(index)
            return False, None, None
        if shift_down and not ctrl_down and not alt_down:
            # A former transfer chord must not send a task accidentally.
            return False, None, None
        if alt_down:
            # Alt+Enter retains its established promotion and agent-send
            # behavior for todo and blocked rows. In-progress and other
            # browse rows stay a swallowed no-op.
            if is_active:
                if self._marked_ids:
                    return self._send_marked_to_agent()
                index = min(self.cursor, max(len(self.notes) - 1, 0))
                section = self._cursor_section()
                if section in ("todo", "blocked"):
                    return self._promote_todo_to_in_progress_and_agent()
            return False, None, None
        if ctrl_down:
            return self._select(keep=True)
        if is_active:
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
    if code == _facade().ecodes.KEY_LEFT:
        # In a drill-in (history/done/daily) Left backs out to the active
        # list; in the active list it switches to composing (or a held draft).
        # Shift+Left demotes in-progress or blocked rows back to todo.
        if not is_active:
            return self.enter_view(from_top=True, paginated=self._return_paginated)
        if shift_down and self._marked_ids and self._cursor_section() in (
            "in_progress",
            "blocked",
        ):
            return self._demote_marked_to_todo()
        if shift_down and self._cursor_section() == "in_progress":
            return self._demote_in_progress_to_todo()
        if shift_down and self._cursor_section() == "blocked":
            return self._unblock_to_todo_route()
        return self.enter_compose(preserve=self._draft_pending)
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        # A drill-in view (history/done/daily) is entered from the active
        # list, so Esc steps back to it rather than closing outright.
        if not is_active:
            return self.enter_view(from_top=True, paginated=self._return_paginated)
        # First Esc with a multi-selection only clears it; a second Esc
        # then closes the list as usual.
        if self._marked_ids:
            self._clear_multi_select()
            self.overlay.update(self._render_view())
            return False, None, None
        return self._esc_close_active_browse()
    return False, None, None


def _handle_view_0(self, event, shift_down, ctrl_down, alt_down, meta_down, left_ctrl_down, right_ctrl_down):
    """Chunk 0 of _impl_NotesInputMixin__handle_view (extracted per SRP).

    Parameters: self, event, shift_down, ctrl_down, alt_down, meta_down, left_ctrl_down, right_ctrl_down.
    Returns: code, is_active, is_history.
    """
    code = event.code
    # The used-notes history and the done-tasks list share the drill-in
    # behavior, so both count as "history" for the view-level key handling.
    # The daily-task list edits notes in the active stash, so it behaves like
    # the active list (is_history False) but is not the main list (is_active
    # False), which only changes back-out navigation.
    is_active = self.list_kind == "active"
    is_history = self.list_kind not in ("active", "daily")
    return code, is_active, is_history



def _impl_NotesInputMixin__handle_search(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
    """Route keys while the temporary Ctrl+F search box is open.

    Plain characters and Space append to the query; readline-style
    Left/Right/Home/End/Backspace/Delete move and edit the caret. Esc or
    Enter leaves the box: with an empty query it is dismissed entirely, with a
    non-empty query the search stays applied and the filtered list is shown
    behind it. A second Ctrl+F toggles the box too.
    """
    code = event.code
    # A second Ctrl+F closes the box without disturbing an applied query.
    if ctrl_down and code == _facade().ecodes.KEY_F:
        return self._toggle_search()
    # Esc leaves the box. An empty query dismisses the search entirely; a
    # non-empty one is kept applied and the filtered list is shown behind it.
    # Backspace is handled below as a character deletion (not a close).
    if code == _facade().ecodes.KEY_ESC:
        if not self._search_query:
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    # Enter applies the current query (if any) and returns to the list.
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None
    # Readline-style caret motion; the list never moves while typing.
    if code == _facade().ecodes.KEY_LEFT:
        self._search_caret = max(0, self._search_caret - 1)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_RIGHT:
        self._search_caret = min(len(self._search_query), self._search_caret + 1)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_HOME:
        self._search_caret = 0
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_END:
        self._search_caret = len(self._search_query)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_BACKSPACE:
        if self._search_caret > 0:
            self._search_query = (
                self._search_query[: self._search_caret - 1]
                + self._search_query[self._search_caret :]
            )
            self._search_caret -= 1
        self._reload_active_lists()
        self.cursor = 0
        self.revealed = len(self.notes)
        self.overlay.update(self._render_view())
        return False, None, None
    if code == _facade().ecodes.KEY_DELETE:
        if self._search_caret < len(self._search_query):
            self._search_query = (
                self._search_query[: self._search_caret]
                + self._search_query[self._search_caret + 1 :]
            )
        self._reload_active_lists()
        self.cursor = 0
        self.revealed = len(self.notes)
        self.overlay.update(self._render_view())
        return False, None, None
    # Space and any resolved character append at the caret, then refilter.
    char = " " if code == _facade().ecodes.KEY_SPACE else self._resolve_char(
        code, shift_down, caps_lock
    )
    if char:
        self._search_query = (
            self._search_query[: self._search_caret]
            + char
            + self._search_query[self._search_caret :]
        )
        self._search_caret += len(char)
        self._reload_active_lists()
        self.cursor = 0
        self.revealed = len(self.notes)
        self.overlay.update(self._render_view())
    return False, None, None


