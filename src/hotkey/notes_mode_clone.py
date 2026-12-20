"""GitHub clone-browser screens for the notes overlay.

This module owns the P → G clone browser: owner entry and favourites, the
background repo-list fetch, the clone plan/progress run, and the setup screen
that links a freshly cloned repo to a project.

The methods live on :class:`NotesCloneMixin`, which
:class:`~src.hotkey.notes_mode.NotesModeController` inherits. They are written
against the controller's own attributes (``self.store``, ``self.overlay``,
``self.mode``, the ``_clone_*`` state fields) rather than standing alone, so
the mixin is not usable on its own -- it is a seam for readability and testing,
not an independent component.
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

from .notes_mode_clone_fetch import _impl_NotesCloneMixin__handle_clone_progress, _impl_NotesCloneMixin__notify_clone_result, _impl_NotesCloneMixin__publish_clone_progress, _impl_NotesCloneMixin__request_clone_progress_paint, _impl_NotesCloneMixin__start_clone_list_fetch, _impl_NotesCloneMixin__start_clone_progress_run
from .notes_mode_clone_menu import _impl_NotesCloneMixin__clamp_clone_cursor, _impl_NotesCloneMixin__clone_menu_list_budget, _impl_NotesCloneMixin__clone_visible_rows, _impl_NotesCloneMixin__confirm_clone_selection, _impl_NotesCloneMixin__drain_clone_menu, _impl_NotesCloneMixin__enter_clone_favourites, _impl_NotesCloneMixin__enter_clone_menu, _impl_NotesCloneMixin__handle_clone_favourites, _impl_NotesCloneMixin__handle_clone_menu, _impl_NotesCloneMixin__leave_clone_menu, _impl_NotesCloneMixin__return_to_clone_menu_after_progress
from .notes_mode_clone_setup import _impl_NotesCloneMixin__enter_clone_owner_edit, _impl_NotesCloneMixin__enter_clone_setup, _impl_NotesCloneMixin__handle_clone_owner, _impl_NotesCloneMixin__handle_clone_setup, _impl_NotesCloneMixin__link_clone_row_to_project, _impl_NotesCloneMixin__paste_clone_owner_from_clipboard, _impl_NotesCloneMixin__save_clone_setup_project



class NotesCloneMixin:
    """Clone-browser screens mixed into :class:`NotesModeController`."""
    def _enter_clone_menu(self):
        return _impl_NotesCloneMixin__enter_clone_menu(self)
    def _clone_visible_rows(self):
        return _impl_NotesCloneMixin__clone_visible_rows(self)
    def _clamp_clone_cursor(self):
        return _impl_NotesCloneMixin__clamp_clone_cursor(self)
    def _publish_clone_progress(self, generation: int, progress: CloneFetchProgress):
        return _impl_NotesCloneMixin__publish_clone_progress(self, generation, progress)
    def _start_clone_list_fetch(self, owners: list[str] | None=None, *, force_refresh: bool=False):
        return _impl_NotesCloneMixin__start_clone_list_fetch(self, owners, force_refresh=force_refresh)
    def _drain_clone_menu(self):
        return _impl_NotesCloneMixin__drain_clone_menu(self)
    def _notify_clone_result(self, message: str):
        return _impl_NotesCloneMixin__notify_clone_result(self, message)
    def _handle_clone_menu(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesCloneMixin__handle_clone_menu(self, event, shift_down, ctrl_down, caps_lock)
    def _confirm_clone_selection(self):
        return _impl_NotesCloneMixin__confirm_clone_selection(self)
    def _start_clone_progress_run(self, to_clone: list[ClonePlanItem], *, skipped_count: int):
        return _impl_NotesCloneMixin__start_clone_progress_run(self, to_clone, skipped_count=skipped_count)
    def _request_clone_progress_paint(self):
        return _impl_NotesCloneMixin__request_clone_progress_paint(self)
    def _link_clone_row_to_project(self, row: CloneMenuRow):
        return _impl_NotesCloneMixin__link_clone_row_to_project(self, row)
    def _enter_clone_owner_edit(self):
        return _impl_NotesCloneMixin__enter_clone_owner_edit(self)
    def _handle_clone_owner(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesCloneMixin__handle_clone_owner(self, event, shift_down, ctrl_down, caps_lock)
    def _paste_clone_owner_from_clipboard(self):
        return _impl_NotesCloneMixin__paste_clone_owner_from_clipboard(self)
    def _enter_clone_favourites(self):
        return _impl_NotesCloneMixin__enter_clone_favourites(self)
    def _handle_clone_favourites(self, event: InputEvent):
        return _impl_NotesCloneMixin__handle_clone_favourites(self, event)
    def _leave_clone_menu(self):
        return _impl_NotesCloneMixin__leave_clone_menu(self)
    def _clone_menu_list_budget(self, head_lines: int, footer_lines: int):
        return _impl_NotesCloneMixin__clone_menu_list_budget(self, head_lines, footer_lines)
    def _handle_clone_progress(self, event: InputEvent):
        return _impl_NotesCloneMixin__handle_clone_progress(self, event)
    def _return_to_clone_menu_after_progress(self):
        return _impl_NotesCloneMixin__return_to_clone_menu_after_progress(self)
    def _enter_clone_setup(self, queue: list[ClonePlanItem]):
        return _impl_NotesCloneMixin__enter_clone_setup(self, queue)
    def _handle_clone_setup(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
        return _impl_NotesCloneMixin__handle_clone_setup(self, event, shift_down, ctrl_down, caps_lock)
    def _save_clone_setup_project(self):
        return _impl_NotesCloneMixin__save_clone_setup_project(self)
