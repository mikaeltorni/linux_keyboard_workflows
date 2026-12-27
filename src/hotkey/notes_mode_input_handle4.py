"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_input.py (SRP split): handle4.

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
from .notes_compose_keys import COMPOSE_KEY_HANDLERS, ComposeKeyPress
from ..key_routing import route_key

_facade = facade_loader(__package__, "notes_mode_input")


def _impl_NotesInputMixin__handle_compose(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, alt_down: bool, caps_lock: bool, meta_down: bool=False, left_ctrl_down: bool | None=None, right_ctrl_down: bool=False):
    """Handle a key while composing a new note.
    Parameters: self - Notes controller, event - private key event, shift_down - held Shift keys, ctrl_down - Ctrl state, alt_down - Alt state, caps_lock - Caps Lock state, meta_down - Super state, left_ctrl_down - left Ctrl state, right_ctrl_down - right Ctrl state.
    Returns: routing decision.
    """
    key = ComposeKeyPress(
        event, event.code, shift_down, ctrl_down, alt_down, caps_lock,
        meta_down, left_ctrl_down, right_ctrl_down,
    )
    return route_key(self, COMPOSE_KEY_HANDLERS, key)


def _impl_NotesInputMixin__handle_filter(self, event: InputEvent, shift_down: set[int]):
    """Route keys inside the unified filter menu.

    Parameters: self - notes controller; event - private press; shift_down - shift down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down}")
    code = event.code
    category, _label = _facade()._FILTER_CATEGORY_LABELS[self._filter_category]
    rows = self._filter_rows_for_category(category)
    last = max(len(rows) - 1, 0)
    if code == _facade().ecodes.KEY_TAB:
        if shift_down:
            self._filter_category = (
                len(_facade()._FILTER_CATEGORY_LABELS) - 1
                if self._filter_category <= 0
                else self._filter_category - 1
            )
        else:
            self._filter_category = (
                0
                if self._filter_category >= len(_facade()._FILTER_CATEGORY_LABELS) - 1
                else self._filter_category + 1
            )
        self._filter_cursor = 0
        self.overlay.update(self._render_filter())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_UP:
        self._filter_cursor = last if self._filter_cursor <= 0 else self._filter_cursor - 1
        self.overlay.update(self._render_filter())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_DOWN:
        self._filter_cursor = 0 if self._filter_cursor >= last else self._filter_cursor + 1
        self.overlay.update(self._render_filter())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_SPACE:
        if self._filter_cursor < len(rows):
            row_id, _name, kind = rows[self._filter_cursor]
            self._toggle_filter_row(category, row_id, kind)
        self.overlay.update(self._render_filter())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in _facade()._PROJECT_DIGIT_SLOTS and category in ("projects", "groups", "tags"):
        slot = _facade()._PROJECT_DIGIT_SLOTS[code]
        # rows[0] = clear, rows[1] = none (untagged); items follow.
        items = rows[2:]
        if slot < len(items):
            row_id, _name, kind = items[slot]
            self._toggle_filter_row(category, row_id, kind, ensure_present=True)
            decision = self._apply_filters()
            print("decision=<route>")
            return decision
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        if self._filter_cursor < len(rows):
            row_id, _name, kind = rows[self._filter_cursor]
            if kind == "clear":
                self._set_filter_for_category(category, set(), draft=True)
            else:
                self._toggle_filter_row(category, row_id, kind, ensure_present=True)
        decision = self._apply_filters()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_DELETE:
        decision = self._clear_all_filters()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_ESC:
        decision = self._apply_filters()
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_BACKSPACE):
        self.mode = "view"
        self.overlay.update(self._render_view())
        decision = False, None, None
        print("decision=<route>")
        return decision
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_group(self, event: InputEvent):
    """Route keys inside the group management submenu.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    code = event.code
    if code == _facade().ecodes.KEY_UP and self._groups:
        last_group = len(self._groups) - 1
        self._group_cursor = (
            last_group if self._group_cursor <= 0 else self._group_cursor - 1
        )
        self.overlay.update(self._render_group_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_DOWN and self._groups:
        last_group = len(self._groups) - 1
        self._group_cursor = (
            0 if self._group_cursor >= last_group else self._group_cursor + 1
        )
        self.overlay.update(self._render_group_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_A:
        decision = self._enter_group_config(None)
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_E and self._groups:
        decision = self._enter_group_config(self._groups[self._group_cursor].id)
        print("decision=<route>")
        return decision
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._groups
    ):
        decision = self._enter_group_members(self._groups[self._group_cursor].id)
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_DELETE and self._groups:
        decision = self._delete_selected_group()
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        decision = self._leave_group_menu()
        print("decision=<route>")
        return decision
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_group_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the group name editor.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        decision = self._save_group_config()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_ESC:
        # Esc commits the edit like Enter, then leaves; an unsavable
        # (blank-name) draft still exits cleanly instead of trapping.
        self._save_group_config()
        if self.mode == "group_config":
            self.mode = "group"
            self.overlay.update(self._render_group_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_LEFT and not ctrl_down:
        # Plain Left still backs out to the group submenu without saving;
        # Ctrl+Left falls through to the LineEditor for word-left motion.
        self.mode = "group"
        self.overlay.update(self._render_group_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if self._group_name_editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_group_config())
        decision = False, None, None
        print("decision=<route>")
        return decision
    char = self._resolve_char(code, shift_down, caps_lock)
    if char is not None:
        self._group_name_editor.insert(char)
        self.overlay.update(self._render_group_config())
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_dispatch_skills(self, event: InputEvent):
    """Route keys inside the dispatchable-skill picker.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    code = event.code
    rows = len(self._dispatch_skill_catalog)
    if code == _facade().ecodes.KEY_UP and rows:
        last = rows - 1
        self._dispatch_skill_cursor = (
            last
            if self._dispatch_skill_cursor <= 0
            else self._dispatch_skill_cursor - 1
        )
        self.overlay.update(self._render_dispatch_skills())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_DOWN and rows:
        last = rows - 1
        self._dispatch_skill_cursor = (
            0
            if self._dispatch_skill_cursor >= last
            else self._dispatch_skill_cursor + 1
        )
        self.overlay.update(self._render_dispatch_skills())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_SPACE, _facade().ecodes.KEY_RIGHT) and rows:
        name = self._dispatch_skill_catalog[self._dispatch_skill_cursor].name
        if name in self._dispatch_skill_picked:
            self._dispatch_skill_picked.remove(name)
        else:
            self._dispatch_skill_picked.append(name)
        self.overlay.update(self._render_dispatch_skills())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        decision = self._save_dispatch_skills()
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_BACKSPACE):
        decision = self._cancel_dispatch_skills()
        print("decision=<route>")
        return decision
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_dispatch_prompt(self, event: InputEvent, shift_down: set[int], ctrl_down: bool=False, caps_lock: bool=False):
    """Route keys inside the note-less dispatch-run picker.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    code = event.code
    shift = bool(shift_down)
    rows = self._dispatch_prompt_row_count()
    if code == _facade().ecodes.KEY_ESC:
        if self._dispatch_prompt_stage == "projects":
            # Step back to the skill stage with the picks intact.
            self._dispatch_prompt_stage = "skills"
            self._dispatch_prompt_cursor = 0
            self.overlay.update(self._render_dispatch_prompt())
            decision = False, None, None
            print("decision=<route>")
            return decision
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
            decision = False, None, None
            print("decision=<route>")
            return decision
        self.mode = "view"
        self.overlay.update(self._render_view())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        decision = self._advance_dispatch_prompt()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_UP and rows:
        if shift:
            self._toggle_dispatch_prompt_row()
        self._dispatch_prompt_cursor = (
            rows - 1
            if self._dispatch_prompt_cursor <= 0
            else self._dispatch_prompt_cursor - 1
        )
        self.overlay.update(self._render_dispatch_prompt())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_DOWN and rows:
        if shift:
            self._toggle_dispatch_prompt_row()
        self._dispatch_prompt_cursor = (
            0
            if self._dispatch_prompt_cursor >= rows - 1
            else self._dispatch_prompt_cursor + 1
        )
        self.overlay.update(self._render_dispatch_prompt())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_TAB and rows:
        # Tab also toggles: a familiar "check this one" key that never
        # collides with the free-text line.
        self._toggle_dispatch_prompt_row()
        self.overlay.update(self._render_dispatch_prompt())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_SPACE and not shift and rows:
        self._toggle_dispatch_prompt_row()
        self.overlay.update(self._render_dispatch_prompt())
        decision = False, None, None
        print("decision=<route>")
        return decision
    # -- free-text context line ---------------------------------------
    # The same LineEditor the command and compose overlays use, so caret
    # motion and the readline deletions behave identically here.
    if self._dispatch_prompt_editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_dispatch_prompt())
        decision = False, None, None
        print("decision=<route>")
        return decision
    char = (
        " "
        if code == _facade().ecodes.KEY_SPACE
        else self._resolve_char(code, shift_down, caps_lock)
    )
    if char:
        self._dispatch_prompt_editor.insert(char)
        self.overlay.update(self._render_dispatch_prompt())
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_group_members(self, event: InputEvent):
    """Route keys inside the group project membership picker.

    Parameters: self - notes controller; event - private press.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private>")
    code = event.code
    rows = len(self._projects)
    if code == _facade().ecodes.KEY_UP and self._projects:
        last = rows - 1
        self._group_member_cursor = (
            last if self._group_member_cursor <= 0 else self._group_member_cursor - 1
        )
        self.overlay.update(self._render_group_members())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_DOWN and self._projects:
        last = rows - 1
        self._group_member_cursor = (
            0 if self._group_member_cursor >= last else self._group_member_cursor + 1
        )
        self.overlay.update(self._render_group_members())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_SPACE and self._projects and self._group_members_id:
        project = self._projects[self._group_member_cursor]
        self.store.toggle_group_project(self._group_members_id, project.id)
        self._groups = self.store.read_groups()
        self.overlay.update(self._render_group_members())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._projects
        and self._group_members_id
    ):
        project = self._projects[self._group_member_cursor]
        self.store.toggle_group_project(self._group_members_id, project.id)
        self._groups = self.store.read_groups()
        self.overlay.update(self._render_group_members())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.mode = "group"
        self.overlay.update(self._render_group_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_tag(self, event: InputEvent, alt_down: bool):
    """Route keys inside the tag selector submenu.

    Parameters: self - notes controller; event - private press; alt_down - alt down state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> alt_down={alt_down}")
    code = event.code
    page_count = _facade()._slot_page_count(len(self._tags))
    # Alt+←/→ pages the quick-assign slots when the tag list overflows one
    # page; it runs before the plain ←/Esc back handler so a held Alt never
    # leaves the submenu. Cycling wraps and parks the selector on the first
    # row of the new page. (Alt+↑/↓ stays reserved for reordering below.)
    if (
        alt_down
        and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT)
        and page_count > 1
    ):
        step = -1 if code == _facade().ecodes.KEY_LEFT else 1
        self._tag_page = (self._tag_page + step) % page_count
        self._tag_cursor = min(
            self._tag_page * _facade()._SLOT_PAGE_SIZE, len(self._tags) - 1
        )
        self.overlay.update(self._render_tag_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN) and self._tags:
        moved = self._tags[self._tag_cursor]
        offset = -1 if code == _facade().ecodes.KEY_UP else 1
        self._tags = self.store.move_tag(moved.id, offset)
        self._tag_cursor = next(
            (i for i, t in enumerate(self._tags) if t.id == moved.id), 0
        )
        self._tag_page = _facade()._slot_page_for_index(self._tag_cursor)
        self.overlay.update(self._render_tag_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_UP and self._tags:
        last_tag = len(self._tags) - 1
        self._tag_cursor = last_tag if self._tag_cursor <= 0 else self._tag_cursor - 1
        self._tag_page = _facade()._slot_page_for_index(self._tag_cursor)
        self.overlay.update(self._render_tag_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_DOWN and self._tags:
        last_tag = len(self._tags) - 1
        self._tag_cursor = 0 if self._tag_cursor >= last_tag else self._tag_cursor + 1
        self._tag_page = _facade()._slot_page_for_index(self._tag_cursor)
        self.overlay.update(self._render_tag_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_A:
        decision = self._enter_tag_config(None)
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_E and self._tags:
        decision = self._enter_tag_config(self._tags[self._tag_cursor].id)
        print("decision=<route>")
        return decision
    if code in _facade()._ALT_DIGIT_SLOTS:
        index = self._tag_page * _facade()._SLOT_PAGE_SIZE + _facade()._ALT_DIGIT_SLOTS[code]
        if index < len(self._tags):
            decision = self._toggle_tag(self._tags[index].id)
            print("decision=<route>")
            return decision
        decision = False, None, None
        print("decision=<route>")
        return decision
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._tags
    ):
        decision = self._toggle_tag(self._tags[self._tag_cursor].id)
        print("decision=<route>")
        return decision
    # Delete alone removes the highlighted tag definition; Backspace backs
    # out of the submenu like Left/Esc. This matches every sibling submenu
    # (project, group, repo, worktree, agent presets) where Backspace is a
    # non-destructive "back" — the tag menu previously deleted on Backspace,
    # so a user backing out as usual would silently drop a tag.
    if code == _facade().ecodes.KEY_DELETE:
        decision = self._delete_selected_tag()
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        decision = self._leave_tag_menu()
        print("decision=<route>")
        return decision
    decision = False, None, None
    print("decision=<route>")
    return decision


def _impl_NotesInputMixin__handle_tag_config(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the tag config submenu.

    Parameters: self - notes controller; event - private press; shift_down - shift down state; ctrl_down - ctrl down state; caps_lock - caps lock state.
    Returns: the key routing decision.
    """
    print(f"self={object.__repr__(self)} event=<private> shift_down={shift_down} ctrl_down={ctrl_down} caps_lock={caps_lock}")
    code = event.code
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        decision = self._save_tag_config()
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_ESC:
        # Esc commits the edit like Enter, then leaves; an unsavable
        # (blank-name) draft still exits cleanly instead of trapping.
        self._save_tag_config()
        if self.mode == "tag_config":
            self.mode = "tag"
            self.overlay.update(self._render_tag_menu())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        step = -1 if code == _facade().ecodes.KEY_UP else 1
        self._tag_field = (self._tag_field + step) % len(_facade()._PROJECT_CONFIG_FIELDS)
        self.overlay.update(self._render_tag_config())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if self._tag_field == 0:
        if self._tag_name_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_tag_config())
            decision = False, None, None
            print("decision=<route>")
            return decision
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None:
            self._tag_name_editor.insert(char)
            self.overlay.update(self._render_tag_config())
        decision = False, None, None
        print("decision=<route>")
        return decision
    if code == _facade().ecodes.KEY_R:
        self._tag_color = [_facade().random.randint(0, 255) for _ in range(3)]
        self.log_entry(
            "notes_mode.py__randomize_tag_color",
            color=_facade()._color_hex(tuple(self._tag_color)),
        )
        self.overlay.update(self._render_tag_config())
        decision = False, None, None
        print("decision=<route>")
        return decision
    channel = self._tag_field - 1
    value = self._tag_color[channel]
    if code == _facade().ecodes.KEY_LEFT:
        self._tag_color[channel] = (value - 1) % 256
    elif code == _facade().ecodes.KEY_RIGHT:
        self._tag_color[channel] = (value + 1) % 256
    elif code == _facade().ecodes.KEY_BACKSPACE:
        self._tag_color[channel] = value // 10
    else:
        char = self._resolve_char(code, shift_down, caps_lock)
        if char is not None and char.isdigit():
            appended = value * 10 + int(char)
            self._tag_color[channel] = (
                appended if appended <= 255 else int(char)
            )
    self.overlay.update(self._render_tag_config())
    decision = False, None, None
    print("decision=<route>")
    return decision


