"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_projects.py (SRP split): leave.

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


def _impl_NotesProjectsMixin__project_metrics_name(self, project: ProjectEntry):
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
        f"{_facade().STAR_FG_MARKER}★{stars}{_facade().STAR_FG_END} "
        f"{_facade().FORK_FG_MARKER}⑂{forks}{_facade().FORK_FG_END}"
    )


def _impl_NotesProjectsMixin__project_metrics_for_name(self, name: str):
    """Decorate a stored project name in secondary screens when it still exists."""
    project = next((item for item in self._projects if item.name == name), None)
    return self._project_metrics_name(project) if project else name


def _impl_NotesProjectsMixin__project_marker(self, project_id: str | None):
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
    return _facade().project_row_prefix(_facade()._color_hex(entry.color), entry.label)


def _impl_NotesProjectsMixin__pick_project_merge_destination(self):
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


def _impl_NotesProjectsMixin__project_export_stores(self, *, full_history: bool=False):
    """Return the ordered status→store map used for project exports.

    Active task lists and the done list are always included so an export
    covers current and completed work. When ``full_history`` is True (the
    Ctrl+I raw path), the used/pasted history store is appended so the
    document is the whole project history without LLM filtering.

    Args:
        full_history: Include the used/history store when True.
    """
    stores: dict[str, _facade().NotesStore | None] = {
        "Todo": self.store,
        "In progress": self.in_progress_store,
        "Scheduled": self.scheduled_store,
        "Blocked": self.blocked_store,
        "Done": self.done_store,
    }
    if full_history:
        stores["History"] = self.history_store
    return stores


def _impl_NotesProjectsMixin__project_export_error_message(result: ProjectExportCompressResult | None, clipboard_success: bool | None):
    """Return one concise user-facing project-export failure.

    Args:
        result: Compress outcome, or None when the worker never finished.
        clipboard_success: Clipboard write outcome when known.
    """
    if result is None:
        return "Project export failed"
    if result.status == _facade().STATUS_OK and clipboard_success is False:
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


def _impl_NotesProjectsMixin__project_prompt_error_message(result: ProjectPromptResult):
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


def _impl_NotesProjectsMixin__leave_project_menu(self):
    """Return from the project submenu to wherever it was opened from."""
    if self._project_return == "compose":
        self.mode = "compose"
        self.overlay.update(self._render_compose())
    else:
        self.mode = "view"
        self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesProjectsMixin__project_completion_line(self, project_id: str | None):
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
    gauge = _facade().format_progress_bar(stats.percent)
    return f"{gauge} {stats.percent}% {stats.done}/{stats.total}"


def _impl_NotesProjectsMixin__project_menu_gauge(self, project_id: str):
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
    gauge = _facade().format_progress_bar(percent, width=_facade()._MENU_PROGRESS_BAR_WIDTH)
    return f"{gauge} {percent:>3}% {done}/{total}"


def _impl_NotesProjectsMixin__project_completion_rows(self):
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
                _facade()._color_hex(project.color),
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


def _impl_NotesProjectsMixin__project_completion_snapshot(self):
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


def _impl_NotesProjectsMixin__project_completion_file_token_value(self):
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


def _impl_NotesProjectsMixin__project_delete_confirmation_line(self):
    """Return the type-name prompt for a pending project-definition delete.

    Instructs the user to retype the exact project name; wrong or empty
    Enter is a silent failed confirmation (the prompt stays open).
    """
    pending = self._pending_project_delete
    if pending is None:
        return ""
    name = pending["name"]
    typed = self._project_delete_name_editor.render()
    return _facade()._join_hint_segments(
        f"⚠ type project name «{name}» to delete",
        f"name: {typed}",
        "enter-confirm",
        "esc-cancel",
    )


def _impl_NotesProjectsMixin__leave_group_menu(self):
    """Return from the group submenu to the browse list."""
    self._groups = self.store.read_groups()
    self._reload_active_lists()
    self.mode = "view"
    self.overlay.update(self._render_view())
    return False, None, None


def _impl_NotesProjectsMixin__leave_project_repo(self):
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


def _impl_NotesProjectsMixin__on_visibility_cache_update(self):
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


