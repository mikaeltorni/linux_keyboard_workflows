"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_projects.py (SRP split): delete.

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


def _impl_NotesProjectsMixin_drain_github_activity_poll_complete(self):
    """Apply a queued log repaint on the input loop, never the worker."""
    if not self._github_activity_poll_pending.is_set():
        return
    self._github_activity_poll_pending.clear()
    self._github_activity_refreshing = False
    if self.active and self.mode == "github_activity":
        self.overlay.update(self._render_github_activity())
        self.logger.info("notes_mode.py:github_activity_refreshed")


def _impl_NotesProjectsMixin__enter_github_activity(self):
    """Open the read-only cross-project GitHub activity log."""
    self.mode = "github_activity"
    self.log_entry("notes_mode.py__enter_github_activity")
    request = self._github_activity_refresh_request
    self._github_activity_refreshing = request is not None
    self.overlay.update(self._render_github_activity())
    if request is not None:
        request()
    return False, None, None


def _impl_NotesProjectsMixin__execute_project_merge(self):
    """Run the store merge for the armed source/destination pair.

    Calls :meth:`NotesStore.merge_projects`, refreshes in-memory project
    lists and filters, hides the popup, and redraws the projects menu.

    Returns:
        A swallow decision staying in the project submenu.
    """
    pending = self._pending_project_merge
    if pending is None or pending.get("stage") != "confirm":
        return False, None, None
    source_id = pending["source_id"]
    dest_id = pending["dest_id"]
    self.log_entry(
        "notes_mode.py__execute_project_merge",
        source_id=source_id,
        dest_id=dest_id,
        source_name=pending.get("source_name"),
        dest_name=pending.get("dest_name"),
    )
    merged = self.store.merge_projects(source_id, dest_id)
    self._pending_project_merge = None
    self._hide_confirm_popup()
    if not merged:
        self.log_entry(
            "notes_mode.py__project_merge_failed",
            source_id=source_id,
            dest_id=dest_id,
        )
        self._projects = self.store.read_projects()
        self.overlay.update(self._render_project_menu())
        return False, None, None
    # Store merge already rewrote browse/workspace filters; reload the
    # in-memory applied set so a subsequent persist cannot wipe the
    # destination selection with a stale empty controller filter.
    self._load_applied_filters_from_store()
    if self._compose_project == source_id:
        self._compose_project = dest_id
    self._projects = self.store.read_projects()
    # Prefer landing the cursor on the surviving destination project.
    dest_index = next(
        (i for i, p in enumerate(self._projects) if p.id == dest_id),
        None,
    )
    if dest_index is not None:
        self._project_cursor = dest_index
    else:
        self._project_cursor = min(
            self._project_cursor, max(len(self._projects) - 1, 0)
        )
    self._project_completion_cache = None
    self._reload_preserving_selection()
    self.mode = "project"
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesProjectsMixin__execute_project_delete(self):
    """Remove the armed project after a matching type-name confirmation.

    Calls :meth:`NotesStore.remove_project`, refreshes in-memory project
    lists and filters, hides the popup, and redraws the projects menu.

    Returns:
        A swallow decision staying in the project submenu.
    """
    pending = self._pending_project_delete
    if pending is None:
        return False, None, None
    project_id = pending["id"]
    self.log_entry(
        "notes_mode.py__execute_project_delete",
        project_id=project_id,
        name=pending["name"],
    )
    removed = self.store.remove_project(project_id)
    self._pending_project_delete = None
    self._project_delete_name_editor.reset("")
    self._hide_confirm_popup()
    if not removed:
        self.log_entry(
            "notes_mode.py__project_delete_missing",
            project_id=project_id,
        )
        self._projects = self.store.read_projects()
        self.overlay.update(self._render_project_menu())
        return False, None, None
    self._project_filter.discard(project_id)
    if self._compose_project == project_id:
        self._compose_project = None
    self._persist_applied_filters()
    self._projects = self.store.read_projects()
    self._project_cursor = min(
        self._project_cursor, max(len(self._projects) - 1, 0)
    )
    self._project_completion_cache = None
    self._reload_preserving_selection()
    self.mode = "project"
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesProjectsMixin__export_project_notes(self, project: ProjectEntry, *, compress: bool=True, full_history: bool=False):
    """Copy project notes to the clipboard (compressed or full raw history).

    Bound in the projects submenu:

    - Plain **I**: LLM-compress notes (active + done) into a comprehensive
      key-features / completed-work list via
      :class:`ProjectExportCompressService` (Qwen Flash).
    - **Ctrl+I**: Format the full project history (including used/history)
      as raw Markdown with :func:`format_project_export` and no model call.

    Model calls, formatting of large histories, and clipboard writes run on
    a worker thread so the evdev hotkey loop never stalls (see AGENTS.md
    "Input / evdev safety"). The submenu stays open; a toast confirms the
    result. Notes stores are read-only.

    Args:
        project: The highlighted project-menu entry to export.
        compress: When True, run Qwen Flash compression; when False, raw
            Markdown only.
        full_history: When True, include the used/history store in the
            export map (Ctrl+I path).

    Returns:
        A swallow decision; the submenu is left as-is.
    """
    if self.clipboard_manager is None:
        self.log_entry(
            "notes_mode.py__export_project_notes",
            project_id=project.id,
            clipboard=False,
            compress=compress,
            full_history=full_history,
        )
        return False, None, None
    stores = self._project_export_stores(full_history=full_history)
    status_counts = _facade().count_project_notes_by_status(project.id, stores)
    note_count = sum(count for _, count in status_counts)
    self.log_entry(
        "notes_mode.py__export_project_notes",
        project_id=project.id,
        note_count=note_count,
        compress=compress,
        full_history=full_history,
    )
    if compress:
        return self._start_project_export_compress(
            project, stores, note_count, status_counts
        )
    document = _facade().format_project_export(project, stores)
    self.log_entry(
        "notes_mode.py__export_project_notes_raw",
        project_id=project.id,
        characters=len(document),
    )
    self._project_export_thread_runner(
        lambda: self._export_project_notes_worker(
            project.name, document, note_count, status_counts
        )
    )
    return False, None, None


