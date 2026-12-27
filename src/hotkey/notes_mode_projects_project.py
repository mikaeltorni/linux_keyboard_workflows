"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_projects.py (SRP split): project.

The facade notes_mode_projects.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import sys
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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_projects")


def _impl_NotesProjectsMixin_set_github_activity_refresh(self, request: Callable[[], None] | None):
    """Register the monitor's nonblocking, on-demand refresh request.

    Parameters: self - notes controller; request - optional monitor refresh callback.
    Returns: None.
    """
    print(f"self=<private> request=<private>", file=sys.stderr)
    self._github_activity_refresh_request = request
    print(None, file=sys.stderr)


def _impl_NotesProjectsMixin_queue_github_activity_poll_complete(self, entries: Sequence[GithubActivityEntry]):
    """Cache worker-loaded entries and repaint an open log after a scan.

    Parameters: self - notes controller; entries - activity rows.
    Returns: None.
    """
    print(f"self=<private> entries=<private>", file=sys.stderr)
    self._github_activity_entries = tuple(entries)
    if not self.active or self.mode != "github_activity":
        print(None, file=sys.stderr)
        return
    self._github_activity_poll_pending.set()
    wakeup = self._external_edit_wakeup
    if wakeup is not None:
        wakeup()
    print(None, file=sys.stderr)


def _impl_NotesProjectsMixin__selected_entry_project(self):
    """Return the project id of the currently selected list note, if any.

    Parameters: self - notes controller.
    Returns: selected project ID or None.
    """
    print(f"self=<private>", file=sys.stderr)
    entry = self._entry_at_unified_index(min(self.cursor, max(len(self.notes) - 1, 0)))
    if entry is None:
        print(None, file=sys.stderr)
        return None
    print("<private project>", file=sys.stderr)
    return entry.project


def _impl_NotesProjectsMixin__resolve_export_project(self):
    """Return the project to export from the main notes list.

    Prefers the selected note's project tag. When the browse list is
    filtered to exactly one project id (and the selected note has no tag),
    that filter project is used so a project-scoped view can still export
    with **I** without opening the projects submenu.

    Parameters: self - notes controller.
    Returns: export project or None.
    """
    print(f"self=<private>", file=sys.stderr)
    project_id = self._selected_entry_project()
    if project_id is None and len(self._project_filter) == 1:
        project_id = next(iter(self._project_filter))
    if not project_id:
        print(None, file=sys.stderr)
        return None
    self._projects = self.store.read_projects()
    project = next((p for p in self._projects if p.id == project_id), None)
    if project is None:
        self.logger.warn(
            "notes_mode.py:export_project_missing",
            project_id=project_id,
        )
    print("<private project>", file=sys.stderr)
    return project


def _impl_NotesProjectsMixin__start_project_export_compress(self, project: ProjectEntry, stores: Mapping[str, NotesStore | None], note_count: int, status_counts: Sequence[tuple[str, int]] | None=None):
    """Enqueue Qwen Flash features compression on the shared LLM job panel.

    Prefers :attr:`job_coordinator` so multiple compress (and system
    prompt) starts stack in the bottom-right panel instead of being dropped
    while one job runs. Falls back to the legacy modal progress path when
    no coordinator is configured (tests without the panel).

    Parameters: self - notes controller; project - selected project; stores - status stores; note_count - tagged note count; status_counts - optional counts by status.
    Returns: consumed key decision.
    """
    print(f"self=<private> project=<private> stores=<private> note_count={note_count} status_counts=<private>", file=sys.stderr)
    self.logger.info(
        "notes_mode.py:project_export_compress_start",
        project_id=project.id,
        project_name=project.name,
        note_count=note_count,
        via_coordinator=self.job_coordinator is not None,
    )
    if self.job_coordinator is not None:
        def work(progress) -> None:
            """Execute the queued project job.

            Parameters: progress - worker progress.
            Returns: None.
            """
            print(f"progress=<private>", file=sys.stderr)
            def on_stage(stage: _facade().ProjectExportCompressProgress) -> None:
                """Forward stage progress to the panel.

                Parameters: stage - current stage.
                Returns: None.
                """
                print(f"stage=<private>", file=sys.stderr)
                progress(stage.percent, stage.message)
                print(None, file=sys.stderr)

            self._export_project_notes_compress_worker(
                project,
                stores,
                note_count,
                status_counts,
                progress_callback=on_stage,
            )
            print(None, file=sys.stderr)

        self.job_coordinator.enqueue(
            kind=_facade().KIND_EXPORT_COMPRESS,
            label=project.name,
            work=work,
        )
        print((False,None,None), file=sys.stderr)
        return False, None, None

    # Legacy single-job modal path (no multi-job panel).
    self.mode = "project_export"
    self.overlay.set_color(_facade().PROJECT_EXPORT_OVERLAY_COLOR)
    if self._project_export_running:
        self.overlay.update(self._render_project_export())
        print((False,None,None), file=sys.stderr)
        return False, None, None
    self._project_export_project_id = project.id
    self._project_export_project_name = project.name
    self._project_export_running = True
    self._project_export_progress = _facade().ProjectExportCompressProgress(0, "Queued…")
    self._project_export_result = None
    self._project_export_clipboard_success = None
    self.overlay.update(self._render_project_export())

    def _run() -> None:
        """Execute the modal project job.

        Parameters: none.
        Returns: None.
        """
        print(f"parameters=none", file=sys.stderr)
        self._export_project_notes_compress_worker(
            project, stores, note_count, status_counts
        )
        print(None, file=sys.stderr)

    self._project_export_thread_runner(_run)
    print((False,None,None), file=sys.stderr)
    return False, None, None


