"""Python callbacks for the native project menu and background jobs."""
from __future__ import annotations

import sys
from collections.abc import Callable, Mapping, Sequence

from ..native import review_module
from ..notes.notes_store import GithubActivityEntry, NoteEntry, NotesStore, ProjectEntry
from ..notes.project_system_prompt import ProjectPromptProgress, ProjectPromptResult
from ..notes.project_export import ProjectExportCompressProgress, ProjectExportCompressResult
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_projects")


def _impl_NotesProjectsMixin_set_github_activity_refresh(self, request: Callable[[], None] | None):
    """Register the monitor's nonblocking, on-demand refresh request.

    Parameters: self - notes controller; request - optional monitor refresh callback.
    Returns: None.
    """
    return review_module().notes_set_github_activity_refresh(self, request)


def _impl_NotesProjectsMixin_queue_github_activity_poll_complete(self, entries: Sequence[GithubActivityEntry]):
    """Cache worker-loaded entries and repaint an open log after a scan.

    Parameters: self - notes controller; entries - activity rows.
    Returns: None.
    """
    return review_module().notes_queue_github_activity_poll_complete(self, entries)


def _impl_NotesProjectsMixin__selected_entry_project(self):
    """Return the project id of the currently selected list note, if any.

    Parameters: self - notes controller.
    Returns: selected project ID or None.
    """
    return review_module().notes_selected_entry_project(self)


def _impl_NotesProjectsMixin__resolve_export_project(self):
    """Return the project to export from the main notes list.

    Prefers the selected note's project tag. When the browse list is
    filtered to exactly one project id (and the selected note has no tag),
    that filter project is used so a project-scoped view can still export
    with **I** without opening the projects submenu.

    Parameters: self - notes controller.
    Returns: export project or None.
    """
    return review_module().notes_resolve_export_project(self)


def _impl_NotesProjectsMixin__start_project_export_compress(self, project: ProjectEntry, stores: Mapping[str, NotesStore | None], note_count: int, status_counts: Sequence[tuple[str, int]] | None=None):
    """Enqueue Qwen Flash features compression on the shared LLM job panel.

    Prefers :attr:`job_coordinator` so multiple compress (and system
    prompt) starts stack in the bottom-right panel instead of being dropped
    while one job runs. Falls back to the legacy modal progress path when
    no coordinator is configured (tests without the panel).

    Parameters: self - notes controller; project - selected project; stores - status stores; note_count - tagged note count; status_counts - optional counts by status.
    Returns: consumed key decision.
    """
    review_module().notes_start_project_export_compress(self, _facade(), project, stores, note_count, status_counts, _forward_stage)
    return False, None, None


def _impl_NotesProjectsMixin__queue_project_export_progress(self, progress: ProjectExportCompressProgress, *, result: ProjectExportCompressResult | None=None, clipboard_success: bool | None=None):
    """Queue a compress-worker update and wake the interceptor event loop.

    Parameters: self - notes controller; progress - worker progress; result - final worker result; clipboard_success - clipboard write status.
    Returns: None.
    """
    return review_module().notes_queue_progress(self, 'export', (progress, result, clipboard_success))


def _impl_NotesProjectsMixin__start_project_prompt(self, project: ProjectEntry, *, copy_to_clipboard: bool=False):
    """Start selected-project prompt generation on a background worker.

    When :attr:`job_coordinator` is set, jobs enqueue on the shared
    bottom-right panel so multiple system-prompt updates stack instead of
    the second start being ignored while the first is running. Without a
    coordinator the legacy modal progress screen is used.

    Parameters: self - notes controller; project - selected project; copy_to_clipboard - copy generated body.
    Returns: consumed key decision.
    """
    review_module().notes_start_project_prompt(self, _facade(), project, copy_to_clipboard, _forward_stage)
    return False, None, None


def _impl_NotesProjectsMixin__queue_project_prompt_progress(self, progress: ProjectPromptProgress, *, result: ProjectPromptResult | None=None):
    """Queue a worker update and wake the interceptor event loop.

    Parameters: self - notes controller; progress - worker progress; result - final worker result.
    Returns: None.
    """
    return review_module().notes_queue_progress(self, 'prompt', (progress, result))


def _impl_NotesProjectsMixin__reorder_selected_project(self, direction: int, *, to_edge: bool):
    """Persist the selected project's move and keep its row highlighted.

    Parameters: self - Notes controller; direction - signed step; to_edge - move to the corresponding list edge.
    Returns: a consumed-key routing decision.
    """
    review_module().notes_reorder_selected_project(self, direction, to_edge)
    return False, None, None


