"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): drain.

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


def _impl_NotesInputMixin_handle_wheel(self, direction: WheelDirection, shift_down: set[int], ctrl_down: bool=False, alt_down: bool=False, left_alt_down: bool | None=None, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False, caps_lock: bool=False, forwarded_down: set[int] | None=None, forward: Callable[[InputEvent], RouteDecision] | None=None):
    """Process one wheel step while notes mode is active.

    Wheel steps reuse the same selection paths as ↑/↓ by synthesizing the
    matching arrow press, so every browse sub-view inherits wheel navigation
    without duplicating cursor math.

    Args:
        direction: Parsed scroll direction from a ``REL_WHEEL`` event.
        shift_down: Shift keycodes currently held.
        ctrl_down: Whether Ctrl is held.
        alt_down: Whether Alt is held for inline editors and pickers.
        left_alt_down: Whether Left Alt is held for workspace assignment;
            ``None`` keeps direct-call compatibility with ``alt_down``.
        left_ctrl_down: Whether Left Ctrl is held for the workspace
            assignment chord; omitted callers infer it from Ctrl/Right Ctrl.
        right_ctrl_down: Whether Right Ctrl is held.
        caps_lock: Whether Caps Lock is toggled on.
        forwarded_down: Keycodes pressed into the OS before notes mode.
        forward: Router callback that forwards and updates held-key state.

    Returns:
        A route decision from the delegated arrow-key handler.
    """
    self.log_verbose(
        "notes_mode.py_handle_wheel",
        direction=direction,
        mode=self.mode,
    )
    code = _facade().ecodes.KEY_UP if direction == "up" else _facade().ecodes.KEY_DOWN
    event = _facade().InputEvent(
        sec=0,
        usec=0,
        type=_facade().ecodes.EV_KEY,
        code=code,
        value=1,
    )
    return self.handle(
        event,
        shift_down=shift_down,
        ctrl_down=ctrl_down,
        alt_down=alt_down,
        left_alt_down=left_alt_down,
        left_ctrl_down=left_ctrl_down,
        right_ctrl_down=right_ctrl_down,
        caps_lock=caps_lock,
        forwarded_down=forwarded_down,
        forward=forward,
    )


def _impl_NotesInputMixin__drain_optional_integration_results(self):
    """Drain only the optional integration that owns the active screen.

    Optional integrations may add background-result drains through mixins.
    Keeping those drains behind their screen mode prevents a dormant or
    partially configured integration from affecting ordinary notes input.
    """
    if self.mode == "trello":
        drain_trello = getattr(self, "_drain_trello", None)
        if drain_trello is not None:
            drain_trello()


