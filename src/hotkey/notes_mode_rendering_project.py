"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_rendering.py (SRP split): project.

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


def _impl_NotesRenderingMixin__render_images(self):
    """Render image controls and pass absolute attachment paths to GTK thumbnails.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    names = self._image_names()
    paths: list[str] = []
    for name in names:
        try:
            paths.append(str(self.image_manager.path_for(name)))
        except ValueError:
            continue
    origin = "draft" if (self._image_context or {}).get("kind") == "compose" else "card"
    selected = f" {self._image_cursor + 1}/{len(names)}" if names else ""
    rows = [f"🖼 {origin} images{selected}"]
    rows.extend(
        f"{'▶' if index == self._image_cursor else ' '} {_facade().Path(name).name}"
        for index, name in enumerate(names)
    )
    if not names:
        rows.append("no images attached")
    rows.append(
        _facade()._join_hint_segments(
            "a-add from screenshots",
            "Ctrl+Shift+V-paste",
            "del-remove(confirm)",
            "←/esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return _facade().image_manager_payload(paths, "\n".join(rows))


def _impl_NotesRenderingMixin__render_text_for_mode(self, mode: str):
    """Return the main-overlay body for ``mode``.
    Parameters: self - notes controller; mode - overlay mode.
    Returns: formatted overlay text.
    """
    print(f"self=<private> mode={mode}", file=sys.stderr)
    if mode == "help":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_help()
    if mode == "project":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_project_menu()
    if mode == "github_activity":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_github_activity()
    if mode == "unpushed_overview":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_unpushed_overview()
    if mode == "tag":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_tag_menu()
    if mode == "filter":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_filter()
    if mode == "calendar":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_calendar()
    if mode == "recurring":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_recurring()
    if mode == "agent":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_agent_menu()
    if mode == "agent_presets":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_agent_presets(picking=False)
    if mode == "agent_preset_pick":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_agent_presets(picking=True)
    if mode == "model_catalog":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_model_catalog()
    if mode == "group":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_group_menu()
    if mode == "group_config":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_group_config()
    if mode == "dispatch_skills":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_dispatch_skills()
    if mode == "dispatch_prompt":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_dispatch_prompt()
    if mode == "group_members":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_group_members()
    if mode == "tag_config":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_tag_config()
    if mode == "project_config":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_project_config()
    if mode == "project_rename":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_project_rename()
    if mode == "project_repo":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_project_repo()
    if mode == "trello":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_trello_menu()
    if mode == "clone_menu":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_clone_menu()
    if mode == "clone_owner":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_clone_owner()
    if mode == "clone_favourites":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_clone_favourites()
    if mode == "clone_progress":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_clone_progress()
    if mode == "clone_setup":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_clone_setup()
    if mode == "commit_log":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_commit_log()
    if mode == "unpushed_push":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_unpushed_push_menu()
    if mode == "codex_instance":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_codex_instance_picker()
    if mode == "worktree_diff":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_worktree_diff()
    if mode == "worktree":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_note_worktree()
    if mode == "project_export":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_project_export()
    if mode == "project_prompt":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_project_prompt()
    if mode == "goal_refinement":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_goal_refinement()
    if mode == "task_split":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_task_split()
    if mode == "task_split_prompt":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_task_split()
    if mode == "backlog_review":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_backlog_review()
    if mode == "retry_prompt":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_retry_prompt()
    if mode == "images":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_images()
    if mode == "image_confirm":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_images()
    if mode == "compose":
        print("result=<private rendering>", file=sys.stderr)
        return self._render_compose()
    # view / search / text_edit / deadline / notify_before / event /
    # schedule / recurrence_window share the browse body (+ inline hints).
    print("result=<private rendering>", file=sys.stderr)
    return self._render_view()


def _impl_NotesRenderingMixin__render_help(self):
    """Return the current hotkey-help page sized to the primary monitor.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    print("result=<private rendering>", file=sys.stderr)
    return _facade().render_help_page(
        self._help_page,
        self._help_row_budget(),
        self._help_search_query,
        self._help_search_active,
    )


