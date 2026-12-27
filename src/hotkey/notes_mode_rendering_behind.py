"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_rendering.py (SRP split): behind.

The facade notes_mode_rendering.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import sys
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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_rendering")

from .notes_mode_rendering_constants import _BROWSE_GIT_REPAINT_DELAY_SECONDS


def _impl_NotesRenderingMixin__paint_clone_rows_from_cache_if_any(self):
    """Fill ``_clone_rows`` from the disk cache for an instant first paint.

    Relative ages recompute from cached activity timestamps vs now, so the
    list is never frozen in time even without a network round-trip.
    Parameters: self - notes controller.
    Returns: whether stored rows were painted.
    """
    print("self=<private>", file=sys.stderr)
    owners = self._clone_owners_query or [self._clone_owner or _facade().CLONE_DEFAULT_OWNER]
    projects = self.store.read_projects()
    stored = _facade().read_stored_repos(owners)
    if stored is None or not stored[0]:
        print(False, file=sys.stderr)
        return False
    remotes, oldest_fetch = stored
    rows = _facade().build_clone_menu_rows(
        remotes,
        projects_root=self.projects_root,
        projects=projects,
    )
    self._clone_rows = rows
    self._clone_from_cache = True
    self._clone_cache_age_seconds = max(_facade().time.time() - oldest_fetch, 0.0)
    self._clamp_clone_cursor()
    self.log_entry(
        "notes_mode.py__clone_cache_paint",
        count=len(rows),
        cache_age=self._clone_cache_age_seconds,
    )
    print(True, file=sys.stderr)
    return True


