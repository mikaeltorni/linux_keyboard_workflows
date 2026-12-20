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

from .notes_mode_projects_arm import _impl_NotesProjectsMixin__arm_project_delete, _impl_NotesProjectsMixin__arm_project_merge, _impl_NotesProjectsMixin__assign_compose_project_by_slot, _impl_NotesProjectsMixin__assign_project, _impl_NotesProjectsMixin__assign_project_by_slot, _impl_NotesProjectsMixin__cancel_project_merge, _impl_NotesProjectsMixin__copy_project_prompt_body_to_clipboard, _impl_NotesProjectsMixin__cycle_compose_project, _impl_NotesProjectsMixin__cycle_selected_project, _impl_NotesProjectsMixin__default_workspace_project
from .notes_mode_projects_delete import _impl_NotesProjectsMixin__delete_selected_group, _impl_NotesProjectsMixin__enter_github_activity, _impl_NotesProjectsMixin__execute_project_delete, _impl_NotesProjectsMixin__execute_project_merge, _impl_NotesProjectsMixin__export_project_notes, _impl_NotesProjectsMixin__export_project_notes_compress_worker, _impl_NotesProjectsMixin__export_project_notes_worker, _impl_NotesProjectsMixin_drain_github_activity_poll_complete, _impl_NotesProjectsMixin_drain_project_export_progress, _impl_NotesProjectsMixin_drain_project_prompt_progress, _impl_NotesProjectsMixin_drain_project_rename_result
from .notes_mode_projects_leave import _impl_NotesProjectsMixin__leave_group_menu, _impl_NotesProjectsMixin__leave_project_menu, _impl_NotesProjectsMixin__leave_project_repo, _impl_NotesProjectsMixin__on_visibility_cache_update, _impl_NotesProjectsMixin__pick_project_merge_destination, _impl_NotesProjectsMixin__project_completion_file_token_value, _impl_NotesProjectsMixin__project_completion_line, _impl_NotesProjectsMixin__project_completion_rows, _impl_NotesProjectsMixin__project_completion_snapshot, _impl_NotesProjectsMixin__project_delete_confirmation_line, _impl_NotesProjectsMixin__project_export_error_message, _impl_NotesProjectsMixin__project_export_stores, _impl_NotesProjectsMixin__project_marker, _impl_NotesProjectsMixin__project_menu_gauge, _impl_NotesProjectsMixin__project_metrics_for_name, _impl_NotesProjectsMixin__project_metrics_name, _impl_NotesProjectsMixin__project_prompt_error_message
from .notes_mode_projects_project import _impl_NotesProjectsMixin__project_cycle_ids, _impl_NotesProjectsMixin__project_for_entry, _impl_NotesProjectsMixin__project_merge_confirmation_line, _impl_NotesProjectsMixin__queue_project_export_progress, _impl_NotesProjectsMixin__queue_project_prompt_progress, _impl_NotesProjectsMixin__reorder_selected_project, _impl_NotesProjectsMixin__resolve_export_project, _impl_NotesProjectsMixin__save_group_config, _impl_NotesProjectsMixin__save_project_config, _impl_NotesProjectsMixin__save_project_rename, _impl_NotesProjectsMixin__selected_entry_project, _impl_NotesProjectsMixin__show_project_delete_confirm_popup, _impl_NotesProjectsMixin__show_project_merge_confirm_popup, _impl_NotesProjectsMixin__slot_page_indicator, _impl_NotesProjectsMixin__start_project_export_compress, _impl_NotesProjectsMixin__start_project_prompt, _impl_NotesProjectsMixin_queue_github_activity_poll_complete, _impl_NotesProjectsMixin_set_github_activity_refresh
from .notes_mode_projects_step import _impl_NotesProjectsMixin__step_project_cycle, _impl_NotesProjectsMixin__toggle_project_cannot_one_agent, _impl_NotesProjectsMixin__toggle_project_hidden, _impl_NotesProjectsMixin__toggle_project_vibe, _impl_NotesProjectsMixin__workspace_env_for_entry, _impl_NotesProjectsMixin__workspace_placement_labels, _impl_NotesProjectsMixin__workspace_project_ids