def _impl_NotesRenderingMixin__render_calendar(self):
    """Return the month grid for the shown month with its dated notes.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    print("result=<private rendering>", file=sys.stderr)
    return _facade()._render_calendar_screen(
        self.store, self._calendar_year, self._calendar_month
    )


def _impl_NotesRenderingMixin__render_recurring(self):
    """Return the recurring tab: repeat rules plus the shown week's agenda.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    print("result=<private rendering>", file=sys.stderr)
    return _facade()._render_recurring_screen(self.store, self._recurring_week_offset)


def _impl_NotesRenderingMixin__render_retry_prompt(self):
    """Return the Ctrl+R retry popup: note, agent badge, context editor.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    entry = self._entry_by_id(self._retry_note_id)
    note_line = entry.text.splitlines()[0] if entry is not None else ""
    badge = self._agent_config_badge(entry) if entry is not None else ""
    header = f"retry {note_line}"
    if badge:
        header = f"{header} {badge}"
    print("result=<private rendering>", file=sys.stderr)
    return (
        f"{header}\n"
        f"extra context: {self._retry_editor.render()}\n"
        "enter-send esc-cancel (alt+k/l model, alt+,/. effort before ctrl+r)"
    )


def _impl_NotesRenderingMixin__render_filter(self):
    """Return the unified browse-list filter menu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    lines = ["🔎 filter"]
    for index, (category, label) in enumerate(_facade()._FILTER_CATEGORY_LABELS):
        active = self._filter_set_for_category(category, draft=True)
        marker = "▶ " if index == self._filter_category else "  "
        badge = f" ☑{len(active)}" if active else ""
        lines.append(f"{marker}{label}{badge}")
    lines.append("—")
    category, _label = _facade()._FILTER_CATEGORY_LABELS[self._filter_category]
    active = self._filter_set_for_category(category, draft=True)
    rows = self._filter_rows_for_category(category)
    if category == "projects" and not self._projects:
        lines.append("   no projects yet — press p on a note to add one")
    elif category == "groups" and not self._groups:
        lines.append("   no groups yet — press Ctrl+G to add one")
    elif category == "tags" and not self._tags:
        lines.append("   no tags yet — press Shift+G on a note to add one")
    for slot, (row_id, name, kind) in enumerate(rows):
        marker = "▶ " if slot == self._filter_cursor else "  "
        if kind == "clear":
            check = " ✓" if not active else ""
            lines.append(f"{marker}{name}{check}")
            continue
        check = " ☑" if row_id in active else ""
        if category == "projects" and kind == "item":
            project = self._projects[slot - 2]
            # Digit shows the 1-based quick-slot (none row occupies slot 1).
            digit = _facade().slot_display_number(slot - 2)
            # Match the project submenu row shape so the display layer
            # renders the colored square instead of leaking raw hex digits.
            lines.append(
                f"{_facade().project_row_prefix(_facade()._color_hex(project.color), project.label)}"
                f"{marker}{digit} - {self._project_metrics_name(project)}{check}"
            )
            continue
        if category == "tags" and kind == "item":
            tag = self._tags[slot - 2]
            # Digit shows the 1-based quick-slot (none row occupies slot 1).
            digit = _facade().slot_display_number(slot - 2)
            # Match the tag submenu row shape (name + terminator) so tags
            # render as colored labels rather than stray hex/digit blobs.
            lines.append(
                f"{_facade().TAG_ROW_MARKER}{_facade()._color_hex(tag.color)}"
                f"{marker}{digit} {tag.name}{check}{_facade().TAG_NAME_TERMINATOR}"
            )
            continue
        if category == "groups" and kind == "item":
            digit = _facade().slot_display_number(slot - 2)
            lines.append(f"{marker}{digit} - {name}{check}")
            continue
        lines.append(f"{marker}{name}{check}")
    lines.append(
        _facade()._join_hint_segments(
            "tab-category",
            "↑↓-move",
            "space-toggle",
            "→/enter-apply",
            "1-9,0-show slot",
            "del-clear all",
            "←/esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)


def _impl_NotesRenderingMixin__render_group_config(self):
    """Return the group name editor submenu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    title = "new group" if self._group_config_id is None else "edit group"
    value = self._group_name_editor.render()
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(
        [
            f"📁 {title}",
            f"name: {value}",
            _facade()._join_hint_segments("type-name", "enter-save", "esc-save"),
        ]
    )


def _impl_NotesRenderingMixin__render_group_menu(self):
    """Return the group management submenu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    lines = ["📁 groups"]
    if not self._groups:
        lines.append("   no groups yet — press a to add one")
    for slot, entry in enumerate(self._groups, start=1):
        marker = "▶ " if slot - 1 == self._group_cursor else "  "
        count = len(entry.project_ids)
        lines.append(
            f"{marker}{entry.name} ({count} project{'s' if count != 1 else ''})"
        )
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-move",
            "a-add",
            "e-edit",
            "→/enter-projects",
            "del-delete",
            "←/esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)


def _impl_NotesRenderingMixin__render_dispatch_skills(self):
    """Return the dispatchable-skill picker overlay text.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    lines = ["🛠 dispatch skills — prepended to the agent prompt"]
    for slot, skill in enumerate(self._dispatch_skill_catalog):
        marker = "▶ " if slot == self._dispatch_skill_cursor else "  "
        if skill.name in self._dispatch_skill_picked:
            order = self._dispatch_skill_picked.index(skill.name) + 1
            check = f" ☑{order}"
        else:
            check = ""
        label = skill.title.strip() or skill.name
        title = f" — {label}" if label != skill.name else ""
        lines.append(f"{marker}{skill.name}{check}{title}")
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-move",
            "space/→-toggle",
            "enter-save",
            "esc-discard",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)


def _impl_NotesRenderingMixin__render_codex_instance_picker(self):
    """Return the Codex login picker with live remaining percents.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    from .notes_mode_codex_instance import format_codex_instance_row

    pending = getattr(self, "_codex_instance_picker", None) or {}
    rows = list(pending.get("rows") or [])
    cursor = int(pending.get("cursor") or 0)
    tmux_name = str(pending.get("tmux_name") or "").strip()
    note_override = pending.get("purpose") in ("note_override", "project_default")
    if pending.get("purpose") == "project_default":
        lines = ["Codex account default for selected project"]
    elif note_override:
        lines = ["Codex account override for selected note"]
    else:
        focus = tmux_name or "no focused acc session (caN sets the default)"
        lines = [f"Codex logins — {focus}"]
    if not rows:
        lines.append("  (no Codex instances in status.json)")
    for slot, row in enumerate(rows):
        lines.append(format_codex_instance_row(row, marked=slot == cursor))
    if pending.get("error"):
        lines.append(f"Switch failed: {pending['error']}")
    hints = (
        ("1-9-set CX", "0-clear", "↑↓-move", "enter-set", "esc-cancel")
        if note_override
        else ("↑↓-move", "enter-switch focused pane", "esc-close")
    )
    lines.append(_facade()._join_hint_segments(*hints))
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)


def _impl_NotesRenderingMixin__project_commit_graph_budget(self, menu_lines: int):
    """Return how many activity graphs the submenu has room to draw.

    The notes overlay is top-anchored and does not scroll, so every row
    added below the project list pushes the key grid -- and eventually the
    list's own tail -- off the bottom of the monitor where it is simply
    lost. The graphs are therefore treated as an optional decoration that
    may only spend rows the fully-rendered menu has left over.
    Parameters: self - notes controller; menu_lines - number of menu rows.
    Returns: available graph slots.
    """
    print(f"self=<private> menu_lines={menu_lines}", file=sys.stderr)
    spare = self._max_visible_rows - menu_lines
    budget = max(spare, 0) // _facade().COMMIT_GRID_LINES
    self.log_verbose(
        "notes_mode.py:project_menu_commit_graph_budget",
        rows=self._max_visible_rows,
        menu_lines=menu_lines,
        budget=budget,
    )
    print(budget, file=sys.stderr)
    return budget


def _impl_NotesRenderingMixin__refresh_worktree_behind_scale(self):
    """Rebuild the In Progress behind-master counts and their color scale.

    Runs once per active-list paint, before any row is built, so every badge
    in one frame is normalized against the same maximum.

    Two deliberate choices:

    - The scale is taken over ``in_progress_entries``, i.e. exactly the rows
      the list is currently showing after filtering and benching. Benched
      rows therefore carry a number *and* count toward the red end while the
      bench is revealed (F7), and drop out of both the moment it is hidden
      again — the reddest badge is always the worst thing actually on
      screen, never a number scaled against a hidden row.
    - Counts are read with ``peek`` and only *scheduled* with ``prime``, so
      no Git ever runs on the hotkey thread; a cold list paints without
      badges and the cache's ``on_update`` repaints it as counts arrive.

    Parameters: self - Notes controller holding the loaded browse metadata.
    Returns: None.
    """
    print("self=<private>", file=sys.stderr)
    cache = getattr(self, "_worktree_behind_cache", None)
    entries = getattr(self, "in_progress_entries", [])
    if cache is None or not entries:
        self._behind_by_note_id = {}
        self._behind_scale_max = 0
        print(None, file=sys.stderr)
        return
    # Browse entry and project edits already load this metadata.
    project_paths = {
        project.id: (project.path or "").strip()
        for project in self._projects
    }
    checkouts = {
        entry.id: path
        for entry in entries
        if (path := self._behind_checkout_for_entry(entry, project_paths)) is not None
    }
    paths = tuple(dict.fromkeys(checkouts.values()))
    cache.prime(paths)
    counts_by_path = {path: cache.peek(path) for path in paths}
    counts = {
        note_id: behind
        for note_id, path in checkouts.items()
        if (behind := counts_by_path[path])
    }
    self._behind_by_note_id = counts
    self._behind_scale_max = max(counts.values(), default=0)
    print(None, file=sys.stderr)


def _impl_NotesRenderingMixin__published_title_checkout(self, entry: NoteEntry, project_path: str | None):
    """Return the worktree named by the note's stored ACC title.

    The title carries a directory *name*, not a path. Worktrees live in the
    shared ``.worktrees`` store, which sits beside the project's own
    checkout (and, failing a tagged project, beside the configured projects
    root), so both roots are tried and the first one that exists on disk
    wins. Resolutions are memoized for the process: a name resolves to the
    same directory every paint, and the miss for a truncated or pruned
    worktree is worth remembering too.
    Parameters: self - notes controller; entry - selected entry; project_path - optional project checkout.
    Returns: checkout path or None.
    """
    print("self=<private> entry=<private> project_path=<private>", file=sys.stderr)
    name = _facade().worktree_name_from_title(getattr(entry, "agent_task", None))
    if not name:
        print(None, file=sys.stderr)
        return None
    roots = []
    if project_path:
        roots.append(_facade().os.path.dirname(_facade().os.path.abspath(_facade().os.path.expanduser(project_path))))
    roots.append(self.projects_root)
    cache = self._behind_worktree_path_cache
    key = (name, tuple(roots))
    if key in cache:
        print("result=<private rendering>", file=sys.stderr)
        return cache[key]
    resolved: str | None = None
    for root in roots:
        candidate = _facade().os.path.join(root, _facade()._SHARED_WORKTREES_DIRNAME, name)
        if _facade().os.path.isdir(candidate):
            resolved = candidate
            break
    cache[key] = resolved
    print("result=<private rendering>", file=sys.stderr)
    return resolved


