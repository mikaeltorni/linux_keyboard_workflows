"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_screens.py (SRP split): enter.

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
    KBW_IN_PROGRESS_NOTE_ID_ENV,
    KBW_NOTES_FILE_ENV,
    RouteDecision,
    _AGENT_CLIS,
    _FILTER_CATEGORY_LABELS,
    _PROJECT_DEFAULT_COLOR,
)
from .notes_repo_discovery import discover_git_repos, list_repo_worktrees

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_screens")


def _impl_NotesScreensMixin__enter_time_editor(self):
    """Begin inline time editing: notify-before for events, deadline otherwise.

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    if not self.notes:
        result = False, None, None
        print(result)
        return result
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        result = False, None, None
        print(result)
        return result
    if target.event_date_datetime() is not None:
        result = self._enter_notify_before_editor(target, index)
        print("result=<private>")
        return result
    result = self._enter_deadline_editor(target, index)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_deadline_editor(self, target: NoteEntry | None=None, index: int | None=None):
    """Begin editing the selected note's deadline inline within the list.

    Parameters: self - controller; target - selected note; index - unified index.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} target=<private> index={index}")
    if target is None or index is None:
        if not self.notes:
            result = False, None, None
            print(result)
            return result
        index = min(self.cursor, len(self.notes) - 1)
        target = self._entry_at_unified_index(index)
        if target is None:
            result = False, None, None
            print(result)
            return result
    value = target.deadline_datetime()
    source = self._active_store_for_cursor()
    if value is None:
        value = (_facade().datetime.now().astimezone() + _facade().timedelta(hours=1)).replace(
            second=0, microsecond=0
        )
        source.update_deadline_at(self._store_index(index), value)
        self._reload_active_selection(target.id)
    self.mode = "deadline"
    self._deadline_field = 0
    self._deadline_value = value
    self._inline_edit_help_visible = False
    self.logger.info(
        "notes_mode.py:enter_deadline",
        note_id=target.id,
        deadline=value.isoformat(),
    )
    result = self._open_date_editor_popup("deadline", origin="view", note_id=target.id)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_notify_before_editor(self, target: NoteEntry, index: int):
    """Begin editing an event note's notify-before offset inline.

    Parameters: self - controller; target - selected note; index - unified index.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} target=<private> index={index}")
    value = target.notify_before_duration()
    source = self._active_store_for_cursor()
    if value is None:
        value = _facade().timedelta(hours=1)
    # Rewrite unconditionally: besides defaulting a missing offset this arms
    # the note's bell, so a pre-existing offset on a muted note also starts
    # firing instead of silently staying unnotified.
    source.update_notify_before_at(self._store_index(index), value)
    self._reload_active_selection(target.id)
    self.mode = "notify_before"
    self._notify_before_field = 0
    self._notify_before_value = value
    self._inline_edit_help_visible = False
    self.logger.info(
        "notes_mode.py:enter_notify_before",
        note_id=target.id,
        notify_before=str(value),
    )
    result = self._open_date_editor_popup(
        "notify_before", origin="view", note_id=target.id
    )
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_event_editor(self):
    """Begin editing the selected note's event date and time inline.

    Mirrors the inline deadline editor (hour/minute/day/month/year). A note
    with an event date is an *event*; use T to set its notify-before offset.

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    if not self.notes:
        result = False, None, None
        print(result)
        return result
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        result = False, None, None
        print(result)
        return result
    value = target.event_date_datetime()
    source = self._active_store_for_cursor()
    if value is None:
        value = (_facade().datetime.now().astimezone() + _facade().timedelta(hours=1)).replace(
            second=0, microsecond=0
        )
        source.update_event_date_at(self._store_index(index), value)
        self._reload_active_selection(target.id)
    self.mode = "event"
    self._event_field = 0
    self._recurrence_window_pending = False
    self._event_value = value
    self._event_end_value = target.event_end_datetime()
    self._event_editing_end = False
    self._inline_edit_help_visible = False
    self.logger.info(
        "notes_mode.py:enter_event",
        note_id=target.id,
        event_date=value.isoformat(),
        event_end=target.event_end,
    )
    result = self._open_date_editor_popup("event", origin="view", note_id=target.id)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_schedule_editor(self):
    """Begin editing the selected note's relative schedule inline within the list.

    Ctrl+Y adds a 01:00:00 schedule when none exists or clears the existing
    one. The shared popup uses plain arrows to pick and adjust the
    hour/minute/second field, Delete clears it, and Enter/Esc finish. A new
    schedule starts counting immediately, matching compose.
    In-progress rows remain in their running-task collection; any schedule
    metadata stays attached to that task instead of moving it to the
    Scheduled tab.

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    if not self.notes:
        result = False, None, None
        print(result)
        return result
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        result = False, None, None
        print(result)
        return result
    value = target.schedule_duration_value()
    source = self._active_store_for_cursor()
    if value is None:
        value = _facade().timedelta(hours=1)
        source.update_schedule_at(self._store_index(index), value)
        self._sync_schedule_collection(target.id)
        self._reload_active_selection(target.id)
    self.mode = "schedule"
    self._schedule_field = 0
    self._schedule_value = value
    self._inline_edit_help_visible = False
    self.logger.info(
        "notes_mode.py:enter_schedule",
        note_id=target.id,
        schedule=str(value),
    )
    result = self._open_date_editor_popup("schedule", origin="view", note_id=target.id)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_help(self):
    """Open help and remember the menu to restore when it closes.

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    origin = self.mode
    self.log_entry("notes_mode.py_enter_help", return_mode=origin)
    self._help_return_mode = origin
    self._help_page = 0
    self._help_search_query = ""
    self._help_search_active = False
    self.mode = "help"
    self.overlay.update("Loading hotkey help…")
    self._queue_help_update()
    result = (False, None, None)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_calendar(self):
    """Open the month calendar of dated notes (events).

    The calendar opens on the soonest *plain* event's month. A recurring
    template's own date is only the rule's start (often long past), so it
    must not drag the view backwards — with recurrences alone the calendar
    opens on the current month, where the rule is still firing.

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    self.log_entry("notes_mode.py_enter_calendar")
    events = [
        entry for entry in self.store.read_events() if not entry.is_recurring()
    ]
    if events:
        soonest = events[0].event_date_datetime().astimezone()
        self._calendar_year = soonest.year
        self._calendar_month = soonest.month
    else:
        today = _facade().datetime.now().astimezone()
        self._calendar_year = today.year
        self._calendar_month = today.month
    self.mode = "calendar"
    self.overlay.update(self._render_calendar())
    result = False, None, None
    print(result)
    return result


def _impl_NotesScreensMixin__enter_recurring(self):
    """Open the recurring tab on the current week.

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    self.log_entry("notes_mode.py_enter_recurring")
    self._recurring_week_offset = 0
    self.mode = "recurring"
    self.overlay.update(self._render_recurring())
    result = False, None, None
    print(result)
    return result


