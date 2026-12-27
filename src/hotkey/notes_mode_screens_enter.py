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

from .. import native
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_screens")


def _impl_NotesScreensMixin__enter_time_editor(self):
    """Begin inline time editing: notify-before for events, deadline otherwise.

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().date_editor(self, _facade(), "time")
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_deadline_editor(self, target: NoteEntry | None=None, index: int | None=None):
    """Begin editing the selected note's deadline inline within the list.

    Parameters: self - controller; target - selected note; index - unified index.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} target=<private> index={index}")
    result = native.review_module().date_editor(self, _facade(), "deadline", target, index)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_notify_before_editor(self, target: NoteEntry, index: int):
    """Begin editing an event note's notify-before offset inline.

    Parameters: self - controller; target - selected note; index - unified index.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} target=<private> index={index}")
    result = native.review_module().date_editor(self, _facade(), "notify_before", target, index)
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
    result = native.review_module().date_editor(self, _facade(), "event")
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
    result = native.review_module().date_editor(self, _facade(), "schedule")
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
    native.review_module().note_menu(self, _facade(), "help", origin)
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
    native.review_module().calendar_month(self, _facade())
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
    native.review_module().note_menu(self, _facade(), "recurring", None)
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

    Parameters: self - controller.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().enter_screen(self, _facade(), "retry_prompt", None)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_agent_menu_multi(self, note_ids: list[str]):
    """Open the CLI/model/effort selector once for several notes.

    The project stage is skipped: each note launches in its own project
    repo (or the projects root when untagged), resolved per note at
    launch time, so one picker run fans out to every selected note.

    Parameters: self - controller; note_ids - selected note identities.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)} note_ids=<private>")
    result = native.review_module().enter_screen(self, _facade(), "agent_menu_multi", note_ids)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_filter(self):
    """Open the unified browse-list filter menu (S).

    Parameters: self - controller.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)}")
    native.review_module().note_menu(self, _facade(), "filter", None)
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
    native.review_module().note_menu(self, _facade(), "group", None)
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
    native.review_module().note_menu(self, _facade(), "group_config", group_id)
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

    Parameters: self - controller.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().enter_screen(self, _facade(), "dispatch_skills", None)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_dispatch_prompt(self):
    """Open the note-less dispatch-run picker.

    Unlike ``z`` (which stores skills *on* the selected note), this flow
    runs skills as the task itself: pick one or more dispatchable skills,
    pick the projects to run them against, optionally type extra context,
    and every selected project gets its own agent launched with the skill
    invocations leading the prompt.

    Parameters: self - controller.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().enter_screen(self, _facade(), "dispatch_prompt", None)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_dispatch_prompt_for_project(self, project: ProjectEntry):
    """Open the dispatch-run picker already scoped to one project.

    This is the Shift+Z entry point from the project submenu. The repo is
    settled before the flow starts, so the project-picking stage is skipped
    entirely: pick skills, optionally type context, Enter launches. Both
    entry points share :meth:`_advance_dispatch_prompt` and
    :meth:`_launch_dispatch_prompt`, so harness selection and prompt
    rendering stay identical to the note-less flow.

    Parameters: self - controller; project - selected project.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)} project=<private>")
    result = native.review_module().enter_screen(self, _facade(), "dispatch_prompt_for_project", project)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_group_members(self, group_id: str):
    """Open the project membership picker for one group.

    Parameters: self - controller; group_id - group identity.
    Returns: routing decision for the triggering key.
    """
    print(f"self={object.__repr__(self)} group_id=<private>")
    native.review_module().note_menu(self, _facade(), "group_members", group_id)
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
    native.review_module().note_menu(self, _facade(), "tag", source)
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
    native.review_module().note_menu(self, _facade(), "tag_config", tag_id)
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

    Parameters: self - controller; project_id - project identity; return_to - return screen.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)} project_id=<private> return_to={return_to}")
    result = native.review_module().enter_screen(self, _facade(), "project_repo", project_id, return_to)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_commit_log(self, project_id: str):
    """Open the read-only recent-commit log for a project (P → C).

    Answers "what landed lately, and what is still only local" without
    leaving the menu. The Git reads happen on a worker thread so the
    evdev loop never blocks on a slow or network-mounted checkout; the
    submenu paints a "reading…" line until :meth:`_drain_commit_log`
    applies the result.

    Parameters: self - controller; project_id - project identity.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)} project_id=<private>")
    result = native.review_module().enter_screen(self, _facade(), "commit_log", project_id)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_worktree_diff_menu(self):
    """Open the per-checkout uncommitted line-count breakdown (Alt+W).

    The projects menu and the bottom project bar show one summed
    ``[N] +A/-R`` per project; this submenu opens that sum up and lists
    every checkout — the tagged repo plus each linked worktree under the
    shared ``.worktrees`` store — that currently holds uncommitted changes,
    largest diff first. Read-only: no key in here touches a repository.

    Parameters: self - controller.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().enter_screen(self, _facade(), "worktree_diff_menu", None)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_worktree_diff_agent_menu(self):
    """Start a new agent instance in the selected breakdown checkout.

    Reuses the shared send-to-agent selector (same CLI → model → effort
    stages, same ACC launcher) so the "a" hotkey behaves exactly like a
    note send, except the target is the highlighted worktree and the
    prompt is generated instead of taken from a note.

    Parameters: self - controller.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().enter_screen(self, _facade(), "worktree_diff_agent_menu", None)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_note_worktree(self, *, allow_repo_detour: bool=True):
    """Open the worktree picker for the selected active note (Shift+W).

    Lists the git worktrees of the note's project repo sorted by last
    commit time (newest first) so a partial attempt can be pinned to the
    note; the launch prompt then tells a fresh agent context window (or a
    newer model) to continue that branch instead of starting over. A note
    without a project gets an explanatory line instead of a list, and a
    project without a tagged repo routes into the repo picker first.

    Parameters: self - controller; allow_repo_detour - offer repository setup.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)} allow_repo_detour={allow_repo_detour}")
    result = native.review_module().enter_screen(self, _facade(), "note_worktree", allow_repo_detour)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_transfer_mode(self):
    """Open Shift+Enter transfer mode for the selected active note.

    Detects the note's project, lists its worktrees for ↑/↓ selection,
    and accepts a free-text prompt. In-progress notes also get compact
    toggle + transcript sizing / context-fill bars and launch via ACC
    ``transfer``. Todo and other non-in-progress notes only assign the
    chosen worktree (no transcript).

    Parameters: self - controller.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().enter_screen(self, _facade(), "transfer_mode", None)
    print("result=<private>")
    return result


def _impl_NotesScreensMixin__enter_agent_menu(self):
    """Start the send-to-agent flow for the selected active note.

    A note tagged with a repo-tagged project goes straight to the CLI
    menu. An untagged note, or one whose project has no tagged repo,
    first shows a project picker (arrows or 1-0); confirming a project
    with a repo tags that project on the note permanently. The goal
    prefix is not managed here: the acc
    launchers already prepend /goal themselves when automatic goal
    setting is enabled.

    Parameters: self - controller.
    Returns: the triggering key decision.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().enter_screen(self, _facade(), "agent_menu", None)
    print("result=<private>")
    return result


