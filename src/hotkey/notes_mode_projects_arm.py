"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_projects.py (SRP split): arm.

The facade notes_mode_projects.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from pathlib import Path
from collections.abc import (
    Callable,
    Mapping,
    Sequence,
)
from ..notes.copy_notifier import (
    estimate_export_tokens,
)
from ..notes.job_queue import (
    KIND_EXPORT_COMPRESS,
    KIND_PROJECT_PROMPT,
)
from ..notes.project_system_prompt import (
    ProjectPromptProgress,
    ProjectPromptResult,
)
from ..notes.project_export import (
    ProjectExportCompressProgress,
    ProjectExportCompressResult,
    count_project_notes_by_status,
    format_project_export,
)
from ..openrouter_client import (
    STATUS_OK,
)
from ..notes.notes_store import (
    GithubActivityEntry,
    NoteEntry,
    NotesStore,
    ProjectCompletion,
    ProjectEntry,
)
from ..notes.project_rename import (
    ProjectRenameResult,
    normalize_project_name,
)
from ..notes.browse_filter import (
    FILTER_NONE,
    _matches_or_dimension,
)
from ..notes.primary_monitor import resolve_primary_monitor
from ..notes.acc_projects import effective_workspace
from ..notes.workspace_runtime import (
    build_workspace_launch_env,
    monitor_label,
    tile_label,
    workspace_label,
)
from ..overlay.notes_display import (
    FORK_FG_END,
    FORK_FG_MARKER,
    STAR_FG_END,
    STAR_FG_MARKER,
    format_default_monitor_label,
    format_progress_bar,
    project_row_prefix,
)
from .notes_mode_constants import (
    CONFIRM_OVERLAY_COLOR,
    PROJECT_EXPORT_OVERLAY_COLOR,
    PROJECT_PROMPT_OVERLAY_COLOR,
    RouteDecision,
    _MENU_PROGRESS_BAR_WIDTH,
    _color_hex,
    _join_hint_segments,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_projects (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_projects module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_projects')


def _impl_NotesProjectsMixin__arm_project_merge(self):
    """Arm merge for the highlighted project and enter destination-pick.

    Requires at least two projects so a distinct destination exists. Esc
    cancels; Enter on a different project opens the confirmation popup.

    Returns:
        A swallow decision with the projects menu redrawn for pick mode,
        or unchanged when merge cannot start.
    """
    if len(self._projects) < 2:
        self.log_entry(
            "notes_mode.py__arm_project_merge_rejected",
            reason="need_two_projects",
            project_count=len(self._projects),
        )
        self.overlay.update(self._render_project_menu())
        return False, None, None
    project = self._projects[self._project_cursor]
    self._pending_project_merge = {
        "stage": "pick_dest",
        "source_id": project.id,
        "source_name": project.name,
    }
    self.log_entry(
        "notes_mode.py__arm_project_merge",
        source_id=project.id,
        source_name=project.name,
    )
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesProjectsMixin__cancel_project_merge(self):
    """Abort a pending project merge without changing the notes document.

    Always restores ``mode`` to the projects submenu so a cancelled confirm
    cannot leave the controller on a different mode while the projects
    menu is painted (e.g. if a global shortcut ever slipped through).

    Returns:
        A swallow decision staying in the projects menu.
    """
    pending = self._pending_project_merge
    if pending is not None:
        self.log_entry(
            "notes_mode.py__cancel_project_merge",
            source_id=pending.get("source_id"),
            dest_id=pending.get("dest_id"),
            stage=pending.get("stage"),
        )
    self._pending_project_merge = None
    self._hide_confirm_popup()
    self.mode = "project"
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesProjectsMixin__arm_project_delete(self):
    """Arm the red type-name confirmation for the highlighted project.

    Projects menu only: plain Delete no longer untags the note. The user
    must retype the project's stored name and press Enter; mismatch or empty
    input leaves the confirmation open and the project untouched.

    Returns:
        A swallow decision with the confirmation popup shown when a project
        is selected; otherwise leaves the project menu unchanged.
    """
    if not self._projects:
        return False, None, None
    project = self._projects[self._project_cursor]
    self._pending_project_delete = {"id": project.id, "name": project.name}
    self._project_delete_name_editor.reset("")
    self.log_entry(
        "notes_mode.py__arm_project_delete",
        project_id=project.id,
        name=project.name,
    )
    self._show_project_delete_confirm_popup()
    return False, None, None


def _impl_NotesProjectsMixin__copy_project_prompt_body_to_clipboard(self, result: ProjectPromptResult):
    """Copy a successful prompt's marker-free body to the system clipboard.

    Intended to run only on the project-prompt worker (or any non-hotkey
    path). Failures and missing clipboard helpers leave the clipboard
    untouched and never invent content.

    Args:
        result: Outcome of :meth:`ProjectSystemPromptService.generate`.
    """
    if result.status not in ("created", "updated", "tracked", "unchanged"):
        self.logger.info(
            "notes_mode.py:project_prompt_clipboard_skip",
            status=result.status,
            reason="unsuccessful",
        )
        return
    if self.clipboard_manager is None:
        self.logger.info(
            "notes_mode.py:project_prompt_clipboard_skip",
            status=result.status,
            reason="no_clipboard_manager",
        )
        return
    try:
        body = self.project_prompt_service.context_from_result(result)
    except Exception as error:  # pragma: no cover - defensive boundary
        self.logger.warn(
            "notes_mode.py:project_prompt_clipboard_context_failed",
            error=str(error),
        )
        return
    if not body or not isinstance(body, str):
        self.logger.info(
            "notes_mode.py:project_prompt_clipboard_skip",
            status=result.status,
            reason="empty_body",
        )
        return
    success = False
    try:
        success = bool(self.clipboard_manager.write_text(body))
    except Exception as error:  # pragma: no cover - defensive boundary
        self.logger.warn(
            "notes_mode.py:project_prompt_clipboard_write_failed",
            error=str(error),
        )
    self.logger.info(
        "notes_mode.py:project_prompt_clipboard",
        success=success,
        characters=len(body),
        project_id=self._project_prompt_project_id,
    )


def _impl_NotesProjectsMixin__assign_project(self, project_id: str | None):
    """Tag the target note (or compose draft) and leave the submenu.

    Args:
        project_id: The chosen project id, or ``None`` to clear the tag.

    Returns:
        A route decision swallowing the key.
    """
    self.log_entry("notes_mode.py__assign_project", project_id=project_id)
    if self._project_return == "compose":
        self._compose_project = project_id
        return self._leave_project_menu()
    if self.notes:
        # With a multi-selection the chosen project tags every marked
        # note; ids are re-resolved one at a time because store indices
        # shift as sibling stores change underneath.
        marked_ids = [
            entry.id
            for index in self._marked_display_indices()
            if (entry := self._entry_at_unified_index(index)) is not None
        ]
        if marked_ids:
            for note_id in marked_ids:
                source = self._store_for_note_id(note_id)
                if source is None:
                    continue
                store_index = next(
                    (
                        i
                        for i, entry in enumerate(source.read_entries_sorted())
                        if entry.id == note_id
                    ),
                    None,
                )
                if store_index is not None:
                    source.set_project_at(store_index, project_id)
            self.log_entry(
                "notes_mode.py__assign_project_multi",
                count=len(marked_ids),
                project_id=project_id,
            )
            self._reload_preserving_selection()
            return self._leave_project_menu()
        index = min(self.cursor, len(self.notes) - 1)
        self._active_store_for_cursor().set_project_at(
            self._store_index(index), project_id
        )
        self._reload_preserving_selection()
    return self._leave_project_menu()


def _impl_NotesProjectsMixin__assign_project_by_slot(self, slot: int, sweep_code: int):
    """Tag the selected note with the project in a quick-assign slot.

    Pressing the slot's number directly on the browse list mirrors the
    p-then-number submenu shortcut; pressing it again on a note already
    carrying that tag clears it. Left Ctrl (or plain digit) uses indices
    0–9; Right Ctrl alone uses 10–19 (see :func:`project_quick_assign_slot`).
    The held key arms hold-to-sweep so ↑/↓ replicate the resulting tag onto
    neighboring notes until release.

    The list re-renders and the selection follows the tagged note by
    stable id: a project change re-sorts the list (and can drop the note
    out of a tight project filter), so keeping the old row index would
    make it look like the note vanished or select a neighbor.

    Args:
        slot: Absolute zero-based project index (0–9 Left bank, 10–19 Right).
        sweep_code: Keycode of the pressed number key.

    Returns:
        A route decision swallowing the key.
    """
    if not self.notes:
        return False, None, None
    projects = self.store.read_projects()
    if slot >= len(projects):
        return False, None, None
    project_id = projects[slot].id
    marked_ids = [
        entry.id
        for index in self._marked_display_indices()
        if (entry := self._entry_at_unified_index(index)) is not None
    ]
    if marked_ids:
        self.store.begin_sync_batch()
        self._sweep_batch_open = True
        for note_id in marked_ids:
            source = self._store_for_note_id(note_id)
            if source is None:
                continue
            store_index = next(
                (
                    i
                    for i, entry in enumerate(source.read_entries_sorted())
                    if entry.id == note_id
                ),
                None,
            )
            if store_index is not None:
                source.set_project_at(store_index, project_id)
        self.log_entry(
            "notes_mode.py__assign_project_by_slot_multi",
            count=len(marked_ids),
            slot=slot,
            project_id=project_id,
        )
        self._reload_preserving_selection()
        self.overlay.update(self._render_view())
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        return False, None, None
    new_project = None if target.project == project_id else project_id
    # Clearing the project (pressing the same slot again) must not silently
    # eject the note from a project filter that does not include "none".
    # That looks like the note was deleted; refuse the clear instead.
    if (
        new_project is None
        and self._project_filter
        and not _facade()._matches_or_dimension(None, self._project_filter)
    ):
        self.log_entry(
            "notes_mode.py__refuse_project_clear_would_hide",
            note_id=target.id,
            slot=slot,
            project_filter=sorted(self._project_filter),
        )
        return False, None, None
    self.log_entry(
        "notes_mode.py__assign_project_by_slot",
        note_id=target.id,
        slot=slot,
        project_id=new_project,
    )
    # Open a sync batch before the first mutation so the whole keypress
    # (press plus any hold-to-sweep run) lands in one git commit on release
    # instead of one blocking commit+push per swept note.
    source = self._active_store_for_cursor()
    source.begin_sync_batch()
    self._sweep_batch_open = True
    source.set_project_at(self._store_index(index), new_project)
    self._sweep_code = sweep_code
    self._sweep_action = ("project", new_project)
    # Follow the note by stable id. Project changes re-sort the list and
    # can also drop a note out of a tight project filter (clearing the only
    # matching project). Keeping the old row index makes it look like the
    # note vanished when it only moved — or the cursor lands on a neighbor.
    self._reload_active_selection(target.id)
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesProjectsMixin__assign_compose_project_by_slot(self, slot: int):
    """Tag the compose draft with the project in a quick-assign slot.

    Pressing Left Ctrl plus the slot's number while composing tags projects
    1–10; Right Ctrl alone tags 11–20 (absolute zero-based ``slot``). That
    mirrors the project-submenu order without leaving the text editor.
    Pressing the slot that is already tagged clears it, matching the
    browse-list toggle behavior. The tag lives only in memory until the note
    is saved, so no store mutation happens here.

    Args:
        slot: Absolute zero-based project index (0–9 Left bank, 10–19 Right).

    Returns:
        A route decision swallowing the key.
    """
    projects = self.store.read_projects()
    if slot >= len(projects):
        return False, None, None
    project_id = projects[slot].id
    new_project = None if self._compose_project == project_id else project_id
    self._compose_project = new_project
    self.log_entry(
        "notes_mode.py__assign_compose_project_by_slot",
        slot=slot,
        project_id=new_project,
    )
    self.overlay.update(self._render_compose())
    return False, None, None


def _impl_NotesProjectsMixin__default_workspace_project(self):
    """Return the project a brand-new note starts tagged with, if any.

    While a workspace-filter view is on, a fresh capture is pre-tagged with
    the *first* project assigned to that workspace in store order, so notes
    written on a workspace land in that workspace's project without any
    extra keypress. Ctrl+Alt+←/→ (or the usual Ctrl+digit slot) still
    overrides it before the note is saved.

    Returns:
        The seed project id, or ``None`` when no workspace filter is active
        or the workspace has no assigned project.
    """
    if not self._workspace_filter_active:
        return None
    workspace = self._workspace_filter_workspace
    if workspace is None:
        return None
    return next(
        (
            project.id
            for project in self.store.read_projects()
            if project.workspace == workspace
        ),
        None,
    )


def _impl_NotesProjectsMixin__cycle_compose_project(self, direction: int):
    """Step the compose draft's project tag (Ctrl+Alt+←/→ while composing).

    In-memory only, exactly like :meth:`_assign_compose_project_by_slot`;
    the tag reaches the store when the note is saved.

    Args:
        direction: ``-1`` backwards, ``+1`` forwards.

    Returns:
        A route decision swallowing the key.
    """
    project_id = self._step_project_cycle(self._compose_project, direction)
    if project_id is None:
        return False, None, None
    self._compose_project = project_id
    self.log_entry(
        "notes_mode.py__cycle_compose_project",
        direction=direction,
        project_id=project_id,
    )
    self.overlay.update(self._render_compose())
    return False, None, None


def _impl_NotesProjectsMixin__cycle_selected_project(self, direction: int, sweep_code: int):
    """Step the highlighted note's project tag on the browse list.

    The browse-list sibling of :meth:`_cycle_compose_project`. Unlike the
    Ctrl+digit slot this never clears a tag, so it cannot eject a note from
    a project filter that excludes "none"; it also does not arm
    hold-to-sweep, since a held cycle would walk the project list rather
    than replicate one tag. Multi-selection is honored: every marked note
    is retagged to the same next project, computed from the note under the
    cursor so a mixed selection converges instead of scattering.

    Args:
        direction: ``-1`` backwards, ``+1`` forwards.
        sweep_code: Keycode of the pressed arrow. It is recorded as the
            sweep key purely so releasing it flushes the batched commit;
            ``_sweep_action`` stays ``None`` so ↑/↓ during the hold move
            the cursor normally instead of replicating a tag.

    Returns:
        A route decision swallowing the key.
    """
    if not self.notes:
        return False, None, None
    index = min(self.cursor, len(self.notes) - 1)
    target = self._entry_at_unified_index(index)
    if target is None:
        return False, None, None
    project_id = self._step_project_cycle(target.project, direction)
    if project_id is None:
        return False, None, None
    marked_ids = [
        entry.id
        for display_index in self._marked_display_indices()
        if (entry := self._entry_at_unified_index(display_index)) is not None
    ]
    if marked_ids:
        self.store.begin_sync_batch()
        self._sweep_batch_open = True
        self._sweep_code = sweep_code
        self._sweep_action = None
        for note_id in marked_ids:
            source = self._store_for_note_id(note_id)
            if source is None:
                continue
            store_index = next(
                (
                    i
                    for i, entry in enumerate(source.read_entries_sorted())
                    if entry.id == note_id
                ),
                None,
            )
            if store_index is not None:
                source.set_project_at(store_index, project_id)
        self.log_entry(
            "notes_mode.py__cycle_selected_project_multi",
            count=len(marked_ids),
            direction=direction,
            project_id=project_id,
        )
        self._reload_preserving_selection()
        self.overlay.update(self._render_view())
        return False, None, None
    self.log_entry(
        "notes_mode.py__cycle_selected_project",
        note_id=target.id,
        direction=direction,
        project_id=project_id,
    )
    source = self._active_store_for_cursor()
    source.begin_sync_batch()
    self._sweep_batch_open = True
    self._sweep_code = sweep_code
    self._sweep_action = None
    source.set_project_at(self._store_index(index), project_id)
    # Retagging re-sorts the list, so follow the note by stable id rather
    # than leaving the cursor parked on whatever slid into the old row.
    self._reload_active_selection(target.id)
    self.overlay.update(self._render_view())
    return False, None, None