def _impl_NotesScreensMixin__enter_retry_prompt(self):
    """Open the Ctrl+R retry popup for the selected in-progress note.

    The popup is a single-line editor where the user types additional
    context for the fresh attempt; Enter relaunches the note's stored
    agent config (harness/model/effort — retunable beforehand via
    Alt+K/L and Alt+,/.) with the original prompt plus that context, and
    Esc returns to the browse list untouched. Outside the in-progress
    section, or on an in-progress note without a stored agent harness,
    the chord is a logged no-op swallow.

    Returns:
        A swallow decision; either the popup opened or nothing changed.
    """
    if not self.notes:
        return False, None, None
    if self._cursor_section() != "in_progress":
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    entry = self._entry_at_unified_index(index)
    if entry is None:
        return False, None, None
    if not entry.agent_harness:
        self.log_entry(
            "notes_mode.py__retry_prompt_skipped",
            note_id=entry.id,
            reason="no_agent_config",
        )
        return False, None, None
    self._retry_note_id = entry.id
    self._retry_editor.reset("")
    self.mode = "retry_prompt"
    self.log_entry("notes_mode.py__retry_prompt_opened", note_id=entry.id)
    self.overlay.update(self._render_retry_prompt())
    return False, None, None


def _impl_NotesScreensMixin__enter_agent_menu_multi(self, note_ids: list[str]):
    """Open the CLI/model/effort selector once for several notes.

    The project stage is skipped: each note launches in its own project
    repo (or the projects root when untagged), resolved per note at
    launch time, so one picker run fans out to every selected note.

    Args:
        note_ids: Stable ids of the promoted in-progress notes to send.

    Returns:
        A route decision swallowing the key, inside the agent menu.
    """
    self._agent_multi_ids = list(note_ids)
    self._agent_note = f"{len(note_ids)} selected notes"
    self._agent_note_id = note_ids[0]
    # Send mode must never inherit a leftover config-edit context; if it
    # did, the final stage would save instead of launch.
    self._clear_agent_config_state()
    self._agent_cli = None
    self._agent_model_flag = None
    self._agent_effort_flag = None
    self._agent_cursor = 0
    self._agent_path = None
    self._agent_untagged_folder = None
    self._agent_stage = "cli"
    self.mode = "agent"
    self.log_entry(
        "notes_mode.py__enter_agent_menu_multi", count=len(note_ids)
    )
    self.overlay.update(self._render_agent_menu())
    return False, None, None