def _impl_NotesProjectsMixin__save_project_config(self):
    """Persist the config submenu (add or update) and return to the selector.

    Parameters: self - notes controller.
    Returns: consumed key decision.
    """
    review_module().notes_save_catalog(self, False)
    return False, None, None


def _impl_NotesProjectsMixin__save_project_rename(self):
    """Start the deterministic repository rename on a worker thread.

    Parameters: self - notes controller.
    Returns: consumed key decision.
    """
    review_module().notes_save_project_rename(self, _facade(), _update_link)
    return False, None, None


def _impl_NotesProjectsMixin__show_project_delete_confirm_popup(self):
    """Render the red type-name project-delete confirmation popup.

    Uses the same danger-red confirmation overlay as permanent note delete.
    When no popup overlay is wired, the projects menu footer shows the same
    instruction via :meth:`_project_delete_confirmation_line`.

    Parameters: self - notes controller.
    Returns: None.
    """
    return review_module().notes_confirm_project(self, _facade(), False)


def _impl_NotesProjectsMixin__project_merge_confirmation_line(self):
    """Return the Enter/Esc prompt for a pending project merge.

    Names both the source project being absorbed and the destination that
    keeps its definition so the user can verify the direction before Enter.

    Parameters: self - notes controller.
    Returns: merge prompt or empty text.
    """
    return review_module().notes_project_merge_confirmation_line(self, _facade())


def _impl_NotesProjectsMixin__show_project_merge_confirm_popup(self):
    """Render the red project-merge confirmation popup.

    Uses the same danger-red confirmation overlay as permanent note delete
    and project delete. When no popup overlay is wired, the projects menu
    footer shows the same text via :meth:`_project_merge_confirmation_line`.

    Parameters: self - notes controller.
    Returns: None.
    """
    return review_module().notes_confirm_project(self, _facade(), True)


def _impl_NotesProjectsMixin__project_cycle_ids(self):
    """Return the ordered project ids the Ctrl+Alt+←/→ cycle walks.

    With either workspace-filter view active (Left Ctrl+W or Left
    Ctrl+Shift+W) the cycle is restricted to the projects assigned to that
    filter's workspace, in store order, so cycling never leaves the desk
    the user is filtered to. With the filter off — or on a workspace that
    has no assigned projects at all — the cycle walks every project.

    ``self._workspace_filter`` is deliberately not reused here: the
    Ctrl+Shift+W view seeds it with ``FILTER_NONE`` and the empty-workspace
    case seeds it with a match-nothing sentinel, neither of which is a
    project id. The assignment is re-read from the store instead.

    Parameters: self - notes controller.
    Returns: ordered project IDs.
    """
    return review_module().notes_project_cycle_ids(self)


def _impl_NotesProjectsMixin__save_group_config(self):
    """Persist the group name editor and return to the group submenu.

    Parameters: self - notes controller.
    Returns: consumed key decision.
    """
    review_module().notes_save_catalog(self, True)
    return False, None, None


def _impl_NotesProjectsMixin__project_for_entry(self, entry: NoteEntry | None, *, refresh: bool=False):
    """Resolve project metadata without disk I/O during browse rendering.

    Parameters: self - notes controller; entry - optional note; refresh - reload catalog.
    Returns: matching project or None.
    """
    return review_module().notes_project_for_entry(self, entry, refresh)


def _impl_NotesProjectsMixin__slot_page_indicator(page: int, page_count: int, cycle_hint: str):
    """Return the bold pager row shown under a paginated project/tag list.

    Parameters: page - zero-based page; page_count - total pages; cycle_hint - paging shortcut.
    Returns: pager text.
    """
    return review_module().notes_slot_page_indicator(page, page_count, cycle_hint)


def _forward_stage(progress, stage):
    """Adapt service progress to the panel callback.

    Parameters: progress - panel callback; stage - current service update.
    Returns: None.
    """
    print("progress=<callback> stage=<private>", file=sys.stderr)
    progress(stage.percent, stage.message)
    print(None, file=sys.stderr)


def _update_link(self, project_id, path):
    """Keep the backup and relink inside the store's mutation transaction.

    Parameters: self - notes controller; project_id - stable project identity; path - new checkout.
    Returns: updated project or None.
    """
    print("self=<notes> project_id=<private> path=<private>", file=sys.stderr)
    with self.store.mutation_transaction():
        backup = self._notes_backup(self.store.path)
        self.logger.info(
            "notes_mode.py:project_rename_notes_backup",
            project_id=project_id,
            path=str(backup),
        )
        saved = self.store.set_project_path(project_id, path)
    print("<private project>", file=sys.stderr)
    return saved
