"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_clone.py (SRP split): setup.

The facade notes_mode_clone.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import random
import threading
from collections.abc import Callable
from evdev import InputEvent, ecodes
from ..notes.job_queue import KIND_CLONE_LIST, KIND_CLONE_REPOS
from ..notes.repo_clone_menu import (
    DEFAULT_OWNER as CLONE_DEFAULT_OWNER,
    CloneFetchProgress,
    CloneMenuRow,
    ClonePlanItem,
    GitCloneProgress,
    add_favourite_owner,
    build_clone_menu_rows,
    clone_repo_primary_branch,
    list_owner_repos,
    list_owners_repos,
    normalize_owner,
    overall_clone_percent,
    plan_clones,
    read_favourite_owners,
    read_last_owner,
    remove_favourite_owner,
    suggest_project_label,
    suggest_project_name,
    write_last_owner,
)
from .notes_mode_constants import (
    _CLONE_MENU_MIN_ROWS,
    CLONE_PROGRESS_OVERLAY_COLOR,
    NOTES_OVERLAY_COLOR,
    RouteDecision,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_clone (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_clone module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_clone')


def _impl_NotesCloneMixin__link_clone_row_to_project(self, row: CloneMenuRow):
    """Tag the menu's remembered project with this row's local checkout.

    Uses the same :meth:`NotesStore.set_project_path` path as the R repo
    picker so linking stays one mechanism.

    Args:
        row: Highlighted clone-menu row.

    Returns:
        A swallow decision; no-op when there is no local path or project.
    """
    project_id = self._clone_link_project_id
    path = row.local_path
    if not project_id:
        self._clone_message = "no project selected — open G from a project row"
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if not path:
        self._clone_message = "not local yet — Enter clones primary branch first"
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    updated = self.store.set_project_path(project_id, path)
    if updated is None:
        self._clone_message = "could not link project"
    else:
        self._clone_message = f"linked {row.repo.name} → {updated.name}"
        self.log_entry(
            "notes_mode.py__clone_link",
            project_id=project_id,
            path=path,
            repo=row.repo.full_name,
        )
        # Refresh link markers without re-hitting the network.
        self._clone_rows = _facade().build_clone_menu_rows(
            [r.repo for r in self._clone_rows],
            projects_root=self.projects_root,
            projects=self.store.read_projects(),
        )
    self.overlay.update(self._render_clone_menu())
    return False, None, None


def _impl_NotesCloneMixin__enter_clone_owner_edit(self):
    """Open the owner line editor (type or paste a GitHub login)."""
    self._clone_owner_editor.reset(self._clone_owner)
    self.mode = "clone_owner"
    self.log_entry(
        "notes_mode.py__enter_clone_owner",
        owner=self._clone_owner,
    )
    self.overlay.update(self._render_clone_owner())
    return False, None, None


def _impl_NotesCloneMixin__handle_clone_owner(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Edit the GitHub owner login and reload the remote list on Enter."""
    code = event.code
    if ctrl_down and code == _facade().ecodes.KEY_V:
        text = ""
        if self.clipboard_manager is not None:
            try:
                text = self.clipboard_manager.read_text() or ""
            except Exception:
                text = ""
        if text.strip():
            self._clone_owner_editor.insert(text.strip().splitlines()[0])
            self.overlay.update(self._render_clone_owner())
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        owner = _facade().normalize_owner(self._clone_owner_editor.buffer)
        self._clone_owner = owner
        self._clone_owners_query = [owner]
        _facade().write_last_owner(owner)
        self.mode = "clone_menu"
        self._clone_marked = set()
        self._clone_cursor = 0
        self._start_clone_list_fetch([owner])
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_ESC:
        self.mode = "clone_menu"
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if self._clone_owner_editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_clone_owner())
        return False, None, None
    char = self._resolve_char(code, shift_down, caps_lock)
    if char:
        self._clone_owner_editor.insert(char)
        self.overlay.update(self._render_clone_owner())
        return False, None, None
    return False, None, None


def _impl_NotesCloneMixin__paste_clone_owner_from_clipboard(self):
    """Set the owner from the clipboard and reload remotes (Ctrl+V)."""
    text = ""
    if self.clipboard_manager is not None:
        try:
            text = self.clipboard_manager.read_text() or ""
        except Exception as error:
            self.logger.warn(
                "notes_mode.py:clone_owner_clipboard", error=str(error)
            )
    if not text.strip():
        self._clone_message = "clipboard empty — copy an owner name first"
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    owner = _facade().normalize_owner(text.strip().splitlines()[0])
    self._clone_owner = owner
    self._clone_owners_query = [owner]
    _facade().write_last_owner(owner)
    self._clone_marked = set()
    self._clone_cursor = 0
    self.log_entry("notes_mode.py__clone_owner_paste", owner=owner)
    self._start_clone_list_fetch([owner])
    self.overlay.update(self._render_clone_menu())
    return False, None, None


def _impl_NotesCloneMixin__enter_clone_setup(self, queue: list[ClonePlanItem]):
    """Start assigning project name + short identifier for cloned repos.

    Args:
        queue: Successful clone plan items, first becomes the active form.
    """
    if not queue:
        self._return_to_clone_menu_after_progress()
        return
    item = queue[0]
    rest = queue[1:]
    self._clone_setup_queue = rest
    self._clone_setup_item = item
    self._clone_setup_name_editor.reset(_facade().suggest_project_name(item.name))
    self._clone_setup_label_editor.reset(_facade().suggest_project_label(item.name))
    self._clone_setup_field = 1  # focus identifier first (ACC / PA / …)
    self._clone_setup_color = [_facade().random.randint(40, 220) for _ in range(3)]
    self.mode = "clone_setup"
    self.overlay.set_color(_facade().CLONE_PROGRESS_OVERLAY_COLOR)
    self.log_entry(
        "notes_mode.py__enter_clone_setup",
        repo=item.full_name,
        remaining=len(rest),
        label=self._clone_setup_label_editor.buffer,
    )
    self.overlay.update(self._render_clone_setup())


def _impl_NotesCloneMixin__handle_clone_setup(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Edit project name + short identifier after a successful clone."""
    code = event.code
    editor = (
        self._clone_setup_name_editor
        if self._clone_setup_field == 0
        else self._clone_setup_label_editor
    )
    if code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
        self._clone_setup_field = 0 if code == _facade().ecodes.KEY_UP else 1
        self.overlay.update(self._render_clone_setup())
        return False, None, None
    if code == _facade().ecodes.KEY_TAB:
        self._clone_setup_field = 1 - self._clone_setup_field
        self.overlay.update(self._render_clone_setup())
        return False, None, None
    if code == _facade().ecodes.KEY_R and not ctrl_down:
        self._clone_setup_color = [_facade().random.randint(40, 220) for _ in range(3)]
        self.overlay.update(self._render_clone_setup())
        return False, None, None
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        return self._save_clone_setup_project()
    if code in (_facade().ecodes.KEY_ESC,):
        # Skip this repo's project; continue queue or leave.
        self.log_entry(
            "notes_mode.py__clone_setup_skip",
            repo=(
                self._clone_setup_item.full_name
                if self._clone_setup_item
                else None
            ),
        )
        if self._clone_setup_queue:
            self._enter_clone_setup(self._clone_setup_queue)
        else:
            return self._return_to_clone_menu_after_progress()
        return False, None, None
    if editor.apply_editing_key(code, ctrl_down):
        self.overlay.update(self._render_clone_setup())
        return False, None, None
    char = self._resolve_char(code, shift_down, caps_lock)
    if char:
        editor.insert(char)
        self.overlay.update(self._render_clone_setup())
        return False, None, None
    return False, None, None


def _impl_NotesCloneMixin__save_clone_setup_project(self):
    """Create a notes project with label + path for the active setup item."""
    item = self._clone_setup_item
    if item is None:
        return self._return_to_clone_menu_after_progress()
    name = self._clone_setup_name_editor.buffer.strip() or _facade().suggest_project_name(
        item.name
    )
    label = self._clone_setup_label_editor.buffer.strip() or _facade().suggest_project_label(
        item.name
    )
    color = (
        int(self._clone_setup_color[0]),
        int(self._clone_setup_color[1]),
        int(self._clone_setup_color[2]),
    )
    project = self.store.add_project(name, color, label=label)
    if project is None:
        self._clone_message = "could not create project (name blank or list full)"
        self.log_entry(
            "notes_mode.py__clone_setup_failed",
            repo=item.full_name,
            name=name,
        )
    else:
        self.store.set_project_path(project.id, item.target_path)
        self._clone_message = (
            f"project {label} — {name} → {item.name}"
        )
        self.log_entry(
            "notes_mode.py__clone_setup_saved",
            project_id=project.id,
            label=label,
            path=item.target_path,
        )
        self._notify_clone_result(f"project {label} linked to {item.name}")
    if self._clone_setup_queue:
        self._enter_clone_setup(self._clone_setup_queue)
    else:
        return self._return_to_clone_menu_after_progress()
    return False, None, None