def _impl_NotesScreensMixin__enter_filter(self):
    """Open the unified browse-list filter menu (S).

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    self._projects = self.store.read_projects()
    self._groups = self.store.read_groups()
    self._tags = self.store.read_tags()
    self._begin_filter_draft()
    self._filter_category = 0
    self._filter_cursor = 0
    for index, (category, _label) in enumerate(_facade()._FILTER_CATEGORY_LABELS):
        active = self._filter_set_for_category(category, draft=True)
        if active:
            self._filter_category = index
            rows = self._filter_rows_for_category(category)
            for slot, (row_id, _name, _kind) in enumerate(rows):
                if row_id and row_id in active:
                    self._filter_cursor = slot
                    break
            break
    self.mode = "filter"
    self.log_entry(
        "notes_mode.py__enter_filter",
        projects=len(self._projects),
        groups=len(self._groups),
        tags=len(self._tags),
    )
    self.overlay.update(self._render_filter())
    result = False, None, None
    print(result)
    return result


def _impl_NotesScreensMixin__enter_group_menu(self):
    """Open the group management submenu (Ctrl+G).

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    self._groups = self.store.read_groups()
    self._group_cursor = 0
    self._group_members_id = None
    self.mode = "group"
    self.log_entry(
        "notes_mode.py__enter_group_menu", groups=len(self._groups)
    )
    self.overlay.update(self._render_group_menu())
    result = False, None, None
    print(result)
    return result