def _impl_NotesProjectsMixin__export_project_notes_compress_worker(self, project: ProjectEntry, stores: Mapping[str, NotesStore | None], note_count: int, status_counts: Sequence[tuple[str, int]] | None=None, progress_callback: Callable[[ProjectExportCompressProgress], None] | None=None):
    """Compress project notes with Qwen Flash, then write the clipboard.

    Runs only on a worker thread. Failures never invent clipboard content;
    the progress callback (LLM panel or legacy modal) and copy-notifier
    report the outcome. Raises ``RuntimeError`` on failure when invoked via
    the shared coordinator so the job is marked failed in the panel.

    Args:
        project: Project whose notes are compressed.
        stores: Read-only status→store map used for compression input.
        note_count: Pre-counted tagged notes for the toast when the model
            path fails before a structured result is available.
        status_counts: Per-status counts for the success/failure toast.
        progress_callback: Optional stage receiver; defaults to the legacy
            modal drain path when omitted.
    """
    report = progress_callback or self._queue_project_export_progress
    result: _facade().ProjectExportCompressResult | None = None
    try:
        result = self.project_export_compress_service.compress(
            project,
            stores,
            progress_callback=report,
        )
    except Exception as error:  # pragma: no cover - defensive worker boundary
        self.logger.error(
            "notes_mode.py:export_project_notes_compress_failed",
            project_id=project.id,
            error=str(error),
        )
        result = _facade().ProjectExportCompressResult(
            "error",
            "",
            detail=str(error),
            note_count=note_count,
            status_counts=list(status_counts or []),
        )
    success = False
    document = result.document if result is not None else ""
    export_note_count = (
        result.note_count if result is not None else note_count
    )
    export_status_counts = (
        result.status_counts if result is not None else status_counts
    )
    if result is not None and result.status == _facade().STATUS_OK and document:
        report(_facade().ProjectExportCompressProgress(92, "Writing clipboard…"))
        try:
            success = bool(self.clipboard_manager.write_text(document))
        except Exception as error:  # pragma: no cover - defensive boundary
            self.logger.warn(
                "notes_mode.py:export_project_notes_compress_clipboard",
                error=str(error),
            )
    else:
        self.logger.warn(
            "notes_mode.py:export_project_notes_compress_skip",
            project_id=project.id,
            status=result.status if result is not None else "missing",
            detail=(result.detail if result is not None else "")[:300],
        )
    character_count = len(document) if document else 0
    if success:
        tokens = _facade().estimate_export_tokens(character_count)
        final_message = (
            f"Features list copied ({character_count} characters · ~{tokens} tokens)."
        )
    else:
        final_message = self._project_export_error_message(result, success)
    self.log_entry(
        "notes_mode.py__export_project_notes_result",
        success=success,
        note_count=export_note_count,
        compress=True,
        characters=character_count,
        status=result.status if result is not None else "missing",
    )
    if progress_callback is not None:
        report(_facade().ProjectExportCompressProgress(100, final_message))
    else:
        self._queue_project_export_progress(
            _facade().ProjectExportCompressProgress(100, final_message),
            result=result,
            clipboard_success=success,
        )
    notifier = self.copy_notifier
    if notifier is not None:
        notifier.show_project_export(
            project.name,
            export_note_count,
            success=success,
            status_counts=export_status_counts,
            character_count=character_count if success else None,
            compressed=True,
        )
    if not success and progress_callback is not None:
        raise RuntimeError(final_message)


