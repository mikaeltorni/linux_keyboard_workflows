"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_rendering.py (SRP split): session.

The facade notes_mode_rendering.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import threading
import time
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
    read_owner_repo_cache,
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

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_rendering (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_rendering module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_rendering')


def _impl_NotesRenderingMixin__session_checkout_for_note(self, note_id: str):
    """Return the directory a live session launched from ``note_id`` runs in.

    Args:
        note_id: The In Progress note's id.

    Returns:
        The session's checkout path, or ``None`` when the monitor published
        no provider, no session belongs to this note, or the lookup fails.
    """
    provider = getattr(self, "_review_session_provider", None)
    if provider is None:
        return None
    try:
        sessions = provider() or ()
    except Exception as error:  # pragma: no cover - defensive provider boundary
        self.logger.warn(
            "notes_mode.py:behind_session_lookup_failed",
            note_id=note_id,
            error=str(error),
        )
        return None
    for session in sessions:
        if getattr(session, "note_id", None) != note_id:
            continue
        path = (getattr(session, "project_path", "") or "").strip()
        if path:
            return path
    return None


def _impl_NotesRenderingMixin__worktree_behind_badge(self, entry: NoteEntry):
    """Return this row's ``↓N`` behind-master badge, or ``""``.

    Args:
        entry: The In Progress note being rendered.

    Returns:
        The marker-encoded badge plus one trailing space (the row builder
        concatenates status badges without inserting spacing), or ``""``
        when no checkout could be resolved for the note (see
        :meth:`_behind_checkout_for_entry`), its count is not known yet, or
        that checkout is level with the primary branch.
    """
    behind = self._behind_by_note_id.get(entry.id)
    if not behind:
        return ""
    badge = _facade().build_behind_badge(behind, self._behind_scale_max)
    return f"{badge} " if badge else ""


def _impl_NotesRenderingMixin__watch_notes_auto_push(self, sync):
    """Refresh configuration off the input thread and queue coalesced repaints.

    Parameters: self - notes controller; sync - configured notes Git synchronizer.
    Returns: None.
    """
    print(f"self={self}, sync={sync}")
    pause = _facade().threading.Event()
    try:
        while self.active:
            disabled = not sync._live_auto_push()
            with self._browse_git_repaint_lock:
                previous = getattr(self, "_notes_auto_push_disabled_cached", not sync.config.auto_push)
                self._notes_auto_push_disabled_cached = disabled
            # Never re-enter the repaint lock or touch notes storage here.
            if previous != disabled:
                self._on_browse_git_cache_update()
            pause.wait(1.0)
    finally:
        with self._browse_git_repaint_lock:
            self._notes_auto_push_refresh_running = False
    print(None)


def _impl_NotesRenderingMixin__workspace_commit_graph_repo_paths(self):
    """Return visible project paths plus the notes Git repo exactly once.

    The configured notes repository is a workspace-wide source, not a
    project row. If it is already tagged as a visible project, its history
    is counted through that project entry instead of being added twice.
    """
    paths = [
        project.path for project in self._projects if not project.hidden
    ]
    notes_path = self._notes_git_repository_path()
    if notes_path is None:
        return paths
    notes_key = str(notes_path.expanduser().resolve(strict=False))
    project_keys = {
        str(_facade().Path(path).expanduser().resolve(strict=False))
        for path in paths
        if path
    }
    if notes_key not in project_keys:
        paths.append(notes_path)
    return paths


