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

from ..lazy_facade import facade_loader
from .notes_event_keys import NOTES_EVENT_HANDLERS, NotesKeyEvent
from .notes_key_routing import route_key

_facade = facade_loader(__package__, "notes_mode_input")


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
    _drain_background_results(self, event)
    key = NotesKeyEvent(
        event, shift_down, ctrl_down, alt_down, meta_down, left_alt_down,
        left_ctrl_down, right_ctrl_down, caps_lock, forwarded_down, forward,
    )
    return route_key(self, NOTES_EVENT_HANDLERS, key)


def _drain_background_results(self, event):
    """Apply finished background work before the key is handled.

    Parameters: self - controller; event - evdev event.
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
