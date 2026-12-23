"""Project-menu keys that move, edit, open, or assign a project.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in ``PROJECT_KEY_HANDLERS`` try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def pick_merge_destination(self, key):
    """Navigate and confirm the destination of a project merge.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.pending_merge is not None and key.pending_merge.get("stage") == "pick_dest":
        if key.code == _facade().ecodes.KEY_UP and self._projects:
            last_proj = len(self._projects) - 1
            self._project_cursor = (
                last_proj if self._project_cursor <= 0 else self._project_cursor - 1
            )
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if key.code == _facade().ecodes.KEY_DOWN and self._projects:
            last_proj = len(self._projects) - 1
            self._project_cursor = (
                0 if self._project_cursor >= last_proj else self._project_cursor + 1
            )
            self.overlay.update(self._render_project_menu())
            return False, None, None
        if key.code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
            return self._pick_project_merge_destination()
        if key.code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            return self._cancel_project_merge()
        # Swallow other keys while picking a merge destination.
        return False, None, None
    return UNHANDLED


def choose_codex_instance(self, key):
    """Assign or open the Codex instance choice.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if (key.code in _facade().CODEX_INSTANCE_QUICK_DIGITS and key.ctrl_down and key.shifts
            and not key.alt_down and not key.meta_down):
        return self._quick_assign_codex_instance(_facade().CODEX_INSTANCE_QUICK_DIGITS[key.code])
    if (key.code == _facade().PROJECT_CODEX_INSTANCE_KEYCODE and self._projects
            and not key.ctrl_down and not key.alt_down and not key.shifts and not key.meta_down):
        return self.open_project_codex_instance_menu()
    return UNHANDLED


def move_project_selection(self, key):
    """Move the selection, or reorder the selected project.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    direction = _facade().PROJECT_REORDER_DIRECTIONS.get(key.code)
    if key.alt_down and direction is not None and self._projects:
        return self._reorder_selected_project(direction, to_edge=key.ctrl_down)
    if key.code == _facade().ecodes.KEY_UP and self._projects:
        last_proj = len(self._projects) - 1
        self._project_cursor = last_proj if self._project_cursor <= 0 else self._project_cursor - 1
        self.overlay.update(self._render_project_menu())
        return False, None, None
    if key.code == _facade().ecodes.KEY_DOWN and self._projects:
        last_proj = len(self._projects) - 1
        self._project_cursor = 0 if self._project_cursor >= last_proj else self._project_cursor + 1
        self.overlay.update(self._render_project_menu())
        return False, None, None
    return UNHANDLED