def _impl_NotesProjectsMixin__queue_project_export_progress(self, progress: ProjectExportCompressProgress, *, result: ProjectExportCompressResult | None=None, clipboard_success: bool | None=None):
    """Queue a compress-worker update and wake the interceptor event loop.

    Parameters: self - notes controller; progress - worker progress; result - final worker result; clipboard_success - clipboard write status.
    Returns: None.
    """
    print(f"self=<private> progress=<private> result=<private> clipboard_success={clipboard_success}", file=sys.stderr)
    with self._project_export_lock:
        self._project_export_pending = (progress, result, clipboard_success)
    if self._external_edit_wakeup is not None:
        self._external_edit_wakeup()
    print(None, file=sys.stderr)


def _impl_NotesProjectsMixin__start_project_prompt(self, project: ProjectEntry, *, copy_to_clipboard: bool=False):
    """Start selected-project prompt generation on a background worker.

    When :attr:`job_coordinator` is set, jobs enqueue on the shared
    bottom-right panel so multiple system-prompt updates stack instead of
    the second start being ignored while the first is running. Without a
    coordinator the legacy modal progress screen is used.

    Parameters: self - notes controller; project - selected project; copy_to_clipboard - copy generated body.
    Returns: consumed key decision.
    """
    print(f"self=<private> project=<private> copy_to_clipboard={copy_to_clipboard}", file=sys.stderr)
    self.logger.info(
        "notes_mode.py:project_prompt_start",
        project_id=project.id,
        project_name=project.name,
        copy_to_clipboard=copy_to_clipboard,
        via_coordinator=self.job_coordinator is not None,
    )
    if not self.project_prompt_service.available:
        if self.job_coordinator is not None:
            def fail(_progress) -> None:
                """Report missing Git storage.

                Parameters: _progress - unused callback.
                Returns: None.
                """
                print(f"_progress=<private>", file=sys.stderr)
                raise RuntimeError("Git-backed NOTES repository required")

            self.job_coordinator.enqueue(
                kind=_facade().KIND_PROJECT_PROMPT,
                label=project.name,
                work=fail,
            )
            print((False,None,None), file=sys.stderr)
            return False, None, None
        self.mode = "project_prompt"
        self.overlay.set_color(_facade().PROJECT_PROMPT_OVERLAY_COLOR)
        self._project_prompt_progress = _facade().ProjectPromptProgress(
            100,
            "Git-backed NOTES repository required.",
        )
        self._project_prompt_result = _facade().ProjectPromptResult(
            "git_notes_required",
            None,
            detail="Git-backed NOTES repository required",
        )
        self.overlay.update(self._render_project_prompt())
        print((False,None,None), file=sys.stderr)
        return False, None, None

    stores = {
        "Todo": self.store,
        "In progress": self.in_progress_store,
        "Scheduled": self.scheduled_store,
        "Blocked": self.blocked_store,
        "Done": self.done_store,
        "History": self.history_store,
    }

    if self.job_coordinator is not None:
        def work(progress) -> None:
            """Execute the queued project job.

            Parameters: progress - worker progress.
            Returns: None.
            """
            print(f"progress=<private>", file=sys.stderr)
            def on_stage(stage: _facade().ProjectPromptProgress) -> None:
                """Forward stage progress to the panel.

                Parameters: stage - current stage.
                Returns: None.
                """
                print(f"stage=<private>", file=sys.stderr)
                progress(stage.percent, stage.message)
                print(None, file=sys.stderr)

            try:
                result = self.project_prompt_service.generate(
                    project,
                    stores,
                    progress_callback=on_stage,
                )
            except Exception as error:  # defensive worker boundary
                self.logger.error(
                    "notes_mode.py:project_prompt_worker_failed",
                    project_id=project.id,
                    error=str(error),
                )
                raise RuntimeError(str(error)) from error
            if copy_to_clipboard:
                self._copy_project_prompt_body_to_clipboard(result)
            if result.status in ("created", "updated", "tracked", "unchanged"):
                progress(100, "Project prompt complete.")
                print(None, file=sys.stderr)
                return
            raise RuntimeError(self._project_prompt_error_message(result))
            print(None, file=sys.stderr)

        self.job_coordinator.enqueue(
            kind=_facade().KIND_PROJECT_PROMPT,
            label=project.name,
            work=work,
        )
        print((False,None,None), file=sys.stderr)
        return False, None, None

    # Legacy single-job modal path.
    self.mode = "project_prompt"
    self.overlay.set_color(_facade().PROJECT_PROMPT_OVERLAY_COLOR)
    if self._project_prompt_running:
        self.overlay.update(self._render_project_prompt())
        print((False,None,None), file=sys.stderr)
        return False, None, None
    self._project_prompt_project_id = project.id
    self._project_prompt_project_name = project.name
    self._project_prompt_running = True
    self._project_prompt_progress = _facade().ProjectPromptProgress(0, "Queued…")
    self._project_prompt_result = None
    self.overlay.update(self._render_project_prompt())

    def _run() -> None:
        """Execute the modal project job.

        Parameters: none.
        Returns: None.
        """
        print(f"parameters=none", file=sys.stderr)
        try:
            result = self.project_prompt_service.generate(
                project,
                stores,
                progress_callback=self._queue_project_prompt_progress,
            )
        except Exception as error:  # defensive worker boundary
            self.logger.error(
                "notes_mode.py:project_prompt_worker_failed",
                project_id=project.id,
                error=str(error),
            )
            result = _facade().ProjectPromptResult(
                "error",
                None,
                detail=str(error),
            )
        if copy_to_clipboard:
            self._copy_project_prompt_body_to_clipboard(result)
        final_message = (
            "Project prompt complete."
            if result.status in ("created", "updated", "tracked", "unchanged")
            else self._project_prompt_error_message(result)
        )
        self._queue_project_prompt_progress(
            _facade().ProjectPromptProgress(100, final_message),
            result=result,
        )
        print(None, file=sys.stderr)

    self._project_prompt_thread_runner(_run)
    print((False,None,None), file=sys.stderr)
    return False, None, None


