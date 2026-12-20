"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_screens.py (SRP split): enter2.

The facade notes_mode_screens.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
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

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_screens (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_screens module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_screens')


def _impl_NotesScreensMixin__exit_text_edit(self, *, save: bool):
    """Persist the inline text edit (if any) and return to plain browsing.

    Args:
        save: When True, write the edited text back to its store (preserving
            all other metadata); a blank buffer leaves the note unchanged.

    Returns:
        A swallowed route decision after the list is re-rendered.
    """
    store = self._editing_store
    note_id = self._editing_note_id
    self.mode = "view"
    if (
        save
        and store is not None
        and note_id is not None
        and self._editor.buffer.strip()
    ):
        # Save by stable id: a metadata change during the edit may have
        # re-sorted the store, so the positional index is no longer reliable.
        updated = store.update_text_by_id(
            note_id, self._editor.buffer, multiline=True
        )
        if updated is not None:
            self.logger.info(
                "notes_mode.py:text_edit_saved", note_id=updated.id
            )
            self._editor.reset("")
            self._editing_store = None
            self._editing_index = None
            self._editing_note_id = None
            self._restore_view_after_text_edit(updated.id)
            return False, None, None
    # Blank text or an unchanged note: drop the edit state and re-render the
    # list in place, keeping the row selected.
    self._editing_store = None
    self._editing_index = None
    self._editing_note_id = None
    self._editor.reset("")
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesScreensMixin__exit_deadline_editor(self):
    """Leave inline deadline editing and restore the plain browse view."""
    self.mode = "view"
    self._deadline_value = None
    self._deadline_field = 0
    self._inline_edit_help_visible = False
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesScreensMixin__exit_notify_before_editor(self):
    """Leave inline notify-before editing and restore the plain browse view."""
    self.mode = "view"
    self._notify_before_value = None
    self._notify_before_field = 0
    self._inline_edit_help_visible = False
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesScreensMixin__exit_event_editor(self):
    """Leave inline event-date editing and restore the plain browse view.

    When this visit created a repeat rule, the editor hands over to the
    optional recurrence-window popup ("from day X" / "until day X") instead
    of returning straight to the list — the rule is only complete once the
    user has been offered its bounds (Esc there means "no bounds").
    """
    if self._recurrence_window_pending:
        self._recurrence_window_pending = False
        entry = self._entry_at_unified_index(self.cursor)
        if entry is not None and entry.is_recurring():
            self._reset_event_editor_state()
            return self._open_recurrence_window_prompt(entry)
    self.mode = "view"
    self._reset_event_editor_state()
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesScreensMixin__exit_schedule_editor(self):
    """Leave inline schedule editing and restore the plain browse view."""
    self.mode = "view"
    self._schedule_value = None
    self._schedule_field = 0
    self._inline_edit_help_visible = False
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesScreensMixin__queue_help_update(self):
    """Queue the latest Notes help page without waiting on the input loop.

    Parameters: self - notes controller.
    Returns: None.
    """
    from .help_worker import AsyncHelpView

    view = getattr(self, "_async_help_view", None)
    if view is None:
        view = AsyncHelpView(self.overlay)
        self._async_help_view = view
    view.request({"page": self._help_page, "rows": self._help_row_budget(),
                  "query": self._help_search_query, "active": self._help_search_active,
                  "terminal": False})


def _impl_NotesScreensMixin__exit_help(self):
    """Close help and restore the menu that opened it.

    Parameters: self - notes controller.
    Returns: the swallowed input decision.
    """
    view = getattr(self, "_async_help_view", None)
    if view is not None:
        view.close()
    previous = self._help_return_mode
    self.log_entry("notes_mode.py_exit_help", return_mode=previous)
    self._help_return_mode = None
    if not previous or previous == "help":
        previous = "view"
    self.mode = previous
    project_text = getattr(self, "_last_project_menu_text", None)
    if previous == "project" and project_text is not None:
        self.overlay.update(project_text)
    else:
        self._restore_overlay_for_mode()
    result = (False, None, None)
    return result


def _impl_NotesScreensMixin__exit_calendar(self):
    """Close the calendar and return to the browse list."""
    self.mode = "view"
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesScreensMixin__exit_recurring(self):
    """Close the recurring tab and return to the browse list."""
    self.mode = "view"
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesScreensMixin__enter_agent_project_picker(self, note_id: str | None):
    """Open the send-flow project picker for a confirmed untagged note.

    The note is resolved by stable id (not the cursor) because callers of
    :meth:`_enter_agent_menu` may restore the browse cursor while the
    confirmation popup is standing.

    Args:
        note_id: Stable id of the note whose send was just confirmed.

    Returns:
        A route decision swallowing the key, in the agent project stage.
    """
    entry = self._entry_by_id(note_id)
    if entry is None:
        self.overlay.update(self._render_view())
        return False, None, None
    projects = self.store.read_projects()
    self._agent_note = entry.text
    self._agent_note_id = entry.id
    self._agent_projects = projects
    self._agent_path = None
    self._agent_untagged_folder = None
    self._agent_stage = "project"
    self._agent_cursor = 0
    self.mode = "agent"
    self.log_entry("notes_mode.py__enter_agent_menu_pick_project")
    self.overlay.update(self._render_agent_menu())
    return False, None, None


def _impl_NotesScreensMixin__enter_model_catalog(self):
    """Open Ctrl+Shift+M's harness/model visibility editor."""
    self._model_catalog_stage = "harness"
    self._model_catalog_harness_cursor = 0
    self._model_catalog_model_cursor = 0
    self._model_catalog_harness = None
    self.mode = "model_catalog"
    self.log_entry("notes_mode.py__enter_model_catalog")
    self.overlay.update(self._render_model_catalog())
    return False, None, None


def _impl_NotesScreensMixin__enter_agent_config_menu(self):
    """Open the agent selector to set the selected note's stored config.

    Reuses the same CLI → model → effort stages as the send flow, but the
    final stage persists the picks to the note (``agent_harness`` /
    ``agent_model`` / ``agent_effort``) instead of launching. A note tagged
    with a repo-tagged project resolves its launch path from that repo; for
    an untagged note the projects root is captured as a fallback. The goal
    prefix is not stored here: the acc launchers prepend ``/goal`` themselves.

    Returns:
        A route decision swallowing the key.
    """
    entry = self._entry_at_unified_index(min(self.cursor, max(len(self.notes) - 1, 0)))
    if entry is None:
        return False, None, None
    section = self._cursor_section()
    store = self._store_for_section(section)
    # Prefill the stages with the note's currently stored configuration so
    # the editor resumes exactly where the note last left off. Harness is
    # selected by matching its launcher against _AGENT_CLIS; model/effort
    # are selected by their stored identifiers.
    self._agent_config_store = store
    self._agent_config_index = self._store_index_for_section(section, self._section_local_index())
    self._agent_config_id = entry.id
    self._agent_config_note = entry.text
    self._agent_config_path = self._resolve_agent_path_for_note(entry)
    self._agent_config_extra_env = {}
    if section == "in_progress":
        self._agent_config_extra_env = {
            _facade().PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: entry.id,
            _facade().PHRASE_AUTOMATION_NOTES_FILE_ENV: str(self.in_progress_store.path),
        }
    self._agent_cli = entry.agent_harness
    self._agent_model_flag = self._agent_model_flag_for(entry.agent_harness or "", entry.agent_model)
    self._agent_effort_flag = self._agent_effort_flag_for(entry.agent_harness or "", entry.agent_effort)
    self._agent_cursor = 0
    # Seed the cursor onto the stored harness when present, otherwise the
    # first CLI row; the model/effort cursors are seeded in _advance_stage.
    if entry.agent_harness:
        for index, (_label, value) in enumerate(_facade()._AGENT_CLIS):
            if value == entry.agent_harness:
                self._agent_cursor = index
                break
    self._agent_stage = "cli"
    self.mode = "agent"
    self.log_entry(
        "notes_mode.py__enter_agent_config_menu",
        note_id=entry.id,
        harness=entry.agent_harness,
    )
    self.overlay.update(self._render_agent_menu())
    return False, None, None


def _impl_NotesScreensMixin__enter_agent_presets(self):
    """Open the reusable agent-preset editor from the active notes list."""
    self._agent_presets = self.store.read_agent_presets()
    self._agent_preset_cursor = min(
        self._agent_preset_cursor, max(len(self._agent_presets) - 1, 0)
    )
    self.mode = "agent_presets"
    self.log_entry("notes_mode.py__enter_agent_presets", count=len(self._agent_presets))
    self.overlay.update(self._render_agent_presets())
    return False, None, None


def _impl_NotesScreensMixin__enter_agent_preset_pick(self):
    """Let a compose draft inherit one reusable agent configuration."""
    self._agent_presets = self.store.read_agent_presets()
    self._agent_preset_cursor = 0
    self.mode = "agent_preset_pick"
    self.overlay.update(self._render_agent_presets(picking=True))
    return False, None, None


def _impl_NotesScreensMixin__enter_project_menu(self, source: str):
    """Open the project selector submenu beside the note text.

    Args:
        source: ``"view"`` when opened with p on the list, ``"compose"``
            when opened with Ctrl+P while writing/editing a note.

    Returns:
        A route decision swallowing the trigger key.
    """
    self._projects = self.store.read_projects()
    self._project_return = source
    current = (
        self._compose_project
        if source == "compose"
        else self._selected_entry_project()
    )
    self._project_cursor = next(
        (i for i, p in enumerate(self._projects) if p.id == current), 0
    )
    # Open on the page holding the current selection so a project past the
    # first ten is visible immediately instead of on hidden page one.
    self.mode = "project"
    self.log_entry(
        "notes_mode.py__enter_project_menu",
        opened_from=source,
        projects=len(self._projects),
    )
    # Warm private/public classification off-thread so menu rows can show
    # indicators without blocking the hotkey path on ``gh``.
    self._project_visibility_cache.prefetch(
        project.path for project in self._projects
    )
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesScreensMixin__enter_project_config(self, project_id: str | None):
    """Open the third-level submenu configuring a project's name and color.

    Args:
        project_id: The project to edit, or ``None`` to create a new one.

    Returns:
        A route decision swallowing the key.
    """
    self._project_config_id = project_id
    entry = next((p for p in self._projects if p.id == project_id), None)
    if entry is not None:
        self._project_name_editor.reset(entry.name)
        self._project_label_editor.reset(entry.label)
        self._project_color = list(entry.color)
    else:
        self._project_name_editor.reset("")
        self._project_label_editor.reset("")
        self._project_color = list(_facade()._PROJECT_DEFAULT_COLOR)
    self._project_field = 0
    self.mode = "project_config"
    self.log_entry(
        "notes_mode.py__enter_project_config", project_id=project_id
    )
    self.overlay.update(self._render_project_config())
    return False, None, None


def _impl_NotesScreensMixin__enter_project_rename(self, project_id: str):
    """Open the single-field repository rename screen for a selected project.

    Args:
        project_id: Stable project id whose linked repository will change.

    Returns:
        A swallowed route decision with the rename screen painted.
    """
    entry = next((p for p in self._projects if p.id == project_id), None)
    if entry is None:
        self.log_entry(
            "notes_mode.py__enter_project_rename_rejected",
            project_id=project_id,
            reason="unknown_project",
        )
        return False, None, None
    self._project_rename_id = project_id
    self._project_rename_editor.reset("")
    self._project_rename_status = ""
    self.mode = "project_rename"
    self.log_entry(
        "notes_mode.py__enter_project_rename",
        project_id=project_id,
        old_name=_facade().Path(entry.path).name if entry.path else None,
        path=entry.path,
    )
    self.overlay.update(self._render_project_rename())
    return False, None, None