def _impl_NotesScreensMixin__enter_group_config(self, group_id: str | None):
    """Open the group name editor for a new or existing group.

    Parameters: self - controller; group_id - group identity.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} group_id=<private>")
    self._group_config_id = group_id
    entry = next((g for g in self._groups if g.id == group_id), None)
    if entry is not None:
        self._group_name_editor.reset(entry.name)
    else:
        self._group_name_editor.reset("")
    self.mode = "group_config"
    self.log_entry(
        "notes_mode.py__enter_group_config", group_id=group_id
    )
    self.overlay.update(self._render_group_config())
    result = False, None, None
    print(result)
    return result


def _impl_NotesScreensMixin__enter_dispatch_skills(self):
    """Open the multi-select dispatchable-skill picker for the selected note.

    Reads the skill catalog from the dispatchable-skills folder (see
    :func:`read_dispatch_skills`) and seeds the checked set from the note's
    stored ``dispatch_skills`` so reopening the picker shows the current
    selection. Refuses to open when the catalog is empty or no note is
    selected, leaving the browse view untouched.

    Returns:
        A no-consume route decision; the overlay shows the picker.
    """
    entry = self._entry_at_unified_index(self.cursor)
    if entry is None:
        return False, None, None
    self._dispatch_skill_catalog = _facade().read_dispatch_skills()
    if not self._dispatch_skill_catalog:
        self.log_entry("notes_mode.py__enter_dispatch_skills_empty_catalog")
        return False, None, None
    self._dispatch_skill_note_id = entry.id
    self._dispatch_skill_cursor = 0
    stored = next(
        (
            row.dispatch_skills
            for row in self.store.read_entries_sorted()
            if row.id == entry.id
        ),
        entry.dispatch_skills,
    )
    self._dispatch_skill_picked = [
        name
        for name in stored
        if any(skill.name == name for skill in self._dispatch_skill_catalog)
    ]
    self.mode = "dispatch_skills"
    self.log_entry(
        "notes_mode.py__enter_dispatch_skills",
        note_id=entry.id,
        catalog=len(self._dispatch_skill_catalog),
        picked=list(self._dispatch_skill_picked),
    )
    self.overlay.update(self._render_dispatch_skills())
    return False, None, None


def _impl_NotesScreensMixin__enter_dispatch_prompt(self):
    """Open the note-less dispatch-run picker.

    Unlike ``z`` (which stores skills *on* the selected note), this flow
    runs skills as the task itself: pick one or more dispatchable skills,
    pick the projects to run them against, optionally type extra context,
    and every selected project gets its own agent launched with the skill
    invocations leading the prompt.

    Returns:
        A no-consume route decision; the browse view is restored when the
        catalog or the project list is empty.
    """
    self._dispatch_prompt_catalog = _facade().read_dispatch_skills()
    if not self._dispatch_prompt_catalog:
        self.log_entry("notes_mode.py__enter_dispatch_prompt_empty_catalog")
        return False, None, None
    self._dispatch_prompt_rows = [
        project
        for project in self.store.read_projects()
        if (project.path or "").strip()
    ]
    if not self._dispatch_prompt_rows:
        # Every launch needs a repository to run in; a project with no
        # tagged repo cannot host a dispatch run.
        self.log_entry("notes_mode.py__enter_dispatch_prompt_no_repo_projects")
        return False, None, None
    self._dispatch_prompt_stage = "skills"
    self._dispatch_prompt_skills = []
    self._dispatch_prompt_projects = []
    self._dispatch_prompt_scoped = False
    self._dispatch_prompt_cursor = 0
    self._dispatch_prompt_editor.reset("")
    self.mode = "dispatch_prompt"
    self.log_entry(
        "notes_mode.py__enter_dispatch_prompt",
        catalog=len(self._dispatch_prompt_catalog),
        projects=len(self._dispatch_prompt_rows),
    )
    self.overlay.update(self._render_dispatch_prompt())
    return False, None, None


def _impl_NotesScreensMixin__enter_dispatch_prompt_for_project(self, project: ProjectEntry):
    """Open the dispatch-run picker already scoped to one project.

    This is the Shift+Z entry point from the project submenu. The repo is
    settled before the flow starts, so the project-picking stage is skipped
    entirely: pick skills, optionally type context, Enter launches. Both
    entry points share :meth:`_advance_dispatch_prompt` and
    :meth:`_launch_dispatch_prompt`, so harness selection and prompt
    rendering stay identical to the note-less flow.

    Args:
        project: The highlighted project row to run the skills against; it
            must carry a tagged repository path.

    Returns:
        A no-consume route decision; the project submenu is left in place
        when the catalog is empty or the project has no repo.
    """
    path = (project.path or "").strip()
    if not path:
        # Without a repo there is nowhere to launch the agent.
        self.log_entry(
            "notes_mode.py__enter_dispatch_prompt_for_project_no_repo",
            project_id=project.id,
        )
        return False, None, None
    self._dispatch_prompt_catalog = _facade().read_dispatch_skills()
    if not self._dispatch_prompt_catalog:
        self.log_entry(
            "notes_mode.py__enter_dispatch_prompt_for_project_empty_catalog",
            project_id=project.id,
        )
        return False, None, None
    # _launch_dispatch_prompt resolves every picked id against these rows,
    # so the scoped project has to be present in both lists.
    self._dispatch_prompt_rows = [project]
    self._dispatch_prompt_projects = [project.id]
    self._dispatch_prompt_scoped = True
    self._dispatch_prompt_stage = "skills"
    self._dispatch_prompt_skills = []
    self._dispatch_prompt_cursor = 0
    self._dispatch_prompt_editor.reset("")
    self.mode = "dispatch_prompt"
    self.log_entry(
        "notes_mode.py__enter_dispatch_prompt_for_project",
        catalog=len(self._dispatch_prompt_catalog),
        project_id=project.id,
        project=project.name,
    )
    self.overlay.update(self._render_dispatch_prompt())
    return False, None, None


def _impl_NotesScreensMixin__enter_group_members(self, group_id: str):
    """Open the project membership picker for one group.

    Parameters: self - controller; group_id - group identity.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} group_id=<private>")
    self._projects = self.store.read_projects()
    self._groups = self.store.read_groups()
    self._group_members_id = group_id
    self._group_member_cursor = 0
    self.mode = "group_members"
    self.log_entry(
        "notes_mode.py__enter_group_members",
        group_id=group_id,
        projects=len(self._projects),
    )
    self.overlay.update(self._render_group_members())
    result = False, None, None
    print(result)
    return result