def _impl_NotesProjectsMixin__queue_project_prompt_progress(self, progress: ProjectPromptProgress, *, result: ProjectPromptResult | None=None):
    """Queue a worker update and wake the interceptor event loop.

    Parameters: self - notes controller; progress - worker progress; result - final worker result.
    Returns: None.
    """
    print(f"self=<private> progress=<private> result=<private>", file=sys.stderr)
    with self._project_prompt_lock:
        self._project_prompt_pending = (progress, result)
    if self._external_edit_wakeup is not None:
        self._external_edit_wakeup()
    print(None, file=sys.stderr)


def _impl_NotesProjectsMixin__reorder_selected_project(self, direction: int, *, to_edge: bool):
    """Persist the selected project's move and keep its row highlighted.

    Parameters: self - Notes controller; direction - signed step; to_edge - move to the corresponding list edge.
    Returns: a consumed-key routing decision.
    """
    print(f"self={self} direction={direction} to_edge={to_edge}")
    project = self._projects[self._project_cursor]
    self._projects = self.store.move_project(project.id, direction, to_edge=to_edge)
    self._project_cursor = next(
        (i for i, entry in enumerate(self._projects) if entry.id == project.id), 0
    )
    self.overlay.update(self._render_project_menu())
    result = (False, None, None)
    print(result)
    return result