def edit_project(self, key):
    """Add, configure, rename, hide, or flag a project.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code == _facade().ecodes.KEY_A:
        return self._enter_project_config(None)
    if key.code == _facade().ecodes.KEY_F2 and self._projects:
        return self._enter_project_config(
            self._projects[self._project_cursor].id
        )
    if (
        key.code == _facade().RENAME_PROJECT_KEYCODE
        and self._projects
        and not key.alt_down
        and not key.ctrl_down
        and not key.shifts
        and not key.meta_down
    ):
        return self._enter_project_rename(
            self._projects[self._project_cursor].id
        )
    if key.code == _facade().ecodes.KEY_R and self._projects:
        return self._enter_project_repo(
            self._projects[self._project_cursor].id
        )
    if key.code == _facade().ecodes.KEY_H and self._projects:
        return self._toggle_project_hidden(
            self._projects[self._project_cursor].id
        )
    if key.code == _facade().PROJECT_VIBE_KEYCODE and self._projects:
        project_id = self._projects[self._project_cursor].id
        # Shift+V is the explicit public-repo override; bare V calls the
        # toggle without the kwarg so the plain path is unchanged.
        if key.shifts and not key.ctrl_down and not key.alt_down:
            return self._toggle_project_vibe(project_id, override_public=True)
        return self._toggle_project_vibe(project_id)
    # Ctrl+X marks the project default "cannot be done with one agent"
    # (same robot+stop mark notes inherit). Mirrors browse Ctrl+X.
    if (
        key.ctrl_down
        and not key.alt_down
        and not key.shifts
        and key.code == _facade().CANNOT_ONE_AGENT_KEYCODE
        and self._projects
    ):
        return self._toggle_project_cannot_one_agent(
            self._projects[self._project_cursor].id
        )
    return UNHANDLED


def open_project_tool(self, key):
    """Open a project log, clone, board, prompt, or export.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # C opens the read-only recent-commit log for the selected project so
    # "what was pushed lately" is answerable without leaving the menu.
    if key.code == _facade().ecodes.KEY_C and self._projects and not key.alt_down and not key.ctrl_down:
        return self._enter_commit_log(
            self._projects[self._project_cursor].id
        )
    if (
        key.code == _facade().PROJECT_ACTIVITY_LOG_KEYCODE
        and not key.alt_down
        and not key.ctrl_down
        and not key.shifts
    ):
        return self._enter_github_activity()
    # G opens the GitHub clone browser (owner remotes + local/link status).
    # Free unshifted letter; C stays the commit log (see CLONE_MENU_KEYCODE).
    if (
        key.code == _facade().CLONE_MENU_KEYCODE
        and not key.alt_down
        and not key.ctrl_down
        and not key.shifts
    ):
        return self._enter_clone_menu()
    # T opens the Trello board-binding wizard for the highlighted project:
    # workspace -> organization -> board. Unshifted and unmodified so it
    # cannot collide with the _TILE_MODE_KEYS chords (those need a modifier).
    if (
        key.code == _facade().PROJECT_TRELLO_KEYCODE
        and not key.alt_down
        and not key.ctrl_down
        and not key.shifts
    ):
        return self._enter_trello_menu(
            self._projects[self._project_cursor].id if self._projects else None
        )
    # Plain P copies the saved prompt to the clipboard after success;
    # Ctrl+P runs the same generate/update path without clipboard I/O.
    # Scoped to project mode only so browse/compose entry chords stay
    # intact (plain P opens this menu from view; Ctrl+P from compose).
    if key.code == _facade().ecodes.KEY_P and self._projects and not key.alt_down:
        return self._start_project_prompt(
            self._projects[self._project_cursor],
            copy_to_clipboard=not key.ctrl_down,
        )
    # Shift+Z runs dispatch skills against the highlighted project only,
    # mirroring the browse-list Shift+Z but with the repo already settled
    # so the project-picking stage drops out of the flow.
    if key.code == _facade().ecodes.KEY_Z and key.shifts and self._projects and not key.alt_down:
        return self._enter_dispatch_prompt_for_project(
            self._projects[self._project_cursor]
        )
    # Plain I = LLM-compressed key-features list; Ctrl+I = raw full history.
    # Scoped to project mode so browse-list I (images) and compose Ctrl+I
    # (draft images) stay intact.
    if key.code == _facade().ecodes.KEY_I and self._projects and not key.alt_down:
        return self._export_project_notes(
            self._projects[self._project_cursor],
            compress=not key.ctrl_down,
            full_history=bool(key.ctrl_down),
        )
    return UNHANDLED


def assign_project_or_leave(self, key):
    """Assign, delete, or merge a project, or leave the menu.

    Parameters: self - controller; key - project-menu key press.
    Returns: the routing decision, or UNHANDLED.
    """
    if key.code in _facade()._PROJECT_DIGIT_SLOTS:
        # The list is never paged, so the number row addresses the first
        # ten rows directly (slot 10 = the 0 key).
        index = _facade()._PROJECT_DIGIT_SLOTS[key.code]
        if index < len(self._projects):
            return self._assign_project(self._projects[index].id)
        return False, None, None
    if (
        key.code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and self._projects
    ):
        return self._assign_project(self._projects[self._project_cursor].id)
    if key.code == _facade().ecodes.KEY_DELETE and self._projects:
        return self._arm_project_delete()
    # M arms project merge (source = highlighted); free on this submenu.
    if (
        key.code == _facade().MERGE_PROJECT_KEYCODE
        and self._projects
        and not key.alt_down
        and not key.ctrl_down
        and not key.shifts
    ):
        return self._arm_project_merge()
    if key.code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_project_menu()
    return UNHANDLED