def _impl_NotesScreensMixin__enter_tag_menu(self, source: str):
    """Open the tag selector submenu beside the note text (G / Ctrl+G).

    Parameters: self - controller; source - return menu.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} source={source}")
    self._tags = self.store.read_tags()
    self._tag_return = source
    if source == "compose" or not self.notes:
        self._tag_target_note_id = None
    else:
        entry = self._entry_at_unified_index(
            min(self.cursor, len(self.notes) - 1)
        )
        self._tag_target_note_id = entry.id if entry is not None else None
    current = (
        self._compose_tags
        if source == "compose"
        else self._selected_entry_tags()
    )
    self._tag_cursor = next(
        (i for i, t in enumerate(self._tags) if t.id == current[0]), 0
    ) if current else 0
    # Open on the page holding the current selection so a tag past the first
    # ten is visible immediately (see _SLOT_PAGE_SIZE).
    self._tag_page = _facade()._slot_page_for_index(self._tag_cursor)
    self.mode = "tag"
    self.log_entry(
        "notes_mode.py__enter_tag_menu", opened_from=source, tags=len(self._tags)
    )
    self.overlay.update(self._render_tag_menu())
    result = False, None, None
    print(result)
    return result


def _impl_NotesScreensMixin__enter_tag_config(self, tag_id: str | None):
    """Open the tag config submenu configuring a tag's name and color.

    Parameters: self - controller; tag_id - tag identity.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} tag_id=<private>")
    self._tag_config_id = tag_id
    entry = next((t for t in self._tags if t.id == tag_id), None)
    if entry is not None:
        self._tag_name_editor.reset(entry.name)
        self._tag_color = list(entry.color)
    else:
        self._tag_name_editor.reset("")
        self._tag_color = list(_facade()._PROJECT_DEFAULT_COLOR)
    self._tag_field = 0
    self.mode = "tag_config"
    self.log_entry("notes_mode.py__enter_tag_config", tag_id=tag_id)
    self.overlay.update(self._render_tag_config())
    result = False, None, None
    print(result)
    return result