def _impl_NotesProjectsMixin__save_project_config(self):
    """Persist the config submenu (add or update) and return to the selector.

    Parameters: self - notes controller.
    Returns: consumed key decision.
    """
    print(f"self=<private>", file=sys.stderr)
    name = self._project_name_editor.buffer
    label = self._project_label_editor.buffer
    color = (
        self._project_color[0],
        self._project_color[1],
        self._project_color[2],
    )
    if self._project_config_id is None:
        saved = self.store.add_project(name, color, label)
    else:
        saved = self.store.update_project(
            self._project_config_id, name=name, color=color, label=label
        )
    self.log_entry(
        "notes_mode.py__save_project_config",
        saved=saved is not None,
        editing=self._project_config_id,
    )
    if saved is None:
        # Blank name or a full list (10 projects): stay in the editor.
        self.overlay.update(self._render_project_config())
        print((False,None,None), file=sys.stderr)
        return False, None, None
    self._projects = self.store.read_projects()
    self._project_cursor = next(
        (i for i, p in enumerate(self._projects) if p.id == saved.id), 0
    )
    self.mode = "project"
    self.overlay.update(self._render_project_menu())
    print((False,None,None), file=sys.stderr)
    return False, None, None


def _impl_NotesProjectsMixin__save_project_rename(self):
    """Start the deterministic repository rename on a worker thread.

    Parameters: self - notes controller.
    Returns: consumed key decision.
    """
    print(f"self=<private>", file=sys.stderr)
    project_id = self._project_rename_id
    new_name = _facade().normalize_project_name(self._project_rename_editor.buffer)
    if project_id is None:
        print((False,None,None), file=sys.stderr)
        return False, None, None
    project = next((item for item in self._projects if item.id == project_id), None)
    if project is None or not new_name:
        self._project_rename_status = "Enter a non-empty new name."
        self.overlay.update(self._render_project_rename())
        print((False,None,None), file=sys.stderr)
        return False, None, None
    if not project.path:
        self._project_rename_status = "Link a repository with R before renaming."
        self.overlay.update(self._render_project_rename())
        print((False,None,None), file=sys.stderr)
        return False, None, None
    if self._project_rename_running:
        print((False,None,None), file=sys.stderr)
        return False, None, None
    self._project_rename_running = True
    self._project_rename_status = "Queued repository rename…"
    self.log_entry(
        "notes_mode.py__start_project_rename",
        project_id=project_id,
        old_name=_facade().Path(project.path).name,
        new_name=new_name,
        path=project.path,
    )
    self.overlay.update(self._render_project_rename())

    def work() -> None:
        """Move/commit the repository, then repoint its stable Notes tag.

        Parameters: none.
        Returns: None.
        """
        print(f"parameters=none", file=sys.stderr)
        try:
            result = self.project_rename_service.rename(
                project.path,
                new_name,
            )
            if result.success:
                try:
                    with self.store.mutation_transaction():
                        backup = self._notes_backup(self.store.path)
                        self.logger.info(
                            "notes_mode.py:project_rename_notes_backup",
                            project_id=project_id,
                            path=str(backup),
                        )
                        saved = self.store.set_project_path(project_id, result.new_path)
                except Exception as error:
                    self.logger.error(
                        "notes_mode.py:project_rename_link_update_failed",
                        project_id=project_id,
                        new_path=result.new_path,
                        error=str(error),
                    )
                    saved = None
                if saved is None:
                    result = _facade().ProjectRenameResult(
                        False,
                        "store_error",
                        f"Repository moved to {result.new_path}, but its Notes link could not be updated.",
                        result.old_name,
                        result.new_name,
                        primary_branch=result.primary_branch,
                        commit=result.commit,
                        files_changed=result.files_changed,
                        replacements=result.replacements,
                        new_path=result.new_path,
                    )
        except Exception as error:  # defensive worker boundary
            self.logger.error(
                "notes_mode.py:project_rename_worker_failed",
                project_id=project_id,
                error=str(error),
            )
            result = _facade().ProjectRenameResult(
                False,
                "error",
                str(error),
                _facade().Path(project.path).name,
                new_name,
            )
        with self._project_rename_lock:
            self._project_rename_pending = result
        if self._external_edit_wakeup is not None:
            self._external_edit_wakeup()
        print(None, file=sys.stderr)

    self._project_rename_thread_runner(work)
    print((False,None,None), file=sys.stderr)
    return False, None, None


