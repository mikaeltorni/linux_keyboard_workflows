"""Project tagging, export, system-prompt, merge, and delete flows.

Split out of ``notes_mode.py`` so the controller no longer carries the whole
project subsystem inline.  :class:`NotesProjectsMixin` owns everything the
notes overlay does with *projects*: the project menu (assign, hide, vibe
toggle, config save), completion gauges rendered next to project rows, the
markdown export pipeline (plain and OpenRouter-compressed) with its background
workers and progress draining, the generated project system prompt, and the
armed merge/delete confirmations.

The mixin is meant to be combined into ``NotesModeController``; it relies on
controller state (``self._state``, ``self._store``, ``self._overlay``, the job
queue, and the interceptor wakeup) rather than owning a standalone component.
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


class NotesProjectsMixin:
    """Project menu, export, system-prompt, merge, and delete behavior."""

    # A project-only workspace filter with no assigned projects must remain an
    # active empty result rather than falling through to the unfiltered list.
    _WORKSPACE_FILTER_MATCH_NOTHING = "\x00workspace-filter-no-projects"

    def set_github_activity_refresh(self, request: Callable[[], None] | None) -> None:
        """Register the monitor's nonblocking, on-demand refresh request."""
        self._github_activity_refresh_request = request

    def queue_github_activity_poll_complete(
        self, entries: Sequence[GithubActivityEntry]
    ) -> None:
        """Cache worker-loaded entries and repaint an open log after a scan."""
        self._github_activity_entries = tuple(entries)
        if not self.active or self.mode != "github_activity":
            return
        self._github_activity_poll_pending.set()
        wakeup = self._external_edit_wakeup
        if wakeup is not None:
            wakeup()

    def drain_github_activity_poll_complete(self) -> None:
        """Apply a queued log repaint on the input loop, never the worker."""
        if not self._github_activity_poll_pending.is_set():
            return
        self._github_activity_poll_pending.clear()
        self._github_activity_refreshing = False
        if self.active and self.mode == "github_activity":
            self.overlay.update(self._render_github_activity())
            self.logger.info("notes_mode.py:github_activity_refreshed")

    def _enter_github_activity(self) -> RouteDecision:
        """Open the read-only cross-project GitHub activity log."""
        self.mode = "github_activity"
        self.log_entry("notes_mode.py__enter_github_activity")
        request = self._github_activity_refresh_request
        self._github_activity_refreshing = request is not None
        self.overlay.update(self._render_github_activity())
        if request is not None:
            request()
        return False, None, None

    def _project_metrics_name(self, project: ProjectEntry) -> str:
        """Return a project name with its star and fork count indicators.

        Projects without a linked repository show only their name. Linked
        repositories use ``?`` until statistics become available. Keeping this
        in one helper makes every project row use the same indicator order and
        spacing.
        """
        if not project.path:
            return project.name
        stats = self._project_github_stats_cache.get(project.path)
        stars = stats.stars if stats is not None else "?"
        forks = stats.forks if stats is not None else "?"
        return (
            f"{project.name} "
            f"{STAR_FG_MARKER}★{stars}{STAR_FG_END} "
            f"{FORK_FG_MARKER}⑂{forks}{FORK_FG_END}"
        )

    def _project_metrics_for_name(self, name: str) -> str:
        """Decorate a stored project name in secondary screens when it still exists."""
        project = next((item for item in self._projects if item.name == name), None)
        return self._project_metrics_name(project) if project else name

    def _project_marker(self, project_id: str | None) -> str:
        """Return the colored-square marker prefix for a tagged note row.

        Args:
            project_id: Stable project id from the note, or ``None``.

        Returns:
            A ``PROJECT_ROW_MARKER`` + hex prefix the display layer turns into
            a colored square at the left edge, or ``""`` when untagged. No
            space follows the hex digits: any overdue/priority marker must sit
            directly after them, or the display layer would render the raw
            private-use marker glyph instead of coloring the row.
        """
        if project_id is None:
            return ""
        entry = next((p for p in self._projects if p.id == project_id), None)
        if entry is None:
            self._projects = self.store.read_projects()
            entry = next((p for p in self._projects if p.id == project_id), None)
        if entry is None:
            return ""
        return project_row_prefix(_color_hex(entry.color), entry.label)


    def _selected_entry_project(self) -> str | None:
        """Return the project id of the currently selected list note, if any."""
        entry = self._entry_at_unified_index(min(self.cursor, max(len(self.notes) - 1, 0)))
        if entry is None:
            return None
        return entry.project

    def _resolve_export_project(self) -> ProjectEntry | None:
        """Return the project to export from the main notes list.

        Prefers the selected note's project tag. When the browse list is
        filtered to exactly one project id (and the selected note has no tag),
        that filter project is used so a project-scoped view can still export
        with **I** without opening the projects submenu.

        Returns:
            The :class:`ProjectEntry` to export, or ``None`` when no single
            project can be resolved (caller may fall back to image manager).
        """
        project_id = self._selected_entry_project()
        if project_id is None and len(self._project_filter) == 1:
            project_id = next(iter(self._project_filter))
        if not project_id:
            return None
        self._projects = self.store.read_projects()
        project = next((p for p in self._projects if p.id == project_id), None)
        if project is None:
            self.logger.warn(
                "notes_mode.py:export_project_missing",
                project_id=project_id,
            )
        return project


    def _arm_project_merge(self) -> RouteDecision:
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

    def _cancel_project_merge(self) -> RouteDecision:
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

    def _pick_project_merge_destination(self) -> RouteDecision:
        """Advance from destination pick to the Enter/Esc confirmation popup.

        The highlighted project becomes the destination. Selecting the source
        itself is rejected without opening the popup.

        Returns:
            A swallow decision with the confirmation popup shown, or still in
            pick-destination mode when the cursor is on the source.
        """
        pending = self._pending_project_merge
        if pending is None or pending.get("stage") != "pick_dest":
            return False, None, None
        if not self._projects:
            return self._cancel_project_merge()
        dest = self._projects[self._project_cursor]
        if dest.id == pending["source_id"]:
            self.log_entry(
                "notes_mode.py__project_merge_dest_is_source",
                source_id=pending["source_id"],
            )
            self.overlay.update(self._render_project_menu())
            return False, None, None
        self._pending_project_merge = {
            "stage": "confirm",
            "source_id": pending["source_id"],
            "source_name": pending["source_name"],
            "dest_id": dest.id,
            "dest_name": dest.name,
        }
        self.log_entry(
            "notes_mode.py__project_merge_confirm_armed",
            source_id=pending["source_id"],
            dest_id=dest.id,
        )
        self._show_project_merge_confirm_popup()
        return False, None, None


    def _execute_project_merge(self) -> RouteDecision:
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

    def _arm_project_delete(self) -> RouteDecision:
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


    def _execute_project_delete(self) -> RouteDecision:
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

    def _project_export_stores(
        self, *, full_history: bool = False
    ) -> "dict[str, NotesStore | None]":
        """Return the ordered status→store map used for project exports.

        Active task lists and the done list are always included so an export
        covers current and completed work. When ``full_history`` is True (the
        Ctrl+I raw path), the used/pasted history store is appended so the
        document is the whole project history without LLM filtering.

        Args:
            full_history: Include the used/history store when True.
        """
        stores: dict[str, NotesStore | None] = {
            "Todo": self.store,
            "In progress": self.in_progress_store,
            "Scheduled": self.scheduled_store,
            "Blocked": self.blocked_store,
            "Done": self.done_store,
        }
        if full_history:
            stores["History"] = self.history_store
        return stores

    def _export_project_notes(
        self,
        project: ProjectEntry,
        *,
        compress: bool = True,
        full_history: bool = False,
    ) -> RouteDecision:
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
        status_counts = count_project_notes_by_status(project.id, stores)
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
        document = format_project_export(project, stores)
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

    def _start_project_export_compress(
        self,
        project: ProjectEntry,
        stores: Mapping[str, NotesStore | None],
        note_count: int,
        status_counts: Sequence[tuple[str, int]] | None = None,
    ) -> RouteDecision:
        """Enqueue Qwen Flash features compression on the shared LLM job panel.

        Prefers :attr:`job_coordinator` so multiple compress (and system
        prompt) starts stack in the bottom-right panel instead of being dropped
        while one job runs. Falls back to the legacy modal progress path when
        no coordinator is configured (tests without the panel).

        Args:
            project: Highlighted project-menu entry or resolved list project.
            stores: Read-only status→store map for compression input.
            note_count: Tagged-note total for toasts/diagnostics.
            status_counts: Per-status breakdown for the result toast.

        Returns:
            A swallow decision; browse/project mode is left open when queued.
        """
        self.logger.info(
            "notes_mode.py:project_export_compress_start",
            project_id=project.id,
            project_name=project.name,
            note_count=note_count,
            via_coordinator=self.job_coordinator is not None,
        )
        if self.job_coordinator is not None:
            def work(progress) -> None:
                def on_stage(stage: ProjectExportCompressProgress) -> None:
                    progress(stage.percent, stage.message)

                self._export_project_notes_compress_worker(
                    project,
                    stores,
                    note_count,
                    status_counts,
                    progress_callback=on_stage,
                )

            self.job_coordinator.enqueue(
                kind=KIND_EXPORT_COMPRESS,
                label=project.name,
                work=work,
            )
            return False, None, None

        # Legacy single-job modal path (no multi-job panel).
        self.mode = "project_export"
        self.overlay.set_color(PROJECT_EXPORT_OVERLAY_COLOR)
        if self._project_export_running:
            self.overlay.update(self._render_project_export())
            return False, None, None
        self._project_export_project_id = project.id
        self._project_export_project_name = project.name
        self._project_export_running = True
        self._project_export_progress = ProjectExportCompressProgress(0, "Queued…")
        self._project_export_result = None
        self._project_export_clipboard_success = None
        self.overlay.update(self._render_project_export())

        def _run() -> None:
            self._export_project_notes_compress_worker(
                project, stores, note_count, status_counts
            )

        self._project_export_thread_runner(_run)
        return False, None, None

    def _export_project_notes_compress_worker(
        self,
        project: ProjectEntry,
        stores: Mapping[str, NotesStore | None],
        note_count: int,
        status_counts: Sequence[tuple[str, int]] | None = None,
        progress_callback: Callable[[ProjectExportCompressProgress], None] | None = None,
    ) -> None:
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
        result: ProjectExportCompressResult | None = None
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
            result = ProjectExportCompressResult(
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
        if result is not None and result.status == STATUS_OK and document:
            report(ProjectExportCompressProgress(92, "Writing clipboard…"))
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
            tokens = estimate_export_tokens(character_count)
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
            report(ProjectExportCompressProgress(100, final_message))
        else:
            self._queue_project_export_progress(
                ProjectExportCompressProgress(100, final_message),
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

    def _queue_project_export_progress(
        self,
        progress: ProjectExportCompressProgress,
        *,
        result: ProjectExportCompressResult | None = None,
        clipboard_success: bool | None = None,
    ) -> None:
        """Queue a compress-worker update and wake the interceptor event loop.

        Args:
            progress: Latest stage percent/message for the progress screen.
            result: Final structured compress result when the worker finishes.
            clipboard_success: Whether the clipboard write succeeded (final only).
        """
        with self._project_export_lock:
            self._project_export_pending = (progress, result, clipboard_success)
        if self._external_edit_wakeup is not None:
            self._external_edit_wakeup()

    def drain_project_export_progress(self) -> None:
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



    @staticmethod
    def _project_export_error_message(
        result: ProjectExportCompressResult | None,
        clipboard_success: bool | None,
    ) -> str:
        """Return one concise user-facing project-export failure.

        Args:
            result: Compress outcome, or None when the worker never finished.
            clipboard_success: Clipboard write outcome when known.
        """
        if result is None:
            return "Project export failed"
        if result.status == STATUS_OK and clipboard_success is False:
            return "Compression succeeded but clipboard write failed"
        if result.status == "no_key":
            return "No OPENROUTER_API_KEY configured"
        if result.status == "rate_limited":
            return "OpenRouter rate limited the request"
        if result.status == "out_of_credits":
            return "OpenRouter account is out of credits"
        if result.status == "empty":
            return "Model returned an empty features list"
        if result.detail:
            return result.detail[:240]
        return f"Project export failed ({result.status})"

    def _export_project_notes_worker(
        self,
        project_name: str,
        document: str,
        note_count: int,
        status_counts: Sequence[tuple[str, int]] | None = None,
    ) -> None:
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

    def _start_project_prompt(
        self,
        project: ProjectEntry,
        *,
        copy_to_clipboard: bool = False,
    ) -> RouteDecision:
        """Start selected-project prompt generation on a background worker.

        When :attr:`job_coordinator` is set, jobs enqueue on the shared
        bottom-right panel so multiple system-prompt updates stack instead of
        the second start being ignored while the first is running. Without a
        coordinator the legacy modal progress screen is used.

        Args:
            project: Highlighted project-menu entry.
            copy_to_clipboard: When True (plain **P**), copy the marker-free
                saved prompt body to the system clipboard after a successful
                status. When False (**Ctrl+P**), only update the NOTES artifact.
                Clipboard I/O runs on the project-prompt worker path so the
                evdev hotkey loop never blocks on ``wl-copy``/``xclip``.

        Returns:
            A swallow decision; project mode stays open when queued to the panel.
        """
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
                    raise RuntimeError("Git-backed NOTES repository required")

                self.job_coordinator.enqueue(
                    kind=KIND_PROJECT_PROMPT,
                    label=project.name,
                    work=fail,
                )
                return False, None, None
            self.mode = "project_prompt"
            self.overlay.set_color(PROJECT_PROMPT_OVERLAY_COLOR)
            self._project_prompt_progress = ProjectPromptProgress(
                100,
                "Git-backed NOTES repository required.",
            )
            self._project_prompt_result = ProjectPromptResult(
                "git_notes_required",
                None,
                detail="Git-backed NOTES repository required",
            )
            self.overlay.update(self._render_project_prompt())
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
                def on_stage(stage: ProjectPromptProgress) -> None:
                    progress(stage.percent, stage.message)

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
                    return
                raise RuntimeError(self._project_prompt_error_message(result))

            self.job_coordinator.enqueue(
                kind=KIND_PROJECT_PROMPT,
                label=project.name,
                work=work,
            )
            return False, None, None

        # Legacy single-job modal path.
        self.mode = "project_prompt"
        self.overlay.set_color(PROJECT_PROMPT_OVERLAY_COLOR)
        if self._project_prompt_running:
            self.overlay.update(self._render_project_prompt())
            return False, None, None
        self._project_prompt_project_id = project.id
        self._project_prompt_project_name = project.name
        self._project_prompt_running = True
        self._project_prompt_progress = ProjectPromptProgress(0, "Queued…")
        self._project_prompt_result = None
        self.overlay.update(self._render_project_prompt())

        def _run() -> None:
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
                result = ProjectPromptResult(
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
                ProjectPromptProgress(100, final_message),
                result=result,
            )

        self._project_prompt_thread_runner(_run)
        return False, None, None

    def _copy_project_prompt_body_to_clipboard(
        self, result: ProjectPromptResult
    ) -> None:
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

    def _queue_project_prompt_progress(
        self,
        progress: ProjectPromptProgress,
        *,
        result: ProjectPromptResult | None = None,
    ) -> None:
        """Queue a worker update and wake the interceptor event loop."""
        with self._project_prompt_lock:
            self._project_prompt_pending = (progress, result)
        if self._external_edit_wakeup is not None:
            self._external_edit_wakeup()

    def drain_project_prompt_progress(self) -> None:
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



    @staticmethod
    def _project_prompt_error_message(result: ProjectPromptResult) -> str:
        """Return one concise user-facing project-prompt failure."""
        if result.status == "git_notes_required":
            return "Git-backed NOTES repository required"
        if result.status == "project_repo_required":
            return "Tag this project with its Git repository first"
        if result.status == "master_required":
            return "The tagged repository needs a local master branch"
        if result.status == "baseline_commit_missing":
            return "The prompt's recorded master commit is unavailable"
        if result.status == "git_context_failed":
            return "Could not read the complete local-master changes"
        if result.status == "no_key":
            return "No OPENROUTER_API_KEY configured"
        if result.status == "rate_limited":
            return "OpenRouter rate limited the request"
        if result.status == "out_of_credits":
            return "OpenRouter account is out of credits"
        if result.status == "commit_failed":
            return result.detail or "Markdown saved, but NOTES Git commit failed"
        if result.detail:
            return result.detail[:240]
        return f"Project prompt failed ({result.status})"

    def _assign_project(self, project_id: str | None) -> RouteDecision:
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

    def _leave_project_menu(self) -> RouteDecision:
        """Return from the project submenu to wherever it was opened from."""
        if self._project_return == "compose":
            self.mode = "compose"
            self.overlay.update(self._render_compose())
        else:
            self.mode = "view"
            self.overlay.update(self._render_view())
        return False, None, None

    def _reorder_selected_project(self, direction: int, *, to_edge: bool) -> RouteDecision:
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

    def _toggle_project_hidden(self, project_id: str) -> RouteDecision:
        """Toggle the footer-hidden flag of the selected project (H in P menu).

        Hidden projects stay listed in the project submenu (rendered dimmed)
        and keep their 1-10 quick-assign slot, so notes already tagged with
        the project keep their tag and remain filterable. They only disappear
        from the bottom completion footer on the main notes browse list. The
        menu stays open so several projects can be hidden/unhidden in a row,
        and the cached ``self._projects`` is reloaded so the next view render
        drops the hidden ones from the footer.

        Args:
            project_id: Stable id of the project to toggle.

        Returns:
            A route decision swallowing the key.
        """
        current = next(
            (p.hidden for p in self._projects if p.id == project_id), False
        )
        self.store.set_project_hidden(project_id, not current)
        self._projects = self.store.read_projects()
        self.log_entry(
            "notes_mode.py__toggle_project_hidden",
            project_id=project_id,
            hidden=not current,
        )
        self.overlay.update(self._render_project_menu())
        return False, None, None

    def _toggle_project_vibe(self, project_id: str, override_public: bool = False) -> RouteDecision:
        """Toggle vibe mode for the selected project (V in the P submenu).

        A vibe-mode project suppresses the ``§`` + Right code review for its live
        sessions — the right arrow no longer opens the reviewer for that project.
        Holding Ctrl while pressing Right forces a review even for vibe-mode
        projects. The project name is prefixed with the ``VIBE MODE`` tag inside
        the projects submenu so the state is unmistakable. The menu stays open so
        several projects can be toggled in a row.

        Shift+V passes ``override_public``: a verified PUBLIC repository rejects
        the plain toggle with a popup and only accepts the explicit override,
        which writes the destination-pinned public consent into the repo config.

        Args:
            project_id: Stable id of the project to toggle.
            override_public: Explicit consent for a PUBLIC repo override.

        Returns:
            A route decision swallowing the key.
        """
        current = next(
            (p.vibe for p in self._projects if p.id == project_id), False
        )
        try:
            self.store.set_project_vibe(project_id, not current, override_public=override_public)
        except ValueError as error:
            self.log_entry(
                "notes_mode.py__toggle_project_vibe",
                project_id=project_id,
                rejected=str(error),
            )
            self._show_confirmation_popup(f"⚠ {error}")
            self.overlay.update(self._render_project_menu())
            return False, None, None
        self._projects = self.store.read_projects()
        self.log_entry(
            "notes_mode.py__toggle_project_vibe",
            project_id=project_id,
            vibe=not current,
        )
        self.overlay.update(self._render_project_menu())
        return False, None, None

    def _toggle_project_cannot_one_agent(self, project_id: str) -> RouteDecision:
        """Toggle the project-wide cannot-one-agent default (Ctrl+X in P menu).

        When on, every note tagged with this project inherits the robot+stop
        badge and the red send confirmation. Per-note Ctrl+X is blocked while
        the default is set. The menu stays open so several projects can be
        toggled in a row.

        Args:
            project_id: Stable id of the project to toggle.

        Returns:
            A route decision swallowing the key.
        """
        current = next(
            (
                p.cannot_one_agent
                for p in self._projects
                if p.id == project_id
            ),
            False,
        )
        self.store.set_project_cannot_one_agent(project_id, not current)
        self._projects = self.store.read_projects()
        self.log_entry(
            "notes_mode.py__toggle_project_cannot_one_agent",
            project_id=project_id,
            cannot_one_agent=not current,
        )
        self.overlay.update(self._render_project_menu())
        return False, None, None

    def _save_project_config(self) -> RouteDecision:
        """Persist the config submenu (add or update) and return to the selector."""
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
            return False, None, None
        self._projects = self.store.read_projects()
        self._project_cursor = next(
            (i for i, p in enumerate(self._projects) if p.id == saved.id), 0
        )
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
        return False, None, None

    def _save_project_rename(self) -> RouteDecision:
        """Start the deterministic repository rename on a worker thread."""
        project_id = self._project_rename_id
        new_name = normalize_project_name(self._project_rename_editor.buffer)
        if project_id is None:
            return False, None, None
        project = next((item for item in self._projects if item.id == project_id), None)
        if project is None or not new_name:
            self._project_rename_status = "Enter a non-empty new name."
            self.overlay.update(self._render_project_rename())
            return False, None, None
        if not project.path:
            self._project_rename_status = "Link a repository with R before renaming."
            self.overlay.update(self._render_project_rename())
            return False, None, None
        if self._project_rename_running:
            return False, None, None
        self._project_rename_running = True
        self._project_rename_status = "Queued repository rename…"
        self.log_entry(
            "notes_mode.py__start_project_rename",
            project_id=project_id,
            old_name=Path(project.path).name,
            new_name=new_name,
            path=project.path,
        )
        self.overlay.update(self._render_project_rename())

        def work() -> None:
            """Move/commit the repository, then repoint its stable Notes tag."""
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
                        result = ProjectRenameResult(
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
                result = ProjectRenameResult(
                    False,
                    "error",
                    str(error),
                    Path(project.path).name,
                    new_name,
                )
            with self._project_rename_lock:
                self._project_rename_pending = result
            if self._external_edit_wakeup is not None:
                self._external_edit_wakeup()

        self._project_rename_thread_runner(work)
        return False, None, None

    def drain_project_rename_result(self) -> None:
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


    def _project_completion_line(self, project_id: str | None) -> str:
        """Return a completion bar for one project when it has tagged notes.

        Used by the project selector and config submenus so the user sees how
        much of a project is done while tagging or editing it. Projects with no
        tagged notes yet return an empty string — a hollow ``0% 0/0`` bar used
        to reserve a full row between the list and the hint for no reason
        (every project row already carries its own compact gauge).

        Args:
            project_id: Stable project id, or ``None`` for an untagged draft.

        Returns:
            A footer-style line ``bar NN% done/total`` when the project has at
            least one tagged note, otherwise ``""``. The surrounding submenu
            already shows the project's color/name.
        """
        if project_id is None:
            return ""
        stats = self._project_completion_snapshot().get(project_id)
        if stats is None or stats.total <= 0:
            return ""
        gauge = format_progress_bar(stats.percent)
        return f"{gauge} {stats.percent}% {stats.done}/{stats.total}"

    def _project_menu_gauge(self, project_id: str) -> str:
        """Return the compact per-row completion gauge for the project submenu.

        Every project row in the selector carries its own bar so the whole
        portfolio can be compared at a glance instead of only the one row the
        cursor happens to sit on (that one still gets the wider
        :meth:`_project_completion_line` with its ``done/total`` counts).
        Projects with no tagged notes yet render an empty bar at ``0% 0/0``
        rather than nothing, keeping every row the same shape so the names stay
        aligned. The ``done/total`` counts trail the percentage exactly as they
        do on the footer line, so a row reading ``80% 80/100`` says both how
        far along the project is and how much work it actually holds — 80% of
        five notes and 80% of a hundred are very different things.

        Args:
            project_id: Stable project id of the row being rendered.

        Returns:
            A run like ``██░░░░░░ 25% 5/20`` whose bar is sized to
            :data:`_MENU_PROGRESS_BAR_WIDTH`.
        """
        stats = self._project_completion_snapshot().get(project_id)
        percent = stats.percent if stats is not None else 0
        done = stats.done if stats is not None else 0
        total = stats.total if stats is not None else 0
        gauge = format_progress_bar(percent, width=_MENU_PROGRESS_BAR_WIDTH)
        return f"{gauge} {percent:>3}% {done}/{total}"

    def _project_completion_rows(
        self,
    ) -> list[
        tuple[
            int, str, str, int, int, int,
            int | None, str, float | None, int | None, int | None, int | None,
        ]
    ]:
        """Return completion-footer rows including primary-branch pending counts.

        Hidden projects are excluded here so they disappear from the bottom
        completion footer on the main notes browse list while still being
        listed (dimmed) in the project submenu. Their 1-10 quick-assign slot
        is preserved by non-hidden projects so the digits the footer shows
        match the slot keys (S+digit, Ctrl+digit). Completion is read once
        from the shared store so the footer and the project submenu agree on
        the numbers. A project with no tagged notes yet still appears at 0%
        so its bar is visible from the moment it is created.

        Each row is ``(slot, name, hex, percent, done, total, unpushed, label,
        commit_age, diff_added, diff_removed, dirty_worktrees)`` where
        ``unpushed`` is the primary-branch local-only commit
        count for the project's tagged repository path (or ``None`` when
        pathless / unavailable), ``label`` is the project's optional external
        tag rendered left of the square, ``commit_age`` is the seconds since the
        project repo's last commit (``None`` when pathless / unavailable), and
        ``diff_added``/``diff_removed`` are the lines added/removed in that
        checkout's uncommitted diff (``None`` when pathless / unavailable).
        ``dirty_worktrees`` is the number of checkouts carrying those changes.
        Positive unpushed counts become trailing ``(N)`` markers via
        :func:`format_completion_footer` (which also reads ``commit_age`` for
        the trailing age marker and the diff pair for the trailing
        ``+A/-R`` marker). Git fields are read with ``peek`` and only scheduled
        with ``prime``, so a cold browse open never blocks on Git.

        Parameters: self - notes controller.
        Returns: ordered footer rows with hidden projects omitted and primary-only commit badges.
        """
        paths = [project.path for project in self._projects if not project.hidden]
        graph_paths = self._workspace_commit_graph_repo_paths()
        self._project_commit_days_cache.prime(graph_paths)
        token_cache = getattr(self, "_daily_token_cache", None)
        if token_cache is not None:
            token_cache.prime()
        if not self._projects:
            return []
        # Peek/prime like the In Progress behind-master badges: first paint
        # never cold-fills Git on the hotkey thread. Background workers
        # repaint via ``_on_browse_git_cache_update`` when counts land.
        self._project_unpushed_cache.prime(paths)
        primary_cache = self._footer_primary_unpushed_cache()
        self._project_off_main_cache.prime(paths)
        self._project_commit_age_cache.prime(paths)
        self._project_diff_stat_cache.prime(paths)
        completion = self._project_completion_snapshot()
        rows: list[
            tuple[
                int,
                str,
                str,
                int,
                int,
                int,
                int | None,
                str,
                float | None,
                int | None,
                int | None,
                int | None,
            ]
        ] = []
        for slot, project in enumerate(self._projects, start=1):
            if project.hidden:
                continue
            stats = completion.get(project.id)
            if stats is None:
                percent = done = total = 0
            else:
                percent, done, total = stats.percent, stats.done, stats.total
            unpushed = primary_cache.peek(project.path)
            commit_age = self._project_commit_age_cache.peek(project.path)
            diff_summary = self._project_diff_stat_cache.peek_summary(project.path)
            diff_stat = None if diff_summary is None else diff_summary.stat
            rows.append(
                (
                    slot,
                    self._project_metrics_name(project),
                    _color_hex(project.color),
                    percent,
                    done,
                    total,
                    unpushed,
                    project.label,
                    commit_age,
                    diff_stat.added if diff_stat else None,
                    diff_stat.removed if diff_stat else None,
                    None if diff_summary is None else diff_summary.dirty_count,
                )
            )
        return rows

    def _project_completion_snapshot(self) -> dict[str, ProjectCompletion]:
        """Return project completion without rereading the notes file per key.

        The active-list renderer runs on the evdev thread and is called for every
        Up/Down autorepeat. ``NotesStore.project_completion`` parses the shared
        JSON document, so doing that directly in the renderer turns a sustained
        key hold into synchronous disk work. The snapshot is invalidated by
        :meth:`_reload_active_lists`; a changed project-id set or notes-file
        metadata token also forces a refresh for project menus and concurrent
        checkouts that change the document without a list reload.

        Returns:
            Completion records keyed by stable project id.
        """
        project_ids = {project.id for project in self._projects}
        cached = self._project_completion_cache
        file_token = self._project_completion_file_token_value()
        if (
            cached is None
            or set(cached) != project_ids
            or file_token != self._project_completion_file_token
        ):
            self._project_completion_cache = self.store.project_completion()
            self._project_completion_file_token = (
                self._project_completion_file_token_value()
            )
            self.log_entry(
                "notes_mode.py:project_completion_snapshot_refreshed",
                project_count=len(self._project_completion_cache),
            )
        return self._project_completion_cache

    def _project_completion_file_token_value(self) -> tuple[int, int] | None:
        """Return a cheap change token for the shared notes document.

        A notes file can be updated by another checkout while this menu remains
        open. Checking metadata preserves live completion updates without
        reparsing JSON for every key repeat; an unavailable file simply leaves
        the current snapshot in place until the next explicit list reload.
        """
        try:
            stat_result = self.store.path.stat()
        except OSError:
            return None
        return stat_result.st_mtime_ns, stat_result.st_size

    def _project_delete_confirmation_line(self) -> str:
        """Return the type-name prompt for a pending project-definition delete.

        Instructs the user to retype the exact project name; wrong or empty
        Enter is a silent failed confirmation (the prompt stays open).
        """
        pending = self._pending_project_delete
        if pending is None:
            return ""
        name = pending["name"]
        typed = self._project_delete_name_editor.render()
        return _join_hint_segments(
            f"⚠ type project name «{name}» to delete",
            f"name: {typed}",
            "enter-confirm",
            "esc-cancel",
        )

    def _show_project_delete_confirm_popup(self) -> None:
        """Render the red type-name project-delete confirmation popup.

        Uses the same danger-red confirmation overlay as permanent note delete.
        When no popup overlay is wired, the projects menu footer shows the same
        instruction via :meth:`_project_delete_confirmation_line`.
        """
        if self._pending_project_delete is None:
            return
        body = self._project_delete_confirmation_line()
        if self.confirm_overlay is None:
            # Fallback: refresh the project menu so the footer shows the prompt.
            self.overlay.update(self._render_project_menu())
            return
        self._show_confirmation_popup(body, color=CONFIRM_OVERLAY_COLOR)

    def _project_merge_confirmation_line(self) -> str:
        """Return the Enter/Esc prompt for a pending project merge.

        Names both the source project being absorbed and the destination that
        keeps its definition so the user can verify the direction before Enter.
        """
        pending = self._pending_project_merge
        if pending is None:
            return ""
        source = pending.get("source_name", "?")
        dest = pending.get("dest_name", "?")
        return _join_hint_segments(
            f"⚠ merge project «{source}» into «{dest}»?",
            "enter-confirm",
            "esc-cancel",
        )

    def _show_project_merge_confirm_popup(self) -> None:
        """Render the red project-merge confirmation popup.

        Uses the same danger-red confirmation overlay as permanent note delete
        and project delete. When no popup overlay is wired, the projects menu
        footer shows the same text via :meth:`_project_merge_confirmation_line`.
        """
        if (
            self._pending_project_merge is None
            or self._pending_project_merge.get("stage") != "confirm"
        ):
            return
        body = self._project_merge_confirmation_line()
        if self.confirm_overlay is None:
            self.overlay.update(self._render_project_menu())
            return
        self._show_confirmation_popup(body, color=CONFIRM_OVERLAY_COLOR)


    def _assign_project_by_slot(self, slot: int, sweep_code: int) -> RouteDecision:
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
            and not _matches_or_dimension(None, self._project_filter)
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

    def _assign_compose_project_by_slot(self, slot: int) -> RouteDecision:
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

    def _workspace_project_ids(
        self,
        workspace: int,
        *,
        include_unprojected: bool,
    ) -> set[str]:
        """Return project ids assigned to one workspace for the chosen view.

        Projects gain workspace assignments through the Left
        Ctrl+Shift+Alt+digit chord in the project submenu. The
        Ctrl+Shift+W view adds ``FILTER_NONE`` so notes with no project are
        visible; plain Ctrl+W uses a match-nothing sentinel when the current
        workspace has no assigned projects, keeping the active filter from
        accidentally becoming an unfiltered list.
        """
        self._projects = self.store.read_projects()
        project_ids = {
            project.id
            for project in self._projects
            if project.workspace == workspace
        }
        if include_unprojected:
            project_ids.add(FILTER_NONE)
        return project_ids or {self._WORKSPACE_FILTER_MATCH_NOTHING}

    def _project_cycle_ids(self) -> list[str]:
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

        Returns:
            Project ids in store order; empty when no project exists.
        """
        projects = self.store.read_projects()
        workspace = self._workspace_filter_workspace
        if self._workspace_filter_active and workspace is not None:
            scoped = [
                project.id
                for project in projects
                if project.workspace == workspace
            ]
            if scoped:
                return scoped
        return [project.id for project in projects]

    def _default_workspace_project(self) -> str | None:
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

    def _step_project_cycle(self, current: str | None, direction: int) -> str | None:
        """Return the project id one step from ``current`` around the cycle.

        The cycle wraps in both directions, so stepping back off the first
        entry lands on the last and stepping forward off the last lands on the
        first. There is no "no project" stop: the cycle only visits real
        projects, and clearing a tag stays on the Ctrl+digit toggle.

        Args:
            current: The project id currently tagged, or ``None``/an id outside
                the cycle (e.g. a project on another workspace while a
                workspace filter is on).
            direction: ``-1`` for Ctrl+Alt+←, ``+1`` for Ctrl+Alt+→.

        Returns:
            The next project id, or ``None`` when there is nothing to cycle.
        """
        ids = self._project_cycle_ids()
        if not ids:
            return None
        if current in ids:
            return ids[(ids.index(current) + direction) % len(ids)]
        # Entering the cycle from outside it (untagged, or tagged to a project
        # the current scope excludes): ← starts at the end, → at the start, so
        # the very first press already moves in the pressed direction.
        return ids[0] if direction > 0 else ids[-1]

    def _cycle_compose_project(self, direction: int) -> RouteDecision:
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

    def _cycle_selected_project(
        self, direction: int, sweep_code: int
    ) -> RouteDecision:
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

    def _delete_selected_group(self) -> RouteDecision:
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

    def _leave_group_menu(self) -> RouteDecision:
        """Return from the group submenu to the browse list."""
        self._groups = self.store.read_groups()
        self._reload_active_lists()
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None

    def _save_group_config(self) -> RouteDecision:
        """Persist the group name editor and return to the group submenu."""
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
            return False, None, None
        self._groups = self.store.read_groups()
        self._group_cursor = next(
            (i for i, g in enumerate(self._groups) if g.id == saved.id), 0
        )
        self.mode = "group"
        self.overlay.update(self._render_group_menu())
        return False, None, None

    def _leave_project_repo(self) -> RouteDecision:
        """Return from the repo picker to the project or agent project stage."""
        return_to = self._repo_return
        pending_confirm = self._agent_repo_confirm_after_tag
        self._repo_project_id = None
        self._repo_return = "project"
        self._agent_repo_confirm_after_tag = None
        if return_to == "agent":
            self._agent_projects = self.store.read_projects()
            if pending_confirm:
                project = next(
                    (p for p in self._agent_projects if p.id == pending_confirm),
                    None,
                )
                if project is not None and project.path:
                    self._persist_agent_project_pick(project.id)
                    self._agent_path = project.path
                    # Repo just tagged: promote now that the note may proceed.
                    self._promote_agent_send_note_to_in_progress()
                    self._agent_stage = "cli"
                    self._agent_cursor = 0
                    self.mode = "agent"
                    self.overlay.update(self._render_agent_menu())
                    return False, None, None
            self.mode = "agent"
            self.overlay.update(self._render_agent_menu())
            return False, None, None
        if return_to == "worktree":
            # Repo tagging was a detour from Shift+W: retry the worktree
            # picker now that the project may have a path (Esc without
            # tagging simply shows the "tag a repo" hint again).
            return self._enter_note_worktree(allow_repo_detour=False)
        self._projects = self.store.read_projects()
        self.mode = "project"
        self.overlay.update(self._render_project_menu())
        return False, None, None

    def _project_for_entry(
        self,
        entry: NoteEntry | None,
        *,
        refresh: bool = False,
    ) -> ProjectEntry | None:
        """Resolve project metadata without disk I/O during browse rendering.

        Args:
            entry: Note whose project id should be resolved.
            refresh: Read the shared project catalog for an external action such
                as launching a terminal. Browse redraws leave this false and use
                the catalog loaded when the menu opened, avoiding one full notes
                document read for every visible row and key repeat.

        Returns:
            The matching project entry, or ``None`` for an untagged/unknown id.
        """
        if entry is None or not entry.project:
            return None
        projects = self.store.read_projects() if refresh else self._projects
        return next(
            (project for project in projects if project.id == entry.project),
            None,
        )

    def _workspace_env_for_entry(
        self,
        entry: NoteEntry | None,
        extra_env: dict[str, str] | None,
    ) -> dict[str, str] | None:
        """Add explicit or inherited project placement to the launch environment.

        Parameters: self - controller; entry - selected note; extra_env - additional launch variables.
        Returns: the combined launch environment.
        """
        print(f"self={object.__repr__(self)} entry={object.__repr__(entry)} extra_env={ {key: '<redacted>' if any(marker in key.upper() for marker in ('KEY', 'TOKEN', 'SECRET', 'PASSWORD')) else value for key, value in (extra_env or {}).items()} }")
        project = self._project_for_entry(entry, refresh=True)
        workspace = effective_workspace(project.workspace if project is not None else None)
        placement = self.store.read_workspace_placement(workspace)
        result = build_workspace_launch_env(
            extra_env, workspace, monitor=placement.monitor, tile=placement.tile,
        )
        print({key: '<redacted>' if any(marker in key.upper() for marker in ('KEY', 'TOKEN', 'SECRET', 'PASSWORD')) else value for key, value in result.items()})
        return result

    def _workspace_placement_labels(
        self,
        workspace: int | None,
        placements: dict | None = None,
    ) -> str:
        """Show explicit or inherited workspace, monitor, and tile labels.

        Parameters: self - controller; workspace - explicit workspace or None;
            placements - optional map from one document read. When omitted, the
            store reads that one workspace.
        Returns: the compact project-row placement labels.
        """
        print(
            f"self={object.__repr__(self)} workspace={workspace} "
            f"placements={placements}"
        )
        inherited = workspace is None
        workspace = effective_workspace(workspace)
        if placements is None:
            placement = (
                self.store.read_workspace_placement(workspace)
                if workspace is not None
                else None
            )
        else:
            placement = placements.get(workspace) if workspace is not None else None
        configured_monitor = placement.monitor if placement is not None else None
        monitor = (
            monitor_label(configured_monitor)
            if configured_monitor is not None
            else format_default_monitor_label(
                resolve_primary_monitor(logger=self.logger)
            )
        )
        labels = [
            workspace_label(workspace) + (" (default)" if inherited else ""),
            monitor,
            tile_label(placement.tile) if placement is not None else "",
        ]
        result = " ".join(label for label in labels if label)
        print(result)
        return result

    @staticmethod
    def _slot_page_indicator(page: int, page_count: int, cycle_hint: str) -> str:
        """Return the bold pager row shown under a paginated project/tag list.

        Args:
            page: Zero-based current page.
            page_count: Total number of slot pages.
            cycle_hint: Key combo that cycles pages (``ctrl+←/→`` or ``alt+←/→``).

        Returns:
            A single centred-looking status row, e.g. ``⟨ page 2/3 · ctrl+←/→
            cycle ⟩``, making the paging affordance obvious near the rows.
        """
        return f"   ⟨ page {page + 1}/{page_count} · {cycle_hint} cycle ⟩"

    def _on_visibility_cache_update(self) -> None:
        """Schedule one coalesced repaint after visibility or GitHub counts land.

        Invoked off the hotkey thread. Several repositories can finish
        together, so this does not render here. The shared timer repaints the
        open projects menu or the browse list, and leaves every other mode
        alone.

        Parameters: self - the notes controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._on_browse_git_cache_update()
        print(None)
