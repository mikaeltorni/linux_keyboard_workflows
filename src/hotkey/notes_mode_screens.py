"""Screen-entry and screen-exit transitions for the notes overlay.

Each ``_enter_*`` method sets ``self.mode`` for a screen and seeds the state
that screen renders from (cursor, buffers, cached rows, overlay colors); each
``_exit_*`` method tears that state down and returns to the list. The methods
live on :class:`NotesScreensMixin`, which
:class:`~src.hotkey.notes_mode.NotesModeController` inherits; they are written
against the controller's own attributes, so the mixin is a readability seam
rather than a standalone component.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path
from ..notes import uncategorized_send
from ..notes.dispatch_skills import read_dispatch_skills
from ..notes.notes_store import NoteEntry, ProjectEntry
from .notes_agent_launch import _worktree_agent_prompt
from .notes_keymap import _slot_page_for_index
from .notes_mode_constants import (
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    PHRASE_AUTOMATION_NOTES_FILE_ENV,
    RouteDecision,
    _AGENT_CLIS,
    _FILTER_CATEGORY_LABELS,
    _PROJECT_DEFAULT_COLOR,
)
from .notes_repo_discovery import discover_git_repos, list_repo_worktrees

from .notes_mode_screens_enter import _impl_NotesScreensMixin__enter_agent_menu, _impl_NotesScreensMixin__enter_agent_menu_multi, _impl_NotesScreensMixin__enter_calendar, _impl_NotesScreensMixin__enter_commit_log, _impl_NotesScreensMixin__enter_deadline_editor, _impl_NotesScreensMixin__enter_dispatch_prompt, _impl_NotesScreensMixin__enter_dispatch_prompt_for_project, _impl_NotesScreensMixin__enter_dispatch_skills, _impl_NotesScreensMixin__enter_event_editor, _impl_NotesScreensMixin__enter_filter, _impl_NotesScreensMixin__enter_group_config, _impl_NotesScreensMixin__enter_group_members, _impl_NotesScreensMixin__enter_group_menu, _impl_NotesScreensMixin__enter_help, _impl_NotesScreensMixin__enter_note_worktree, _impl_NotesScreensMixin__enter_notify_before_editor, _impl_NotesScreensMixin__enter_project_repo, _impl_NotesScreensMixin__enter_recurring, _impl_NotesScreensMixin__enter_retry_prompt, _impl_NotesScreensMixin__enter_schedule_editor, _impl_NotesScreensMixin__enter_tag_config, _impl_NotesScreensMixin__enter_tag_menu, _impl_NotesScreensMixin__enter_time_editor, _impl_NotesScreensMixin__enter_transfer_mode, _impl_NotesScreensMixin__enter_worktree_diff_agent_menu, _impl_NotesScreensMixin__enter_worktree_diff_menu
from .notes_mode_screens_enter2 import _impl_NotesScreensMixin__enter_agent_config_menu, _impl_NotesScreensMixin__enter_agent_preset_pick, _impl_NotesScreensMixin__enter_agent_presets, _impl_NotesScreensMixin__enter_agent_project_picker, _impl_NotesScreensMixin__enter_model_catalog, _impl_NotesScreensMixin__enter_project_config, _impl_NotesScreensMixin__enter_project_menu, _impl_NotesScreensMixin__enter_project_rename, _impl_NotesScreensMixin__exit_calendar, _impl_NotesScreensMixin__exit_deadline_editor, _impl_NotesScreensMixin__exit_event_editor, _impl_NotesScreensMixin__exit_help, _impl_NotesScreensMixin__exit_notify_before_editor, _impl_NotesScreensMixin__exit_recurring, _impl_NotesScreensMixin__exit_schedule_editor, _impl_NotesScreensMixin__exit_text_edit, _impl_NotesScreensMixin__queue_help_update



class NotesScreensMixin:
    """Screen entry/exit transitions mixed into the notes controller."""
    def _exit_text_edit(self, *, save: bool):
        return _impl_NotesScreensMixin__exit_text_edit(self, save=save)
    def _enter_time_editor(self):
        return _impl_NotesScreensMixin__enter_time_editor(self)
    def _enter_deadline_editor(self, target: NoteEntry | None=None, index: int | None=None):
        return _impl_NotesScreensMixin__enter_deadline_editor(self, target, index)
    def _enter_notify_before_editor(self, target: NoteEntry, index: int):
        return _impl_NotesScreensMixin__enter_notify_before_editor(self, target, index)
    def _exit_deadline_editor(self):
        return _impl_NotesScreensMixin__exit_deadline_editor(self)
    def _exit_notify_before_editor(self):
        return _impl_NotesScreensMixin__exit_notify_before_editor(self)
    def _enter_event_editor(self):
        return _impl_NotesScreensMixin__enter_event_editor(self)
    def _exit_event_editor(self):
        return _impl_NotesScreensMixin__exit_event_editor(self)
    def _enter_schedule_editor(self):
        return _impl_NotesScreensMixin__enter_schedule_editor(self)
    def _exit_schedule_editor(self):
        return _impl_NotesScreensMixin__exit_schedule_editor(self)
    def _queue_help_update(self):
        return _impl_NotesScreensMixin__queue_help_update(self)
    def _enter_help(self):
        return _impl_NotesScreensMixin__enter_help(self)
    def _exit_help(self):
        return _impl_NotesScreensMixin__exit_help(self)
    def _enter_calendar(self):
        return _impl_NotesScreensMixin__enter_calendar(self)
    def _exit_calendar(self):
        return _impl_NotesScreensMixin__exit_calendar(self)
    def _enter_recurring(self):
        return _impl_NotesScreensMixin__enter_recurring(self)
    def _exit_recurring(self):
        return _impl_NotesScreensMixin__exit_recurring(self)
    def _enter_retry_prompt(self):
        return _impl_NotesScreensMixin__enter_retry_prompt(self)
    def _enter_agent_menu_multi(self, note_ids: list[str]):
        return _impl_NotesScreensMixin__enter_agent_menu_multi(self, note_ids)
    def _enter_filter(self):
        return _impl_NotesScreensMixin__enter_filter(self)
    def _enter_group_menu(self):
        return _impl_NotesScreensMixin__enter_group_menu(self)
    def _enter_group_config(self, group_id: str | None):
        return _impl_NotesScreensMixin__enter_group_config(self, group_id)
    def _enter_dispatch_skills(self):
        return _impl_NotesScreensMixin__enter_dispatch_skills(self)
    def _enter_dispatch_prompt(self):
        return _impl_NotesScreensMixin__enter_dispatch_prompt(self)
    def _enter_dispatch_prompt_for_project(self, project: ProjectEntry):
        return _impl_NotesScreensMixin__enter_dispatch_prompt_for_project(self, project)
    def _enter_group_members(self, group_id: str):
        return _impl_NotesScreensMixin__enter_group_members(self, group_id)
    def _enter_tag_menu(self, source: str):
        return _impl_NotesScreensMixin__enter_tag_menu(self, source)
    def _enter_tag_config(self, tag_id: str | None):
        return _impl_NotesScreensMixin__enter_tag_config(self, tag_id)
    def _enter_project_repo(self, project_id: str, *, return_to: str='project'):
        return _impl_NotesScreensMixin__enter_project_repo(self, project_id, return_to=return_to)
    def _enter_commit_log(self, project_id: str):
        return _impl_NotesScreensMixin__enter_commit_log(self, project_id)
    def _enter_worktree_diff_menu(self):
        return _impl_NotesScreensMixin__enter_worktree_diff_menu(self)
    def _enter_worktree_diff_agent_menu(self):
        return _impl_NotesScreensMixin__enter_worktree_diff_agent_menu(self)
    def _enter_note_worktree(self, *, allow_repo_detour: bool=True):
        return _impl_NotesScreensMixin__enter_note_worktree(self, allow_repo_detour=allow_repo_detour)
    def _enter_transfer_mode(self):
        return _impl_NotesScreensMixin__enter_transfer_mode(self)
    def _enter_agent_menu(self):
        return _impl_NotesScreensMixin__enter_agent_menu(self)
    def _enter_agent_project_picker(self, note_id: str | None):
        return _impl_NotesScreensMixin__enter_agent_project_picker(self, note_id)
    def _enter_model_catalog(self):
        return _impl_NotesScreensMixin__enter_model_catalog(self)
    def _enter_agent_config_menu(self):
        return _impl_NotesScreensMixin__enter_agent_config_menu(self)
    def _enter_agent_presets(self):
        return _impl_NotesScreensMixin__enter_agent_presets(self)
    def _enter_agent_preset_pick(self):
        return _impl_NotesScreensMixin__enter_agent_preset_pick(self)
    def _enter_project_menu(self, source: str):
        return _impl_NotesScreensMixin__enter_project_menu(self, source)
    def _enter_project_config(self, project_id: str | None):
        return _impl_NotesScreensMixin__enter_project_config(self, project_id)
    def _enter_project_rename(self, project_id: str):
        return _impl_NotesScreensMixin__enter_project_rename(self, project_id)