def _impl_NotesScreensMixin__enter_project_repo(self, project_id: str, *, return_to: str='project'):
    """Open the git-repository picker for a project tag.

    Scans the projects root for working copies (directories holding a
    ``.git`` entry, subfolders included) and lists them so the project can
    be tagged with the repository the Enter agent flow launches in.

    Args:
        project_id: The project being tagged with a repository.
        return_to: ``"project"`` for the project submenu, ``"agent"`` for
            the send-to-agent project stage, or ``"worktree"`` to retry
            the Shift+W worktree picker after tagging.

    Returns:
        A route decision swallowing the key.
    """
    self._repo_return = return_to
    self._repo_project_id = project_id
    self._repo_choices = _facade().discover_git_repos(self.projects_root)
    projects = self.store.read_projects()
    current = next(
        (p.path for p in projects if p.id == project_id), None
    )
    self._repo_cursor = 0
    if current:
        relative = _facade().os.path.relpath(current, self.projects_root)
        if relative in self._repo_choices:
            self._repo_cursor = self._repo_choices.index(relative)
    self.mode = "project_repo"
    self.log_entry(
        "notes_mode.py__enter_project_repo",
        project_id=project_id,
        repos=len(self._repo_choices),
    )
    self.overlay.update(self._render_project_repo())
    return False, None, None


def _impl_NotesScreensMixin__enter_commit_log(self, project_id: str):
    """Open the read-only recent-commit log for a project (P → C).

    Answers "what landed lately, and what is still only local" without
    leaving the menu. The Git reads happen on a worker thread so the
    evdev loop never blocks on a slow or network-mounted checkout; the
    submenu paints a "reading…" line until :meth:`_drain_commit_log`
    applies the result.

    Args:
        project_id: The project whose tagged repo is read.

    Returns:
        A route decision swallowing the key.
    """
    project = next(
        (p for p in self.store.read_projects() if p.id == project_id), None
    )
    self._commit_log_project_id = project_id
    self._commit_log_project_name = project.name if project else "(project)"
    self._commit_log_repo_path = (project.path or "") if project else ""
    self._commit_log = None
    self._commit_log_cursor = 0
    self._commit_log_pending = False
    self._commit_log_message = ""
    self.mode = "commit_log"
    if not self._commit_log_repo_path:
        self._commit_log_message = "no repo tagged — press R in the project menu"
    else:
        self._start_commit_log_read()
    self.log_entry(
        "notes_mode.py__enter_commit_log",
        project_id=project_id,
        repo=self._commit_log_repo_path or None,
    )
    self.overlay.update(self._render_commit_log())
    return False, None, None


def _impl_NotesScreensMixin__enter_worktree_diff_menu(self):
    """Open the per-checkout uncommitted line-count breakdown (Alt+W).

    The projects menu and the bottom project bar show one summed
    ``[N] +A/-R`` per project; this submenu opens that sum up and lists
    every checkout — the tagged repo plus each linked worktree under the
    shared ``.worktrees`` store — that currently holds uncommitted changes,
    largest diff first. Read-only: no key in here touches a repository.

    Returns:
        A route decision swallowing the key.
    """
    self._worktree_diff_cursor = 0
    self._worktree_diff_filter = set()
    self._worktree_diff_page = 0
    self.mode = "worktree_diff"
    self._collect_worktree_diff_rows()
    self.logger.info(
        "notes_mode.py:enter_worktree_diff_menu",
        checkouts=len(self._worktree_diff_rows),
    )
    self.overlay.update(self._render_worktree_diff())
    return False, None, None


def _impl_NotesScreensMixin__enter_worktree_diff_agent_menu(self):
    """Start a new agent instance in the selected breakdown checkout.

    Reuses the shared send-to-agent selector (same CLI → model → effort
    stages, same ACC launcher) so the "a" hotkey behaves exactly like a
    note send, except the target is the highlighted worktree and the
    prompt is generated instead of taken from a note.

    Returns:
        A route decision swallowing the key; placeholder rows (no
        checkout yet) leave the breakdown untouched.
    """
    rows = self._worktree_diff_rows
    if not rows or not 0 <= self._worktree_diff_cursor < len(rows):
        return False, None, None
    row = rows[self._worktree_diff_cursor]
    path = row.entry.path if row.entry is not None else ""
    if not path:
        self.log_entry("notes_mode.py:worktree_agent_no_checkout")
        self.overlay.show("⚠ No checkout on this row", centered=True)
        return False, None, None
    # Send mode state must be clean: no note, no multi-selection, and no
    # leftover config-edit context that would save instead of launch.
    self._clear_agent_config_state()
    self._agent_worktree_launch = path
    self._agent_note = _facade()._worktree_agent_prompt(path)
    self._agent_note_id = None
    self._agent_multi_ids = []
    self._agent_projects = []
    self._agent_path = path
    self._agent_untagged_folder = None
    self._agent_cli = None
    self._agent_model_flag = None
    self._agent_effort_flag = None
    self._agent_cursor = 0
    self._agent_stage = "cli"
    self.mode = "agent"
    self.log_entry("notes_mode.py:worktree_agent_menu_opened", path=path)
    self.overlay.update(self._render_agent_menu())
    return False, None, None


