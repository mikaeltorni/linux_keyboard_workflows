"""Screen-rendering methods for the notes overlay controller.

Every ``_render_*`` / ``_paint_*`` method of
:class:`~src.hotkey.notes_mode.NotesModeController` lives here as
:class:`NotesRenderingMixin`. The controller mixes this class in, so the methods
keep their original names, signatures, and ``self`` access to controller state --
only their file changed.

The mixin is deliberately not standalone: it reads controller attributes
(``self.store``, ``self.cursor``, ``self.mode``, the various menu/browse cursors)
and calls controller helpers. It is split out so the screen-building code -- by
far the bulk of the module -- can be read, reviewed, and tested apart from the
controller's input handling and side effects.

Extracted from :mod:`src.hotkey.notes_mode` during the notes-monolith
breakdown; behavior is unchanged.
"""

from __future__ import annotations

import os
import sys
from .notes_mode_rendering_constants import rendering_diagnostics_enabled
import threading
import time
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from ..command_usage_store import format_relative_age
from ..notes.calendar_view import (
    WEEKDAY_ABBREVIATIONS as _WEEKDAY_ABBREVIATIONS,
    render_calendar as _render_calendar_screen,
    render_recurring as _render_recurring_screen,
)
from ..notes.agent_worktree_sessions import worktree_name_from_title
from ..notes.copy_notifier import estimate_export_tokens
from ..notes.notes_store import (
    NoteEntry,
    ProjectEntry,
    github_positive_star_days,
    recurrence_label,
    recurrence_window_label,
)
from ..notes.project_system_prompt import PROJECT_PROMPTS_DIR
from ..notes.repo_clone_menu import (
    DEFAULT_OWNER as CLONE_DEFAULT_OWNER,
    RemoteRepoInfo,
    build_clone_menu_rows,
    format_clone_fetch_progress_line,
    format_clone_row_label,
    format_git_progress_bar,
    read_stored_repos,
)
from ..notes.worktree_transfer import (
    context_fill_bar,
    estimate_transfer_tokens,
    model_context_window,
)
from ..openrouter_client import STATUS_OK
from ..overlay.commit_graph import COMMIT_GRID_LINES
from ..overlay.notes_display import (
    AGENT_BADGE_MARKER,
    AGENT_BRANDS,
    DEFAULT_AGENT_BRAND,
    AI_REWRITTEN_BACKGROUND_HEX,
    BENCHED_BACKGROUND_HEX,
    COLLAPSED_MULTILINE_PENDING,
    DEADLINE_BG_ROW_MARKER,
    HIDDEN_PROJECT_ROW_MARKER,
    NOTIFYING_BACKGROUND_HEX,
    PRIORITY_ROW_MARKERS,
    TAG_NAME_TERMINATOR,
    TAG_ROW_MARKER,
    TRANSFERRED_BACKGROUND_HEX,
    WINDOW_FOCUS_FG_END,
    WINDOW_FOCUS_FG_MARKER,
    build_agent_config_badge,
    build_behind_badge,
    build_cannot_one_agent_badge,
    build_chronotype_badge,
    build_effort_badge,
    build_night_mode_badge,
    build_pin_badge,
    cached_completion_footer_wrap_budget,
    catalog_columns_payload,
    commit_graph_payload,
    commit_graph_row_payload,
    completion_footer_block_width,
    completion_footer_status_budget,
    deadline_background_hex,
    format_age_suffix,
    format_commit_age_suffix,
    format_completion_footer,
    format_completion_footer_header,
    format_diff_stat_suffix,
    format_dirty_worktree_tag,
    format_progress_bar,
    format_visibility_indicator,
    full_width_rule,
    image_manager_payload,
    note_extra_line_count,
    note_first_line,
    project_prefix_display_width,
    project_row_prefix,
    slot_display_number,
    workspace_top_rule,
)
from .line_editor import CARET
from .notes_help import (
    PROJECT_MENU_HELP_ENTRIES,
    render_help_page,
    render_key_grid,
)
from .notes_hotkeys import TRANSFER_COMPACT_KEY_LABEL
from .notes_keymap import _SLOT_PAGE_SIZE, _clamp_slot_page, _slot_page_count
from .notes_mode_constants import (
    SEARCH_QUERY_MARKER,
    VIBE_MODE_TAG,
    _AGENT_CLIS,
    _COMMIT_LOG_ROWS,
    _COMMIT_LOG_SUBJECT_WIDTH,
    _FILTER_CATEGORY_LABELS,
    _PROJECT_CONFIG_FIELDS,
    _PROJECT_CONFIG_FIELDS_WITH_LABEL,
    _WORKTREE_DIFF_SESSION_LINES,
    _color_hex,
    _commit_log_window_start,
    _join_hint_segments,
    _menu_window_start,
    _worktree_session_line,
    _worktree_session_tag,
)
from .notes_repo_discovery import _SHARED_WORKTREES_DIRNAME, _one_line_preview