def _impl_NotesProjectsMixin_drain_project_export_progress(self):
    """Apply the latest project-export worker update on the hotkey thread."""
    with self._project_export_lock:
        pending = self._project_export_pending
        self._project_export_pending = None
    if pending is None:
        return
    progress, result, clipboard_success = pending
    self._project_export_progress = progress
    if clipboard_success is not None:
        self._project_export_clipboard_success = clipboard_success
    if result is not None:
        self._project_export_result = result
        self._project_export_running = False
        self.logger.info(
            "notes_mode.py:project_export_compress_complete",
            project_id=self._project_export_project_id,
            status=result.status,
            clipboard_success=self._project_export_clipboard_success,
            note_count=result.note_count,
            characters=len(result.document or ""),
        )
    if self.active and self.mode == "project_export":
        self.overlay.update(self._render_project_export())


def _impl_NotesProjectsMixin__export_project_notes_worker(self, project_name: str, document: str, note_count: int, status_counts: Sequence[tuple[str, int]] | None=None):
    """Write a raw project export to the clipboard and surface the result.

    Runs on a worker thread (see :meth:`_export_project_notes`) so the
    clipboard subprocess never blocks the hotkey/evdev loop. Only the
    dedicated copy-notifier overlay (its own GTK process) is touched here.

    Args:
        project_name: Display name shown in the confirmation popup.
        document: The fully formatted export written to the clipboard.
        note_count: How many notes the export contained, shown in the popup.
        status_counts: Per-status ``(label, count)`` pairs counted on the
            hotkey thread, shown as a breakdown line in the popup.
    """
    success = False
    try:
        success = bool(self.clipboard_manager.write_text(document))
    except Exception as error:  # pragma: no cover - defensive boundary
        self.logger.warn("notes_mode.py:export_project_notes", error=str(error))
    character_count = len(document) if document else 0
    self.log_entry(
        "notes_mode.py__export_project_notes_result",
        success=success,
        note_count=note_count,
        compress=False,
        characters=character_count,
    )
    notifier = self.copy_notifier
    if notifier is not None:
        notifier.show_project_export(
            project_name,
            note_count,
            success=success,
            status_counts=status_counts,
            character_count=character_count if success else None,
            compressed=False,
        )


def _impl_NotesProjectsMixin_drain_project_prompt_progress(self):
    """Apply the latest project-prompt worker update on the hotkey thread."""
    with self._project_prompt_lock:
        pending = self._project_prompt_pending
        self._project_prompt_pending = None
    if pending is None:
        return
    progress, result = pending
    self._project_prompt_progress = progress
    if result is not None:
        self._project_prompt_result = result
        self._project_prompt_running = False
        self.logger.info(
            "notes_mode.py:project_prompt_complete",
            project_id=self._project_prompt_project_id,
            status=result.status,
            path=str(result.path) if result.path else None,
            characters=result.characters,
        )
    if self.active and self.mode == "project_prompt":
        self.overlay.update(self._render_project_prompt())


def _impl_NotesProjectsMixin_drain_project_rename_result(self):
    """Apply the worker result on the hotkey thread and repaint safely."""
    with self._project_rename_lock:
        result = self._project_rename_pending
        self._project_rename_pending = None
    if result is None:
        return
    self._project_rename_running = False
    self._project_rename_status = result.message
    self.logger.info(
        "notes_mode.py:project_rename_complete",
        status=result.status,
        success=result.success,
        files_changed=result.files_changed,
        replacements=result.replacements,
        commit=result.commit,
    )
    if result.success:
        project_id = self._project_rename_id
        self._projects = self.store.read_projects()
        self._project_cursor = next(
            (
                index
                for index, project in enumerate(self._projects)
                if project.id == project_id
            ),
            self._project_cursor,
        )
        self._project_rename_id = None
        self._project_rename_editor.reset("")
        self._project_rename_status = ""
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
        return
    if self.mode == "project_rename":
        self.overlay.update(self._render_project_rename())


def _impl_NotesProjectsMixin__delete_selected_group(self):
    """Remove the highlighted group definition and refresh the submenu."""
    if not self._groups:
        return self._leave_group_menu()
    group = self._groups[self._group_cursor]
    self.log_entry("notes_mode.py__delete_selected_group", group_id=group.id)
    if not self.store.remove_group(group.id):
        return self._leave_group_menu()
    self._group_filter.discard(group.id)
    self._persist_applied_filters()
    self._groups = self.store.read_groups()
    self._group_cursor = min(self._group_cursor, max(len(self._groups) - 1, 0))
    self.mode = "group"
    self.overlay.update(self._render_group_menu())
    return False, None, None