def _impl_NotesScreensMixin__enter_note_worktree(self, *, allow_repo_detour: bool=True):
    """Open the worktree picker for the selected active note (Shift+W).

    Lists the git worktrees of the note's project repo sorted by last
    commit time (newest first) so a partial attempt can be pinned to the
    note; the launch prompt then tells a fresh agent context window (or a
    newer model) to continue that branch instead of starting over. A note
    without a project gets an explanatory line instead of a list, and a
    project without a tagged repo routes into the repo picker first.

    Args:
        allow_repo_detour: When True (the Shift+W entry point) an
            untagged project routes into the repo picker. False on the
            way back from that detour so cancelling it shows the hint
            instead of looping into the picker forever.

    Returns:
        A route decision swallowing the key.
    """
    entry = self._entry_at_unified_index(self.cursor)
    if entry is None:
        return False, None, None
    project = self._project_for_entry(entry, refresh=True)
    self._worktree_choices = []
    self._worktree_cursor = 0
    self._worktree_message = None
    if project is None:
        self._worktree_message = (
            "note has no project — tag one (P) before assigning a worktree"
        )
    elif not project.path:
        if allow_repo_detour:
            # Make the user tag a repo first: reuse the existing picker
            # and come back here once it closes.
            self.log_entry(
                "notes_mode.py__worktree_needs_repo", project_id=project.id
            )
            return self._enter_project_repo(project.id, return_to="worktree")
        self._worktree_message = (
            f"project {project.name} has no tagged repo — tag one (P → R)"
        )
    else:
        self._worktree_choices = _facade().list_repo_worktrees(project.path)
        if not self._worktree_choices:
            self._worktree_message = (
                f"no git worktrees found for {project.path}"
            )
        elif entry.agent_worktree:
            for index, (path, _branch, _stamp) in enumerate(
                self._worktree_choices
            ):
                if path == entry.agent_worktree:
                    self._worktree_cursor = index
                    break
    self.mode = "worktree"
    self.log_entry(
        "notes_mode.py__enter_note_worktree",
        note_id=entry.id,
        worktrees=len(self._worktree_choices),
    )
    self.overlay.update(self._render_note_worktree())
    return False, None, None


def _impl_NotesScreensMixin__enter_transfer_mode(self):
    """Open Shift+Enter transfer mode for the selected active note.

    Detects the note's project, lists its worktrees for ↑/↓ selection,
    and accepts a free-text prompt. In-progress notes also get compact
    toggle + transcript sizing / context-fill bars and launch via ACC
    ``transfer``. Todo and other non-in-progress notes only assign the
    chosen worktree (no transcript).

    Returns:
        A swallow decision with the transfer overlay open, or a no-op
        when the selection is empty.
    """
    entry = self._entry_at_unified_index(self.cursor)
    if entry is None:
        return False, None, None
    section = self._cursor_section()
    project = self._project_for_entry(entry, refresh=True)
    self._transfer_note_id = entry.id
    self._transfer_section = section
    self._transfer_compact = False
    self._transfer_message = None
    self._transfer_token_estimate = 0
    self._transfer_transcript_preview = None
    self._transfer_editor.reset("")
    self._worktree_choices = []
    self._worktree_cursor = 0
    self._worktree_message = None
    if project is None:
        self._worktree_message = (
            "note has no project — tag one (P) before transferring"
        )
    elif not project.path:
        self._worktree_message = (
            f"project {project.name} has no tagged repo — tag one (P → R)"
        )
    else:
        self._worktree_choices = _facade().list_repo_worktrees(project.path)
        if not self._worktree_choices:
            self._worktree_message = (
                f"no git worktrees found for {project.path}"
            )
        elif entry.agent_worktree:
            for index, (path, _branch, _stamp) in enumerate(
                self._worktree_choices
            ):
                if path == entry.agent_worktree:
                    self._worktree_cursor = index
                    break
    # Free-text-only token estimate on the hotkey thread. Full transcript
    # capture is forbidden here (AGENTS.md "Input / evdev safety") — it
    # runs only on the transfer background worker / ACC subprocess.
    if section == "in_progress":
        self._transfer_transcript_preview = None
        self._refresh_transfer_token_estimate_from_prompt()
    self.mode = "transfer"
    self.log_entry(
        "notes_mode.py__enter_transfer_mode",
        note_id=entry.id,
        section=section,
        worktrees=len(self._worktree_choices),
    )
    self.overlay.update(self._render_transfer())
    return False, None, None


