"""Key-event handlers for the notes overlay.

This module owns input handling: the top-level :meth:`NotesInputMixin.handle`
dispatcher that routes a key press to the screen currently in ``self.mode``,
the wheel handler, and the per-screen ``_handle_*`` handlers for the list view,
compose/text editing, search and filters, tags and groups, deadlines and
events, agents and dispatch prompts, the projects menu, and every confirmation
dialog.

The methods live on :class:`NotesInputMixin`, which
:class:`~src.hotkey.notes_mode.NotesModeController` inherits. They are written
against the controller's own attributes (``self.store``, ``self.overlay``,
``self.mode``, the cursor and buffer fields) rather than standing alone, so the
mixin is not usable on its own -- it is a seam for readability and testing, not
an independent component.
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


class NotesInputMixin:
    """Key handling mixed into :class:`NotesModeController`."""

    def handle_wheel(
        self,
        direction: WheelDirection,
        shift_down: set[int],
        ctrl_down: bool = False,
        alt_down: bool = False,
        left_alt_down: bool | None = None,
        left_ctrl_down: bool | None = None,
        right_ctrl_down: bool = False,
        caps_lock: bool = False,
        forwarded_down: set[int] | None = None,
        forward: Callable[[InputEvent], RouteDecision] | None = None,
    ) -> RouteDecision:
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
        code = ecodes.KEY_UP if direction == "up" else ecodes.KEY_DOWN
        event = InputEvent(
            sec=0,
            usec=0,
            type=ecodes.EV_KEY,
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

    def _drain_optional_integration_results(self) -> None:
        """Drain only the optional integration that owns the active screen.

        Optional integrations may add background-result drains through mixins.
        Keeping those drains behind their screen mode prevents a dormant or
        partially configured integration from affecting ordinary notes input.
        """
        if self.mode == "trello":
            drain_trello = getattr(self, "_drain_trello", None)
            if drain_trello is not None:
                drain_trello()

    def handle(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool = False,
        alt_down: bool = False,
        meta_down: bool = False,
        left_alt_down: bool | None = None,
        left_ctrl_down: bool | None = None,
        right_ctrl_down: bool = False,
        caps_lock: bool = False,
        forwarded_down: set[int] | None = None,
        forward: Callable[[InputEvent], RouteDecision] | None = None,
    ) -> RouteDecision:
        """Process one key event while notes mode is active.

        Parameters: self - controller; event - evdev event; shift_down - held Shift keys; ctrl_down - Ctrl state; alt_down - Alt state; meta_down - Super state; left_alt_down - left Alt state; left_ctrl_down - left Ctrl state; right_ctrl_down - right Ctrl state; caps_lock - Caps Lock state; forwarded_down - keys already forwarded; forward - forwarding callback.
        Returns: the decision to paste, forward a release, or swallow input.
        """
        if not self.active:
            return False, None, None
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
        # Releases never edit state, but the release of a key forwarded to the OS
        # before notes mode opened must still be forwarded so it is not stuck.
        if event.value == 0:
            if event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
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
            and event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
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
        # value-2 on a collection-move key re-arms the hold after one interface
        # released early; the event is still swallowed by the policy below.
        if event.value == 2 and (
            event.code in self._browse_move_fired
            or event.code in self._browse_move_press_depth
            or time.monotonic() < self._browse_move_cool_until.get(event.code, 0.0)
        ):
            self._note_browse_move_repeat(event.code)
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
        if event.value == 1 and ctrl_down and event.code == ecodes.KEY_ESC:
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
            and event.code in (PROJECT_CYCLE_PREV_KEYCODE, PROJECT_CYCLE_NEXT_KEYCODE)
            and self.mode in ("compose", "view")
            and not self._external_edit_in_progress
            and self._pending_delete is None
            and self._pending_project_delete is None
            and self._pending_project_merge is None
            and self._pending_paste is None
        ):
            direction = 1 if event.code == PROJECT_CYCLE_NEXT_KEYCODE else -1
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
            and event.code == ecodes.KEY_LEFT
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
            and event.code == BRAIN_DUMP_KEYCODE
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
            and event.code == HELP_KEYCODE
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
            (self.mode == "help" and event.code == HELP_SEARCH_KEYCODE)
            or (self.mode != "help" and event.code == ecodes.KEY_F)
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
                WORKSPACE_FILTER_KEYCODE,
                WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE,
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
            and event.code == DATE_EDITOR_POPUP_KEYCODE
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
            if event.code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
                pages = max(1, (len(self._unpushed_overview_rows) + 4) // 5)
                step = 1 if event.code == ecodes.KEY_RIGHT else -1
                self._unpushed_overview_page = (
                    self._unpushed_overview_page + step
                ) % pages
                self.overlay.update(self._render_unpushed_overview())
            elif event.code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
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

    def _handle_date_editor_popup(
        self,
        event: InputEvent,
        *,
        ctrl_down: bool,
        shift_down: set[int],
        caps_lock: bool = False,
    ) -> RouteDecision:
        """Route plain-arrow and action keys while the date popup is visible.

        The popup intentionally has no Alt-dependent controls: arrow keys move
        between fields and change the focused value directly. Browse changes
        are persisted through the shared time-field helpers; compose changes
        remain in the draft until the note is saved.
        """
        popup = self._date_editor_popup
        if popup is None:
            return False, None, None
        code = event.code
        kind = str(popup["kind"])
        if popup.get("prompt_active"):
            # The typed date prompt owns every key (including Esc/Enter and the
            # letters the field editor uses) until it is applied or cancelled.
            return self._handle_date_phrase_prompt(
                event,
                shift_down=shift_down,
                ctrl_down=ctrl_down,
                caps_lock=caps_lock,
            )
        if not ctrl_down and not shift_down and code == DATE_PHRASE_KEYCODE:
            return self._open_date_phrase_prompt()
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE, ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._close_date_editor_popup()
        if code == DATE_EDITOR_POPUP_KEYCODE:
            return self._close_date_editor_popup()
        if ctrl_down and code == ecodes.KEY_T and kind in {
            "deadline",
            "notify_before",
        }:
            if kind == "deadline":
                self._deadline_value = None
                if popup.get("origin") == "view":
                    entry = self._entry_at_unified_index(self.cursor)
                    if entry is not None:
                        self._active_store_for_cursor().update_deadline_at(
                            self._store_index(self.cursor), None
                        )
                        self._reload_active_selection(entry.id)
            else:
                self._notify_before_value = None
                if popup.get("origin") == "view":
                    entry = self._entry_at_unified_index(self.cursor)
                    if entry is not None:
                        self._active_store_for_cursor().update_notify_before_at(
                            self._store_index(self.cursor), None
                        )
                        self._reload_active_selection(entry.id)
            self._recompute_compose_time_focus()
            return self._close_date_editor_popup()
        if kind == "event" and ctrl_down and code == ecodes.KEY_E:
            if popup.get("origin") == "compose":
                self._event_value = None
                self._event_end_value = None
                self._notify_before_value = None
                self._recompute_compose_time_focus()
            else:
                self._remove_event()
            return self._close_date_editor_popup()
        if kind == "event" and not ctrl_down and not shift_down and code in (
            ecodes.KEY_TAB,
            ecodes.KEY_E,
        ):
            if popup.get("origin") == "view":
                # Reuse the browse implementation so a new end is seeded at
                # start + 1h and written to the selected note immediately.
                self._toggle_event_end_editing()
            elif self._event_editing_end:
                self._event_editing_end = False
                self._event_field = 0
            elif self._event_value is not None:
                self._event_end_value = (
                    self._event_value + timedelta(hours=1)
                ).replace(second=0, microsecond=0)
                self._event_editing_end = True
                self._event_field = 0
            popup["editing_end"] = self._event_editing_end
            popup["field"] = self._event_field
            self._refresh_date_editor_popup()
            return False, None, None
        if code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            fields = {
                "event": self._event_fields,
                "deadline": self._deadline_fields,
                "notify_before": self._notify_before_fields,
                "schedule": self._schedule_fields,
            }[kind]
            direction = -1 if code == ecodes.KEY_LEFT else 1
            popup["field"] = (int(popup["field"]) + direction) % len(fields)
            if kind == "event":
                self._event_field = int(popup["field"])
            elif kind == "deadline":
                self._deadline_field = int(popup["field"])
            elif kind == "notify_before":
                self._notify_before_field = int(popup["field"])
            else:
                self._schedule_field = int(popup["field"])
            self._refresh_date_editor_popup()
            return False, None, None
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self._date_editor_adjust(1 if code == ecodes.KEY_UP else -1)
            self._refresh_date_editor_popup()
            return False, None, None
        if kind != "event" and not ctrl_down and not shift_down:
            digit = {
                ecodes.KEY_0: 0,
                ecodes.KEY_1: 1,
                ecodes.KEY_2: 2,
                ecodes.KEY_3: 3,
                ecodes.KEY_4: 4,
                ecodes.KEY_5: 5,
                ecodes.KEY_6: 6,
                ecodes.KEY_7: 7,
                ecodes.KEY_8: 8,
                ecodes.KEY_9: 9,
            }.get(code)
            if digit is not None:
                self._date_editor_type_digit(digit)
                return False, None, None
        if code == ecodes.KEY_DELETE:
            if kind == "event":
                if popup.get("editing_end"):
                    if popup.get("origin") == "view":
                        self._active_store_for_cursor().update_event_end_at(
                            self._store_index(self.cursor), None
                        )
                    self._event_end_value = None
                    popup["editing_end"] = False
                    popup["field"] = 0
                    self._event_editing_end = False
                    self._event_field = 0
                    self._refresh_date_editor_popup()
                    return False, None, None
                self._remove_event()
            elif kind == "deadline":
                self._deadline_value = None
                if popup.get("origin") == "view":
                    entry = self._entry_at_unified_index(self.cursor)
                    if entry is not None:
                        self._active_store_for_cursor().update_deadline_at(
                            self._store_index(self.cursor), None
                        )
                        self._reload_active_selection(entry.id)
            elif kind == "notify_before":
                self._notify_before_value = None
                if popup.get("origin") == "view":
                    entry = self._entry_at_unified_index(self.cursor)
                    if entry is not None:
                        self._active_store_for_cursor().update_notify_before_at(
                            self._store_index(self.cursor), None
                        )
                        self._reload_active_selection(entry.id)
            else:
                self._schedule_value = None
                if popup.get("origin") == "view":
                    entry = self._entry_at_unified_index(self.cursor)
                    if entry is not None:
                        self._active_store_for_cursor().update_schedule_at(
                            self._store_index(self.cursor), None
                        )
                        self._sync_schedule_collection(entry.id)
                        self._reload_active_selection(entry.id)
            return self._close_date_editor_popup()
        if kind == "event" and not ctrl_down and not shift_down:
            if code in _EVENT_WEEKDAY_KEYCODES:
                self._toggle_event_weekday(_EVENT_WEEKDAY_KEYCODES[code])
                self._refresh_date_editor_popup()
                return False, None, None
            if code == ecodes.KEY_0:
                self._clear_event_recurrence()
                self._refresh_date_editor_popup()
                return False, None, None
            if code in (ecodes.KEY_M, ecodes.KEY_Y):
                self._toggle_event_frequency(
                    "monthly" if code == ecodes.KEY_M else "yearly"
                )
                self._refresh_date_editor_popup()
                return False, None, None
            if code == ecodes.KEY_W:
                entry = self._entry_at_unified_index(self.cursor)
                if entry is not None and entry.is_recurring():
                    # Hand ownership to the recurrence popup before showing
                    # it; otherwise the modal date gate would consume its
                    # next key instead of the recurrence-window handler.
                    self._date_editor_popup = None
                    self.mode = "view"
                    self._reset_event_editor_state()
                    if self.confirm_overlay is not None:
                        self._hide_confirm_popup()
                    return self._open_recurrence_window_prompt(entry)
        if kind == "schedule" and ctrl_down and code == ecodes.KEY_Y:
            self._schedule_value = None
            if popup.get("origin") == "view":
                entry = self._entry_at_unified_index(self.cursor)
                if entry is not None:
                    self._active_store_for_cursor().update_schedule_at(
                        self._store_index(self.cursor), None
                    )
                    self._sync_schedule_collection(entry.id)
                    self._reload_active_selection(entry.id)
            self._recompute_compose_time_focus()
            return self._close_date_editor_popup()
        self._refresh_date_editor_popup()
        return False, None, None
    def _handle_view(
        self, event: InputEvent, shift_down: set[int], ctrl_down: bool,
        alt_down: bool = False, meta_down: bool = False,
        left_ctrl_down: bool | None = None,
        right_ctrl_down: bool = False,
    ) -> RouteDecision:
        """Handle a key while browsing the list.

        Parameters: self - controller; event - evdev event; shift_down - held Shift keys; ctrl_down - Ctrl state; alt_down - Alt state; meta_down - Super state; left_ctrl_down - left Ctrl state; right_ctrl_down - right Ctrl state.
        Returns: the input routing decision.
        """
        code = event.code
        # The used-notes history and the done-tasks list share the drill-in
        # behavior, so both count as "history" for the view-level key handling.
        # The daily-task list edits notes in the active stash, so it behaves like
        # the active list (is_history False) but is not the main list (is_active
        # False), which only changes back-out navigation.
        is_active = self.list_kind == "active"
        is_history = self.list_kind not in ("active", "daily")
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
                self.confirm_overlay.set_color(CONFIRM_OVERLAY_COLOR)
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
        if code in _DAILY_NUMPAD_SLOTS and self._daily_box_shown:
            return self._mark_daily_slot(_DAILY_NUMPAD_SLOTS[code])
        # Ctrl+Shift+P immediately queues current branches of visible primary
        # projects, independent of the selected note. Handle it before the
        # empty-list dismissal so projects with no notes still have the path.
        if (
            not is_history
            and ctrl_down
            and shift_down
            and code == UNPUSHED_PUSH_KEYCODE
            and not alt_down
        ):
            return self._start_unpushed_push()
        # Ctrl+Alt+P directly queues the verified-private subset.
        if (
            not is_history
            and ctrl_down
            and alt_down
            and code == UNPUSHED_PUSH_KEYCODE
            and not shift_down
        ):
            return self._start_unpushed_push(private_only=True)
        if (
            not is_history and ctrl_down and shift_down and not alt_down
            and code == UNPUSHED_OVERVIEW_KEYCODE
        ):
            return self._open_unpushed_overview()
        # Unmodified O merges the primary branch into the highlighted
        # in-progress worktree; Shift+O does every in-progress checkout.
        # Git is scheduled off this thread (see notes_mode_merge).
        if (
            not is_history
            and code == WORKTREE_MERGE_KEYCODE
            and not ctrl_down
            and not alt_down
        ):
            return self._start_worktree_master_merge(
                all_in_progress=bool(shift_down)
            )
        if (not is_history and code in CODEX_INSTANCE_QUICK_DIGITS
                and ctrl_down and shift_down and not alt_down and not meta_down):
            return self._quick_assign_codex_instance(CODEX_INSTANCE_QUICK_DIGITS[code])
        # Bare ¨ is a Nordic-layout-friendly account override for the selected
        # active note. The shared picker validates digits against the currently
        # published Codex rows, and 0 clears the override.
        if (
            not is_history
            and self.notes
            and code == CODEX_INSTANCE_KEYCODE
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
        if ctrl_down and shift_down and code == ecodes.KEY_V:
            return self._open_images_for_selected(is_history, paste_clipboard=True)
        # Main browse list: I / Ctrl+I export the selected note's project
        # (LLM compress / full raw history). Shift+I keeps the card image
        # manager. Untagged notes without a single project filter still use
        # plain I for images so the old path is not fully removed.
        if code == ecodes.KEY_I and not alt_down:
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
        if not is_history and code == ecodes.KEY_T and not ctrl_down and not alt_down:
            return self._enter_time_editor()
        if not is_history and ctrl_down and code == ecodes.KEY_T:
            return self._remove_time()
        # Ctrl+V adds a new note from the current clipboard text after a
        # confirmation. It must run before the plain-KEY_V event-editor handler
        # so the modifier is honoured.
        if is_active and ctrl_down and code == ecodes.KEY_V:
            return self._paste_from_clipboard()
        if not is_history and code == ecodes.KEY_E and not ctrl_down and not alt_down:
            # Plain E opens the inline event editor. V is reserved for vibe
            # mode (projects submenu) and must not open the event editor, so
            # it is no longer a compatibility alias here.
            return self._enter_event_editor()
        # Plain Y toggles the inline schedule editor on the selected note. With
        # no schedule it starts one at 01:00:00 (matching the compose editor);
        # with a schedule it clears it. The editor itself handles Alt+arrow
        # field/value edits and Delete clears, mirroring the T/V inline editors.
        # Ctrl+Y removes a configured schedule straight from the list.
        if not is_history and code == ecodes.KEY_Y and not ctrl_down and not alt_down:
            return self._enter_schedule_editor()
        if not is_history and ctrl_down and code == ecodes.KEY_Y:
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
            and code == BACKLOG_REVIEW_KEYCODE
        ):
            return self._open_backlog_review()
        if (
            is_active
            and not shift_down
            and not ctrl_down
            and not alt_down
            and code == GOAL_REFINEMENT_KEYCODE
        ):
            return self._start_goal_refinement()
        if (
            is_active
            and not shift_down
            and not ctrl_down
            and not alt_down
            and code == TASK_SPLIT_KEYCODE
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
            and code == ORIGINAL_RESTORE_KEYCODE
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
            and code == ecodes.KEY_R
        ):
            return self._open_all_in_progress_sessions()
        if (
            not is_history
            and ctrl_down
            and not shift_down
            and not alt_down
            and code == ecodes.KEY_R
        ):
            return self._enter_retry_prompt()
        # Plain R arms the selected note to fire the minute after its coding
        # agent's rate-limit next resets (data read from the agentic-cli-status
        # taskbar snapshot); pressing R again disarms it. Only offered when the
        # reset-schedule provider is wired — otherwise R is inert and hidden.
        if (
            not is_history
            and code == ecodes.KEY_R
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
        if ctrl_down and alt_down and code == ecodes.KEY_C:
            return self._copy_selected_to_todo(is_history)
        if ctrl_down and not alt_down and code == ecodes.KEY_C:
            return self._copy_selected(is_history)
        if shift_down and not ctrl_down and not alt_down and code == PROMPT_COPY_KEYCODE:
            return self._copy_selected_prompt(is_history)
        # Ctrl+D duplicates the selected note as a fresh clone kept in the list
        # (active and daily views). It must run before the plain-D daily-view
        # toggle below so the modifier is honoured; in the used/done history
        # views duplication is unsupported and Ctrl+D is a silent no-op swallow.
        if ctrl_down and code == ecodes.KEY_D:
            return self._duplicate_selected()
        if code == ecodes.KEY_C:
            return self._enter_calendar()
        # F3 opens the recurring tab from any browse list: the weekly repeat
        # rules plus the instances they produce in the shown week.
        if code == RECURRING_TAB_KEYCODE:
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
            in (TIMELINE_CYCLE_PAST_KEYCODE, TIMELINE_CYCLE_NEXT_KEYCODE)
        ):
            side = (
                "past"
                if code == TIMELINE_CYCLE_PAST_KEYCODE
                else "next"
            )
            return self._cycle_timeline_window(side)
        # u opens the per-note agent configuration editor (harness/model/effort)
        # for the selected todo or in-progress note. It reuses the same selector
        # as the send flow but saves the picks back onto the note instead of
        # launching, so a later Enter can send it straight to that agent.
        if not is_history and ctrl_down and code == ecodes.KEY_U:
            return self._enter_agent_presets()
        # Ctrl+Shift+M configures which models remain visible to the shared
        # agent selector and Alt+K/L cycle. The Shift modifier is required so
        # plain Ctrl+M stays free to set medium priority in the main list,
        # mirroring the Ctrl+H/M/L priority chord used in the inline editor
        # (and matching Ctrl+H / Ctrl+L, which already set priority here).
        if not is_history and ctrl_down and shift_down and code == ecodes.KEY_M:
            return self._enter_model_catalog()
        if not is_history and code == ecodes.KEY_U:
            return self._enter_agent_config_menu()
        if (
            not is_history
            and code == ecodes.KEY_N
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
        if not is_history and code == ecodes.KEY_N:
            return self._toggle_selected_notification(sweep_code=code)
        # Plain K toggles autonomous night mode on the selected active note:
        # when on, the launched/handed-off agent finishes the work without
        # asking the user any architecture or approach questions. The flag is
        # additive metadata, so the shared notes document is never re-versioned
        # and other worktrees preserve it untouched (see AGENTS.md).
        if not is_history and code == ecodes.KEY_K and not ctrl_down and not alt_down:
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
            and code == CANNOT_ONE_AGENT_KEYCODE
        ):
            return self._toggle_selected_cannot_one_agent(sweep_code=code)
        # Plain J toggles pin on the selected active note (todo / in-progress /
        # blocked / scheduled share the active sort key). Pinned notes lead
        # every unpinned note in the same collection; done and archive views
        # never enter this branch (is_history). Additive metadata only.
        if not is_history and code == ecodes.KEY_J and not ctrl_down and not alt_down:
            return self._toggle_selected_pin(sweep_code=code)
        # Alt+K / Alt+L fast-cycle the selected note's agent model across every
        # provider (see _MODEL_CYCLE). The keys are only meaningful under Alt,
        # so the Alt requirement is explicit: plain K toggles night mode and
        # plain L sets low priority, and neither must be swallowed here.
        if (
            not is_history
            and alt_down
            and code in (MODEL_CYCLE_BACK_KEYCODE, MODEL_CYCLE_FWD_KEYCODE)
        ):
            direction = (
                "back" if code == MODEL_CYCLE_BACK_KEYCODE else "forward"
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
            and code == MODEL_CLEAR_KEYCODE
        ):
            return self._clear_selected_model()

        # Alt+I / Alt+O skip the rest of the current provider's models and land
        # on the adjacent provider. Plain I remains the card-image action and
        # plain O remains unbound, so the Alt requirement is explicit.
        if (
            not is_history
            and alt_down
            and code in (MODEL_PROVIDER_BACK_KEYCODE, MODEL_PROVIDER_FWD_KEYCODE)
        ):
            direction = (
                "back"
                if code == MODEL_PROVIDER_BACK_KEYCODE
                else "forward"
            )
            return self._skip_selected_provider(direction)

        if not is_history and code in PRIORITY_KEYS:
            return self._set_selected_priority(PRIORITY_KEYS[code], sweep_code=code)
        # Alt+, / Alt+. fast-nudge the selected note's reasoning effort up/down
        # the canonical ladder. The keys are only meaningful under Alt, so the
        # Alt requirement is explicit (comma/dot unmodified are not bound here
        # and would otherwise be swallowed by the trailing no-op return).
        if (
            not is_history
            and alt_down
            and code in (REASONING_EFFORT_DOWN_KEYCODE, REASONING_EFFORT_UP_KEYCODE)
        ):
            direction = (
                "down" if code == REASONING_EFFORT_DOWN_KEYCODE else "up"
            )
            return self._nudge_selected_reasoning_effort(direction)
        if not is_history and code == ecodes.KEY_P:
            return self._enter_project_menu("view")
        # Alt+digit quick-tags before the plain-digit project branch: both
        # share the number row, and a held Alt must not be swallowed into
        # a project slot assignment.
        if not is_history and code in _ALT_DIGIT_SLOTS and alt_down:
            return self._assign_tag_by_slot(_ALT_DIGIT_SLOTS[code], code)
        # Agent-preset/model slot: Super+digit only. Shift+digit is deliberately
        # left free (it does not select a model) so it can stay consistent with
        # the inline note editor, where Shift+digit must type "!" "@" … and can
        # never double as a model slot. A held Shift also falls through past the
        # plain-digit project branch below so it does nothing in the browse list.
        if (
            not is_history
            and code in _PROJECT_DIGIT_SLOTS
            and meta_down
            and not ctrl_down
            and not alt_down
        ):
            return self._apply_agent_preset_by_slot(_PROJECT_DIGIT_SLOTS[code])
        if (
            not is_history
            and code in _PROJECT_DIGIT_SLOTS
            and not shift_down
        ):
            # Plain digit and Left Ctrl+digit → projects 1–10; Right Ctrl alone
            # → projects 11–20. Both Ctrl held uses the Left bank.
            left_ctrl = (
                ctrl_down and not right_ctrl_down
                if left_ctrl_down is None
                else left_ctrl_down
            )
            slot = project_quick_assign_slot(
                _PROJECT_DIGIT_SLOTS[code],
                left_ctrl_down=left_ctrl,
                right_ctrl_down=right_ctrl_down,
            )
            self.logger.info(
                "notes_mode.py:view_project_slot_bank",
                digit_slot=_PROJECT_DIGIT_SLOTS[code],
                absolute_slot=slot,
                left_ctrl=left_ctrl,
                right_ctrl=right_ctrl_down,
            )
            return self._assign_project_by_slot(slot, code)
        if not is_history and code == ecodes.KEY_G:
            if ctrl_down:
                return self._enter_group_menu()
            if shift_down:
                return self._enter_tag_menu("view")
        # Alt+S arms/disarms the idle-agent auto-shutdown from the active list.
        # Plain S remains the filter action (the branch below requires no Alt),
        # so the Alt requirement here is explicit and non-overlapping.
        if (
            is_active
            and code == ecodes.KEY_S
            and alt_down
            and not ctrl_down
            and not shift_down
            and self._auto_shutdown is not None
        ):
            return self._toggle_auto_shutdown()
        if not is_history and code == ecodes.KEY_S and not alt_down:
            return self._enter_filter()
        if not is_history and code == ecodes.KEY_SPACE:
            return self._toggle_mark()
        if ctrl_down and code == ecodes.KEY_E:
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
        if code == ecodes.KEY_UP:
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
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_DOWN:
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
            self.overlay.update(self._render_view())
            return False, None, None
        if code == NOTE_EDIT_KEYCODE:
            return self._edit_selected(is_history)
        if code == ecodes.KEY_W:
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
        if code == ecodes.KEY_X and not ctrl_down and not alt_down:
            if self._selected_note_extra_lines() > 0:
                self.multiline_expanded = not self.multiline_expanded
            else:
                self.expanded = not self.expanded
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_HOME:
            return self._toggle_history(is_history)
        if code == LAST_EDITED_KEYCODE:
            return self._toggle_last_edited()
        # F11 orders the list by energy band. Like F5 it only means something
        # on the active list: history and done notes are finished, so there is
        # no "which band suits this now" question left to answer.
        if is_active and code == CHRONOTYPE_SORT_KEYCODE:
            return self._toggle_chronotype_sort()
        # The Bench is an active-list-only affordance: F6 sidelines the selected
        # task, F7 reveals or re-hides the ones already benched. Both are inert
        # in the history and done views, where there is nothing to sideline.
        # F5 tags the selected active task with the part of the day it suits.
        # Like the bench keys it is active-list-only: history and done notes are
        # finished, so their energy band no longer decides anything.
        if is_active and code == CHRONOTYPE_KEYCODE:
            return self._cycle_selected_chronotype()
        if is_active and code == BENCH_TOGGLE_KEYCODE:
            return self._toggle_selected_bench()
        if is_active and code == BENCH_REVEAL_KEYCODE:
            return self._toggle_bench_reveal()
        if code == ecodes.KEY_PAGEDOWN:
            if self.list_kind == "history":
                return self._toggle_used_archive(True)
            if self.list_kind in ("active", "done"):
                return self._toggle_used_archive(False)
        if code == ecodes.KEY_D:
            return self._toggle_daily_view(is_active)
        if code == ecodes.KEY_DELETE:
            return self._delete_selected(is_history, shift_down)
        # Shift+R on a Done note arms *continue-resume*: when that note's agent
        # CLI next resets its rate limit the scheduler types `continue` into the
        # tmux window the note already owns instead of launching a fresh agent.
        # Plain R keeps its long-standing "recover" meaning in every history view.
        if self.list_kind == "done" and shift_down and code == ecodes.KEY_R:
            return self._toggle_continue_schedule()
        if is_history and code == ecodes.KEY_R:
            return self._recover_selected()
        if shift_down and code == ecodes.KEY_Z:
            # Shift+Z runs skills as the task itself — no note required: pick
            # skills, pick the projects to run them against, add optional
            # context, and every project gets its own agent. Available from
            # every list (including history) because it never touches a note.
            return self._enter_dispatch_prompt()
        if not is_history and code == ecodes.KEY_Z:
            # z opens the dispatchable-skill picker for the selected note: the
            # skills chosen there lead the prompt of every agent launch the
            # note starts (see _agent_launch_argv). The mnemonic key (l for
            # "skills") is unavailable because PRIORITY_KEYS owns h/m/l above
            # with no modifier guard, so z is the free key closest at hand.
            return self._enter_dispatch_skills()
        if not is_history and code == ecodes.KEY_B:
            # Blocked is a third active-list tab: b toggles the selected note
            # into/out of the Blocked tab, mirroring how Right promotes a todo
            # into in progress. From the Blocked tab b moves the note back to
            # todo; from todo/in-progress it moves the note to blocked.
            return self._toggle_blocked()
        # a picks the selected note up for chaining ("after"): it hovers with
        # the cursor until Enter chains it behind the highlighted note or Esc
        # cancels. Only the main active list supports chaining — the daily and
        # drill-in views don't show the blocked tab the child lands in.
        if is_active and code == ecodes.KEY_A and not alt_down and not ctrl_down:
            return self._chain_pick_up()

        if code == ecodes.KEY_RIGHT:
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
        if not is_history and code == TODO_DONE_KEYCODE:
            # The todo and blocked tabs share the same "mark done" hotkey.
            if self._cursor_section() in ("todo", "blocked"):
                return self._mark_done()
            return False, None, None
        if (not is_history and shift_down and not ctrl_down and not alt_down
                and (code == TRANSFER_CONTINUE_KEYCODE
                     or (TRANSFER_CONTINUE_KEYCODE == ecodes.KEY_ENTER
                         and code == ecodes.KEY_KPENTER))):
            if is_active:
                return self._enter_transfer_mode()
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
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
        if code == ecodes.KEY_LEFT:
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
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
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
    def _handle_search(self, event: InputEvent, shift_down: set[int], ctrl_down: bool = False, caps_lock: bool = False) -> RouteDecision:
        """Route keys while the temporary Ctrl+F search box is open.

        Plain characters and Space append to the query; readline-style
        Left/Right/Home/End/Backspace/Delete move and edit the caret. Esc or
        Enter leaves the box: with an empty query it is dismissed entirely, with a
        non-empty query the search stays applied and the filtered list is shown
        behind it. A second Ctrl+F toggles the box too.
        """
        code = event.code
        # A second Ctrl+F closes the box without disturbing an applied query.
        if ctrl_down and code == ecodes.KEY_F:
            return self._toggle_search()
        # Esc leaves the box. An empty query dismisses the search entirely; a
        # non-empty one is kept applied and the filtered list is shown behind it.
        # Backspace is handled below as a character deletion (not a close).
        if code == ecodes.KEY_ESC:
            if not self._search_query:
                self.mode = "view"
                self.overlay.update(self._render_view())
                return False, None, None
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        # Enter applies the current query (if any) and returns to the list.
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        # Readline-style caret motion; the list never moves while typing.
        if code == ecodes.KEY_LEFT:
            self._search_caret = max(0, self._search_caret - 1)
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_RIGHT:
            self._search_caret = min(len(self._search_query), self._search_caret + 1)
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_HOME:
            self._search_caret = 0
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_END:
            self._search_caret = len(self._search_query)
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_BACKSPACE:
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
        if code == ecodes.KEY_DELETE:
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
        char = " " if code == ecodes.KEY_SPACE else self._resolve_char(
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
    def _handle_text_edit(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        alt_down: bool,
        meta_down: bool,
        caps_lock: bool,
        left_ctrl_down: bool | None = None,
        right_ctrl_down: bool = False,
    ) -> RouteDecision:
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
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            # Shift+Enter breaks the line; plain Enter saves and stops editing.
            if shift_down and not alt_down:
                self._editor.insert("\n")
                self.logger.info("notes_mode.py:text_edit_newline")
                self.overlay.update(self._render_view())
                return False, None, None
            return self._exit_text_edit(save=True)
        # Esc saves too, matching the compose editor: editing a note never
        # discards the text, it just stops the edit.
        if code == ecodes.KEY_ESC:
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
    def _handle_images(
        self, event: InputEvent, ctrl_down: bool, shift_down: set[int]
    ) -> RouteDecision:
        """Route image-manager navigation, picker, paste, and removal controls."""
        code = event.code
        names = self._image_names()
        if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
            return self._leave_images()
        if code == ecodes.KEY_UP and names:
            self._image_cursor = max(0, self._image_cursor - 1)
        elif code == ecodes.KEY_DOWN and names:
            self._image_cursor = min(len(names) - 1, self._image_cursor + 1)
        elif code == ecodes.KEY_A:
            self._queue_image_import(clipboard=False)
        elif ctrl_down and shift_down and code == ecodes.KEY_V:
            self._queue_image_import(clipboard=True)
        elif code == ecodes.KEY_DELETE and names:
            self._pending_image_delete = {"name": names[self._image_cursor]}
            self.mode = "image_confirm"
            self._show_image_confirm_popup()
        self.overlay.update(self._render_images())
        return False, None, None
    def _handle_image_confirmation(self, event: InputEvent) -> RouteDecision:
        """Confirm or cancel removal of the selected copied image attachment."""
        if event.code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
            self._pending_image_delete = None
            self.mode = "images"
            self._hide_confirm_popup()
        elif event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            pending = self._pending_image_delete
            self._pending_image_delete = None
            self.mode = "images"
            self._hide_confirm_popup()
            if pending is not None:
                self._queue_image_remove(str(pending["name"]))
        self.overlay.update(self._render_images())
        return False, None, None
    def _handle_paste_confirmation(self, event) -> RouteDecision:
        """Resolve or cancel a pending paste-from-clipboard confirmation.

        Args:
            event: The pressed key while the confirmation prompt is shown.

        Returns:
            A swallow decision; Enter stores the clipboard text as a new
            note, Esc restores the list unchanged. Every other key is
            swallowed until the prompt resolves.
        """
        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            pending = self._pending_paste
            self._pending_paste = None
            note_id: str | None = None
            if pending is not None:
                # Pre-generate the stable id so the browse cursor can land on
                # the pasted note once the list reloads: pasted text is almost
                # always a rough capture the user wants to edit/tag right away,
                # and add() only reports success, not the entry it wrote.
                note_id = str(uuid.uuid4())
                self.log_entry("notes_mode.py__confirm_paste_note")
                if not self.store.add(pending["text"], note_id=note_id):
                    note_id = None
            self._hide_confirm_popup()
            self._refresh_after_mutation(False)
            if note_id is not None and self._focus_note_id(note_id):
                self.log_entry("notes_mode.py__focus_pasted_note", note_id=note_id)
                self.overlay.update(self._render_view())
            return False, None, None
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry("notes_mode.py__cancel_paste_confirmation")
            self._pending_paste = None
            self._hide_confirm_popup()
            self.overlay.update(self._render_view())
            return False, None, None
        return False, None, None
    def _handle_delete_confirmation(self, event) -> RouteDecision:
        """Resolve or cancel a pending permanent-delete confirmation.

        Args:
            event: The pressed key while the confirmation prompt is shown.

        Returns:
            A swallow decision; Enter executes the delete, Esc restores the list.
        """
        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            self._execute_pending_delete()
            self._pending_delete = None
            self._hide_confirm_popup()
            is_history = self.list_kind not in ("active", "daily")
            self._refresh_after_mutation(is_history)
            return False, None, None
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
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

    def _handle_cannot_one_agent_confirmation(self, event) -> RouteDecision:
        """Resolve or cancel a pending cannot-one-agent send confirmation.

        Enter sets the one-shot bypass and resumes the original send path.
        Esc cancels without launching an agent.

        Args:
            event: The pressed key while the confirmation prompt is shown.

        Returns:
            A swallow decision; resume path's decision when Enter confirms.
        """
        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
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
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry("notes_mode.py__cancel_cannot_one_agent_send")
            self._pending_cannot_one_agent = None
            self._cannot_one_agent_bypass = False
            self._hide_confirm_popup()
            if self.active:
                self.overlay.update(self._render_view())
            return False, None, None
        return False, None, None

    def _handle_unpushed_push_confirmation(self, event) -> RouteDecision:
        """Resolve or cancel a pending public unpushed-push confirmation.

        Args:
            event: The pressed key while the confirmation prompt is shown.

        Returns:
            A swallow decision; Enter schedules the push worker, Esc cancels
            without pushing.
        """
        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            pending = self._pending_unpushed_push
            self._pending_unpushed_push = None
            self._hide_confirm_popup()
            candidates: tuple[UnpushedPushCandidate, ...] = ()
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
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry("notes_mode.py__cancel_unpushed_push")
            self._pending_unpushed_push = None
            self._hide_confirm_popup()
            if self.active:
                self.overlay.update(self._render_view())
            return False, None, None
        return False, None, None
    def _handle_deadline(self, event: InputEvent, alt_down: bool) -> RouteDecision:
        """Compatibility fallback for the selected note's date/time popup.

        Normal routing reaches :meth:`_handle_date_editor_popup` before this
        legacy mode handler. Keeping the fallback allows older direct callers
        to finish safely without restoring modifier-dependent date controls.
        """
        code = event.code
        if code == INLINE_EDIT_HELP_KEYCODE and not alt_down:
            return self._toggle_inline_edit_help()
        if alt_down and code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            direction = -1 if code == ecodes.KEY_LEFT else 1
            self._deadline_field = (
                self._deadline_field + direction
            ) % len(self._deadline_fields)
            self.overlay.update(self._render_view())
            return False, None, None
        if alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self._adjust_deadline(1 if code == ecodes.KEY_UP else -1)
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_DELETE:
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None:
                self._active_store_for_cursor().update_deadline_at(
                    self._store_index(self.cursor), None
                )
                self._reload_active_selection(entry.id)
            return self._exit_deadline_editor()
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            # Plain arrows leave time editing and resume list navigation, so a
            # different note can be selected before pressing T again.
            self.mode = "view"
            self._deadline_value = None
            self._deadline_field = 0
            self._inline_edit_help_visible = False
            if code == ecodes.KEY_UP:
                self._move_up()
            else:
                self._move_down()
            self.expanded = False
            self.overlay.update(self._render_view())
            return False, None, None
        if code in (
            ecodes.KEY_T,
            ecodes.KEY_ENTER,
            ecodes.KEY_KPENTER,
            ecodes.KEY_ESC,
            ecodes.KEY_BACKSPACE,
        ):
            return self._exit_deadline_editor()
        # Swallow any other key so the temporary editor stays put.
        self.overlay.update(self._render_view())
        return False, None, None
    def _handle_notify_before(self, event: InputEvent, alt_down: bool) -> RouteDecision:
        """Edit an event note's notify-before offset inline.

        F4 toggles a compact notify-before key panel under the note.
        """
        code = event.code
        if code == INLINE_EDIT_HELP_KEYCODE and not alt_down:
            return self._toggle_inline_edit_help()
        if alt_down and code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            direction = -1 if code == ecodes.KEY_LEFT else 1
            self._notify_before_field = (
                self._notify_before_field + direction
            ) % len(self._notify_before_fields)
            self.overlay.update(self._render_view())
            return False, None, None
        if alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self._adjust_notify_before(1 if code == ecodes.KEY_UP else -1)
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_DELETE:
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None:
                self._active_store_for_cursor().update_notify_before_at(
                    self._store_index(self.cursor), None
                )
                self._reload_active_selection(entry.id)
            return self._exit_notify_before_editor()
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self.mode = "view"
            self._notify_before_value = None
            self._notify_before_field = 0
            self._inline_edit_help_visible = False
            if code == ecodes.KEY_UP:
                self._move_up()
            else:
                self._move_down()
            self.expanded = False
            self.overlay.update(self._render_view())
            return False, None, None
        if code in (
            ecodes.KEY_T,
            ecodes.KEY_ENTER,
            ecodes.KEY_KPENTER,
            ecodes.KEY_ESC,
            ecodes.KEY_BACKSPACE,
        ):
            return self._exit_notify_before_editor()
        self.overlay.update(self._render_view())
        return False, None, None
    def _handle_recurrence_window(self, event: InputEvent) -> RouteDecision:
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
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.logger.info("notes_mode.py:recurrence_window_skipped")
            return self._close_recurrence_window()
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._save_recurrence_window()
        if code == ecodes.KEY_TAB:
            draft["editing_end"] = not draft.get("editing_end", False)
            draft["field"] = 0
            draft["error"] = None
        elif code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            direction = -1 if code == ecodes.KEY_LEFT else 1
            draft["field"] = (int(draft.get("field", 0)) + direction) % len(
                self._recurrence_window_fields
            )
        elif code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self._adjust_recurrence_window(1 if code == ecodes.KEY_UP else -1)
        elif code == ecodes.KEY_DELETE:
            draft["end" if draft.get("editing_end") else "start"] = None
            draft["error"] = None
        self._show_recurrence_window_popup()
        return False, None, None
    def _handle_event_editor(
        self,
        event: InputEvent,
        alt_down: bool,
        ctrl_down: bool = False,
        shift_down: set[int] | None = None,
    ) -> RouteDecision:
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
        if code == INLINE_EDIT_HELP_KEYCODE and not ctrl_down and not alt_down:
            return self._toggle_inline_edit_help()
        # Ctrl+E inside the editor removes the event outright (matching the
        # view-mode Ctrl+E "cancel event" shortcut). Ctrl+Shift+E is reserved
        # for the external editor, so it is forwarded to that path instead.
        # After removal the inline editor closes back to the browse view,
        # mirroring the schedule editor's Ctrl+Y-while-editing exit.
        if ctrl_down and code == ecodes.KEY_E:
            if shift_down:
                return self._external_edit_selected(
                    self.list_kind not in ("active", "daily")
                )
            self._remove_event()
            return self._exit_event_editor()
        # ``e`` (no modifiers) toggles between editing the event's start and its
        # end time. Enabling the end for the first time seeds it at start + 1h so
        # Alt+↑/↓ have something to adjust; toggling back returns to the start.
        if code == ecodes.KEY_E and not ctrl_down and not alt_down and not shift_down:
            self._toggle_event_end_editing()
            self.overlay.update(self._render_view())
            return False, None, None
        # ``w`` reopens the optional "repeat from/until day" popup on demand, so
        # bounds can be revisited later without deleting and recreating the
        # rule. It is a no-op on a note that does not repeat.
        if code == ecodes.KEY_W and not ctrl_down and not alt_down and not shift_down:
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None and entry.is_recurring():
                self._recurrence_window_pending = False
                self._reset_event_editor_state()
                return self._open_recurrence_window_prompt(entry)
            return False, None, None
        if alt_down and code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            direction = -1 if code == ecodes.KEY_LEFT else 1
            self._event_field = (self._event_field + direction) % len(self._event_fields)
            self.overlay.update(self._render_view())
            return False, None, None
        if alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self._adjust_event_date(1 if code == ecodes.KEY_UP else -1)
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_DELETE:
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
            if code in _EVENT_WEEKDAY_KEYCODES:
                self._toggle_event_weekday(_EVENT_WEEKDAY_KEYCODES[code])
                self.overlay.update(self._render_view())
                return False, None, None
            if code == ecodes.KEY_0:
                self._clear_event_recurrence()
                self.overlay.update(self._render_view())
                return False, None, None
            # ``m``/``y`` repeat the event monthly on its day, or yearly on its
            # month and day. Both derive everything from the event's own date,
            # so they toggle in one press like the weekday digits do.
            if code in (ecodes.KEY_M, ecodes.KEY_Y):
                self._toggle_event_frequency(
                    "monthly" if code == ecodes.KEY_M else "yearly"
                )
                self.overlay.update(self._render_view())
                return False, None, None
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self.mode = "view"
            self._reset_event_editor_state()
            if code == ecodes.KEY_UP:
                self._move_up()
            else:
                self._move_down()
            self.expanded = False
            self.overlay.update(self._render_view())
            return False, None, None
        if code in (
            ecodes.KEY_ENTER,
            ecodes.KEY_KPENTER,
            ecodes.KEY_ESC,
            ecodes.KEY_BACKSPACE,
        ):
            return self._exit_event_editor()
        # Swallow any other key so the temporary editor stays put.
        self.overlay.update(self._render_view())
        return False, None, None
    def _handle_schedule_editor(
        self, event: InputEvent, alt_down: bool, ctrl_down: bool = False
    ) -> RouteDecision:
        """Edit the selected note's relative schedule inline, writing each change.

        Plain arrows pick and adjust a duration field (hour/minute/second);
        Delete or Ctrl+Y clears the schedule;
        plain ↑/↓ leave schedule editing to move the selection so a different
        note can be selected before pressing Y again; Y/Enter/Esc finish.
        F4 toggles a compact schedule-edit key panel under the note.
        """
        code = event.code
        if code == INLINE_EDIT_HELP_KEYCODE and not alt_down and not ctrl_down:
            return self._toggle_inline_edit_help()
        if alt_down and code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            direction = -1 if code == ecodes.KEY_LEFT else 1
            self._schedule_field = (
                self._schedule_field + direction
            ) % len(self._schedule_fields)
            self.overlay.update(self._render_view())
            return False, None, None
        if alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self._adjust_schedule(1 if code == ecodes.KEY_UP else -1)
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_DELETE:
            entry = self._entry_at_unified_index(self.cursor)
            if entry is not None:
                self._active_store_for_cursor().update_schedule_at(
                    self._store_index(self.cursor), None
                )
                self._sync_schedule_collection(entry.id)
                self._reload_active_selection(entry.id)
            return self._exit_schedule_editor()
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            # Plain arrows leave schedule editing and resume list navigation so
            # a different note can be selected before pressing Y again.
            self.mode = "view"
            self._schedule_value = None
            self._schedule_field = 0
            self._inline_edit_help_visible = False
            if code == ecodes.KEY_UP:
                self._move_up()
            else:
                self._move_down()
            self.expanded = False
            self.overlay.update(self._render_view())
            return False, None, None
        if ctrl_down and code == ecodes.KEY_Y:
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
            ecodes.KEY_Y,
            ecodes.KEY_ENTER,
            ecodes.KEY_KPENTER,
            ecodes.KEY_ESC,
            ecodes.KEY_BACKSPACE,
        ):
            return self._exit_schedule_editor()
        # Swallow any other key so the temporary editor stays put.
        self.overlay.update(self._render_view())
        return False, None, None
    def _handle_help(
        self, event: InputEvent, shift_down: set[int] | None = None,
        ctrl_down: bool = False, caps_lock: bool = False,
    ) -> RouteDecision:
        """Navigate or close help without waiting for the renderer.

        Parameters: self - controller; event - key event; shift_down - held Shift keys; ctrl_down - Ctrl state; caps_lock - Caps Lock state.
        Returns: the swallowed input decision.
        """
        code = event.code
        if ctrl_down and code == HELP_SEARCH_KEYCODE:
            result = self._toggle_help_search()
        elif self._help_search_active:
            result = self._handle_help_search(event, shift_down or set(), caps_lock)
        elif code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE, ecodes.KEY_Q, HELP_KEYCODE):
            if code != HELP_KEYCODE and self._help_search_query:
                self._help_search_query = ""
                self._help_page = 0
                self._queue_help_update()
                result = (False, None, None)
            else:
                result = self._exit_help()
        elif code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            delta = 1 if code == ecodes.KEY_RIGHT else -1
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

    def _help_pages_now(self) -> int:
        """Return the latest completed help page count.

        Parameters: self - notes controller.
        Returns: the latest page count, or one while loading.
        """
        view = getattr(self, "_async_help_view", None)
        result = view.pages if view is not None and view.pages else 1
        return result

    def _toggle_help_search(self) -> RouteDecision:
        """Toggle the help search and retain any current filter.

        Parameters: self - notes controller.
        Returns: the swallowed input decision.
        """
        self._help_search_active = not self._help_search_active
        self._help_page = 0
        self.log_entry("notes_mode.py_toggle_help_search", active=self._help_search_active, query=self._help_search_query)
        self._queue_help_update()
        result = (False, None, None)
        return result

    def _handle_help_search(self, event: InputEvent, shift_down: set[int], caps_lock: bool) -> RouteDecision:
        """Edit the help filter and queue the newest matching page.

        Parameters: self - controller; event - key event; shift_down - held Shift keys; caps_lock - Caps Lock state.
        Returns: the swallowed input decision.
        """
        code = event.code
        if code == HELP_KEYCODE:
            result = self._exit_help()
        elif code == ecodes.KEY_ESC and not self._help_search_query:
            result = self._toggle_help_search()
        else:
            if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
                self._help_search_active = False
            elif code == ecodes.KEY_ESC:
                self._help_search_query = ""
            elif code == ecodes.KEY_BACKSPACE:
                self._help_search_query = self._help_search_query[:-1]
            else:
                char = " " if code == ecodes.KEY_SPACE else self._resolve_char(code, shift_down, caps_lock)
                if char:
                    self._help_search_query += char
            self._help_page = 0
            self._queue_help_update()
            result = (False, None, None)
        return result

    def _handle_calendar(self, event: InputEvent) -> RouteDecision:
        """Navigate the calendar: arrows move month/year, c/Esc close."""
        code = event.code
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE, ecodes.KEY_C):
            return self._exit_calendar()
        if code == ecodes.KEY_LEFT:
            self._shift_calendar_month(-1)
        elif code == ecodes.KEY_RIGHT:
            self._shift_calendar_month(1)
        elif code == ecodes.KEY_UP:
            self._calendar_year -= 1
        elif code == ecodes.KEY_DOWN:
            self._calendar_year += 1
        else:
            return False, None, None
        self.overlay.update(self._render_calendar())
        return False, None, None
    def _handle_recurring(self, event: InputEvent) -> RouteDecision:
        """Navigate the recurring tab: ←/→ move a week, F3/Esc close.

        Args:
            event: The key press delivered while the recurring tab is open.

        Returns:
            A route decision; the tab always swallows the key.
        """
        code = event.code
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE, RECURRING_TAB_KEYCODE):
            return self._exit_recurring()
        if code == ecodes.KEY_LEFT:
            self._recurring_week_offset -= 1
        elif code == ecodes.KEY_RIGHT:
            self._recurring_week_offset += 1
        elif code == ecodes.KEY_HOME:
            self._recurring_week_offset = 0
        else:
            return False, None, None
        self.logger.info(
            "notes_mode.py:_handle_recurring.week",
            offset=self._recurring_week_offset,
        )
        self.overlay.update(self._render_recurring())
        return False, None, None
    def _handle_chain_pick(self, code: int) -> RouteDecision:
        """Handle a key while a picked-up note hovers for chaining.

        Args:
            code: The pressed key code.

        Returns:
            A route decision; every key is swallowed while hovering.
        """
        if code == ecodes.KEY_UP:
            self._move_up()
            self.overlay.update(self._render_view())
            return False, None, None
        if code == ecodes.KEY_DOWN:
            self._move_down()
            self.overlay.update(self._render_view())
            return False, None, None
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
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
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._chain_confirm()
        return False, None, None
    def _handle_retry_prompt(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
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
        if code == ecodes.KEY_ESC:
            self.log_entry(
                "notes_mode.py__retry_prompt_cancelled",
                note_id=self._retry_note_id,
            )
            self._retry_note_id = None
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._launch_retry()
        if self._retry_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_retry_prompt())
            return False, None, None
        char = " " if code == ecodes.KEY_SPACE else self._resolve_char(
            code, shift_down, caps_lock
        )
        if char:
            self._retry_editor.insert(char)
            self.overlay.update(self._render_retry_prompt())
        return False, None, None
    def _handle_compose(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        alt_down: bool,
        caps_lock: bool,
        meta_down: bool = False,
        left_ctrl_down: bool | None = None,
        right_ctrl_down: bool = False,
    ) -> RouteDecision:
        """Handle a key while composing a new note.

        Args:
            event: The pressed/autorepeated key event.
            shift_down: Shift keycodes currently held.
            ctrl_down: Whether Ctrl is held (word/line editing shortcuts).
            alt_down: Whether Alt is held for unrelated compose chords.
            caps_lock: Whether Caps Lock is toggled on.
            meta_down: Whether Super/Meta is held (Super+1-0 applies the agent
                preset in that slot to the draft, mirroring the browse list and
                inline text editor).
            left_ctrl_down: Whether Left Ctrl is held (project bank 1–10);
                omitted callers infer it from Ctrl/Right Ctrl.
            right_ctrl_down: Whether Right Ctrl is held (project bank 11–20).

        Returns:
            A route decision for the key.
        """
        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            # Shift+Enter inserts a real line break so multi-line notes are
            # composed and edited inline; plain Enter still saves, so the two
            # never collide.
            if shift_down:
                self._editor.insert("\n")
                self.logger.info("notes_mode.py:compose_newline")
                self.overlay.update(self._render_compose())
                return False, None, None
            # Alt+Enter saves exactly like Enter and then immediately runs the
            # browse list's Alt+Enter send on the note that was just written, so
            # a draft reaches an agent without a save/reopen/press-again detour.
            return self._save_compose(send_to_agent=alt_down)
        # Esc behaves like Enter: persist the draft (or edit) instead of
        # discarding it, so the user never loses the note being written.
        if code == ecodes.KEY_ESC:
            return self._save_compose()
        if ctrl_down and code in PRIORITY_KEYS:
            priority = PRIORITY_KEYS[code]
            self._compose_priority = (
                None if self._compose_priority == priority else priority
            )
            self.logger.info(
                "notes_mode.py:compose_priority",
                priority=self._compose_priority,
            )
            self.overlay.update(self._render_compose())
            return False, None, None
        if (
            ctrl_down
            and not alt_down
            and not shift_down
            and not meta_down
            and code == COMPOSE_PIN_KEYCODE
        ):
            self._compose_pinned = not self._compose_pinned
            self.logger.info(
                "notes_mode.py:compose_pin", pinned=self._compose_pinned
            )
            self.overlay.update(self._render_compose())
            return False, None, None
        if ctrl_down and code == ecodes.KEY_T:
            popup_kind = None
            if self._event_value is not None:
                if self._notify_before_value is None:
                    self._notify_before_value = timedelta(hours=1)
                    self._notify_before_field = 0
                    self._compose_notify = True
                    self._compose_time_focus = "notify_before"
                    popup_kind = "notify_before"
                    self.logger.info("notes_mode.py:compose_notify_before_added")
                else:
                    self._notify_before_value = None
                    self._notify_before_field = 0
                    self._compose_notify = True
                    self._recompute_compose_time_focus()
                    self.logger.info("notes_mode.py:compose_notify_before_removed")
            elif self._deadline_value is None:
                self._deadline_value = (
                    datetime.now().astimezone() + timedelta(hours=1)
                ).replace(second=0, microsecond=0)
                self._deadline_field = 0
                self._compose_notify = True
                self._compose_time_focus = "deadline"
                popup_kind = "deadline"
                self.logger.info(
                    "notes_mode.py:compose_deadline_added",
                    deadline=self._deadline_value.isoformat(),
                )
            else:
                self._deadline_value = None
                self._deadline_field = 0
                self._compose_notify = True
                self._recompute_compose_time_focus()
                self.logger.info("notes_mode.py:compose_deadline_removed")
            if popup_kind is not None:
                return self._open_date_editor_popup(popup_kind, origin="compose")
            self.overlay.update(self._render_compose())
            return False, None, None
        if ctrl_down and code == ecodes.KEY_Y:
            popup_kind = None
            if self._schedule_value is None:
                self._schedule_value = timedelta(hours=1)
                self._schedule_field = 0
                self._compose_time_focus = "schedule"
                popup_kind = "schedule"
                self.logger.info("notes_mode.py:compose_schedule_added")
            else:
                self._schedule_value = None
                self._schedule_field = 0
                self._recompute_compose_time_focus()
                self.logger.info("notes_mode.py:compose_schedule_removed")
            if popup_kind is not None:
                return self._open_date_editor_popup(popup_kind, origin="compose")
            self.overlay.update(self._render_compose())
            return False, None, None
        # Plain I remains ordinary note text. Ctrl+I opens the draft image
        # manager, avoiding a collision with typing "i" in the editor.
        if ctrl_down and code == ecodes.KEY_I:
            return self._open_images_for_compose()
        if ctrl_down and code == ecodes.KEY_V:
            if self._event_value is None:
                self._event_value = (
                    datetime.now().astimezone() + timedelta(hours=1)
                ).replace(second=0, microsecond=0)
                self._event_field = 0
                self._deadline_value = None
                self._deadline_field = 0
                self._compose_time_focus = "event"
                self.logger.info(
                    "notes_mode.py:compose_event_added",
                    event_date=self._event_value.isoformat(),
                )
                return self._open_date_editor_popup("event", origin="compose")
            else:
                self._event_value = None
                self._event_field = 0
                self._notify_before_value = None
                self._notify_before_field = 0
                self._recompute_compose_time_focus()
                self.logger.info("notes_mode.py:compose_event_removed")
            self.overlay.update(self._render_compose())
            return False, None, None
        # Ctrl+Shift+D flags the note being written as a recurring daily task
        # (moved off bare Ctrl+D, which now duplicates a selected note in the
        # browse list). The [DAILY] badge appears at the start of the compose
        # line; pressing it again clears the flag.
        if ctrl_down and shift_down and code == ecodes.KEY_D:
            self._compose_daily = not self._compose_daily
            self.logger.info(
                "notes_mode.py:compose_daily", daily=self._compose_daily
            )
            self.overlay.update(self._render_compose())
            return False, None, None
        # Bare Ctrl+D is a no-op swallow in compose mode: it must not type "d"
        # into the editor (the line editor would delete the char after the
        # caret), so it is consumed without doing anything.
        if ctrl_down and code == ecodes.KEY_D:
            return False, None, None
        if ctrl_down and code == ecodes.KEY_K:
            # Toggle autonomous night mode: when on, the launched/handed-off
            # agent is told to finish the work without asking the user any
            # architecture or approach questions.
            self._compose_night_mode = not self._compose_night_mode
            self.logger.info(
                "notes_mode.py:compose_night_mode",
                night_mode=self._compose_night_mode,
            )
            self.overlay.update(self._render_compose())
            return False, None, None
        if (
            ctrl_down
            and not alt_down
            and not shift_down
            and code == CANNOT_ONE_AGENT_KEYCODE
        ):
            # Toggle "cannot be done with one agent" on the draft: robot+stop
            # badge in the compose line; send-to-agent after save will confirm.
            # Blocked when the draft's project default already forces the mark.
            if self._project_cannot_one_agent(self._compose_project):
                return self._show_cannot_one_override_popup()
            self._compose_cannot_one_agent = not self._compose_cannot_one_agent
            self.logger.info(
                "notes_mode.py:compose_cannot_one_agent",
                cannot_one_agent=self._compose_cannot_one_agent,
            )
            self.overlay.update(self._render_compose())
            return False, None, None
        if ctrl_down and code == ecodes.KEY_P:
            return self._enter_project_menu("compose")
        if ctrl_down and code == ecodes.KEY_U:
            return self._enter_agent_preset_pick()
        # Alt+K / Alt+L fast-cycle the draft's agent model across every
        # provider, mirroring the browse-list shortcut, so the note being
        # written can change model/provider without opening the Ctrl+U preset
        # picker. The Alt requirement is explicit: plain k/l must keep typing
        # into the note text.
        if alt_down and code in (MODEL_CYCLE_BACK_KEYCODE, MODEL_CYCLE_FWD_KEYCODE):
            direction = "back" if code == MODEL_CYCLE_BACK_KEYCODE else "forward"
            return self._cycle_compose_model(direction)
        # Alt+Backspace clears the draft's agent model+provider in one press,
        # mirroring :meth:`_clear_selected_model` for the browse list. Plain
        # Backspace must keep deleting a character in the note text, so the Alt
        # requirement is explicit.
        if alt_down and code == MODEL_CLEAR_KEYCODE:
            return self._clear_compose_model()
        # Alt+I / Alt+O skip the draft's provider back/forward, mirroring the
        # browse-list shortcut and sharing its keycode constants so a future
        # remap changes both menus at once. Same explicit Alt requirement:
        # plain i/o must keep typing into the note text.
        if alt_down and code in (
            MODEL_PROVIDER_BACK_KEYCODE,
            MODEL_PROVIDER_FWD_KEYCODE,
        ):
            direction = (
                "back" if code == MODEL_PROVIDER_BACK_KEYCODE else "forward"
            )
            return self._skip_compose_provider(direction)
        # Alt+, / Alt+. nudge the draft's reasoning effort down/up one rung,
        # mirroring the browse-list shortcut. Same explicit Alt requirement:
        # plain comma/dot must keep typing into the note text.
        if alt_down and code in (
            REASONING_EFFORT_DOWN_KEYCODE,
            REASONING_EFFORT_UP_KEYCODE,
        ):
            direction = "down" if code == REASONING_EFFORT_DOWN_KEYCODE else "up"
            return self._nudge_compose_reasoning_effort(direction)
        if ctrl_down and shift_down and code == ecodes.KEY_G:
            return self._enter_tag_menu("compose")
        # Super+digit applies the agent preset in that slot to the draft,
        # mirroring the browse list and inline text editor so the model slot is
        # reachable the same way in every note-text context. Kept off Shift+digit
        # (which types "!" "@" …) and checked before the Ctrl/Alt digit slots so
        # a lone Super never falls through to project/tag assignment or typing.
        if (
            meta_down
            and not ctrl_down
            and not alt_down
            and code in _PROJECT_DIGIT_SLOTS
        ):
            return self._apply_compose_agent_preset_by_slot(_PROJECT_DIGIT_SLOTS[code])
        # Alt+digit quick-tags before the Ctrl+digit project assignment: both
        # share the number row, and a held Alt must not be swallowed into a
        # project slot (Ctrl+Alt+1 would also type "!" if editing). Mirrors the
        # browse-list Alt+digit quick-tag so the editor works the same way.
        if code in _ALT_DIGIT_SLOTS and alt_down:
            return self._assign_compose_tag_by_slot(_ALT_DIGIT_SLOTS[code])
        if ctrl_down and code in _PROJECT_DIGIT_SLOTS:
            # Left Ctrl → projects 1–10; Right Ctrl alone → 11–20; both → Left.
            left_ctrl = (
                ctrl_down and not right_ctrl_down
                if left_ctrl_down is None
                else left_ctrl_down
            )
            slot = project_quick_assign_slot(
                _PROJECT_DIGIT_SLOTS[code],
                left_ctrl_down=left_ctrl,
                right_ctrl_down=right_ctrl_down,
            )
            self.logger.info(
                "notes_mode.py:compose_project_slot_bank",
                digit_slot=_PROJECT_DIGIT_SLOTS[code],
                absolute_slot=slot,
                left_ctrl=left_ctrl,
                right_ctrl=right_ctrl_down,
            )
            return self._assign_compose_project_by_slot(slot)
        if ctrl_down and code == ecodes.KEY_N and (
            self._deadline_value is not None or self._notify_before_value is not None
        ):
            self._compose_notify = not self._compose_notify
            self.logger.info(
                "notes_mode.py:compose_notification",
                enabled=self._compose_notify,
            )
            self.overlay.update(self._render_compose())
            return False, None, None
        if alt_down and code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            direction = -1 if code == ecodes.KEY_LEFT else 1
            focus = self._compose_time_focus
            if focus == "notify_before" and self._notify_before_value is not None:
                self._notify_before_field = (
                    self._notify_before_field + direction
                ) % len(self._notify_before_fields)
            elif focus == "event" and self._event_value is not None:
                self._event_field = (
                    self._event_field + direction
                ) % len(self._event_fields)
            elif focus == "deadline" and self._deadline_value is not None:
                self._deadline_field = (
                    self._deadline_field + direction
                ) % len(self._deadline_fields)
            elif focus == "schedule" and self._schedule_value is not None:
                self._schedule_field = (
                    self._schedule_field + direction
                ) % len(self._schedule_fields)
            self.overlay.update(self._render_compose())
            return False, None, None
        if alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            amount = 1 if code == ecodes.KEY_UP else -1
            focus = self._compose_time_focus
            if focus == "notify_before" and self._notify_before_value is not None:
                field = self._notify_before_fields[self._notify_before_field]
                self._notify_before_value = self._adjust_notify_before_duration(
                    self._notify_before_value, field, amount
                )
                self.logger.info(
                    "notes_mode.py:compose_notify_before_adjusted",
                    field=field,
                    minute_step=NOTIFY_BEFORE_MINUTE_STEP,
                    notify_before=str(self._notify_before_value),
                )
            elif focus == "event" and self._event_value is not None:
                field = self._event_fields[self._event_field]
                self._event_value = self._adjust_datetime(
                    self._event_value, field, amount
                )
                self.logger.info(
                    "notes_mode.py:compose_event_adjusted",
                    field=field,
                    event_date=self._event_value.isoformat(),
                )
            elif focus == "deadline" and self._deadline_value is not None:
                field = self._deadline_fields[self._deadline_field]
                self._deadline_value = self._adjust_datetime(
                    self._deadline_value, field, amount
                )
                self.logger.info(
                    "notes_mode.py:compose_deadline_adjusted",
                    field=field,
                    deadline=self._deadline_value.isoformat(),
                )
            elif focus == "schedule" and self._schedule_value is not None:
                field = self._schedule_fields[self._schedule_field]
                self._schedule_value = self._adjust_duration(
                    self._schedule_value, field, amount
                )
                self.logger.info(
                    "notes_mode.py:compose_schedule_adjusted",
                    field=field,
                    schedule=str(self._schedule_value),
                )
            self.overlay.update(self._render_compose())
            return False, None, None
        # Up/Down move the caret between lines of a multi-line note. At the
        # first line (Up) or last line (Down) the editor reports the move as
        # unhandled, so the arrow falls through to peeking the saved notes list
        # while the current draft is held for return — preserving the peek
        # gesture for single-line notes.
        if code in (ecodes.KEY_DOWN, ecodes.KEY_UP) and not ctrl_down:
            if self._editor.apply_editing_key(code, ctrl_down):
                self.overlay.update(self._render_compose())
                return False, None, None
            return self._browse_from_compose(from_top=code == ecodes.KEY_DOWN)
        if self._editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_compose())
            return False, None, None
        if not ctrl_down:
            char = self._resolve_char(code, shift_down, caps_lock)
            if char:
                self._editor.insert(char)
                self.overlay.update(self._render_compose())
        return False, None, None
    def _handle_filter(
        self, event: InputEvent, shift_down: set[int]
    ) -> RouteDecision:
        """Route keys inside the unified filter menu."""
        code = event.code
        category, _label = _FILTER_CATEGORY_LABELS[self._filter_category]
        rows = self._filter_rows_for_category(category)
        last = max(len(rows) - 1, 0)
        if code == ecodes.KEY_TAB:
            if shift_down:
                self._filter_category = (
                    len(_FILTER_CATEGORY_LABELS) - 1
                    if self._filter_category <= 0
                    else self._filter_category - 1
                )
            else:
                self._filter_category = (
                    0
                    if self._filter_category >= len(_FILTER_CATEGORY_LABELS) - 1
                    else self._filter_category + 1
                )
            self._filter_cursor = 0
            self.overlay.update(self._render_filter())
            return False, None, None
        if code == ecodes.KEY_UP:
            self._filter_cursor = last if self._filter_cursor <= 0 else self._filter_cursor - 1
            self.overlay.update(self._render_filter())
            return False, None, None
        if code == ecodes.KEY_DOWN:
            self._filter_cursor = 0 if self._filter_cursor >= last else self._filter_cursor + 1
            self.overlay.update(self._render_filter())
            return False, None, None
        if code == ecodes.KEY_SPACE:
            if self._filter_cursor < len(rows):
                row_id, _name, kind = rows[self._filter_cursor]
                self._toggle_filter_row(category, row_id, kind)
            self.overlay.update(self._render_filter())
            return False, None, None
        if code in _PROJECT_DIGIT_SLOTS and category in ("projects", "groups", "tags"):
            slot = _PROJECT_DIGIT_SLOTS[code]
            # rows[0] = clear, rows[1] = none (untagged); items follow.
            items = rows[2:]
            if slot < len(items):
                row_id, _name, kind = items[slot]
                self._toggle_filter_row(category, row_id, kind, ensure_present=True)
                return self._apply_filters()
            return False, None, None
        if code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            if self._filter_cursor < len(rows):
                row_id, _name, kind = rows[self._filter_cursor]
                if kind == "clear":
                    self._set_filter_for_category(category, set(), draft=True)
                else:
                    self._toggle_filter_row(category, row_id, kind, ensure_present=True)
            return self._apply_filters()
        if code == ecodes.KEY_DELETE:
            return self._clear_all_filters()
        if code == ecodes.KEY_ESC:
            return self._apply_filters()
        if code in (ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        return False, None, None
    def _handle_group(self, event: InputEvent) -> RouteDecision:
        """Route keys inside the group management submenu."""
        code = event.code
        if code == ecodes.KEY_UP and self._groups:
            last_group = len(self._groups) - 1
            self._group_cursor = (
                last_group if self._group_cursor <= 0 else self._group_cursor - 1
            )
            self.overlay.update(self._render_group_menu())
            return False, None, None
        if code == ecodes.KEY_DOWN and self._groups:
            last_group = len(self._groups) - 1
            self._group_cursor = (
                0 if self._group_cursor >= last_group else self._group_cursor + 1
            )
            self.overlay.update(self._render_group_menu())
            return False, None, None
        if code == ecodes.KEY_A:
            return self._enter_group_config(None)
        if code == ecodes.KEY_E and self._groups:
            return self._enter_group_config(self._groups[self._group_cursor].id)
        if (
            code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            and self._groups
        ):
            return self._enter_group_members(self._groups[self._group_cursor].id)
        if code == ecodes.KEY_DELETE and self._groups:
            return self._delete_selected_group()
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_group_menu()
        return False, None, None
    def _handle_group_config(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Route keys inside the group name editor."""
        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._save_group_config()
        if code == ecodes.KEY_ESC:
            # Esc commits the edit like Enter, then leaves; an unsavable
            # (blank-name) draft still exits cleanly instead of trapping.
            self._save_group_config()
            if self.mode == "group_config":
                self.mode = "group"
                self.overlay.update(self._render_group_menu())
            return False, None, None
        if code == ecodes.KEY_LEFT and not ctrl_down:
            # Plain Left still backs out to the group submenu without saving;
            # Ctrl+Left falls through to the LineEditor for word-left motion.
            self.mode = "group"
            self.overlay.update(self._render_group_menu())
            return False, None, None
        if self._group_name_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_group_config())
            return False, None, None
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None:
            self._group_name_editor.insert(char)
            self.overlay.update(self._render_group_config())
        return False, None, None
    def _handle_dispatch_skills(self, event: InputEvent) -> RouteDecision:
        """Route keys inside the dispatchable-skill picker.

        ↑↓ move, space/→ toggle the highlighted skill (pick order is preserved
        so the prompt lists skills in the order the user chose them), Enter
        saves the selection onto the note, and Esc/←/Backspace discard it. Both
        exits return to the browse view.

        Args:
            event: Key-down event to route.

        Returns:
            A no-consume route decision.
        """
        code = event.code
        rows = len(self._dispatch_skill_catalog)
        if code == ecodes.KEY_UP and rows:
            last = rows - 1
            self._dispatch_skill_cursor = (
                last
                if self._dispatch_skill_cursor <= 0
                else self._dispatch_skill_cursor - 1
            )
            self.overlay.update(self._render_dispatch_skills())
            return False, None, None
        if code == ecodes.KEY_DOWN and rows:
            last = rows - 1
            self._dispatch_skill_cursor = (
                0
                if self._dispatch_skill_cursor >= last
                else self._dispatch_skill_cursor + 1
            )
            self.overlay.update(self._render_dispatch_skills())
            return False, None, None
        if code in (ecodes.KEY_SPACE, ecodes.KEY_RIGHT) and rows:
            name = self._dispatch_skill_catalog[self._dispatch_skill_cursor].name
            if name in self._dispatch_skill_picked:
                self._dispatch_skill_picked.remove(name)
            else:
                self._dispatch_skill_picked.append(name)
            self.overlay.update(self._render_dispatch_skills())
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._save_dispatch_skills()
        if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
            return self._cancel_dispatch_skills()
        return False, None, None
    def _handle_dispatch_prompt(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool = False,
        caps_lock: bool = False,
    ) -> RouteDecision:
        """Route keys inside the note-less dispatch-run picker.

        ↑↓ move the row cursor and Space toggles the highlighted row, so the
        two stages (skills, then projects) are multi-select. Shift+↑/↓ toggles
        the current row *and* steps, which is how contiguous ranges are picked
        without leaving the home row. Because the same overlay also hosts a
        free-text context line, plain characters type into it and ←/→ (plus
        Home/End, Ctrl+←/→ for word motion) drive the text caret — stage
        navigation is Enter (forward) and Esc (back) only. Shift+Space types a
        literal space so the toggle key stays available.

        Args:
            event: Key-down event to route.
            shift_down: Shift keycodes currently held.
            ctrl_down: Whether Ctrl is held (word-wise caret motion).
            caps_lock: Whether Caps Lock is active (character resolution).

        Returns:
            A no-consume route decision.
        """
        code = event.code
        shift = bool(shift_down)
        rows = self._dispatch_prompt_row_count()
        if code == ecodes.KEY_ESC:
            if self._dispatch_prompt_stage == "projects":
                # Step back to the skill stage with the picks intact.
                self._dispatch_prompt_stage = "skills"
                self._dispatch_prompt_cursor = 0
                self.overlay.update(self._render_dispatch_prompt())
                return False, None, None
            scoped = self._dispatch_prompt_scoped
            self.log_entry(
                "notes_mode.py__cancel_dispatch_prompt",
                skills=list(self._dispatch_prompt_skills),
                projects=len(self._dispatch_prompt_projects),
                scoped=scoped,
            )
            self._clear_dispatch_prompt()
            if scoped and self._projects:
                # Scoped runs are entered from the project submenu, so Esc
                # hands the user back there instead of the browse list.
                self.mode = "project"
                self.overlay.update(self._render_project_menu())
                return False, None, None
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._advance_dispatch_prompt()
        if code == ecodes.KEY_UP and rows:
            if shift:
                self._toggle_dispatch_prompt_row()
            self._dispatch_prompt_cursor = (
                rows - 1
                if self._dispatch_prompt_cursor <= 0
                else self._dispatch_prompt_cursor - 1
            )
            self.overlay.update(self._render_dispatch_prompt())
            return False, None, None
        if code == ecodes.KEY_DOWN and rows:
            if shift:
                self._toggle_dispatch_prompt_row()
            self._dispatch_prompt_cursor = (
                0
                if self._dispatch_prompt_cursor >= rows - 1
                else self._dispatch_prompt_cursor + 1
            )
            self.overlay.update(self._render_dispatch_prompt())
            return False, None, None
        if code == ecodes.KEY_TAB and rows:
            # Tab also toggles: a familiar "check this one" key that never
            # collides with the free-text line.
            self._toggle_dispatch_prompt_row()
            self.overlay.update(self._render_dispatch_prompt())
            return False, None, None
        if code == ecodes.KEY_SPACE and not shift and rows:
            self._toggle_dispatch_prompt_row()
            self.overlay.update(self._render_dispatch_prompt())
            return False, None, None
        # -- free-text context line ---------------------------------------
        # The same LineEditor the command and compose overlays use, so caret
        # motion and the readline deletions behave identically here.
        if self._dispatch_prompt_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_dispatch_prompt())
            return False, None, None
        char = (
            " "
            if code == ecodes.KEY_SPACE
            else self._resolve_char(code, shift_down, caps_lock)
        )
        if char:
            self._dispatch_prompt_editor.insert(char)
            self.overlay.update(self._render_dispatch_prompt())
        return False, None, None
    def _handle_group_members(self, event: InputEvent) -> RouteDecision:
        """Route keys inside the group project membership picker."""
        code = event.code
        rows = len(self._projects)
        if code == ecodes.KEY_UP and self._projects:
            last = rows - 1
            self._group_member_cursor = (
                last if self._group_member_cursor <= 0 else self._group_member_cursor - 1
            )
            self.overlay.update(self._render_group_members())
            return False, None, None
        if code == ecodes.KEY_DOWN and self._projects:
            last = rows - 1
            self._group_member_cursor = (
                0 if self._group_member_cursor >= last else self._group_member_cursor + 1
            )
            self.overlay.update(self._render_group_members())
            return False, None, None
        if code == ecodes.KEY_SPACE and self._projects and self._group_members_id:
            project = self._projects[self._group_member_cursor]
            self.store.toggle_group_project(self._group_members_id, project.id)
            self._groups = self.store.read_groups()
            self.overlay.update(self._render_group_members())
            return False, None, None
        if (
            code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            and self._projects
            and self._group_members_id
        ):
            project = self._projects[self._group_member_cursor]
            self.store.toggle_group_project(self._group_members_id, project.id)
            self._groups = self.store.read_groups()
            self.overlay.update(self._render_group_members())
            return False, None, None
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.mode = "group"
            self.overlay.update(self._render_group_menu())
            return False, None, None
        return False, None, None
    def _handle_tag(self, event: InputEvent, alt_down: bool) -> RouteDecision:
        """Route keys inside the tag selector submenu.

        ↑/↓ move the selector, Alt+↑/↓ reorder the list (renumbering the
        quick-assign slots), →/Enter toggle the tag on the note, 1-9/0 toggle by
        slot number, a adds a new tag, e edits the selected one, Del/Backspace
        delete the highlighted tag (and untag every note), and ←/Esc go back
        without changes. Tags reuse the project submenu's colour component, so
        there is no separate repo option.
        """
        code = event.code
        page_count = _slot_page_count(len(self._tags))
        # Alt+←/→ pages the quick-assign slots when the tag list overflows one
        # page; it runs before the plain ←/Esc back handler so a held Alt never
        # leaves the submenu. Cycling wraps and parks the selector on the first
        # row of the new page. (Alt+↑/↓ stays reserved for reordering below.)
        if (
            alt_down
            and code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT)
            and page_count > 1
        ):
            step = -1 if code == ecodes.KEY_LEFT else 1
            self._tag_page = (self._tag_page + step) % page_count
            self._tag_cursor = min(
                self._tag_page * _SLOT_PAGE_SIZE, len(self._tags) - 1
            )
            self.overlay.update(self._render_tag_menu())
            return False, None, None
        if alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN) and self._tags:
            moved = self._tags[self._tag_cursor]
            offset = -1 if code == ecodes.KEY_UP else 1
            self._tags = self.store.move_tag(moved.id, offset)
            self._tag_cursor = next(
                (i for i, t in enumerate(self._tags) if t.id == moved.id), 0
            )
            self._tag_page = _slot_page_for_index(self._tag_cursor)
            self.overlay.update(self._render_tag_menu())
            return False, None, None
        if code == ecodes.KEY_UP and self._tags:
            last_tag = len(self._tags) - 1
            self._tag_cursor = last_tag if self._tag_cursor <= 0 else self._tag_cursor - 1
            self._tag_page = _slot_page_for_index(self._tag_cursor)
            self.overlay.update(self._render_tag_menu())
            return False, None, None
        if code == ecodes.KEY_DOWN and self._tags:
            last_tag = len(self._tags) - 1
            self._tag_cursor = 0 if self._tag_cursor >= last_tag else self._tag_cursor + 1
            self._tag_page = _slot_page_for_index(self._tag_cursor)
            self.overlay.update(self._render_tag_menu())
            return False, None, None
        if code == ecodes.KEY_A:
            return self._enter_tag_config(None)
        if code == ecodes.KEY_E and self._tags:
            return self._enter_tag_config(self._tags[self._tag_cursor].id)
        if code in _ALT_DIGIT_SLOTS:
            index = self._tag_page * _SLOT_PAGE_SIZE + _ALT_DIGIT_SLOTS[code]
            if index < len(self._tags):
                return self._toggle_tag(self._tags[index].id)
            return False, None, None
        if (
            code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            and self._tags
        ):
            return self._toggle_tag(self._tags[self._tag_cursor].id)
        # Delete alone removes the highlighted tag definition; Backspace backs
        # out of the submenu like Left/Esc. This matches every sibling submenu
        # (project, group, repo, worktree, agent presets) where Backspace is a
        # non-destructive "back" — the tag menu previously deleted on Backspace,
        # so a user backing out as usual would silently drop a tag.
        if code == ecodes.KEY_DELETE:
            return self._delete_selected_tag()
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_tag_menu()
        return False, None, None
    def _handle_tag_config(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Route keys inside the tag config submenu.

        Reuses the project config component verbatim (name field + R/G/B color
        fields, r rerolls all three channels) so tags and projects share one
        colour picker. The only difference is the persisted store call
        (``add_tag``/``update_tag`` instead of ``add_project``/``update_project``),
        and that tags have no git-repository binding, so there is no repo key.
        """
        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._save_tag_config()
        if code == ecodes.KEY_ESC:
            # Esc commits the edit like Enter, then leaves; an unsavable
            # (blank-name) draft still exits cleanly instead of trapping.
            self._save_tag_config()
            if self.mode == "tag_config":
                self.mode = "tag"
                self.overlay.update(self._render_tag_menu())
            return False, None, None
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            step = -1 if code == ecodes.KEY_UP else 1
            self._tag_field = (self._tag_field + step) % len(_PROJECT_CONFIG_FIELDS)
            self.overlay.update(self._render_tag_config())
            return False, None, None
        if self._tag_field == 0:
            if self._tag_name_editor.apply_editing_key(code, ctrl_down):
                self.overlay.update(self._render_tag_config())
                return False, None, None
            char = self._resolve_char(code, shift_down, caps_lock)
            if char is not None:
                self._tag_name_editor.insert(char)
                self.overlay.update(self._render_tag_config())
            return False, None, None
        if code == ecodes.KEY_R:
            self._tag_color = [random.randint(0, 255) for _ in range(3)]
            self.log_entry(
                "notes_mode.py__randomize_tag_color",
                color=_color_hex(tuple(self._tag_color)),
            )
            self.overlay.update(self._render_tag_config())
            return False, None, None
        channel = self._tag_field - 1
        value = self._tag_color[channel]
        if code == ecodes.KEY_LEFT:
            self._tag_color[channel] = (value - 1) % 256
        elif code == ecodes.KEY_RIGHT:
            self._tag_color[channel] = (value + 1) % 256
        elif code == ecodes.KEY_BACKSPACE:
            self._tag_color[channel] = value // 10
        else:
            char = self._resolve_char(code, shift_down, caps_lock)
            if char is not None and char.isdigit():
                appended = value * 10 + int(char)
                self._tag_color[channel] = (
                    appended if appended <= 255 else int(char)
                )
        self.overlay.update(self._render_tag_config())
        return False, None, None
    def _handle_project_repo(self, event: InputEvent) -> RouteDecision:
        """Route keys inside the repository picker.

        ↑/↓ move the selector, →/Enter tag the project with the highlighted
        repository, Del clears the tag, and ←/Esc/Backspace return to the
        project menu without changes.
        """
        code = event.code
        if code == ecodes.KEY_UP and self._repo_choices:
            last_repo = len(self._repo_choices) - 1
            self._repo_cursor = last_repo if self._repo_cursor <= 0 else self._repo_cursor - 1
            self.overlay.update(self._render_project_repo())
            return False, None, None
        if code == ecodes.KEY_DOWN and self._repo_choices:
            last_repo = len(self._repo_choices) - 1
            self._repo_cursor = 0 if self._repo_cursor >= last_repo else self._repo_cursor + 1
            self.overlay.update(self._render_project_repo())
            return False, None, None
        if (
            code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            and self._repo_choices
            and self._repo_project_id is not None
        ):
            chosen = os.path.join(
                self.projects_root, self._repo_choices[self._repo_cursor]
            )
            self.store.set_project_path(self._repo_project_id, chosen)
            return self._leave_project_repo()
        if code == ecodes.KEY_DELETE and self._repo_project_id is not None:
            self.store.set_project_path(self._repo_project_id, None)
            return self._leave_project_repo()
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_project_repo()
        return False, None, None
    def _handle_commit_log(self, event: InputEvent) -> RouteDecision:
        """Route keys inside the commit log.

        ↑/↓ scroll the rows, r re-reads the checkout, and ←/Esc/Backspace
        return to the project menu. The view is read-only: no key here can
        touch the repository.
        """
        code = event.code
        rows = self._commit_log.commits if self._commit_log else ()
        if code == ecodes.KEY_UP and rows:
            last = len(rows) - 1
            self._commit_log_cursor = (
                last if self._commit_log_cursor <= 0 else self._commit_log_cursor - 1
            )
            self.overlay.update(self._render_commit_log())
            return False, None, None
        if code == ecodes.KEY_DOWN and rows:
            last = len(rows) - 1
            self._commit_log_cursor = (
                0 if self._commit_log_cursor >= last else self._commit_log_cursor + 1
            )
            self.overlay.update(self._render_commit_log())
            return False, None, None
        if code == ecodes.KEY_R and not self._commit_log_pending:
            self._commit_log_message = ""
            self._start_commit_log_read()
            self.overlay.update(self._render_commit_log())
            return False, None, None
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_commit_log()
        return False, None, None
    def _handle_worktree_diff(
        self,
        event: InputEvent,
        ctrl_down: bool = False,
        left_ctrl_down: bool | None = None,
        right_ctrl_down: bool = False,
    ) -> RouteDecision:
        """Route keys inside the Alt+W worktree-diff breakdown.

        ↑/↓ scroll the checkout rows, ``a`` opens the shared agent selector to
        start a new instance inside the highlighted checkout, the number row
        toggles the project the breakdown is filtered to, r clears the filter
        back to every project,
        Ctrl+R re-reads the cached summaries, and ←/Esc/Backspace return to the
        browse list. Digit banks match the main notes menu: a plain digit (or
        Left Ctrl+digit) picks projects 1–10 on the current slot page and Right
        Ctrl+digit picks the following ten, so the second page is reachable
        without paging; Ctrl+←/→ still pages when more than ten projects exist.
        The view is read-only.

        Args:
            event: The key-down event to route.
            ctrl_down: Whether either Ctrl is held; it selects refresh and
                paging instead of the plain filter keys.
            left_ctrl_down: Whether Left Ctrl is held (project bank 1–10);
                ``None`` derives it from ``ctrl_down``/``right_ctrl_down``.
            right_ctrl_down: Whether Right Ctrl is held (project bank 11–20).

        Returns:
            A route decision; every handled key is swallowed.
        """
        code = event.code
        rows = self._worktree_diff_rows
        projects = self._worktree_diff_projects
        if ctrl_down and code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
            page_count = _slot_page_count(len(projects))
            if page_count > 1:
                step = -1 if code == ecodes.KEY_LEFT else 1
                self._worktree_diff_page = (self._worktree_diff_page + step) % page_count
                self.overlay.update(self._render_worktree_diff())
            return False, None, None
        if code in _PROJECT_DIGIT_SLOTS:
            # Plain digit and Left Ctrl+digit → the ten slots on the current
            # page; Right Ctrl alone → the following ten, mirroring the browse
            # list's project banks.
            left_ctrl = (
                ctrl_down and not right_ctrl_down
                if left_ctrl_down is None
                else left_ctrl_down
            )
            slot = project_quick_assign_slot(
                _PROJECT_DIGIT_SLOTS[code],
                left_ctrl_down=left_ctrl,
                right_ctrl_down=right_ctrl_down,
            )
            index = self._worktree_diff_page * _SLOT_PAGE_SIZE + slot
            self.logger.info(
                "notes_mode.py:worktree_diff_slot_bank",
                digit_slot=_PROJECT_DIGIT_SLOTS[code],
                absolute_index=index,
                left_ctrl=left_ctrl,
                right_ctrl=right_ctrl_down,
            )
            return self._toggle_worktree_diff_filter(index)
        if code == ecodes.KEY_UP and rows:
            last = len(rows) - 1
            self._worktree_diff_cursor = (
                last
                if self._worktree_diff_cursor <= 0
                else self._worktree_diff_cursor - 1
            )
            self.overlay.update(self._render_worktree_diff())
            return False, None, None
        if code == ecodes.KEY_DOWN and rows:
            last = len(rows) - 1
            self._worktree_diff_cursor = (
                0
                if self._worktree_diff_cursor >= last
                else self._worktree_diff_cursor + 1
            )
            self.overlay.update(self._render_worktree_diff())
            return False, None, None
        if code == ecodes.KEY_A and not ctrl_down:
            # a → launch a new agent instance inside the highlighted checkout.
            return self._enter_worktree_diff_agent_menu()
        if code == ecodes.KEY_R:
            # Plain r widens back to every project; Ctrl+R re-reads the cache.
            if not ctrl_down:
                self._worktree_diff_filter = set()
                self._worktree_diff_cursor = 0
            self._collect_worktree_diff_rows()
            self.overlay.update(self._render_worktree_diff())
            return False, None, None
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_worktree_diff_menu()
        return False, None, None
    def _handle_note_worktree(self, event: InputEvent) -> RouteDecision:
        """Route keys inside the worktree picker.

        ↑/↓ move the selector, →/Enter assign the highlighted worktree to the
        note, Del clears the assignment, and ←/Esc/Backspace return to the
        browse list without changes.
        """
        code = event.code
        if code == ecodes.KEY_UP and self._worktree_choices:
            last = len(self._worktree_choices) - 1
            self._worktree_cursor = (
                last if self._worktree_cursor <= 0 else self._worktree_cursor - 1
            )
            self.overlay.update(self._render_note_worktree())
            return False, None, None
        if code == ecodes.KEY_DOWN and self._worktree_choices:
            last = len(self._worktree_choices) - 1
            self._worktree_cursor = (
                0 if self._worktree_cursor >= last else self._worktree_cursor + 1
            )
            self.overlay.update(self._render_note_worktree())
            return False, None, None
        if (
            code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            and self._worktree_choices
        ):
            chosen = self._worktree_choices[self._worktree_cursor][0]
            return self._assign_note_worktree(chosen)
        if code == ecodes.KEY_DELETE:
            return self._assign_note_worktree(None)
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_note_worktree()
        return False, None, None
    def _handle_transfer(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
        *,
        alt_down: bool = False,
    ) -> RouteDecision:
        """Route keys inside the transfer overlay.

        Parameters: self - controller; event - evdev event; shift_down - held Shift keys; ctrl_down - Ctrl state; caps_lock - Caps Lock state; alt_down - Alt state.
        Returns: the input routing decision.
        """
        code = event.code
        if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
            return self._leave_transfer_mode()
        # Model / provider / effort chords — same bindings as the browse list
        # so users retune the receiving agent without leaving transfer mode.
        if alt_down and code in (MODEL_CYCLE_BACK_KEYCODE, MODEL_CYCLE_FWD_KEYCODE):
            direction = (
                "back" if code == MODEL_CYCLE_BACK_KEYCODE else "forward"
            )
            self._cycle_selected_model(direction)
            return self._stay_in_transfer_after_model_edit()
        if alt_down and code == MODEL_CLEAR_KEYCODE:
            self._clear_selected_model()
            return self._stay_in_transfer_after_model_edit()
        if alt_down and code in (
            MODEL_PROVIDER_BACK_KEYCODE,
            MODEL_PROVIDER_FWD_KEYCODE,
        ):
            direction = (
                "back"
                if code == MODEL_PROVIDER_BACK_KEYCODE
                else "forward"
            )
            self._skip_selected_provider(direction)
            return self._stay_in_transfer_after_model_edit()
        if alt_down and code in (
            REASONING_EFFORT_DOWN_KEYCODE,
            REASONING_EFFORT_UP_KEYCODE,
        ):
            direction = (
                "down"
                if code == REASONING_EFFORT_DOWN_KEYCODE
                else "up"
            )
            self._nudge_selected_reasoning_effort(direction)
            return self._stay_in_transfer_after_model_edit()
        if code == ecodes.KEY_UP and self._worktree_choices:
            last = len(self._worktree_choices) - 1
            self._worktree_cursor = (
                last if self._worktree_cursor <= 0 else self._worktree_cursor - 1
            )
            self.overlay.update(self._render_transfer())
            return False, None, None
        if code == ecodes.KEY_DOWN and self._worktree_choices:
            last = len(self._worktree_choices) - 1
            self._worktree_cursor = (
                0 if self._worktree_cursor >= last else self._worktree_cursor + 1
            )
            self.overlay.update(self._render_transfer())
            return False, None, None
        # The configured compact key applies only to in-progress transfers.
        if code == TRANSFER_COMPACT_TOGGLE_KEYCODE and self._transfer_section == "in_progress":
            self._transfer_compact = not self._transfer_compact
            self.log_entry(
                "notes_mode.py__transfer_compact_toggle",
                compact=self._transfer_compact,
            )
            self.overlay.update(self._render_transfer())
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._confirm_transfer()
        if self._transfer_editor.apply_editing_key(code, ctrl_down):
            self._refresh_transfer_token_estimate_from_prompt()
            self.overlay.update(self._render_transfer())
            return False, None, None
        char = " " if code == ecodes.KEY_SPACE else self._resolve_char(
            code, shift_down, caps_lock
        )
        if char:
            self._transfer_editor.insert(char)
            self._refresh_transfer_token_estimate_from_prompt()
            self.overlay.update(self._render_transfer())
        return False, None, None
    def _handle_agent_untagged_confirmation(
        self, event, alt_down: bool = False
    ) -> RouteDecision:
        """Resolve or cancel a pending send-untagged-note-to-agent confirmation.

        Args:
            event: The pressed key while the confirmation prompt is shown.
            alt_down: Whether Alt is held — Alt+Enter sends the note straight
                into the uncategorized folder shown in the prompt (no project
                picker), and Alt+R opens a folder chooser to change it.

        Returns:
            A swallow decision; Enter opens the agent project picker for the
            armed note, Alt+Enter sends to the uncategorized folder, Alt+R
            re-picks that folder, Esc/Backspace restores the browse list
            untouched.
        """
        code = event.code
        pending = self._pending_agent_untagged
        if alt_down and code == ecodes.KEY_R:
            return self._change_agent_untagged_folder()
        if alt_down and code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._send_agent_untagged_to_folder()
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            self._pending_agent_untagged = None
            self._hide_confirm_popup()
            note_id = pending["id"] if pending is not None else None
            self.log_entry(
                "notes_mode.py__confirm_agent_untagged_send", note_id=note_id
            )
            return self._enter_agent_project_picker(note_id)
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry("notes_mode.py__cancel_agent_untagged_send")
            self._pending_agent_untagged = None
            self._hide_confirm_popup()
            self.overlay.update(self._render_view())
            return False, None, None
        return False, None, None
    def _handle_model_catalog(self, event: InputEvent) -> RouteDecision:
        """Handle provider/model enablement keys in the Ctrl+Shift+M editor."""
        code = event.code
        if self._model_catalog_stage == "harness":
            rows = self._model_catalog_harness_rows()
            if code == ecodes.KEY_UP and rows:
                self._model_catalog_harness_cursor = (
                    self._model_catalog_harness_cursor - 1
                ) % len(rows)
            elif code == ecodes.KEY_DOWN and rows:
                self._model_catalog_harness_cursor = (
                    self._model_catalog_harness_cursor + 1
                ) % len(rows)
            elif code in (ecodes.KEY_ENTER, ecodes.KEY_RIGHT) and rows:
                self._model_catalog_harness = rows[
                    self._model_catalog_harness_cursor
                ][1]
                self._model_catalog_stage = "models"
                self._model_catalog_model_cursor = 0
                self.log_entry(
                    "notes_mode.py__model_catalog_select_harness",
                    harness=self._model_catalog_harness,
                )
            elif code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
                self.mode = "view"
                self.overlay.update(self._render_view())
                return False, None, None
            self.overlay.update(self._render_model_catalog())
            return False, None, None

        rows = self._model_catalog_model_rows()
        if code == ecodes.KEY_UP and rows:
            self._model_catalog_model_cursor = (
                self._model_catalog_model_cursor - 1
            ) % len(rows)
        elif code == ecodes.KEY_DOWN and rows:
            self._model_catalog_model_cursor = (
                self._model_catalog_model_cursor + 1
            ) % len(rows)
        elif code == ecodes.KEY_SPACE and rows:
            option = rows[self._model_catalog_model_cursor]
            enabled = not self.model_catalog_preferences.is_enabled(
                self._model_catalog_harness or "", option.model_id
            )
            self.model_catalog_preferences.set_enabled(
                self._model_catalog_harness or "", option.model_id, enabled, rows
            )
            self.log_entry(
                "notes_mode.py__model_catalog_toggle",
                harness=self._model_catalog_harness,
                model=option.model_id,
                enabled=enabled,
            )
            self._queue_model_catalog_save()
        elif code == ecodes.KEY_A:
            self.model_catalog_preferences.set_all(
                self._model_catalog_harness or "", True, rows
            )
            self.log_entry(
                "notes_mode.py__model_catalog_enable_all",
                harness=self._model_catalog_harness,
            )
            self._queue_model_catalog_save()
        elif code == ecodes.KEY_N:
            self.model_catalog_preferences.set_all(
                self._model_catalog_harness or "", False, rows
            )
            self.log_entry(
                "notes_mode.py__model_catalog_disable_all",
                harness=self._model_catalog_harness,
            )
            self._queue_model_catalog_save()
        elif code == ecodes.KEY_R:
            self._start_model_catalog_refresh()
        elif code in (ecodes.KEY_ENTER, ecodes.KEY_RIGHT):
            self._model_catalog_stage = "harness"
            self._model_catalog_harness = None
            self._model_catalog_harness_cursor = 0
        elif code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
            self._model_catalog_stage = "harness"
            self._model_catalog_harness = None
            self._model_catalog_harness_cursor = 0
        self.overlay.update(self._render_model_catalog())
        return False, None, None
    def _handle_agent_preset_pick(self, event: InputEvent) -> RouteDecision:
        """Apply a selected preset to the draft without writing notes yet."""
        code = event.code
        if code == ecodes.KEY_UP and self._agent_presets:
            self._agent_preset_cursor = (self._agent_preset_cursor - 1) % len(self._agent_presets)
        elif code == ecodes.KEY_DOWN and self._agent_presets:
            self._agent_preset_cursor = (self._agent_preset_cursor + 1) % len(self._agent_presets)
        elif code in (ecodes.KEY_ENTER, ecodes.KEY_RIGHT) and self._agent_presets:
            self._apply_compose_agent_preset(self._agent_presets[self._agent_preset_cursor])
            self.mode = "compose"
            self.overlay.update(self._render_compose())
            return False, None, None
        elif code in _PROJECT_DIGIT_SLOTS and _PROJECT_DIGIT_SLOTS[code] < len(self._agent_presets):
            self._apply_compose_agent_preset(self._agent_presets[_PROJECT_DIGIT_SLOTS[code]])
            self.mode = "compose"
            self.overlay.update(self._render_compose())
            return False, None, None
        elif code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
            self.mode = "compose"
            self.overlay.update(self._render_compose())
            return False, None, None
        self.overlay.update(self._render_agent_presets(picking=True))
        return False, None, None
    def _handle_agent_presets(
        self, event: InputEvent, alt_down: bool
    ) -> RouteDecision:
        """Manage reusable presets without touching selected-note data.

        Alt+Up/Down persists the selected row one slot earlier/later so the
        order shown here remains the source of truth for Super+digit quick
        application.

        Args:
            event: Pressed or repeated key event.
            alt_down: Whether either Alt modifier is currently held.
        """
        code = event.code
        if (
            alt_down
            and code in (ecodes.KEY_UP, ecodes.KEY_DOWN)
            and self._agent_presets
        ):
            moved = self._agent_presets[self._agent_preset_cursor]
            previous_slot = self._agent_preset_cursor
            offset = -1 if code == ecodes.KEY_UP else 1
            self._agent_presets = self.store.move_agent_preset(moved.id, offset)
            self._agent_preset_cursor = next(
                (
                    index
                    for index, preset in enumerate(self._agent_presets)
                    if preset.id == moved.id
                ),
                previous_slot,
            )
            if self._agent_preset_cursor != previous_slot:
                self.log_entry(
                    "notes_mode.py__reorder_agent_preset",
                    preset_id=moved.id,
                    from_slot=previous_slot + 1,
                    to_slot=self._agent_preset_cursor + 1,
                )
        elif code == ecodes.KEY_UP and self._agent_presets:
            self._agent_preset_cursor = (self._agent_preset_cursor - 1) % len(self._agent_presets)
        elif code == ecodes.KEY_DOWN and self._agent_presets:
            self._agent_preset_cursor = (self._agent_preset_cursor + 1) % len(self._agent_presets)
        elif code == ecodes.KEY_A:
            self._begin_agent_preset_editor(None)
            return False, None, None
        elif code == ecodes.KEY_E and self._agent_presets:
            self._begin_agent_preset_editor(self._agent_presets[self._agent_preset_cursor])
            return False, None, None
        elif code == ecodes.KEY_DELETE and self._agent_presets:
            self.store.remove_agent_preset(self._agent_presets[self._agent_preset_cursor].id)
            return self._enter_agent_presets()
        elif code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        self.overlay.update(self._render_agent_presets())
        return False, None, None
    def _handle_agent(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool = False,
        caps_lock: bool = False,
    ) -> RouteDecision:
        """Route keys inside the CLI/model/effort menus of the agent flow.

        Ordinary sends retain arrow/digit shortcuts. During chat handoff, only
        ↑/↓ move the selector: printable keys edit optional receiver guidance,
        ←/→ move its caret, Enter confirms, and Esc steps back.

        Args:
            event: Press event to route.
            shift_down: Held Shift keycodes for typed-character resolution.
            ctrl_down: Whether Ctrl is held for readline editing shortcuts.
            caps_lock: Whether Caps Lock is active.
        """
        code = event.code
        options = self._agent_options()
        if code == ecodes.KEY_UP and options:
            last_opt = len(options) - 1
            self._agent_cursor = last_opt if self._agent_cursor <= 0 else self._agent_cursor - 1
            self.overlay.update(self._render_agent_menu())
            return False, None, None
        if code == ecodes.KEY_DOWN and options:
            last_opt = len(options) - 1
            self._agent_cursor = 0 if self._agent_cursor >= last_opt else self._agent_cursor + 1
            self.overlay.update(self._render_agent_menu())
            return False, None, None
        if self._handoff_session_id is not None:
            if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER) and options:
                return self._advance_agent_stage(options)
            if code == ecodes.KEY_ESC:
                return self._retreat_agent_stage()
            if self._handoff_editor.apply_editing_key(code, ctrl_down):
                self.overlay.update(self._render_agent_menu())
                return False, None, None
            if not ctrl_down:
                char = (
                    " "
                    if code == ecodes.KEY_SPACE
                    else self._resolve_char(code, shift_down, caps_lock)
                )
                if char:
                    self._handoff_editor.insert(char)
                    self.overlay.update(self._render_agent_menu())
            return False, None, None
        if (
            self._agent_stage == "project"
            and code == ecodes.KEY_R
            and options
        ):
            project_id = options[min(self._agent_cursor, len(options) - 1)][1]
            return self._enter_project_repo(project_id, return_to="agent")
        if code in _PROJECT_DIGIT_SLOTS and _PROJECT_DIGIT_SLOTS[code] < len(options):
            self._agent_cursor = _PROJECT_DIGIT_SLOTS[code]
            return self._advance_agent_stage(options)
        if (
            code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            and options
        ):
            return self._advance_agent_stage(options)
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._retreat_agent_stage()
        return False, None, None
    def _handle_unpushed_push_menu(
        self,
        event: InputEvent,
        alt_down: bool = False,
    ) -> RouteDecision:
        """Navigate branch push targets and open/queue their actions.

        Enter is intentionally inert until the selected non-vibe candidate has
        reached the end of the shared reviewer. Each Enter action can queue
        only the highlighted branch. Vibe-mode candidates and the
        verified-private picker retain their explicit review bypasses.
        """
        code = event.code
        candidates = self._unpushed_push_candidates
        if code == ecodes.KEY_UP and candidates:
            self._unpushed_push_cursor = (
                self._unpushed_push_cursor - 1
            ) % len(candidates)
            self.overlay.update(self._render_unpushed_push_menu())
            return False, None, None
        if code == ecodes.KEY_DOWN and candidates:
            self._unpushed_push_cursor = (
                self._unpushed_push_cursor + 1
            ) % len(candidates)
            self.overlay.update(self._render_unpushed_push_menu())
            return False, None, None
        if code == ecodes.KEY_RIGHT and not alt_down and candidates:
            return self._open_unpushed_push_review()
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER) and not alt_down:
            candidate = self._current_unpushed_push_candidate()
            if candidate is not None:
                if (
                    self._unpushed_private_only_push_menu
                    and candidate.visibility == "private"
                ):
                    self._queue_approved_unpushed_push(candidate)
                else:
                    self._push_reviewed_candidate(candidate)
            else:
                self.log_entry(
                    "notes_mode.py:unpushed_push_enter_ignored",
                    reviewed_path=self._unpushed_push_reviewed_path or "",
                )
            return False, None, None
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_unpushed_push_menu()
        return False, None, None

    def _handle_project(
        self,
        event: InputEvent,
        alt_down: bool,
        ctrl_down: bool = False,
        shift_down: set[int] | None = None,
        left_alt_down: bool | None = None,
        left_ctrl_down: bool | None = None,
        right_ctrl_down: bool = False,
        meta_down: bool = False,
    ) -> RouteDecision:
        """Route keys inside the project selector submenu.

        ↑/↓ move the selector, Alt+↑/↓ reorder one row, Ctrl+Alt+↑/↓
        reorder to the top/bottom, →/Enter assign, and 1-9/0 assign a slot.
        Left Ctrl+Left Shift+Left Alt+1-9/0 and Right Ctrl+1-9/0 assign a
        workspace, a adds a new project, F2 edits the selected one, Del arms a
        red type-the-project-name confirmation that removes the definition (and
        strips note/group/filter refs) only when the typed name matches exactly,
        N opens the deterministic repository rename editor (Notes tag unchanged),
        M arms a merge of the highlighted project (pick destination then
        confirm popup; Esc cancels with no data change), p generates/updates
        its NOTES-repo system-prompt Markdown and copies the body to the
        clipboard, Ctrl+P updates without clipboard, i compresses the project's
        notes into a comprehensive key-features list (Qwen Flash) on the
        clipboard, Ctrl+I copies the full raw project history without LLM
        compression, Shift+Z runs dispatch skills against the highlighted
        project (skills → context → launch, no project stage), and
        ←/Esc/Backspace go back without changes.

        Parameters: self - Notes controller; event - key event; alt_down - Alt state;
            ctrl_down - Ctrl state; shift_down - held Shift keys; left_alt_down - Left Alt state;
            left_ctrl_down - Left Ctrl state; right_ctrl_down - Right Ctrl state; meta_down - Super state.
        Returns: the routing decision for the pressed key.
        """
        code = event.code
        shifts = shift_down or set()
        left_alt = alt_down if left_alt_down is None else left_alt_down
        left_ctrl = (
            ctrl_down and not right_ctrl_down
            if left_ctrl_down is None
            else left_ctrl_down
        )
        # Destination pick for merge: only navigation + Enter/Esc so assign,
        # delete, and edit cannot run mid-flow.
        pending_merge = self._pending_project_merge
        if pending_merge is not None and pending_merge.get("stage") == "pick_dest":
            if code == ecodes.KEY_UP and self._projects:
                last_proj = len(self._projects) - 1
                self._project_cursor = (
                    last_proj if self._project_cursor <= 0 else self._project_cursor - 1
                )
                self.overlay.update(self._render_project_menu())
                return False, None, None
            if code == ecodes.KEY_DOWN and self._projects:
                last_proj = len(self._projects) - 1
                self._project_cursor = (
                    0 if self._project_cursor >= last_proj else self._project_cursor + 1
                )
                self.overlay.update(self._render_project_menu())
                return False, None, None
            if code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
                return self._pick_project_merge_destination()
            if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
                return self._cancel_project_merge()
            # Swallow other keys while picking a merge destination.
            return False, None, None
        if (code in CODEX_INSTANCE_QUICK_DIGITS and ctrl_down and shifts
                and not alt_down and not meta_down):
            return self._quick_assign_codex_instance(CODEX_INSTANCE_QUICK_DIGITS[code])
        if (code == PROJECT_CODEX_INSTANCE_KEYCODE and self._projects
                and not ctrl_down and not alt_down and not shifts and not meta_down):
            return self.open_project_codex_instance_menu()
        if code in _PROJECT_DIGIT_SLOTS and self._projects:
            workspace = _PROJECT_DIGIT_SLOTS[code] + 1
            left_chord = (
                left_ctrl
                and not right_ctrl_down
                and ecodes.KEY_LEFTSHIFT in shifts
                and left_alt
            )
            right_workspace_chord = (
                right_ctrl_down
                and not left_ctrl
                and not shifts
                and not alt_down
            )
            if left_chord or right_workspace_chord:
                project = self._projects[self._project_cursor]
                updated = self.store.set_project_workspace(project.id, workspace)
                if updated is not None:
                    self._projects = self.store.read_projects()
                    self._project_cursor = next(
                        (i for i, item in enumerate(self._projects) if item.id == project.id),
                        self._project_cursor,
                    )
                    self.log_entry(
                        "notes_mode.py__assign_project_workspace",
                        project_id=project.id,
                        workspace=workspace,
                    )
                    self.overlay.update(self._render_project_menu())
                return False, None, None
        if code in _MONITOR_DIGIT_SLOTS and self._projects:
            monitor = _MONITOR_DIGIT_SLOTS[code]
            left_monitor_chord = (
                left_ctrl
                and not right_ctrl_down
                and ecodes.KEY_LEFTSHIFT not in shifts
                and not shifts
                and left_alt
            )
            if left_monitor_chord:
                project = self._projects[self._project_cursor]
                workspace = project.workspace
                if workspace is not None:
                    self.store.set_workspace_monitor(workspace, monitor)
                    self.log_entry(
                        "notes_mode.py__assign_workspace_monitor",
                        workspace=workspace,
                        monitor=monitor,
                    )
                    self.overlay.update(self._render_project_menu())
                return False, None, None
        if code in _TILE_MODE_KEYS and self._projects:
            tile_mode = _TILE_MODE_KEYS[code]
            left_tile_chord = (
                left_ctrl
                and not right_ctrl_down
                and ecodes.KEY_LEFTSHIFT not in shifts
                and not shifts
                and left_alt
            )
            if left_tile_chord:
                project = self._projects[self._project_cursor]
                workspace = project.workspace
                if workspace is not None:
                    self.store.set_workspace_tile(workspace, tile_mode)
                    self.log_entry(
                        "notes_mode.py__assign_workspace_tile",
                        workspace=workspace,
                        tile=tile_mode,
                    )
                    self.overlay.update(self._render_project_menu())
                return False, None, None
        if (
            code == ecodes.KEY_DELETE
            and self._projects
            and left_ctrl
            and ecodes.KEY_LEFTSHIFT in shifts
            and left_alt
        ):
            project = self._projects[self._project_cursor]
            self.store.set_project_workspace(project.id, None)
            self._projects = self.store.read_projects()
            self.log_entry(
                "notes_mode.py:clear_project_workspace",
                project_id=project.id,
            )
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if (
            code == ecodes.KEY_DELETE
            and self._projects
            and left_ctrl
            and ecodes.KEY_LEFTSHIFT not in shifts
            and not shifts
            and left_alt
        ):
            project = self._projects[self._project_cursor]
            if project.workspace is not None:
                self.store.clear_workspace_placement(project.workspace)
                self.log_entry(
                    "notes_mode.py:clear_workspace_placement",
                    workspace=project.workspace,
                )
                self.overlay.update(self._render_project_menu())
            return False, None, None
        direction = PROJECT_REORDER_DIRECTIONS.get(code)
        if alt_down and direction is not None and self._projects:
            return self._reorder_selected_project(direction, to_edge=ctrl_down)
        if code == ecodes.KEY_UP and self._projects:
            last_proj = len(self._projects) - 1
            self._project_cursor = last_proj if self._project_cursor <= 0 else self._project_cursor - 1
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if code == ecodes.KEY_DOWN and self._projects:
            last_proj = len(self._projects) - 1
            self._project_cursor = 0 if self._project_cursor >= last_proj else self._project_cursor + 1
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if code == ecodes.KEY_A:
            return self._enter_project_config(None)
        if code == ecodes.KEY_F2 and self._projects:
            return self._enter_project_config(
                self._projects[self._project_cursor].id
            )
        if (
            code == RENAME_PROJECT_KEYCODE
            and self._projects
            and not alt_down
            and not ctrl_down
            and not shifts
            and not meta_down
        ):
            return self._enter_project_rename(
                self._projects[self._project_cursor].id
            )
        if code == ecodes.KEY_R and self._projects:
            return self._enter_project_repo(
                self._projects[self._project_cursor].id
            )
        if code == ecodes.KEY_H and self._projects:
            return self._toggle_project_hidden(
                self._projects[self._project_cursor].id
            )
        if code == PROJECT_VIBE_KEYCODE and self._projects:
            project_id = self._projects[self._project_cursor].id
            # Shift+V is the explicit public-repo override; bare V calls the
            # toggle without the kwarg so the plain path is unchanged.
            if shifts and not ctrl_down and not alt_down:
                return self._toggle_project_vibe(project_id, override_public=True)
            return self._toggle_project_vibe(project_id)
        # Ctrl+X marks the project default "cannot be done with one agent"
        # (same robot+stop mark notes inherit). Mirrors browse Ctrl+X.
        if (
            ctrl_down
            and not alt_down
            and not shifts
            and code == CANNOT_ONE_AGENT_KEYCODE
            and self._projects
        ):
            return self._toggle_project_cannot_one_agent(
                self._projects[self._project_cursor].id
            )
        # C opens the read-only recent-commit log for the selected project so
        # "what was pushed lately" is answerable without leaving the menu.
        if code == ecodes.KEY_C and self._projects and not alt_down and not ctrl_down:
            return self._enter_commit_log(
                self._projects[self._project_cursor].id
            )
        if (
            code == PROJECT_ACTIVITY_LOG_KEYCODE
            and not alt_down
            and not ctrl_down
            and not shifts
        ):
            return self._enter_github_activity()
        # G opens the GitHub clone browser (owner remotes + local/link status).
        # Free unshifted letter; C stays the commit log (see CLONE_MENU_KEYCODE).
        if (
            code == CLONE_MENU_KEYCODE
            and not alt_down
            and not ctrl_down
            and not shifts
        ):
            return self._enter_clone_menu()
        # T opens the Trello board-binding wizard for the highlighted project:
        # workspace -> organization -> board. Unshifted and unmodified so it
        # cannot collide with the _TILE_MODE_KEYS chords (those need a modifier).
        if (
            code == PROJECT_TRELLO_KEYCODE
            and not alt_down
            and not ctrl_down
            and not shifts
        ):
            return self._enter_trello_menu(
                self._projects[self._project_cursor].id if self._projects else None
            )
        # Plain P copies the saved prompt to the clipboard after success;
        # Ctrl+P runs the same generate/update path without clipboard I/O.
        # Scoped to project mode only so browse/compose entry chords stay
        # intact (plain P opens this menu from view; Ctrl+P from compose).
        if code == ecodes.KEY_P and self._projects and not alt_down:
            return self._start_project_prompt(
                self._projects[self._project_cursor],
                copy_to_clipboard=not ctrl_down,
            )
        # Shift+Z runs dispatch skills against the highlighted project only,
        # mirroring the browse-list Shift+Z but with the repo already settled
        # so the project-picking stage drops out of the flow.
        if code == ecodes.KEY_Z and shifts and self._projects and not alt_down:
            return self._enter_dispatch_prompt_for_project(
                self._projects[self._project_cursor]
            )
        # Plain I = LLM-compressed key-features list; Ctrl+I = raw full history.
        # Scoped to project mode so browse-list I (images) and compose Ctrl+I
        # (draft images) stay intact.
        if code == ecodes.KEY_I and self._projects and not alt_down:
            return self._export_project_notes(
                self._projects[self._project_cursor],
                compress=not ctrl_down,
                full_history=bool(ctrl_down),
            )
        if code in _PROJECT_DIGIT_SLOTS:
            # The list is never paged, so the number row addresses the first
            # ten rows directly (slot 10 = the 0 key).
            index = _PROJECT_DIGIT_SLOTS[code]
            if index < len(self._projects):
                return self._assign_project(self._projects[index].id)
            return False, None, None
        if (
            code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            and self._projects
        ):
            return self._assign_project(self._projects[self._project_cursor].id)
        if code == ecodes.KEY_DELETE and self._projects:
            return self._arm_project_delete()
        # M arms project merge (source = highlighted); free on this submenu.
        if (
            code == MERGE_PROJECT_KEYCODE
            and self._projects
            and not alt_down
            and not ctrl_down
            and not shifts
        ):
            return self._arm_project_merge()
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_project_menu()
        return False, None, None

    def _handle_github_activity(self, event: InputEvent) -> RouteDecision:
        """Close the read-only GitHub activity log back to projects."""
        if event.code in (
            ecodes.KEY_LEFT,
            ecodes.KEY_ESC,
            ecodes.KEY_BACKSPACE,
            ecodes.KEY_ENTER,
            ecodes.KEY_KPENTER,
        ):
            self.mode = "project"
            self.overlay.update(self._render_project_menu())
        return False, None, None

    def _handle_project_merge_confirmation(self, event: InputEvent) -> RouteDecision:
        """Resolve or cancel the project-merge confirmation popup.

        Args:
            event: Key event while the merge confirmation popup is open.

        Returns:
            A swallow decision. Enter runs the store merge; Esc aborts with no
            data change.
        """
        code = event.code
        pending = self._pending_project_merge
        if pending is None or pending.get("stage") != "confirm":
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._execute_project_merge()
        if code == ecodes.KEY_ESC:
            return self._cancel_project_merge()
        return False, None, None
    def _handle_project_delete_confirmation(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Resolve, cancel, or edit the type-name project delete confirmation.

        Args:
            event: Key event while the red project-delete popup is open.
            shift_down: Shift keycodes currently held (for typed characters).
            ctrl_down: Whether Ctrl is held (LineEditor word/line shortcuts).
            caps_lock: Whether Caps Lock is on (letter case for typed name).

        Returns:
            A swallow decision. Enter deletes only on exact name match; wrong or
            empty name is a silent failed confirm (prompt stays open). Esc
            cancels without removing the project.
        """
        code = event.code
        pending = self._pending_project_delete
        if pending is None:
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            typed = self._project_delete_name_editor.buffer
            expected = pending["name"]
            if typed != expected:
                self.log_entry(
                    "notes_mode.py__project_delete_name_mismatch",
                    project_id=pending["id"],
                    typed_len=len(typed),
                    expected_len=len(expected),
                )
                # Stay open: silent failure of the delete attempt.
                self._show_project_delete_confirm_popup()
                return False, None, None
            return self._execute_project_delete()
        if code == ecodes.KEY_ESC:
            self.log_entry(
                "notes_mode.py__cancel_project_delete",
                project_id=pending["id"],
            )
            self._pending_project_delete = None
            self._project_delete_name_editor.reset("")
            self._hide_confirm_popup()
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if self._project_delete_name_editor.apply_editing_key(code, ctrl_down):
            self._show_project_delete_confirm_popup()
            return False, None, None
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None:
            self._project_delete_name_editor.insert(char)
            self._show_project_delete_confirm_popup()
        return False, None, None
    def _handle_project_export(self, event: InputEvent) -> RouteDecision:
        """Handle the project-export compress progress/result screen.

        Args:
            event: Key event while the export progress overlay is shown.

        Returns:
            A swallow decision; leave with ←/Esc/Backspace (or Enter when done).
        """
        if event.code in (
            ecodes.KEY_LEFT,
            ecodes.KEY_ESC,
            ecodes.KEY_BACKSPACE,
        ) or (
            not self._project_export_running
            and event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
        ):
            self.mode = "project"
            self.overlay.set_color(NOTES_OVERLAY_COLOR)
            self.overlay.update(self._render_project_menu())
        return False, None, None
    def _handle_project_prompt(self, event: InputEvent) -> RouteDecision:
        """Handle the project-prompt progress/result screen."""
        if event.code in (
            ecodes.KEY_LEFT,
            ecodes.KEY_ESC,
            ecodes.KEY_BACKSPACE,
        ) or (
            not self._project_prompt_running
            and event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
        ):
            self.mode = "project"
            self.overlay.set_color(NOTES_OVERLAY_COLOR)
            self.overlay.update(self._render_project_menu())
        return False, None, None
    def _handle_original_restore_confirmation(self, event) -> RouteDecision:
        """Resolve or cancel a pending F9 restore-original confirmation.

        Args:
            event: The pressed key while the restore prompt is shown.

        Returns:
            A swallow decision; Enter puts the saved text back, Esc/Backspace
            leaves the note as it is.
        """
        code = event.code
        pending = self._pending_original_restore
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            self._pending_original_restore = None
            self._hide_confirm_popup()
            if pending is not None:
                store = cast("NotesStore", pending["store"])
                note_id = cast(str, pending["id"])
                restored = store.restore_original_by_id(note_id)
                self.log_entry(
                    "notes_mode.py__confirm_original_restore",
                    note_id=note_id,
                    restored=restored is not None,
                )
            self._refresh_after_mutation(self.list_kind not in ("active", "daily"))
            return False, None, None
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.log_entry("notes_mode.py__cancel_original_restore")
            self._pending_original_restore = None
            self._hide_confirm_popup()
            self.overlay.update(self._render_view())
            return False, None, None
        return False, None, None
    def _handle_goal_refinement(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        alt_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Route clarification entry and text-only acceptance keys."""
        code = event.code
        if self._goal_refinement_running:
            if self._goal_refinement_applying:
                return False, None, None
            if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
                self._cancel_goal_generation()
                self._return_from_backlog_action()
            return False, None, None
        result = self._goal_refinement_result
        if result is None:
            return False, None, None
        if result.status == "questions":
            if code in (ecodes.KEY_ESC,):
                self._return_from_backlog_action()
                return False, None, None
            if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
                answers = self._goal_answer_editor.buffer.strip()
                if answers:
                    self._queue_goal_generation(answers)
                return False, None, None
            if self._goal_answer_editor.apply_editing_key(code, ctrl_down):
                self.overlay.update(self._render_goal_refinement())
                return False, None, None
            if not ctrl_down and not alt_down:
                char = self._resolve_char(code, shift_down, caps_lock)
                if char:
                    self._goal_answer_editor.insert(char)
                    self.overlay.update(self._render_goal_refinement())
            return False, None, None
        if result.status == "ready":
            if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
                self._goal_accept_enter_held = True
                self._queue_goal_apply()
                return False, None, None
            elif code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
                self._return_from_backlog_action()
                return False, None, None
            self.overlay.update(self._render_goal_refinement())
            return False, None, None
        if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_ENTER):
            self._return_from_backlog_action()
        return False, None, None

    def _handle_task_split(self, event: InputEvent) -> RouteDecision:
        """Accept a ready split with Enter or close it without changing notes."""
        if self._task_split_running:
            if self._task_split_applying:
                return False, None, None
            if event.code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
                self._task_split_request_id += 1
                self._task_split_running = False
                self._task_split_result = None
                self._return_from_backlog_action()
            return False, None, None
        if (
            self._task_split_result is not None
            and self._task_split_result.status == "ready"
            and event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
        ):
            self._goal_accept_enter_held = True
            self._queue_task_split_apply()
            return False, None, None
        if (
            self._task_split_result is not None
            and self._task_split_result.status == "ready"
            and event.code == TASK_SPLIT_REPROMPT_KEYCODE
        ):
            return self._open_task_split_prompt()
        if event.code in (ecodes.KEY_ESC, ecodes.KEY_LEFT):
            self._task_split_request_id += 1
            self._task_split_running = False
            self._task_split_result = None
            self._return_from_backlog_action()
        return False, None, None

    def _handle_backlog_review(
        self,
        event: InputEvent,
        ctrl_down: bool,
        alt_down: bool,
        shift_down: set[int],
    ) -> RouteDecision:
        """Navigate the captured todo queue or start one AI review action."""
        code = event.code
        if code == ecodes.KEY_ESC:
            self._backlog_review_active = False
            self._return_from_backlog_action()
            self.logger.info("notes_mode.py:backlog_review_closed")
        elif not ctrl_down and not alt_down and not shift_down:
            if code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
                self._backlog_review_index = min(
                    self._backlog_review_index + 1, len(self._backlog_review_entries)
                )
                self.logger.info(
                    "notes_mode.py:backlog_review_moved",
                    position=self._backlog_review_index,
                )
                self.overlay.update(self._render_backlog_review())
            elif code == ecodes.KEY_LEFT:
                self._backlog_review_index = max(0, self._backlog_review_index - 1)
                self.logger.info(
                    "notes_mode.py:backlog_review_moved",
                    position=self._backlog_review_index,
                )
                self.overlay.update(self._render_backlog_review())
            elif (target := self._backlog_review_target()) is not None:
                if code == GOAL_REFINEMENT_KEYCODE:
                    return self._start_goal_refinement(target)
                if code == TASK_SPLIT_KEYCODE:
                    return self._start_task_split(target)
        return False, None, None

    def _handle_task_split_prompt(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        alt_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Edit, submit, or cancel the centered task-split revision prompt."""
        code = event.code
        if code == ecodes.KEY_ESC:
            self._hide_confirm_popup()
            self.mode = "task_split"
            self.overlay.update(self._render_task_split())
            self.logger.info("notes_mode.py:task_split_reprompt_cancelled")
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            instructions = self._task_split_prompt_editor.buffer.strip()
            if instructions and self._task_split_target is not None:
                self._hide_confirm_popup()
                self.mode = "task_split"
                self._queue_task_split_generation(
                    self._task_split_target, instructions=instructions
                )
            return False, None, None
        if self._task_split_prompt_editor.apply_editing_key(code, ctrl_down):
            self._refresh_task_split_prompt()
            return False, None, None
        if not ctrl_down and not alt_down:
            char = self._resolve_char(code, shift_down, caps_lock)
            if char:
                self._task_split_prompt_editor.insert(char)
                self._refresh_task_split_prompt()
        return False, None, None

    def _handle_project_config(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Route keys inside the project config submenu.

        ↑/↓ cycle the highlighted field (name, R, G, B); the name field takes
        normal typing, color fields take ←/→ ±1, typed digits (0-255), and r
        rerolls all three channels at random; Enter saves, Esc goes back to
        the selector without saving. r only works on the color fields because
        typing on the name field must be able to insert the letter r.
        """
        code = event.code
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._save_project_config()
        if code == ecodes.KEY_ESC:
            # Esc commits the edit like Enter, then leaves. Unlike Enter, an
            # unsavable (blank-name) draft does not trap the editor: Esc still
            # exits to the selector, discarding the empty draft.
            self._save_project_config()
            if self.mode == "project_config":
                self.mode = "project"
                self.overlay.update(self._render_project_menu())
            return False, None, None
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            step = -1 if code == ecodes.KEY_UP else 1
            self._project_field = (self._project_field + step) % len(
                _PROJECT_CONFIG_FIELDS_WITH_LABEL
            )
            self.overlay.update(self._render_project_config())
            return False, None, None
        if self._project_field in (0, 1):
            editor = (
                self._project_name_editor
                if self._project_field == 0
                else self._project_label_editor
            )
            if editor.apply_editing_key(code, ctrl_down):
                self.overlay.update(self._render_project_config())
                return False, None, None
            char = self._resolve_char(code, shift_down, caps_lock)
            if char is not None:
                editor.insert(char)
                self.overlay.update(self._render_project_config())
            return False, None, None
        if code == ecodes.KEY_R:
            # Reroll the whole color at once; the preview square updates live.
            self._project_color = [random.randint(0, 255) for _ in range(3)]
            self.log_entry(
                "notes_mode.py__randomize_project_color",
                color=_color_hex(tuple(self._project_color)),
            )
            self.overlay.update(self._render_project_config())
            return False, None, None
        channel = self._project_field - 2
        value = self._project_color[channel]
        if code == ecodes.KEY_LEFT:
            self._project_color[channel] = (value - 1) % 256
        elif code == ecodes.KEY_RIGHT:
            self._project_color[channel] = (value + 1) % 256
        elif code == ecodes.KEY_BACKSPACE:
            self._project_color[channel] = value // 10
        else:
            char = self._resolve_char(code, shift_down, caps_lock)
            if char is not None and char.isdigit():
                appended = value * 10 + int(char)
                # Typing past 255 starts the channel over from the new digit.
                self._project_color[channel] = (
                    appended if appended <= 255 else int(char)
                )
        self.overlay.update(self._render_project_config())
        return False, None, None

    def _handle_project_rename(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Edit, submit, or cancel the dedicated project rename screen."""
        code = event.code
        if self._project_rename_running:
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._save_project_rename()
        if code == ecodes.KEY_ESC:
            self.log_entry(
                "notes_mode.py__cancel_project_rename",
                project_id=self._project_rename_id,
            )
            self._project_rename_id = None
            self._project_rename_editor.reset("")
            self.mode = "project"
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if self._project_rename_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_project_rename())
            return False, None, None
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None:
            self._project_rename_editor.insert(char)
            self.overlay.update(self._render_project_rename())
        return False, None, None