from .notes_mode_rendering_behind import _impl_NotesRenderingMixin__behind_checkout_for_entry, _impl_NotesRenderingMixin__cancel_browse_git_repaint, _impl_NotesRenderingMixin__commit_graph_payload_line, _impl_NotesRenderingMixin__compose_model_catalog_lines, _impl_NotesRenderingMixin__compose_project_catalog_lines, _impl_NotesRenderingMixin__flush_browse_git_cache_repaint, _impl_NotesRenderingMixin__join_project_menu, _impl_NotesRenderingMixin__new_browse_git_repaint_timer, _impl_NotesRenderingMixin__notes_auto_push_disabled, _impl_NotesRenderingMixin__notes_git_repository_path, _impl_NotesRenderingMixin__on_browse_git_cache_update, _impl_NotesRenderingMixin__paint_clone_rows_from_cache_if_any, _impl_NotesRenderingMixin__project_commit_graph_payload
from .notes_mode_rendering_constants import _BROWSE_GIT_REPAINT_DELAY_SECONDS, _COMPOSE_SLOT_WIDTH
from .notes_mode_rendering_nonpublic import _nonpublic_unpushed_total
from .notes_mode_rendering_project import _impl_NotesRenderingMixin__project_commit_graph_budget, _impl_NotesRenderingMixin__published_title_checkout, _impl_NotesRenderingMixin__refresh_worktree_behind_scale, _impl_NotesRenderingMixin__render_calendar, _impl_NotesRenderingMixin__render_codex_instance_picker, _impl_NotesRenderingMixin__render_dispatch_skills, _impl_NotesRenderingMixin__render_filter, _impl_NotesRenderingMixin__render_group_config, _impl_NotesRenderingMixin__render_group_menu, _impl_NotesRenderingMixin__render_help, _impl_NotesRenderingMixin__render_images, _impl_NotesRenderingMixin__render_recurring, _impl_NotesRenderingMixin__render_retry_prompt, _impl_NotesRenderingMixin__render_text_for_mode
from .notes_mode_rendering_render import _impl_NotesRenderingMixin__render_agent_menu, _impl_NotesRenderingMixin__render_agent_presets, _impl_NotesRenderingMixin__render_clone_favourites, _impl_NotesRenderingMixin__render_clone_menu, _impl_NotesRenderingMixin__render_clone_owner, _impl_NotesRenderingMixin__render_clone_progress, _impl_NotesRenderingMixin__render_clone_setup, _impl_NotesRenderingMixin__render_commit_log, _impl_NotesRenderingMixin__render_dispatch_prompt, _impl_NotesRenderingMixin__render_group_members, _impl_NotesRenderingMixin__render_merge_instance_picker, _impl_NotesRenderingMixin__render_model_catalog, _impl_NotesRenderingMixin__render_note_worktree, _impl_NotesRenderingMixin__render_project_repo, _impl_NotesRenderingMixin__render_tag_config, _impl_NotesRenderingMixin__render_tag_markers_for_entry, _impl_NotesRenderingMixin__render_tag_menu, _impl_NotesRenderingMixin__render_transfer, _impl_NotesRenderingMixin__render_unpushed_push_menu, _impl_NotesRenderingMixin__render_worktree_diff
from .notes_mode_rendering_render2 import _impl_NotesRenderingMixin__render_backlog_review, _impl_NotesRenderingMixin__render_brain_dump, _impl_NotesRenderingMixin__render_compose, _impl_NotesRenderingMixin__render_github_activity, _impl_NotesRenderingMixin__render_goal_refinement, _impl_NotesRenderingMixin__render_project_config, _impl_NotesRenderingMixin__render_project_export, _impl_NotesRenderingMixin__render_project_menu, _impl_NotesRenderingMixin__render_project_prompt, _impl_NotesRenderingMixin__render_project_rename, _impl_NotesRenderingMixin__render_task_split, _impl_NotesRenderingMixin__render_task_split_prompt
from .notes_mode_rendering_render3 import _impl_NotesRenderingMixin__render_active_view, _impl_NotesRenderingMixin__render_completion_footer, _impl_NotesRenderingMixin__render_note_row, _impl_NotesRenderingMixin__render_search_box, _impl_NotesRenderingMixin__render_view
from .notes_mode_rendering_session import _impl_NotesRenderingMixin__session_checkout_for_note, _impl_NotesRenderingMixin__watch_notes_auto_push, _impl_NotesRenderingMixin__workspace_commit_graph_repo_paths, _impl_NotesRenderingMixin__worktree_behind_badge