def _impl_NotesScreensMixin__enter_agent_menu(self):
    """Start the send-to-agent flow for the selected active note.

    A note tagged with a repo-tagged project goes straight to the CLI
    menu. An untagged note, or one whose project has no tagged repo,
    first shows a project picker (arrows or 1-0); confirming a project
    with a repo tags that project on the note permanently. The goal
    prefix is not managed here: the acc
    launchers already prepend /goal themselves when automatic goal
    setting is enabled.

    Returns:
        A route decision swallowing the key.
    """
    entry = self._entry_at_unified_index(min(self.cursor, max(len(self.notes) - 1, 0)))
    if entry is None:
        return False, None, None
    projects = self.store.read_projects()
    project = next((p for p in projects if p.id == entry.project), None)
    self._agent_note = entry.text
    self._agent_note_id = entry.id
    # A single-note send must never launch a stale multi-selection.
    self._agent_multi_ids = []
    # Send mode must never inherit a leftover config-edit context; if it
    # did, the final stage would save instead of launch.
    self._clear_agent_config_state()
    self._agent_cli = None
    self._agent_model_flag = None
    self._agent_effort_flag = None
    self._agent_cursor = 0
    if project is None:
        # No project on the note: pick one from the list first.
        if not projects:
            self.overlay.update(self._render_view())
            self.overlay.show(
                "⚠ No projects yet — add one in the project menu (p)",
                centered=True,
            )
            return False, None, None
        # Sending an untagged note is confirmed first (same danger popup
        # as Shift+Del) so an uncategorized send is never accidental;
        # Enter then opens the project picker, Alt+Enter sends straight
        # into the uncategorized folder shown in the prompt (Alt+R changes
        # it), Esc cancels the send.
        preview = entry.text if len(entry.text) <= 60 else entry.text[:57] + "…"
        folder = _facade().uncategorized_send.resolve_uncategorized_folder(
            logger=self.logger
        )
        self._pending_agent_untagged = {
            "id": entry.id,
            "preview": preview,
            "folder": folder or "",
        }
        self.log_entry(
            "notes_mode.py__arm_agent_untagged_confirm",
            note_id=entry.id,
            folder=folder,
        )
        self._show_agent_untagged_confirm_popup()
        self.overlay.update(self._render_view())
        return False, None, None
    if not project.path:
        self.log_entry(
            "notes_mode.py__enter_agent_menu_no_repo", project=entry.project
        )
        self._agent_projects = projects
        self._agent_path = None
        self._agent_untagged_folder = None
        self._agent_stage = "project"
        self.mode = "agent"
        self.overlay.update(self._render_agent_menu())
        return False, None, None
    self._agent_projects = []
    self._agent_path = project.path
    self._agent_untagged_folder = None
    self._agent_stage = "cli"
    self.mode = "agent"
    self.log_entry(
        "notes_mode.py__enter_agent_menu", project=project.id, path=project.path
    )
    self.overlay.update(self._render_agent_menu())
    return False, None, None