def _impl_NotesRenderingMixin__project_commit_graph_payload(self, entry: ProjectEntry, *, indent: int, trace: bool=False):
    """Render one project's activity from ACC's shared snapshot.

    Parameters: self - Notes rendering controller; entry - selected project; indent - left padding in cells.
        trace - enable synchronous diagnostics.
    Returns: encoded project activity graph payload, or an empty string.
    """
    if trace:
        print(f"self=<private> entry=<private> indent={indent} trace={trace}", file=sys.stderr)
    if entry.hidden or not entry.path:
        if trace:
            print("result=<private graph>", file=sys.stderr)
        return ""
    shared = getattr(self, "_project_commit_days_cache", None)
    if shared is not None and hasattr(shared, "project"):
        activity = shared.project(entry.path)
        result = _facade().commit_graph_row_payload(
            activity.get("commits", {}), indent=indent, star_counts=activity.get("stars", {}),
            token_counts=activity.get("tokens", {}), loss_counts=activity.get("minus_stars", {}),
        )
        if trace:
            print("result=<private graph>", file=sys.stderr)
        return result

    counts = self._project_commit_days_cache.peek(entry.path) or {}
    stats = self._project_github_stats_cache.get(entry.path)
    repositories = (
        {stats.repo_slug}
        if stats is not None and stats.repo_slug
        else set()
    )
    star_counts = (
        _facade().github_positive_star_days(
            getattr(self, "_github_activity_entries", ()),
            repositories=repositories,
        )
        if repositories
        else {}
    )
    token_cache = getattr(self, "_daily_token_cache", None)
    token_counts = token_cache.peek_project(entry.path) if token_cache is not None else {}
    if not counts and not star_counts and not token_counts:
        if trace:
            print("result=<private graph>", file=sys.stderr)
        return ""
    result = _facade().commit_graph_row_payload(
        counts,
        indent=indent,
        star_counts=star_counts,
        token_counts=token_counts,
    )
    if trace:
        print("result=<private graph>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__join_project_menu(self, lines: list[str], graph_slots: list[tuple[int, str]]):
    """Build and remember the project menu including its visible graph.

    Parameters: self - notes controller; lines - rendered menu rows; graph_slots - graph insertion positions and payloads.
    Returns: the project menu text.
    """
    print("self=<private> lines=<private> graph_slots=<private>", file=sys.stderr)
    if graph_slots:
        budget = self._project_commit_graph_budget(len(lines))
        for position, payload in reversed(graph_slots[:budget]):
            lines.insert(position, payload)
    result = "\n".join(lines)
    self._last_project_menu_text = result
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__compose_project_catalog_lines(self):
    """Return the compose-view project catalog: one row per project + hotkey.

    The compose overlay has vertical room the notes list does not, so the
    projects the draft can be tagged with are shown outright instead of
    hiding behind Ctrl+P. Rows mirror the project submenu
    (:meth:`_render_project_menu`) — color square, hidden marker, name — and
    lead with the bare slot number (1-20). The modifier that picks a bank is
    named once in the hint line (``LCtrl+1-0`` for slots 1-10, ``RCtrl+11-20``
    for the second bank) rather than repeated on every row, and the project
    currently on the draft is marked with a check.
    Parameters: self - notes controller.
    Returns: project catalog lines.
    """
    print("self=<private>", file=sys.stderr)
    if not self._projects:
        print([], file=sys.stderr)
        return []
    # Plain-text headers on purpose: the compose body above already uses
    # 🏷 for tags and 🤖 for the agent badge, and tests assert those glyphs
    # only appear when the draft actually carries them.
    cells: list[str] = []
    for absolute, entry in enumerate(self._projects):
        # Labels count 1-20 straight through; the 0 key backs slots 10
        # and 20, and Right Ctrl selects the second bank. Past slot 20 there
        # is no chord and the number is blank, but the row still lists the
        # project so Ctrl+P is not the only way to learn it exists.
        slot = _facade().slot_display_number(absolute, banks=2)
        hidden = _facade().HIDDEN_PROJECT_ROW_MARKER if entry.hidden else ""
        tagged = " ✓" if entry.id == self._compose_project else ""
        cells.append(
            f"{_facade().project_row_prefix(_facade()._color_hex(entry.color), entry.label)}"
            f"{hidden}{slot.rjust(_facade()._COMPOSE_SLOT_WIDTH)} {self._project_metrics_name(entry)}{tagged}"
        )
    # Shipped as a payload line, not a pre-packed grid: only the overlay
    # helper measures the window, so it packs the columns at the real width
    # (see :func:`catalog_columns_payload`).
    print("result=<private rendering>", file=sys.stderr)
    return ["projects", _facade().catalog_columns_payload(cells)]


def _impl_NotesRenderingMixin__compose_model_catalog_lines(self):
    """Return the compose-view agent-preset catalog: one row per model + hotkey.

    The sibling of :meth:`_compose_project_catalog_lines` for the Ctrl+Super+digit
    agent presets, rendered with the same slot column so the two blocks read
    as one catalog. Row text matches the preset picker
    (:meth:`_render_agent_presets`) — harness · model · effort with fixed
    defaults resolved — and the preset already applied to the draft is
    checked, matching the toggle-off comparison in
    :meth:`_apply_compose_agent_preset_by_slot`.
    Parameters: self - Notes controller.
    Returns: header and one row per preset, or an empty list.
    """
    print("self=<private>", file=sys.stderr)
    if not self._agent_presets:
        print([], file=sys.stderr)
        return []
    cells = []
    for index, preset in enumerate(self._agent_presets):
        model, effort = self._resolved_agent_metadata(
            preset.harness, preset.model, preset.effort
        )
        details = " · ".join(
            part for part in (preset.harness, model, effort) if part
        )
        applied = (
            self._compose_agent_harness == preset.harness
            and self._compose_agent_model == preset.model
            and self._compose_agent_effort == preset.effort
        )
        slot = _facade().slot_display_number(index)
        check = " ✓" if applied else ""
        cells.append(f"{slot.rjust(_facade()._COMPOSE_SLOT_WIDTH)} {details}{check}")
    print("result=<private rendering>", file=sys.stderr)
    return ["models", _facade().catalog_columns_payload(cells)]


def _impl_NotesRenderingMixin__behind_checkout_for_entry(self, entry: NoteEntry, project_paths: dict[str, str]):
    """Return the checkout whose lag this row reports, or ``None``.

    A note is tied to a checkout in four ways, tried strongest first:

    1. ``agent_worktree`` — the user pinned this note to a worktree
       (Shift+W) or launched its agent into one. An explicit assignment
       always wins.
    2. A live coding session launched from this note, which publishes the
       *exact* directory its agent is running in.
    3. The note's own ``agent_task`` title. ACC publishes
       ``"<task> - <project> - <worktree>"`` when it launches, and the store
       keeps that string, so this is a persisted note→worktree link that
       survives the agent exiting — the usual case for a parked task whose
       branch is quietly rotting. Agents launched at a project root publish
       ``no worktree`` and fall through.
    4. The note's tagged project. With none of the above, the honest
       subject is the checkout the project points at; when that is the main
       working tree its lag is zero and no badge is drawn, so this only
       ever lights up a project whose tagged path is itself a worktree.

    All four are string/dict reads off already-loaded data plus at most one
    ``isdir`` — no Git and no tmux on the hotkey thread.
    Parameters: self - notes controller; entry - selected entry; project_paths - project checkout paths.
    Returns: checkout path or None.
    """
    print("self=<private> entry=<private> project_paths=<private>", file=sys.stderr)
    if entry.agent_worktree:
        print("result=<private rendering>", file=sys.stderr)
        return entry.agent_worktree
    session_path = self._session_checkout_for_note(entry.id)
    if session_path:
        print("result=<private rendering>", file=sys.stderr)
        return session_path
    project_path = project_paths.get(getattr(entry, "project", None) or "") or None
    title_path = self._published_title_checkout(entry, project_path)
    if title_path:
        print("result=<private rendering>", file=sys.stderr)
        return title_path
    print("result=<private rendering>", file=sys.stderr)
    return project_path


def _impl_NotesRenderingMixin__on_browse_git_cache_update(self):
    """Schedule one coalesced repaint after Git decorations land.

    Invoked off the hotkey thread by the per-project Git caches (unpushed,
    worktrees, merged, commit age, diff stat) and the In Progress
    behind-master cache only when a refresh actually changed a value.
    The callback itself never renders: several caches can complete at once,
    and concurrent full-list renders would starve the grabbed evdev loop.
    One timer collects the burst and repaints the latest state once.

    Parameters: self - the notes controller.
    Returns: None.
    """
    print("self=<private>", file=sys.stderr)
    refresh_project_menu = self.active and self.mode == "project"
    refresh_browse = (
        self.active
        and self.list_kind == "active"
        and self.mode in ("view", "search")
    )
    if not refresh_project_menu and not refresh_browse:
        print(None, file=sys.stderr)
        return
    timer: _facade().threading.Timer | None = None
    with self._browse_git_repaint_lock:
        self._browse_git_repaint_pending += 1
        self._browse_git_repaint_last_update_at = _facade().time.monotonic()
        if (
            self._browse_git_repaint_timer is None
            and not self._browse_git_repaint_rendering
        ):
            timer = self._new_browse_git_repaint_timer()
            self._browse_git_repaint_timer = timer
    if timer is not None:
        timer.start()
        self.log_verbose(
            "notes_mode.py:browse_git_cache_repaint_scheduled",
            delay=round(_facade()._BROWSE_GIT_REPAINT_DELAY_SECONDS, 4),
        )
    print(None, file=sys.stderr)


def _impl_NotesRenderingMixin__new_browse_git_repaint_timer(self, delay: float=_BROWSE_GIT_REPAINT_DELAY_SECONDS):
    """Return a daemon timer that flushes after ``delay`` quiet seconds.
    Parameters: self - notes controller; delay - quiet seconds.
    Returns: a daemon timer.
    """
    print(f"self=<private> delay={delay}", file=sys.stderr)
    timer = _facade().threading.Timer(
        max(delay, 0.0),
        self._flush_browse_git_cache_repaint,
    )
    timer.daemon = True
    print(timer, file=sys.stderr)
    return timer


def _impl_NotesRenderingMixin__flush_browse_git_cache_repaint(self):
    """Render one frame for all cache changes collected by the timer.

    Parameters: self - the notes controller.
    Returns: None.
    """
    print("self=<private>", file=sys.stderr)
    timer: _facade().threading.Timer | None = None
    with self._browse_git_repaint_lock:
        self._browse_git_repaint_timer = None
        quiet_for = _facade().time.monotonic() - self._browse_git_repaint_last_update_at
        remaining = _facade()._BROWSE_GIT_REPAINT_DELAY_SECONDS - quiet_for
        if remaining > 0:
            timer = self._new_browse_git_repaint_timer(remaining)
            self._browse_git_repaint_timer = timer
        else:
            self._browse_git_repaint_rendering = True
            pending = self._browse_git_repaint_pending
            self._browse_git_repaint_pending = 0
            generation = self._browse_git_repaint_generation
    if timer is not None:
        timer.start()
        print(None, file=sys.stderr)
        return
    try:
        refresh_project_menu = self.active and self.mode == "project"
        refresh_browse = (
            self.active
            and self.list_kind == "active"
            and self.mode in ("view", "search")
        )
        rendered = None
        if refresh_project_menu:
            rendered = self._render_project_menu()
        elif refresh_browse:
            rendered = self._render_view()
        # Reset may have closed the list while the frame was built.
        # Never let that stale background frame reopen or overwrite a
        # later screen.
        still_project = self.active and self.mode == "project"
        still_browse = (
            self.active
            and self.list_kind == "active"
            and self.mode in ("view", "search")
        )
        if (
            rendered is not None
            and generation == self._browse_git_repaint_generation
            and (
                (refresh_project_menu and still_project)
                or (refresh_browse and still_browse)
            )
        ):
            self.overlay.update(rendered)
            self.log_entry(
                "notes_mode.py:browse_git_cache_refresh",
                mode=self.mode,
                coalesced_updates=pending,
            )
    except Exception as error:  # pragma: no cover - defensive UI boundary
        self.logger.warn(
            "notes_mode.py:browse_git_cache_refresh_failed",
            error=str(error),
        )
    finally:
        timer: _facade().threading.Timer | None = None
        with self._browse_git_repaint_lock:
            self._browse_git_repaint_rendering = False
            refresh_project_menu = self.active and self.mode == "project"
            refresh_browse = (
                self.active
                and self.list_kind == "active"
                and self.mode in ("view", "search")
            )
            if (
                self._browse_git_repaint_pending
                and self._browse_git_repaint_timer is None
                and (refresh_project_menu or refresh_browse)
            ):
                timer = self._new_browse_git_repaint_timer()
                self._browse_git_repaint_timer = timer
        if timer is not None:
            timer.start()
    print(None, file=sys.stderr)


def _impl_NotesRenderingMixin__cancel_browse_git_repaint(self):
    """Cancel queued cache repaint work when the browse session closes.
    Parameters: self - notes controller.
    Returns: None.
    """
    print("self=<private>", file=sys.stderr)
    with self._browse_git_repaint_lock:
        timer = self._browse_git_repaint_timer
        self._browse_git_repaint_timer = None
        self._browse_git_repaint_pending = 0
        self._browse_git_repaint_generation += 1
        self._browse_git_repaint_last_update_at = 0.0
    if timer is not None:
        timer.cancel()
    print(None, file=sys.stderr)


def _impl_NotesRenderingMixin__notes_auto_push_disabled(self):
    """Read cached effective sync state and start an asynchronous settings watcher.

    Parameters: self - notes controller.
    Returns: True when Git-backed notes have automatic pushing disabled.
    """
    print("self=<private>", file=sys.stderr)
    sync = getattr(self.store, "sync", None)
    config = getattr(sync, "config", None)
    if getattr(config, "mode", None) != "git":
        print(False, file=sys.stderr)
        return False
    start = False
    with self._browse_git_repaint_lock:
        disabled = getattr(self, "_notes_auto_push_disabled_cached", not config.auto_push)
        if self.active and not getattr(self, "_notes_auto_push_refresh_running", False):
            self._notes_auto_push_refresh_running = True
            start = True
    if start:
        worker = _facade().threading.Thread(
            target=self._watch_notes_auto_push,
            args=(sync,), name="notes-auto-push-status", daemon=True,
        )
        worker.start()
    print(disabled, file=sys.stderr)
    return disabled


def _impl_NotesRenderingMixin__commit_graph_payload_line(self, *, trace=False):
    """Render the ACC-owned workspace activity payload.

    Parameters: self - Notes rendering controller.
        trace - enable synchronous diagnostics.
    Returns: encoded activity graph payload, or an empty string.
    """
    if trace:
        print(f"self=<private> trace={trace}", file=sys.stderr)
    shared = getattr(self, "_acc_activity_cache", None) or getattr(self, "_project_commit_days_cache", None)
    if shared is not None and hasattr(shared, "workspace"):
        activity = shared.workspace()
        result = _facade().commit_graph_payload(
            activity.get("commits", {}), star_counts=activity.get("stars", {}),
            token_counts=activity.get("tokens", {}), runtime_cells=activity.get("runtime"),
            loss_counts=activity.get("minus_stars", {}),
        )
        if trace:
            print("result=<private graph>", file=sys.stderr)
        return result

    totals: dict[str, int] = {}
    repositories: set[str] = set()
    stats_cache = getattr(self, "_project_github_stats_cache", None)
    for project in self._projects:
        if project.hidden:
            continue
        if stats_cache is not None:
            stats = stats_cache.get(project.path)
            if stats is not None and stats.repo_slug:
                repositories.add(stats.repo_slug)
    for repo_path in self._workspace_commit_graph_repo_paths():
        counts = self._project_commit_days_cache.peek(repo_path)
        if not counts:
            continue
        for day, count in counts.items():
            totals[day] = totals.get(day, 0) + count
    star_totals = (
        _facade().github_positive_star_days(
            getattr(self, "_github_activity_entries", ()),
            repositories=repositories,
        )
        if repositories
        else {}
    )
    token_cache = getattr(self, "_daily_token_cache", None)
    result = _facade().commit_graph_payload(
        totals, star_counts=star_totals,
        token_counts=token_cache.peek() if token_cache is not None else None,
    )
    if trace:
        print("result=<private graph>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__notes_git_repository_path(self):
    """Return the separately configured notes repository in Git mode.

    Local-file notes have no Git history to add. Reading the already-loaded
    store/sync configuration avoids inspecting or mutating the notes file.
    Parameters: self - notes controller.
    Returns: checkout path or None.
    """
    print("self=<private>", file=sys.stderr)
    sync = getattr(getattr(self, "store", None), "sync", None)
    config = getattr(sync, "config", None)
    if getattr(config, "mode", None) != "git":
        print(None, file=sys.stderr)
        return None
    repo_dir = getattr(config, "repo_dir", None)
    if repo_dir is None or not str(repo_dir).strip():
        print(None, file=sys.stderr)
        return None
    print("result=<private rendering>", file=sys.stderr)
    return _facade().Path(repo_dir)