# Git repaint timers render the same controller on another thread. Only the
# requesting frame may reuse a footer, never the timer publishing fresh data.
_REUSE_FOOTER = ContextVar("notes_reuse_footer", default=False)
_FOOTER_MAX_AGE_SECONDS = 2.0


class NotesRenderingMixin:
    """Overlay screen builders for :class:`NotesModeController`.

Mixed into the controller; every method here assumes the controller's
attributes exist on ``self``. Methods return the overlay payload text (or
write it through the controller's overlay helpers) and must stay free of
input handling so screens can be rendered in tests."""
    def _render_images(self):
        return _impl_NotesRenderingMixin__render_images(self)
    def _render_text_for_mode(self, mode: str):
        return _impl_NotesRenderingMixin__render_text_for_mode(self, mode)
    def _render_help(self):
        return _impl_NotesRenderingMixin__render_help(self)
    def _render_calendar(self):
        return _impl_NotesRenderingMixin__render_calendar(self)
    def _render_recurring(self):
        return _impl_NotesRenderingMixin__render_recurring(self)
    def _render_retry_prompt(self):
        return _impl_NotesRenderingMixin__render_retry_prompt(self)
    def _render_filter(self):
        return _impl_NotesRenderingMixin__render_filter(self)
    def _render_group_config(self):
        return _impl_NotesRenderingMixin__render_group_config(self)
    def _render_group_menu(self):
        return _impl_NotesRenderingMixin__render_group_menu(self)
    def _render_dispatch_skills(self):
        return _impl_NotesRenderingMixin__render_dispatch_skills(self)
    def _render_codex_instance_picker(self):
        return _impl_NotesRenderingMixin__render_codex_instance_picker(self)
    def _render_merge_instance_picker(self):
        return _impl_NotesRenderingMixin__render_merge_instance_picker(self)
    def _render_dispatch_prompt(self):
        return _impl_NotesRenderingMixin__render_dispatch_prompt(self)
    def _render_group_members(self):
        return _impl_NotesRenderingMixin__render_group_members(self)
    def _render_tag_markers_for_entry(self, entry: NoteEntry):
        return _impl_NotesRenderingMixin__render_tag_markers_for_entry(self, entry)
    def _render_tag_menu(self):
        return _impl_NotesRenderingMixin__render_tag_menu(self)
    def _render_tag_config(self):
        return _impl_NotesRenderingMixin__render_tag_config(self)
    def _render_project_repo(self):
        return _impl_NotesRenderingMixin__render_project_repo(self)
    def _paint_clone_rows_from_cache_if_any(self):
        return _impl_NotesRenderingMixin__paint_clone_rows_from_cache_if_any(self)
    def _render_clone_menu(self):
        return _impl_NotesRenderingMixin__render_clone_menu(self)
    def _render_clone_owner(self):
        return _impl_NotesRenderingMixin__render_clone_owner(self)
    def _render_clone_progress(self):
        return _impl_NotesRenderingMixin__render_clone_progress(self)
    def _render_clone_setup(self):
        return _impl_NotesRenderingMixin__render_clone_setup(self)
    def _render_clone_favourites(self):
        return _impl_NotesRenderingMixin__render_clone_favourites(self)
    def _render_commit_log(self):
        return _impl_NotesRenderingMixin__render_commit_log(self)
    def _render_unpushed_push_menu(self):
        return _impl_NotesRenderingMixin__render_unpushed_push_menu(self)
    def _render_worktree_diff(self):
        return _impl_NotesRenderingMixin__render_worktree_diff(self)
    def _render_note_worktree(self):
        return _impl_NotesRenderingMixin__render_note_worktree(self)
    def _render_transfer(self):
        return _impl_NotesRenderingMixin__render_transfer(self)
    def _render_model_catalog(self):
        return _impl_NotesRenderingMixin__render_model_catalog(self)
    def _render_agent_presets(self, *, picking: bool=False):
        return _impl_NotesRenderingMixin__render_agent_presets(self, picking=picking)
    def _render_agent_menu(self):
        return _impl_NotesRenderingMixin__render_agent_menu(self)
    def _render_project_export(self):
        return _impl_NotesRenderingMixin__render_project_export(self)
    def _render_project_prompt(self):
        return _impl_NotesRenderingMixin__render_project_prompt(self)
    def _render_goal_refinement(self):
        return _impl_NotesRenderingMixin__render_goal_refinement(self)
    def _render_task_split(self):
        return _impl_NotesRenderingMixin__render_task_split(self)
    def _render_backlog_review(self):
        return _impl_NotesRenderingMixin__render_backlog_review(self)
    def _render_task_split_prompt(self):
        return _impl_NotesRenderingMixin__render_task_split_prompt(self)
    def _render_project_menu(self):
        return _impl_NotesRenderingMixin__render_project_menu(self)
    def _render_github_activity(self):
        return _impl_NotesRenderingMixin__render_github_activity(self)
    def _project_commit_graph_payload(self, entry: ProjectEntry, *, indent: int, trace: bool=False):
        return _impl_NotesRenderingMixin__project_commit_graph_payload(self, entry, indent=indent, trace=trace)
    def _project_commit_graph_budget(self, menu_lines: int):
        return _impl_NotesRenderingMixin__project_commit_graph_budget(self, menu_lines)
    def _join_project_menu(self, lines: list[str], graph_slots: list[tuple[int, str]]):
        return _impl_NotesRenderingMixin__join_project_menu(self, lines, graph_slots)
    def _render_project_config(self):
        return _impl_NotesRenderingMixin__render_project_config(self)
    def _render_project_rename(self):
        return _impl_NotesRenderingMixin__render_project_rename(self)
    def _compose_project_catalog_lines(self):
        return _impl_NotesRenderingMixin__compose_project_catalog_lines(self)
    def _compose_model_catalog_lines(self):
        return _impl_NotesRenderingMixin__compose_model_catalog_lines(self)
    def _render_brain_dump(self):
        return _impl_NotesRenderingMixin__render_brain_dump(self)
    def _render_compose(self):
        return _impl_NotesRenderingMixin__render_compose(self)
    def _render_note_row(self, index: int, *, is_history: bool):
        return _impl_NotesRenderingMixin__render_note_row(self, index, is_history=is_history)
    def _refresh_worktree_behind_scale(self):
        return _impl_NotesRenderingMixin__refresh_worktree_behind_scale(self)
    def _behind_checkout_for_entry(self, entry: NoteEntry, project_paths: dict[str, str]):
        return _impl_NotesRenderingMixin__behind_checkout_for_entry(self, entry, project_paths)
    def _published_title_checkout(self, entry: NoteEntry, project_path: str | None):
        return _impl_NotesRenderingMixin__published_title_checkout(self, entry, project_path)
    def _session_checkout_for_note(self, note_id: str):
        return _impl_NotesRenderingMixin__session_checkout_for_note(self, note_id)
    def _worktree_behind_badge(self, entry: NoteEntry):
        return _impl_NotesRenderingMixin__worktree_behind_badge(self, entry)
    def _on_browse_git_cache_update(self):
        return _impl_NotesRenderingMixin__on_browse_git_cache_update(self)
    def _new_browse_git_repaint_timer(self, delay: float=_BROWSE_GIT_REPAINT_DELAY_SECONDS):
        return _impl_NotesRenderingMixin__new_browse_git_repaint_timer(self, delay)
    def _flush_browse_git_cache_repaint(self):
        return _impl_NotesRenderingMixin__flush_browse_git_cache_repaint(self)
    def _cancel_browse_git_repaint(self):
        return _impl_NotesRenderingMixin__cancel_browse_git_repaint(self)
    def _render_active_view(self):
        return _impl_NotesRenderingMixin__render_active_view(self)
    def _render_search_box(self):
        return _impl_NotesRenderingMixin__render_search_box(self)
    def _render_view(self, *, reuse_footer: bool = False):
        """Render the current browse screen.

        Parameters: self - Notes controller; reuse_footer - allow a recent footer on cursor or clock updates.
        Returns: overlay text for the current list and selection.
        """
        token = _REUSE_FOOTER.set(reuse_footer)
        try:
            return _impl_NotesRenderingMixin__render_view(self)
        finally:
            _REUSE_FOOTER.reset(token)

    def _render_completion_footer(self):
        """Return the wrapped project footer for the browse overlay.

        Parameters: self - Notes controller.
        Returns: footer lines including any activity graph.
        """
        if rendering_diagnostics_enabled():
            print("self=<private>", file=sys.stderr)
        # Rebuilding the footer resolves each checkout in multiple Git caches.
        # Keep updating the task rows independently, including live badges.
        now = time.monotonic()
        cached = getattr(self, "_browse_footer", None)
        if _REUSE_FOOTER.get() and cached is not None:
            painted_at, projects, completion, lines = cached
            if (
                now - painted_at < _FOOTER_MAX_AGE_SECONDS
                and projects is self._projects
                and completion is not None
                and completion is getattr(self, "_project_completion_cache", None)
                and self._project_completion_file_token_value() == self._project_completion_file_token
            ):
                if rendering_diagnostics_enabled():
                    print("result=<private footer>", file=sys.stderr)
                return lines

        lines = _impl_NotesRenderingMixin__render_completion_footer(self)
        self._browse_footer = (now, self._projects, getattr(self, "_project_completion_cache", None), lines)
        if rendering_diagnostics_enabled():
            print("result=<private footer>", file=sys.stderr)
        return lines

    def _notes_auto_push_disabled(self):
        return _impl_NotesRenderingMixin__notes_auto_push_disabled(self)
    def _watch_notes_auto_push(self, sync):
        return _impl_NotesRenderingMixin__watch_notes_auto_push(self, sync)
    def _commit_graph_payload_line(self, *, trace=False):
        return _impl_NotesRenderingMixin__commit_graph_payload_line(self, trace=trace)
    def _notes_git_repository_path(self):
        return _impl_NotesRenderingMixin__notes_git_repository_path(self)
    def _workspace_commit_graph_repo_paths(self):
        return _impl_NotesRenderingMixin__workspace_commit_graph_repo_paths(self)