def _impl_NotesInputMixin_handle(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, alt_down: bool=False, meta_down: bool=False, left_alt_down: bool | None=None, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False, caps_lock: bool=False, forwarded_down: set[int] | None=None, forward: Callable[[InputEvent], RouteDecision] | None=None):
    """Process one key event while notes mode is active.

    Parameters: self - controller; event - evdev event; shift_down - held Shift keys; ctrl_down - Ctrl state; alt_down - Alt state; meta_down - Super state; left_alt_down - left Alt state; left_ctrl_down - left Ctrl state; right_ctrl_down - right Ctrl state; caps_lock - Caps Lock state; forwarded_down - keys already forwarded; forward - forwarding callback.
    Returns: the decision to paste, forward a release, or swallow input.
    """
    if not self.active:
        return False, None, None
    _handle_0(self, event, shift_down, ctrl_down, alt_down, meta_down, left_alt_down, left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward)
    # Releases never edit state, but the release of a key forwarded to the OS
    # before notes mode opened must still be forwarded so it is not stuck.
    if event.value == 0:
        if event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            self._goal_accept_enter_held = False
        if (
            event.code in self._browse_move_fired
            or event.code in self._browse_move_press_depth
            or event.code in self._browse_move_cool_until
        ):
            self._note_browse_move_release(event.code)
        # Releasing the held sweep key ends the hold-to-sweep run.
        if event.code == self._sweep_code:
            self._clear_sweep()
        if (
            forwarded_down is not None
            and event.code in forwarded_down
            and forward is not None
        ):
            return forward(event)
        return False, None, None
    if (
        self._goal_accept_enter_held
        and event.code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
    ):
        if event.value == 1:
            self.logger.info(
                "notes_mode.py:goal_refinement_enter_cascade_suppressed"
            )
        return False, None, None
    # Collection-moving browse keys are destructive: promote, mark done,
    # block, demote, archive. Normal autorepeat is rejected below, but a
    # duplicate value-1 (same device, second grabbed interface, or a
    # synthetic press/release "repeat") would otherwise act on the next row.
    # Unmatched press depth + value-2 re-arm keep one physical hold single-
    # fire across multi-device desync; cooldown covers synthetic cycles.
    # Plain Up/Down stay out of this policy so navigation holds still work.
    if event.value == 1 and self._is_browse_collection_move_key(
        event.code,
        shift_down=shift_down,
        ctrl_down=ctrl_down,
        alt_down=alt_down,
    ):
        if self._note_browse_move_press(event.code):
            if event.code not in self._browse_move_suppression_logged:
                self.logger.info(
                    "notes_mode.py:browse_move_hold_suppressed",
                    code=event.code,
                    list_kind=self.list_kind,
                )
                self._browse_move_suppression_logged.add(event.code)
            return False, None, None
    # Autorepeat policy: navigation-only keys repeat; data-changing shortcuts
    # are single-fire. The armed hold-to-sweep key is blocked here so its
    # autorepeat cannot re-toggle the note it already edited; plain ↑/↓
    # autorepeat with an armed sweep still applies the sweep downstream.
    if event.value == 2 and event.code == self._sweep_code:
        return False, None, None
    _handle_1(self, event, shift_down, ctrl_down, alt_down, meta_down, left_alt_down, left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward)
    if event.value == 2 and not self._autorepeat_allowed(
        event.code,
        shift_down=shift_down,
        ctrl_down=ctrl_down,
        alt_down=alt_down,
        meta_down=meta_down,
        caps_lock=caps_lock,
    ):
        return False, None, None
    # The centered date/time popup is modal: plain arrows and function keys
    # belong to it, even when the underlying screen is compose or browse.
    # Keeping this gate before the global opener rules prevents Ctrl+Left,
    # F1, or a menu shortcut from leaking through while a date is being set.
    if self._date_editor_popup is not None:
        return self._handle_date_editor_popup(
            event,
            ctrl_down=ctrl_down,
            shift_down=shift_down,
            caps_lock=caps_lock,
        )
    # Ctrl+Esc parks the whole session instead of closing it, from any menu,
    # picker, or text editor: the next §+↑/↓/Home or §+wheel returns to this
    # exact screen (half-typed note included), while a later plain Esc closes
    # it normally. It sits with the other global shortcuts — before any mode
    # handler sees the key — so no mode can swallow Esc first.
    if event.value == 1 and ctrl_down and event.code == _facade().ecodes.KEY_ESC:
        return self.suspend_session()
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
        event.value in (1, 2)
        and ctrl_down
        and alt_down
        and event.code in (_facade().PROJECT_CYCLE_PREV_KEYCODE, _facade().PROJECT_CYCLE_NEXT_KEYCODE)
        and self.mode in ("compose", "view")
        and not self._external_edit_in_progress
        and self._pending_delete is None
        and self._pending_project_delete is None
        and self._pending_project_merge is None
        and self._pending_paste is None
    ):
        direction = 1 if event.code == _facade().PROJECT_CYCLE_NEXT_KEYCODE else -1
        if self.mode == "compose":
            return self._cycle_compose_project(direction)
        # Browse-list retag. History rows are read-only, so leave the key
        # alone there rather than mutating an archived entry.
        if self.list_kind in ("active", "daily"):
            return self._cycle_selected_project(direction, event.code)
        return False, None, None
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
        event.value == 1
        and ctrl_down
        and event.code == _facade().ecodes.KEY_LEFT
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
        event.value == 1
        and alt_down
        and not ctrl_down
        and event.code == _facade().BRAIN_DUMP_KEYCODE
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
    # F1 opens the same categorized hotkey sheet from every notes menu and
    # submenu that is not a free-text typing field, and closes it again when
    # it is already open. Closing restores the menu/mode it was opened from.
    # Text-entry editors (compose, F2 inline edit, name fields, …) keep F1
    # free so typing is never stolen. Project delete/merge confirms and
    # destination-pick also block F1 so Esc cannot leave mode/overlay
    # desynced (help mode with the projects menu painted).
    if (
        event.value == 1
        and event.code == _facade().HELP_KEYCODE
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
    if event.value == 1 and ctrl_down and (
        (self.mode == "help" and event.code == _facade().HELP_SEARCH_KEYCODE)
        or (self.mode != "help" and event.code == _facade().ecodes.KEY_F)
    ):
        # Only the browse list supports the temporary search box; in
        # compose or any submenu Ctrl+F keeps its existing meaning.
        if self.mode in ("view", "search"):
            return self._toggle_search()
        # On the help sheet the configured chord searches the catalog instead.
        if self.mode == "help":
            return self._toggle_help_search()
        return False, None, None
    # Left Ctrl+W toggles the project-only workspace filter. Left
    # Ctrl+Shift+W is the compatibility view that also includes notes with
    # no project tag. Both use the current desktop workspace and both can
    # switch the active workspace-filter view or turn it off.
    # Right Ctrl is excluded so the chord matches the workspace-assignment
    # convention.
    if (
        event.value == 1
        and event.code in (
            _facade().WORKSPACE_FILTER_KEYCODE,
            _facade().WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE,
        )
        and self.mode == "view"
    ):
        left_ctrl = (
            ctrl_down and not right_ctrl_down
            if left_ctrl_down is None
            else left_ctrl_down
        )
        if left_ctrl and not alt_down and not meta_down:
            return self._toggle_workspace_filter(
                include_unprojected=bool(shift_down),
            )
        # Alt+W opens the per-checkout breakdown of the summed [N] +A/-R
        # indicator the footer and projects menu show. Alt is free here:
        # Ctrl+W is the workspace filter and Shift+W assigns a worktree.
        if alt_down and not ctrl_down and not shift_down and not meta_down:
            return self._enter_worktree_diff_menu()
    # Transient info/warning popups (reset-schedule warn, cannot-one
    # project-default override) dismiss on the next key from any mode.
    if self._pending_reset_warning is not None and event.value == 1:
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
            event, shift_down, ctrl_down, caps_lock
        )
    # Project merge confirm popup: Enter/Esc only, before mode routing so
    # project-menu assign/delete keys cannot fire under the red dialog.
    if (
        self._pending_project_merge is not None
        and self._pending_project_merge.get("stage") == "confirm"
    ):
        return self._handle_project_merge_confirmation(event)
    # F4 is the reusable popup opener. In browse it edits the selected
    # event; in compose it edits whichever date/time block currently owns
    # focus (or creates an event draft when none exists yet).
    if (
        event.value == 1
        and event.code == _facade().DATE_EDITOR_POPUP_KEYCODE
        and not ctrl_down
        and not alt_down
        and not shift_down
        and self.mode in ("view", "compose")
    ):
        if self.mode == "compose":
            return self._open_compose_date_editor_popup()
        if self.list_kind in ("active", "daily"):
            return self._enter_event_editor()
        return False, None, None
    if self.mode == "help":
        return self._handle_help(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "compose":
        return self._handle_compose(
            event,
            shift_down,
            ctrl_down,
            alt_down,
            caps_lock,
            meta_down=meta_down,
            left_ctrl_down=left_ctrl_down,
            right_ctrl_down=right_ctrl_down,
        )
    if self.mode == "text_edit":
        return self._handle_text_edit(
            event,
            shift_down,
            ctrl_down,
            alt_down,
            meta_down,
            caps_lock,
            left_ctrl_down=left_ctrl_down,
            right_ctrl_down=right_ctrl_down,
        )
    if self.mode == "images":
        return self._handle_images(event, ctrl_down, shift_down)
    if self.mode == "image_confirm":
        return self._handle_image_confirmation(event)
    if self.mode == "deadline":
        return self._handle_deadline(event, alt_down)
    if self.mode == "notify_before":
        return self._handle_notify_before(event, alt_down)
    if self.mode == "event":
        return self._handle_event_editor(event, alt_down, ctrl_down, shift_down)
    if self.mode == "schedule":
        return self._handle_schedule_editor(event, alt_down, ctrl_down)
    if self.mode == "calendar":
        return self._handle_calendar(event)
    if self.mode == "recurring":
        return self._handle_recurring(event)
    if self.mode == "recurrence_window":
        return self._handle_recurrence_window(event)
    if self.mode == "project":
        return self._handle_project(
            event,
            alt_down,
            ctrl_down,
            shift_down,
            left_alt_down,
            left_ctrl_down,
            right_ctrl_down,
            meta_down=meta_down,
        )
    if self.mode == "github_activity":
        return self._handle_github_activity(event)
    if self.mode == "unpushed_push":
        return self._handle_unpushed_push_menu(event, alt_down)
    if self.mode == "unpushed_overview":
        if event.code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
            pages = max(1, (len(self._unpushed_overview_rows) + 4) // 5)
            step = 1 if event.code == _facade().ecodes.KEY_RIGHT else -1
            self._unpushed_overview_page = (
                self._unpushed_overview_page + step
            ) % pages
            self.overlay.update(self._render_unpushed_overview())
        elif event.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            with self._unpushed_overview_lock:
                self._unpushed_overview_generation += 1
                self._unpushed_overview_loading = False
            self.mode = "view"
            self.overlay.update(self._render_view())
        return False, None, None
    if self.mode == "project_prompt":
        return self._handle_project_prompt(event)
    if self.mode == "project_export":
        return self._handle_project_export(event)
    if self.mode == "goal_refinement":
        return self._handle_goal_refinement(
            event, shift_down, ctrl_down, alt_down, caps_lock
        )
    if self.mode == "task_split":
        return self._handle_task_split(event)
    if self.mode == "task_split_prompt":
        return self._handle_task_split_prompt(
            event, shift_down, ctrl_down, alt_down, caps_lock
        )
    if self.mode == "backlog_review":
        return self._handle_backlog_review(event, ctrl_down, alt_down, shift_down)
    if self.mode == "project_config":
        return self._handle_project_config(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "project_rename":
        return self._handle_project_rename(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "filter":
        return self._handle_filter(event, shift_down)
    if self.mode == "search":
        return self._handle_search(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "project_repo":
        return self._handle_project_repo(event)
    if self.mode == "trello":
        return self._handle_trello(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "clone_menu":
        return self._handle_clone_menu(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "clone_owner":
        return self._handle_clone_owner(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "clone_favourites":
        return self._handle_clone_favourites(event)
    if self.mode == "clone_progress":
        return self._handle_clone_progress(event)
    if self.mode == "clone_setup":
        return self._handle_clone_setup(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "commit_log":
        return self._handle_commit_log(event)
    if self.mode == "worktree_diff":
        return self._handle_worktree_diff(
            event,
            ctrl_down,
            left_ctrl_down=left_ctrl_down,
            right_ctrl_down=bool(right_ctrl_down),
        )
    if self.mode == "worktree":
        return self._handle_note_worktree(event)
    if self.mode == "transfer":
        return self._handle_transfer(
            event, shift_down, ctrl_down, caps_lock, alt_down=alt_down
        )
    if self.mode == "tag":
        return self._handle_tag(event, alt_down)
    if self.mode == "tag_config":
        return self._handle_tag_config(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "group":
        return self._handle_group(event)
    if self.mode == "group_config":
        return self._handle_group_config(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "dispatch_skills":
        return self._handle_dispatch_skills(event)
    if self.mode == "dispatch_prompt":
        return self._handle_dispatch_prompt(
            event, shift_down, ctrl_down, caps_lock
        )
    if self.mode == "group_members":
        return self._handle_group_members(event)
    if self.mode == "agent":
        return self._handle_agent(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "agent_presets":
        return self._handle_agent_presets(event, alt_down)
    if self.mode == "agent_preset_pick":
        return self._handle_agent_preset_pick(event)
    if self.mode == "model_catalog":
        return self._handle_model_catalog(event)
    if self.mode == "retry_prompt":
        return self._handle_retry_prompt(event, shift_down, ctrl_down, caps_lock)
    if self.mode == "merge_instance":
        return self._handle_merge_instance(event)
    if self.mode == "codex_instance":
        return self._handle_codex_instance(event)
    return self._handle_view(
        event,
        shift_down,
        ctrl_down,
        alt_down,
        meta_down,
        left_ctrl_down=left_ctrl_down,
        right_ctrl_down=right_ctrl_down,
    )


def _handle_0(self, event, shift_down, ctrl_down, alt_down, meta_down, left_alt_down, left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward):
    """Chunk 0 of _impl_NotesInputMixin_handle (extracted per SRP).

    Parameters: self, event, shift_down, ctrl_down, alt_down, meta_down, left_alt_down, left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward.
    Returns: None.
    """
    self._drain_optional_integration_results()
    self.drain_external_edit_completion()
    self.drain_project_prompt_progress()
    self.drain_project_export_progress()
    self.drain_project_rename_result()
    self.drain_goal_refinement_progress()
    self.drain_task_split_progress()
    self.drain_brain_dump_progress()
    self.drain_date_phrase_result()
    self._drain_image_action()
    self.drain_agent_monitor_refresh()
    self.drain_focused_note_refresh()
    self.drain_github_activity_poll_complete()
    self._drain_model_catalog_refresh()
    self._drain_commit_log()
    self._drain_clone_menu()
    self.log_verbose("notes_mode.py_handle", event=event, mode=self.mode)



def _handle_1(self, event, shift_down, ctrl_down, alt_down, meta_down, left_alt_down, left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward):
    """Chunk 1 of _impl_NotesInputMixin_handle (extracted per SRP).

    Parameters: self, event, shift_down, ctrl_down, alt_down, meta_down, left_alt_down, left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward.
    Returns: None.
    """
    # value-2 on a collection-move key re-arms the hold after one interface
    # released early; the event is still swallowed by the policy below.
    if event.value == 2 and (
        event.code in self._browse_move_fired
        or event.code in self._browse_move_press_depth
        or _facade().time.monotonic() < self._browse_move_cool_until.get(event.code, 0.0)
    ):
        self._note_browse_move_repeat(event.code)