def _impl_NotesProjectsMixin__show_project_delete_confirm_popup(self):
    """Render the red type-name project-delete confirmation popup.

    Uses the same danger-red confirmation overlay as permanent note delete.
    When no popup overlay is wired, the projects menu footer shows the same
    instruction via :meth:`_project_delete_confirmation_line`.

    Parameters: self - notes controller.
    Returns: None.
    """
    print(f"self=<private>", file=sys.stderr)
    if self._pending_project_delete is None:
        print(None, file=sys.stderr)
        return
    body = self._project_delete_confirmation_line()
    if self.confirm_overlay is None:
        # Fallback: refresh the project menu so the footer shows the prompt.
        self.overlay.update(self._render_project_menu())
        print(None, file=sys.stderr)
        return
    self._show_confirmation_popup(body, color=_facade().CONFIRM_OVERLAY_COLOR)
    print(None, file=sys.stderr)


def _impl_NotesProjectsMixin__project_merge_confirmation_line(self):
    """Return the Enter/Esc prompt for a pending project merge.

    Names both the source project being absorbed and the destination that
    keeps its definition so the user can verify the direction before Enter.

    Parameters: self - notes controller.
    Returns: merge prompt or empty text.
    """
    pending = self._pending_project_merge
    if pending is None:
        return ""
    source = pending.get("source_name", "?")
    dest = pending.get("dest_name", "?")
    return _facade()._join_hint_segments(
        f"⚠ merge project «{source}» into «{dest}»?",
        "enter-confirm",
        "esc-cancel",
    )


def _impl_NotesProjectsMixin__show_project_merge_confirm_popup(self):
    """Render the red project-merge confirmation popup.

    Uses the same danger-red confirmation overlay as permanent note delete
    and project delete. When no popup overlay is wired, the projects menu
    footer shows the same text via :meth:`_project_merge_confirmation_line`.

    Parameters: self - notes controller.
    Returns: None.
    """
    print(f"self=<private>", file=sys.stderr)
    if (
        self._pending_project_merge is None
        or self._pending_project_merge.get("stage") != "confirm"
    ):
        print(None, file=sys.stderr)
        return
    body = self._project_merge_confirmation_line()
    if self.confirm_overlay is None:
        self.overlay.update(self._render_project_menu())
        print(None, file=sys.stderr)
        return
    self._show_confirmation_popup(body, color=_facade().CONFIRM_OVERLAY_COLOR)
    print(None, file=sys.stderr)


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
    print(f"self=<private>", file=sys.stderr)
    projects = self.store.read_projects()
    workspace = self._workspace_filter_workspace
    if self._workspace_filter_active and workspace is not None:
        scoped = [
            project.id
            for project in projects
            if project.workspace == workspace
        ]
        if scoped:
            print("<private project>", file=sys.stderr)
            return scoped
    print("<private project>", file=sys.stderr)
    return [project.id for project in projects]


def _impl_NotesProjectsMixin__save_group_config(self):
    """Persist the group name editor and return to the group submenu.

    Parameters: self - notes controller.
    Returns: consumed key decision.
    """
    print(f"self=<private>", file=sys.stderr)
    name = self._group_name_editor.buffer
    if self._group_config_id is None:
        saved = self.store.add_group(name)
    else:
        saved = self.store.update_group(self._group_config_id, name=name)
    self.log_entry(
        "notes_mode.py__save_group_config",
        saved=saved is not None,
        editing=self._group_config_id,
    )
    if saved is None:
        self.overlay.update(self._render_group_config())
        print((False,None,None), file=sys.stderr)
        return False, None, None
    self._groups = self.store.read_groups()
    self._group_cursor = next(
        (i for i, g in enumerate(self._groups) if g.id == saved.id), 0
    )
    self.mode = "group"
    self.overlay.update(self._render_group_menu())
    print((False,None,None), file=sys.stderr)
    return False, None, None


def _impl_NotesProjectsMixin__project_for_entry(self, entry: NoteEntry | None, *, refresh: bool=False):
    """Resolve project metadata without disk I/O during browse rendering.

    Parameters: self - notes controller; entry - optional note; refresh - reload catalog.
    Returns: matching project or None.
    """
    if entry is None or not entry.project:
        return None
    projects = self.store.read_projects() if refresh else self._projects
    return next(
        (project for project in projects if project.id == entry.project),
        None,
    )


def _impl_NotesProjectsMixin__slot_page_indicator(page: int, page_count: int, cycle_hint: str):
    """Return the bold pager row shown under a paginated project/tag list.

    Parameters: page - zero-based page; page_count - total pages; cycle_hint - paging shortcut.
    Returns: pager text.
    """
    return f"   ⟨ page {page + 1}/{page_count} · {cycle_hint} cycle ⟩"


