"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_rendering_render.py (SRP split): facade.

The facade notes_mode_rendering_render.py re-exports these names so existing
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


def _impl_NotesRenderingMixin__render_merge_instance_picker(self):
    """Return the conflict-fix LLM instance picker overlay text.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    pending = getattr(self, "_merge_instance_picker", None) or {}
    instances = tuple(pending.get("instances") or ())
    cursor = int(pending.get("cursor") or 0)
    conflicts = getattr(self, "_merge_conflict_results", None) or []
    count = len(conflicts)
    noun = "worktree" if count == 1 else "worktrees"
    lines = [f"⎇ merge conflict — pick an LLM instance to fix {count} {noun}"]
    if not instances:
        lines.append("  (no live LLM instances)")
    for slot, instance in enumerate(instances):
        marker = "▶ " if slot == cursor else "  "
        label = getattr(instance, "label", None) or str(instance)
        lines.append(f"{marker}{label}")
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-move",
            "enter-send fix prompt",
            "esc-leave conflicted",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_dispatch_prompt(self):
    """Return the note-less dispatch-run picker overlay text.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    picking_projects = self._dispatch_prompt_stage == "projects"
    skills = self._dispatch_prompt_skills
    if picking_projects:
        summary = ", ".join(skills) if skills else "no skills"
        lines = [f"🚀 dispatch run — pick projects for {summary}"]
        for slot, project in enumerate(self._dispatch_prompt_rows):
            marker = "▶ " if slot == self._dispatch_prompt_cursor else "  "
            if project.id in self._dispatch_prompt_projects:
                check = f" ☑{self._dispatch_prompt_projects.index(project.id) + 1}"
            else:
                check = ""
            color = _facade().project_row_prefix(_facade()._color_hex(project.color), project.label)
            lines.append(f"{color}{marker}{self._project_metrics_name(project)}{check}")
    else:
        if self._dispatch_prompt_scoped and self._dispatch_prompt_rows:
            # Name the settled repo so a scoped run never looks like it is
            # about to fan out across every project.
            scope = self._project_metrics_name(self._dispatch_prompt_rows[0])
            lines = [f"🚀 dispatch run on {scope} — pick skills to run"]
        else:
            lines = ["🚀 dispatch run — pick skills to run as the task"]
        for slot, skill in enumerate(self._dispatch_prompt_catalog):
            marker = "▶ " if slot == self._dispatch_prompt_cursor else "  "
            if skill.name in skills:
                check = f" ☑{skills.index(skill.name) + 1}"
            else:
                check = ""
            label = skill.title.strip() or skill.name
            title = f" — {label}" if label != skill.name else ""
            lines.append(f"{marker}{skill.name}{check}{title}")
    lines.append(f"context: {self._dispatch_prompt_editor.render()}")
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-move",
            "space/tab-toggle",
            "shift+↑↓-range",
            "type-context",
            (
                "enter-launch"
                if picking_projects or self._dispatch_prompt_scoped
                else "enter-next"
            ),
            "esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_group_members(self):
    """Return the project membership picker for the active group.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    group = next(
        (g for g in self._groups if g.id == self._group_members_id), None
    )
    title = group.name if group is not None else "?"
    member_ids = set(group.project_ids) if group is not None else set()
    lines = [f"📁 {title} — toggle projects"]
    if not self._projects:
        lines.append("   no projects yet — press p on a note to add one")
    for slot, entry in enumerate(self._projects, start=1):
        marker = "▶ " if slot - 1 == self._group_member_cursor else "  "
        check = " ☑" if entry.id in member_ids else ""
        lines.append(
            f"{_facade().project_row_prefix(_facade()._color_hex(entry.color), entry.label)}"
            f"{marker}{entry.name}{check}"
        )
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-move",
            "space-toggle",
            "→/enter-toggle",
            "←/esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_tag_markers_for_entry(self, entry: NoteEntry):
    """Return the full trailing tag block for one note entry.
    Parameters: self - notes controller; entry - selected entry.
    Returns: formatted overlay text.
    """
    print("self=<private> entry=<private>", file=sys.stderr)
    user_tags = "".join(
        self._tag_marker_for_id(tag_id)
        for tag_id in entry.tags
        if tag_id in {t.id for t in self._tags}
    )
    system_tags = "".join(
        self._system_tag_marker(tag) for tag in entry.system_tags
    )
    print("result=<private rendering>", file=sys.stderr)
    return user_tags + system_tags

def _impl_NotesRenderingMixin__render_tag_menu(self):
    """Return the tag selector submenu shown beside the note text.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    if self._tag_return == "compose":
        target_text = self._editor.buffer or "(empty note)"
        current = set(self._compose_tags)
    else:
        index = min(self.cursor, max(len(self.notes) - 1, 0))
        target_text = self.notes[index] if self.notes else "(no note)"
        current = set(self._selected_entry_tags())
    lines = [f"🏷 tag — {target_text}"]
    if not self._tags:
        lines.append("   no tags yet — press a to add one")
    # Only the current slot page of tags is shown so the ten number-row keys
    # always address the visible rows; Alt+←/→ cycles the pages.
    page_count = _facade()._slot_page_count(len(self._tags))
    self._tag_page = _facade()._clamp_slot_page(self._tag_page, len(self._tags))
    start = self._tag_page * _facade()._SLOT_PAGE_SIZE
    page_items = self._tags[start:start + _facade()._SLOT_PAGE_SIZE]
    for offset, entry in enumerate(page_items):
        absolute = start + offset
        marker = "▶ " if absolute == self._tag_cursor else "  "
        tagged = " ✓" if entry.id in current else ""
        digit = _facade().slot_display_number(offset)  # slot 10 is assigned with the 0 key
        # No space after the hex: the display layer appends the user-named
        # token after the row content, matching the note-list rows.
        lines.append(
            f"{_facade().TAG_ROW_MARKER}{_facade()._color_hex(entry.color)}"
            f"{marker}{digit} {entry.name}{tagged}{_facade().TAG_NAME_TERMINATOR}"
        )
    if page_count > 1:
        lines.append(self._slot_page_indicator(self._tag_page, page_count, "alt+←/→"))
    hint_segments = [
        "↑↓-move",
        "alt+↑↓-reorder",
        "a-add",
        "e-edit",
        "→/enter-toggle",
        "1-9,0-toggle slot",
        "del-delete tag",
        "←/esc-back",
    ]
    if page_count > 1:
        hint_segments.insert(2, "alt+←/→-page")
    lines.append(_facade()._join_hint_segments(*hint_segments))
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_tag_config(self):
    """Return the tag config submenu with name, RGB fields, and preview.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    title = "new tag" if self._tag_config_id is None else "edit tag"
    fields = []
    for index, label in enumerate(_facade()._PROJECT_CONFIG_FIELDS):
        selected = index == self._tag_field
        marker = "▶ " if selected else "  "
        if index == 0:
            value = (
                self._tag_name_editor.render()
                if selected
                else self._tag_name_editor.buffer
            )
            fields.append(f"{marker}name: {value}")
        else:
            channel = self._tag_color[index - 1]
            rendered = f"[{channel}]" if selected else f"{channel}"
            fields.append(f"{marker}{label}: {rendered}")
    color = (
        self._tag_color[0],
        self._tag_color[1],
        self._tag_color[2],
    )
    preview = f"{_facade().TAG_ROW_MARKER}{_facade()._color_hex(color)}← preview{_facade().TAG_NAME_TERMINATOR}"
    hint = _facade()._join_hint_segments(
        "↑↓-field",
        "type-name",
        "←→-adjust color",
        "digits-set 0-255",
        "r-randomize color",
        "enter-save",
        "esc-save",
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join([f"🏷 {title}", *fields, preview, hint])

def _impl_NotesRenderingMixin__render_project_repo(self):
    """Return the repository picker shown for the project being tagged.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    projects = self.store.read_projects()
    name = next(
        (p.name for p in projects if p.id == self._repo_project_id),
        "(project)",
    )
    lines = [f"🗂 repo for {self._project_metrics_for_name(name)} — {self.projects_root}"]
    if not self._repo_choices:
        lines.append("   no git repositories found under the projects folder")
    current = next(
        (p.path for p in projects if p.id == self._repo_project_id),
        None,
    )
    for index, relative in enumerate(self._repo_choices):
        marker = "▶ " if index == self._repo_cursor else "  "
        tagged = (
            " ✓"
            if current
            and _facade().os.path.join(self.projects_root, relative) == current
            else ""
        )
        lines.append(f"{marker}{relative}{tagged}")
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-move",
            "→/enter-tag repo",
            "del-untag",
            "←/esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_clone_menu(self):
    """Return the GitHub clone browser overlay body (full-monitor list).
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    owners = self._clone_owners_query or [self._clone_owner]
    owner_label = ", ".join(owners)
    visible = self._clone_visible_rows()
    on_disk_n = sum(1 for row in self._clone_rows if row.is_local)
    need_n = len(self._clone_rows) - on_disk_n
    header = f"⬇ clone — {owner_label} → {self.projects_root}"
    lines = [header]
    # Snapshot progress under the lock so a worker write cannot tear.
    with self._clone_lock:
        progress = self._clone_progress
    if self._clone_job_pending:
        lines.append(f"   {self._clone_message or 'cloning…'}")
    elif self._clone_pending and progress is not None:
        lines.append(_facade().format_clone_fetch_progress_line(progress))
    elif self._clone_pending:
        lines.append("   fetching remotes…")
    elif self._clone_message and not self._clone_rows:
        lines.append(f"   {self._clone_message}")
    elif not self._clone_rows:
        lines.append("   no repositories — press o to change owner")
    elif not visible and not self._clone_show_on_disk:
        lines.append(
            f"   all {on_disk_n} remotes already on disk — D shows them · nothing to clone"
        )
    if self._clone_rows and not self._clone_pending:
        if self._clone_show_on_disk:
            lines.append(
                f"   showing all {len(self._clone_rows)} "
                f"({need_n} need clone · {on_disk_n} on disk) · D hides on-disk"
            )
        elif on_disk_n:
            lines.append(
                f"   {need_n} need clone · {on_disk_n} already on disk hidden · D to show"
            )
    if (
        self._clone_from_cache
        and self._clone_cache_age_seconds is not None
        and not self._clone_pending
        and self._clone_rows
    ):
        age = _facade().format_relative_age(self._clone_cache_age_seconds)
        lines.append(f"   cached {age} ago · R refreshes activity from GitHub")
    # Full-monitor list window: reserve footer chrome (hint always; optional
    # pager + trailing message) so the list can grow to the screen height.
    total = len(visible)
    footer_lines = 1  # hint
    if self._clone_message and visible:
        footer_lines += 1
    # Provisional pager slot; reclaimed when everything fits.
    footer_lines += 1
    window = self._clone_menu_list_budget(len(lines), footer_lines)
    if total <= window:
        # No pager needed — give the reclaimed row back to the list.
        window = self._clone_menu_list_budget(len(lines), footer_lines - 1)
    self._clamp_clone_cursor()
    start = _facade()._menu_window_start(self._clone_cursor, total, window) if total else 0
    for index in range(start, min(start + window, total)):
        row = visible[index]
        lines.append(
            _facade().format_clone_row_label(
                row,
                selected=index == self._clone_cursor,
                marked=row.repo.full_name in self._clone_marked,
            )
        )
    if total > window:
        lines.append(f"   ⟨ {self._clone_cursor + 1}/{total} · ↑↓ scroll ⟩")
    if self._clone_message and visible:
        lines.append(f"   {self._clone_message}")
    marked_n = len(self._clone_marked)
    hint = _facade()._join_hint_segments(
        "↑↓-move",
        "space-mark",
        f"enter-clone{f' ({marked_n})' if marked_n else ''} primary",
        "l-link to project",
        "d-show/hide on-disk",
        "o-owner",
        "ctrl+v-paste owner",
        "f-favourites",
        "r-refresh from GitHub",
        "←/esc-back",
    )
    lines.append(hint)
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_clone_owner(self):
    """Return the owner line-editor overlay.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    lines = [
        "⬇ clone — set GitHub owner",
        f"   {self._clone_owner_editor.render()}",
        _facade()._join_hint_segments(
            "type-name",
            "ctrl+v-paste",
            "enter-load",
            "esc-cancel",
        ),
    ]
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_clone_progress(self):
    """Return the dedicated multi-repo git progress window body.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    with self._clone_lock:
        index = self._clone_run_index
        total = max(self._clone_run_total, 1)
        repo = self._clone_run_repo_name or "…"
        stage = self._clone_run_stage or "…"
        detail = self._clone_run_detail
        stage_pct = self._clone_run_stage_percent
        overall = self._clone_run_overall_percent
        ok = self._clone_run_ok
        failed = list(self._clone_run_failed)
        pending = self._clone_job_pending
    overall_bar = _facade().format_git_progress_bar(overall, width=28)
    stage_bar = _facade().format_git_progress_bar(stage_pct, width=28)
    lines = [
        f"⬇ cloning — {index + 1}/{total}  {repo}",
        f"   overall  {overall_bar}  {overall}%",
        f"   {stage_bar}  {stage_pct}%",
        f"   {stage}" + (f"  ({detail})" if detail else ""),
    ]
    if ok or failed:
        status = f"   done {ok}"
        if failed:
            status += f" · failed {len(failed)}"
        lines.append(status)
    if pending:
        lines.append(
            _facade()._join_hint_segments("git progress live", "esc-background + back")
        )
    else:
        lines.append(
            _facade()._join_hint_segments("finished", "assign project id next or esc")
        )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_clone_setup(self):
    """Return the post-clone project name + identifier form.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    item = self._clone_setup_item
    repo = item.full_name if item else "?"
    path = item.target_path if item else ""
    remaining = len(self._clone_setup_queue)
    name_marker = "▶ " if self._clone_setup_field == 0 else "  "
    label_marker = "▶ " if self._clone_setup_field == 1 else "  "
    name_val = (
        self._clone_setup_name_editor.render()
        if self._clone_setup_field == 0
        else self._clone_setup_name_editor.buffer
    )
    label_val = (
        self._clone_setup_label_editor.render()
        if self._clone_setup_field == 1
        else self._clone_setup_label_editor.buffer
    )
    r, g, b = self._clone_setup_color
    # Preview like project config: short id left of the color square.
    preview = (
        f"{_facade().project_row_prefix(_facade()._color_hex((r, g, b)), label_val or '…')}"
        f"{name_val or '…'}  ← preview"
    )
    lines = [
        f"🏷 new project from clone — {repo}",
        f"   path: {path}",
        f"{name_marker}name:  {name_val}",
        f"{label_marker}id:    {label_val}   (short tag like ACC / PA / KWAD)",
        f"   color: rgb({r},{g},{b})",
        preview,
    ]
    if remaining:
        lines.append(f"   {remaining} more clone(s) after this")
    lines.append(
        _facade()._join_hint_segments(
            "↑↓/tab-field",
            "type-edit",
            "r-random color",
            "enter-create + link path",
            "esc-skip",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_clone_favourites(self):
    """Return the favourite-owners submenu body.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    lines = [f"⭐ favourite owners — load with enter (current: {self._clone_owner})"]
    if not self._clone_favourites:
        lines.append("   no favourites yet — press a to star the current owner")
    for index, name in enumerate(self._clone_favourites):
        marker = "▶ " if index == self._clone_fav_cursor else "  "
        check = "☑ " if name in self._clone_fav_marked else "  "
        lines.append(f"{marker}{check}{name}")
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-move",
            "space-mark",
            "enter-load marked/current",
            "a-add current owner",
            "del-remove",
            "←/esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

