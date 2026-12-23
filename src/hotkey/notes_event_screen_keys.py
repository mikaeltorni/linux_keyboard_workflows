"""Hand a key to the screen that is currently open.

Each handler either returns the routing decision for the key event or
``UNHANDLED``, which lets the next handler in ``NOTES_EVENT_HANDLERS`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def route_note_screen(self, key):
    """Route a key to an open note editing or planning screen.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    if self.mode == "help":
        return self._handle_help(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "compose":
        return self._handle_compose(
            key.event,
            key.shift_down,
            key.ctrl_down,
            key.alt_down,
            key.caps_lock,
            meta_down=key.meta_down,
            left_ctrl_down=key.left_ctrl_down,
            right_ctrl_down=key.right_ctrl_down,
        )
    if self.mode == "text_edit":
        return self._handle_text_edit(
            key.event,
            key.shift_down,
            key.ctrl_down,
            key.alt_down,
            key.meta_down,
            key.caps_lock,
            left_ctrl_down=key.left_ctrl_down,
            right_ctrl_down=key.right_ctrl_down,
        )
    if self.mode == "images":
        return self._handle_images(key.event, key.ctrl_down, key.shift_down)
    if self.mode == "image_confirm":
        return self._handle_image_confirmation(key.event)
    if self.mode == "deadline":
        return self._handle_deadline(key.event, key.alt_down)
    if self.mode == "notify_before":
        return self._handle_notify_before(key.event, key.alt_down)
    if self.mode == "event":
        return self._handle_event_editor(key.event, key.alt_down, key.ctrl_down, key.shift_down)
    if self.mode == "schedule":
        return self._handle_schedule_editor(key.event, key.alt_down, key.ctrl_down)
    if self.mode == "calendar":
        return self._handle_calendar(key.event)
    if self.mode == "recurring":
        return self._handle_recurring(key.event)
    if self.mode == "recurrence_window":
        return self._handle_recurrence_window(key.event)
    return UNHANDLED


def route_project_screen(self, key):
    """Route a key to an open project screen.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    if self.mode == "project":
        return self._handle_project(
            key.event,
            key.alt_down,
            key.ctrl_down,
            key.shift_down,
            key.left_alt_down,
            key.left_ctrl_down,
            key.right_ctrl_down,
            meta_down=key.meta_down,
        )
    if self.mode == "github_activity":
        return self._handle_github_activity(key.event)
    if self.mode == "unpushed_push":
        return self._handle_unpushed_push_menu(key.event, key.alt_down)
    if self.mode == "unpushed_overview":
        if key.event.code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
            pages = max(1, (len(self._unpushed_overview_rows) + 4) // 5)
            step = 1 if key.event.code == _facade().ecodes.KEY_RIGHT else -1
            self._unpushed_overview_page = (
                self._unpushed_overview_page + step
            ) % pages
            self.overlay.update(self._render_unpushed_overview())
        elif key.event.code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            with self._unpushed_overview_lock:
                self._unpushed_overview_generation += 1
                self._unpushed_overview_loading = False
            self.mode = "view"
            self.overlay.update(self._render_view())
        return False, None, None
    if self.mode == "project_prompt":
        return self._handle_project_prompt(key.event)
    if self.mode == "project_export":
        return self._handle_project_export(key.event)
    if self.mode == "goal_refinement":
        return self._handle_goal_refinement(
            key.event, key.shift_down, key.ctrl_down, key.alt_down, key.caps_lock
        )
    if self.mode == "task_split":
        return self._handle_task_split(key.event)
    if self.mode == "task_split_prompt":
        return self._handle_task_split_prompt(
            key.event, key.shift_down, key.ctrl_down, key.alt_down, key.caps_lock
        )
    if self.mode == "backlog_review":
        return self._handle_backlog_review(key.event, key.ctrl_down, key.alt_down, key.shift_down)
    return UNHANDLED


def route_project_setup_screen(self, key):
    """Route a key to an open project setup, search, or clone screen.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    if self.mode == "project_config":
        return self._handle_project_config(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "project_rename":
        return self._handle_project_rename(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "filter":
        return self._handle_filter(key.event, key.shift_down)
    if self.mode == "search":
        return self._handle_search(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "project_repo":
        return self._handle_project_repo(key.event)
    if self.mode == "trello":
        return self._handle_trello(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "clone_menu":
        return self._handle_clone_menu(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "clone_owner":
        return self._handle_clone_owner(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "clone_favourites":
        return self._handle_clone_favourites(key.event)
    if self.mode == "clone_progress":
        return self._handle_clone_progress(key.event)
    if self.mode == "clone_setup":
        return self._handle_clone_setup(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "commit_log":
        return self._handle_commit_log(key.event)
    return UNHANDLED


def route_agent_screen(self, key):
    """Route a key to an open worktree, tag, or agent screen.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision, or UNHANDLED.
    """
    if self.mode == "worktree_diff":
        return self._handle_worktree_diff(
            key.event,
            key.ctrl_down,
            left_ctrl_down=key.left_ctrl_down,
            right_ctrl_down=bool(key.right_ctrl_down),
        )
    if self.mode == "worktree":
        return self._handle_note_worktree(key.event)
    if self.mode == "transfer":
        return self._handle_transfer(
            key.event, key.shift_down, key.ctrl_down, key.caps_lock, alt_down=key.alt_down
        )
    if self.mode == "tag":
        return self._handle_tag(key.event, key.alt_down)
    if self.mode == "tag_config":
        return self._handle_tag_config(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "group":
        return self._handle_group(key.event)
    if self.mode == "group_config":
        return self._handle_group_config(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "dispatch_skills":
        return self._handle_dispatch_skills(key.event)
    if self.mode == "dispatch_prompt":
        return self._handle_dispatch_prompt(
            key.event, key.shift_down, key.ctrl_down, key.caps_lock
        )
    if self.mode == "group_members":
        return self._handle_group_members(key.event)
    if self.mode == "agent":
        return self._handle_agent(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "agent_presets":
        return self._handle_agent_presets(key.event, key.alt_down)
    if self.mode == "agent_preset_pick":
        return self._handle_agent_preset_pick(key.event)
    if self.mode == "model_catalog":
        return self._handle_model_catalog(key.event)
    if self.mode == "retry_prompt":
        return self._handle_retry_prompt(key.event, key.shift_down, key.ctrl_down, key.caps_lock)
    if self.mode == "merge_instance":
        return self._handle_merge_instance(key.event)
    if self.mode == "codex_instance":
        return self._handle_codex_instance(key.event)
    return UNHANDLED


def route_browse_list(self, key):
    """Route a key to the browse list, which is shown when no screen is open.

    Parameters: self - controller; key - notes-mode key event.
    Returns: the routing decision.
    """
    return self._handle_view(
        key.event,
        key.shift_down,
        key.ctrl_down,
        key.alt_down,
        key.meta_down,
        left_ctrl_down=key.left_ctrl_down,
        right_ctrl_down=key.right_ctrl_down,
    )