class NotesProjectsMixin:
    """Project menu, export, system-prompt, merge, and delete behavior."""
    # A project-only workspace filter with no assigned projects must remain an
    # active empty result rather than falling through to the unfiltered list.
    _WORKSPACE_FILTER_MATCH_NOTHING = "\x00workspace-filter-no-projects"

    def set_github_activity_refresh(self, request: Callable[[], None] | None):
        return _impl_NotesProjectsMixin_set_github_activity_refresh(self, request)
    def queue_github_activity_poll_complete(self, entries: Sequence[GithubActivityEntry]):
        return _impl_NotesProjectsMixin_queue_github_activity_poll_complete(self, entries)
    def drain_github_activity_poll_complete(self):
        return _impl_NotesProjectsMixin_drain_github_activity_poll_complete(self)
    def _enter_github_activity(self):
        return _impl_NotesProjectsMixin__enter_github_activity(self)
    def _project_metrics_name(self, project: ProjectEntry):
        return _impl_NotesProjectsMixin__project_metrics_name(self, project)
    def _project_metrics_for_name(self, name: str):
        return _impl_NotesProjectsMixin__project_metrics_for_name(self, name)
    def _project_marker(self, project_id: str | None):
        return _impl_NotesProjectsMixin__project_marker(self, project_id)
    def _selected_entry_project(self):
        return _impl_NotesProjectsMixin__selected_entry_project(self)
    def _resolve_export_project(self):
        return _impl_NotesProjectsMixin__resolve_export_project(self)
    def _arm_project_merge(self):
        return _impl_NotesProjectsMixin__arm_project_merge(self)
    def _cancel_project_merge(self):
        return _impl_NotesProjectsMixin__cancel_project_merge(self)
    def _pick_project_merge_destination(self):
        return _impl_NotesProjectsMixin__pick_project_merge_destination(self)
    def _execute_project_merge(self):
        return _impl_NotesProjectsMixin__execute_project_merge(self)
    def _arm_project_delete(self):
        return _impl_NotesProjectsMixin__arm_project_delete(self)
    def _execute_project_delete(self):
        return _impl_NotesProjectsMixin__execute_project_delete(self)
    def _project_export_stores(self, *, full_history: bool=False):
        return _impl_NotesProjectsMixin__project_export_stores(self, full_history=full_history)
    def _export_project_notes(self, project: ProjectEntry, *, compress: bool=True, full_history: bool=False):
        return _impl_NotesProjectsMixin__export_project_notes(self, project, compress=compress, full_history=full_history)
    def _start_project_export_compress(self, project: ProjectEntry, stores: Mapping[str, NotesStore | None], note_count: int, status_counts: Sequence[tuple[str, int]] | None=None):
        return _impl_NotesProjectsMixin__start_project_export_compress(self, project, stores, note_count, status_counts)
    def _export_project_notes_compress_worker(self, project: ProjectEntry, stores: Mapping[str, NotesStore | None], note_count: int, status_counts: Sequence[tuple[str, int]] | None=None, progress_callback: Callable[[ProjectExportCompressProgress], None] | None=None):
        return _impl_NotesProjectsMixin__export_project_notes_compress_worker(self, project, stores, note_count, status_counts, progress_callback)
    def _queue_project_export_progress(self, progress: ProjectExportCompressProgress, *, result: ProjectExportCompressResult | None=None, clipboard_success: bool | None=None):
        return _impl_NotesProjectsMixin__queue_project_export_progress(self, progress, result=result, clipboard_success=clipboard_success)
    def drain_project_export_progress(self):
        return _impl_NotesProjectsMixin_drain_project_export_progress(self)
    @staticmethod
    def _project_export_error_message(result: ProjectExportCompressResult | None, clipboard_success: bool | None):
        return _impl_NotesProjectsMixin__project_export_error_message(result, clipboard_success)
    def _export_project_notes_worker(self, project_name: str, document: str, note_count: int, status_counts: Sequence[tuple[str, int]] | None=None):
        return _impl_NotesProjectsMixin__export_project_notes_worker(self, project_name, document, note_count, status_counts)
    def _start_project_prompt(self, project: ProjectEntry, *, copy_to_clipboard: bool=False):
        return _impl_NotesProjectsMixin__start_project_prompt(self, project, copy_to_clipboard=copy_to_clipboard)
    def _copy_project_prompt_body_to_clipboard(self, result: ProjectPromptResult):
        return _impl_NotesProjectsMixin__copy_project_prompt_body_to_clipboard(self, result)
    def _queue_project_prompt_progress(self, progress: ProjectPromptProgress, *, result: ProjectPromptResult | None=None):
        return _impl_NotesProjectsMixin__queue_project_prompt_progress(self, progress, result=result)
    def drain_project_prompt_progress(self):
        return _impl_NotesProjectsMixin_drain_project_prompt_progress(self)
    @staticmethod
    def _project_prompt_error_message(result: ProjectPromptResult):
        return _impl_NotesProjectsMixin__project_prompt_error_message(result)
    def _assign_project(self, project_id: str | None):
        return _impl_NotesProjectsMixin__assign_project(self, project_id)
    def _leave_project_menu(self):
        return _impl_NotesProjectsMixin__leave_project_menu(self)
    def _reorder_selected_project(self, direction: int, *, to_edge: bool):
        return _impl_NotesProjectsMixin__reorder_selected_project(self, direction, to_edge=to_edge)
    def _toggle_project_hidden(self, project_id: str):
        return _impl_NotesProjectsMixin__toggle_project_hidden(self, project_id)
    def _toggle_project_vibe(self, project_id: str, override_public: bool=False):
        return _impl_NotesProjectsMixin__toggle_project_vibe(self, project_id, override_public)
    def _toggle_project_cannot_one_agent(self, project_id: str):
        return _impl_NotesProjectsMixin__toggle_project_cannot_one_agent(self, project_id)
    def _save_project_config(self):
        return _impl_NotesProjectsMixin__save_project_config(self)
    def _save_project_rename(self):
        return _impl_NotesProjectsMixin__save_project_rename(self)
    def drain_project_rename_result(self):
        return _impl_NotesProjectsMixin_drain_project_rename_result(self)
    def _project_completion_line(self, project_id: str | None):
        return _impl_NotesProjectsMixin__project_completion_line(self, project_id)
    def _project_menu_gauge(self, project_id: str):
        return _impl_NotesProjectsMixin__project_menu_gauge(self, project_id)
    def _project_completion_rows(self):
        return _impl_NotesProjectsMixin__project_completion_rows(self)
    def _project_completion_snapshot(self):
        return _impl_NotesProjectsMixin__project_completion_snapshot(self)
    def _project_completion_file_token_value(self):
        return _impl_NotesProjectsMixin__project_completion_file_token_value(self)
    def _project_delete_confirmation_line(self):
        return _impl_NotesProjectsMixin__project_delete_confirmation_line(self)
    def _show_project_delete_confirm_popup(self):
        return _impl_NotesProjectsMixin__show_project_delete_confirm_popup(self)
    def _project_merge_confirmation_line(self):
        return _impl_NotesProjectsMixin__project_merge_confirmation_line(self)
    def _show_project_merge_confirm_popup(self):
        return _impl_NotesProjectsMixin__show_project_merge_confirm_popup(self)
    def _assign_project_by_slot(self, slot: int, sweep_code: int):
        return _impl_NotesProjectsMixin__assign_project_by_slot(self, slot, sweep_code)
    def _assign_compose_project_by_slot(self, slot: int):
        return _impl_NotesProjectsMixin__assign_compose_project_by_slot(self, slot)
    def _workspace_project_ids(self, workspace: int, *, include_unprojected: bool):
        return _impl_NotesProjectsMixin__workspace_project_ids(self, workspace, include_unprojected=include_unprojected)
    def _project_cycle_ids(self):
        return _impl_NotesProjectsMixin__project_cycle_ids(self)
    def _default_workspace_project(self):
        return _impl_NotesProjectsMixin__default_workspace_project(self)
    def _step_project_cycle(self, current: str | None, direction: int):
        return _impl_NotesProjectsMixin__step_project_cycle(self, current, direction)
    def _cycle_compose_project(self, direction: int):
        return _impl_NotesProjectsMixin__cycle_compose_project(self, direction)
    def _cycle_selected_project(self, direction: int, sweep_code: int):
        return _impl_NotesProjectsMixin__cycle_selected_project(self, direction, sweep_code)
    def _delete_selected_group(self):
        return _impl_NotesProjectsMixin__delete_selected_group(self)
    def _leave_group_menu(self):
        return _impl_NotesProjectsMixin__leave_group_menu(self)
    def _save_group_config(self):
        return _impl_NotesProjectsMixin__save_group_config(self)
    def _leave_project_repo(self):
        return _impl_NotesProjectsMixin__leave_project_repo(self)
    def _project_for_entry(self, entry: NoteEntry | None, *, refresh: bool=False):
        return _impl_NotesProjectsMixin__project_for_entry(self, entry, refresh=refresh)
    def _workspace_env_for_entry(self, entry: NoteEntry | None, extra_env: dict[str, str] | None):
        return _impl_NotesProjectsMixin__workspace_env_for_entry(self, entry, extra_env)
    def _workspace_placement_labels(self, workspace: int | None, placements: dict | None=None):
        return _impl_NotesProjectsMixin__workspace_placement_labels(self, workspace, placements)
    @staticmethod
    def _slot_page_indicator(page: int, page_count: int, cycle_hint: str):
        return _impl_NotesProjectsMixin__slot_page_indicator(page, page_count, cycle_hint)
    def _on_visibility_cache_update(self):
        return _impl_NotesProjectsMixin__on_visibility_cache_update(self)
