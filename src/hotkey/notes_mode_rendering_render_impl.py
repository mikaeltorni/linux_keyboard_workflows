"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_rendering_render.py (SRP split): impl.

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


def _impl_NotesRenderingMixin__render_commit_log(self):
    """Return the commit-log submenu body for the selected project.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    log = self._commit_log
    header = f"⎇ commits — {self._project_metrics_for_name(self._commit_log_project_name)}"
    if log is not None:
        upstream = log.upstream or "no upstream"
        header += f" — {log.branch} → {upstream}"
        if log.unpushed_count:
            header += f" — {log.unpushed_count} unpushed"
    lines = [header]
    if self._commit_log_pending:
        lines.append("   reading…")
    elif self._commit_log_message:
        lines.append(f"   {self._commit_log_message}")
    elif log is not None and not log.commits:
        lines.append("   no commits yet")
    now = _facade().time.time()
    rows = log.commits if log else ()
    start = _facade()._commit_log_window_start(self._commit_log_cursor, len(rows))
    for index in range(start, min(start + _facade()._COMMIT_LOG_ROWS, len(rows))):
        commit = rows[index]
        marker = "▶ " if index == self._commit_log_cursor else "  "
        # ● = local-only (also every row when no upstream is configured),
        # ✓ = already contained in the upstream.
        state = "✓" if commit.pushed else "●"
        age = (
            _facade().format_relative_age(max(now - commit.timestamp, 0.0))
            if commit.timestamp
            else "?"
        )
        subject = commit.subject or "(no message)"
        if len(subject) > _facade()._COMMIT_LOG_SUBJECT_WIDTH:
            subject = subject[: _facade()._COMMIT_LOG_SUBJECT_WIDTH - 1] + "…"
        lines.append(f"{marker}{state} {commit.sha} {age:>5}  {subject}")
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-scroll",
            "r-refresh",
            "←/esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_unpushed_push_menu(self):
    """Render a bounded branch picker with the selected commit preview.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    candidates = self._unpushed_push_candidates
    if candidates:
        self._unpushed_push_cursor %= len(candidates)
    page_size = 5
    pages = max(1, (len(candidates) + page_size - 1) // page_size)
    page = self._unpushed_push_cursor // page_size
    start = page * page_size
    visible = candidates[start:start + page_size]
    lines = [
        f"↑ outgoing branches — {len(candidates)} target(s) · "
        f"page {page + 1}/{pages}"
    ]
    if not candidates:
        lines.append("No local branches with outgoing commits.")
        lines.append("Enter ignored · ←/esc-back")
        print("result=<private rendering>", file=sys.stderr)
        return "\n".join(lines)
    for index, candidate in enumerate(visible, start=start):
        marker = "▶ " if index == self._unpushed_push_cursor else "  "
        visibility = _facade().format_visibility_indicator(candidate.visibility)
        if not self._candidate_requires_push_review(candidate):
            reviewed = " · VIBE MODE · review skipped"
        elif candidate.push_key in self._unpushed_push_reviewed_paths:
            reviewed = " ✓ reviewed"
        else:
            reviewed = " · review required"
        branch = candidate.branch_name or "current branch"
        behind = f" · ↓{candidate.behind} behind (blocked)" if candidate.behind else ""
        lines.append(
            f"{marker}{self._project_metrics_for_name(candidate.project_name)}"
            f" · {branch} → {candidate.display_target}"
            f"{visibility} ↑{candidate.count}{behind}{reviewed}"
        )
    selected = candidates[self._unpushed_push_cursor]
    lines.append(
        f"{selected.project_name} · {selected.branch_name or 'current branch'}:"
    )
    if selected.commits:
        commits = selected.commits[:4]
        lines.extend(f"  {item.sha} {item.subject}" for item in commits)
        remaining = len(selected.commits) - len(commits)
        if remaining:
            lines.append(f"  … {remaining} more in review")
    else:
        lines.append("  commit subjects unavailable")
    lines.append(
        "↑↓ project · → review · Enter push selected · ←/esc-back"
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_worktree_diff(self):
    """Return the Alt+W breakdown body: one row per known checkout.

    Rows are grouped under a project header line and carry the checkout's
    directory label, its branch, and the same green/red ``+A/-R`` marker
    the projects menu uses, so the numbers add up visibly to the project
    total shown there. Clean checkouts render a ``clean`` word instead of a
    ``+0/-0`` marker, and placeholder rows explain projects that have
    nothing to show yet.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    rows = self._worktree_diff_rows
    entries = [row.entry for row in rows if row.entry is not None]
    added = sum(entry.stat.added for entry in entries)
    removed = sum(entry.stat.removed for entry in entries)
    dirty = sum(1 for entry in entries if entry.stat.added or entry.stat.removed)
    projects = len({row.project_name for row in rows})
    # Agents are counted across the visible rows, so the header answers
    # "how many of these checkouts are being written right now".
    agent_count = sum(len(row.sessions) for row in rows)
    header = (
        f"⎇ worktree diffs — {dirty} dirty of {len(entries)} checkout"
        f"{'' if len(entries) == 1 else 's'} in {projects} project"
        f"{'' if projects == 1 else 's'}"
        f"{_facade().format_diff_stat_suffix(added, removed)}"
        f"{f'  ⟳ {agent_count} agent' if agent_count else ''}"
        f"{'s' if agent_count > 1 else ''}"
    )
    # A screen-wide rule under the header pins the popup at the real
    # monitor width, so the breakdown never shrink-wraps to its longest
    # checkout row; only the overlay helper knows that width, so it ships
    # as a payload line it expands (see :func:`full_width_rule`).
    lines = [header, _facade().full_width_rule()]
    if not rows:
        lines.append("   no project is tagged with a repository")
    if self._worktree_diff_partial:
        # A capped or still-sweeping scan makes the totals a lower bound;
        # say so instead of showing a number that quietly under-reports.
        lines.append(
            "   partial scan: " + ", ".join(self._worktree_diff_partial)
        )
    # The project list and the hint row are drawn below the checkouts, so
    # render them first: their height is what the row budget must give up.
    project_lines = self._worktree_diff_project_lines()
    budget = self._worktree_diff_row_budget(len(lines), len(project_lines))
    start = _facade()._menu_window_start(self._worktree_diff_cursor, len(rows), budget)
    shown = self._fit_worktree_diff_rows(rows, start, budget)
    last_project: str | None = None
    for offset, row in enumerate(shown):
        if row.project_name != last_project:
            lines.append(f"  {self._project_metrics_for_name(row.project_name)}")
            last_project = row.project_name
        marker = "▶ " if start + offset == self._worktree_diff_cursor else "  "
        entry = row.entry
        if entry is None:
            lines.append(f"{marker}  ⋯ {row.status}")
            continue
        # ● = the project's own tagged checkout, · = a linked worktree.
        kind = "●" if entry.is_main else "·"
        branch = entry.branch or "detached"
        suffix = _facade().format_diff_stat_suffix(entry.stat.added, entry.stat.removed)
        # A clean checkout renders no +A/-R marker; say "clean" so the row
        # reads as scanned-and-empty rather than as missing data.
        # ⟳ names the agent harnesses live in this checkout right now, so a
        # dirty worktree says who is writing it, not just how much.
        agents = _facade()._worktree_session_tag(row.sessions)
        lines.append(
            f"{marker}  {kind} {entry.label} [{branch}]"
            f"{suffix or '  clean'}{agents}"
        )
        if start + offset == self._worktree_diff_cursor and row.sessions:
            # Only the selected row spends a second line on the AI task
            # description, so the fixed-height overlay never overflows.
            for session in row.sessions[:_facade()._WORKTREE_DIFF_SESSION_LINES]:
                lines.append(f"      ↳ {_facade()._worktree_session_line(session)}")
    lines.extend(project_lines)
    hint_segments = [
        "↑↓-scroll",
        "a-new agent here",
        "1-9,0-filter project",
        "rctrl+digit-11-20",
        "r-reset filter",
        "ctrl+r-refresh",
        "←/esc-back",
    ]
    if _facade()._slot_page_count(len(self._worktree_diff_projects)) > 1:
        hint_segments.insert(2, "ctrl+←/→-page")
    lines.append(_facade()._join_hint_segments(*hint_segments))
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_note_worktree(self):
    """Return the worktree picker for the selected note.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    entry = self._entry_at_unified_index(self.cursor)
    preview = _facade()._one_line_preview(entry.text, 40) if entry is not None else ""
    lines = [f"⎇ WIP worktree — {preview}"]
    if self._worktree_message:
        lines.append(f"   {self._worktree_message}")
    current = entry.agent_worktree if entry is not None else None
    now = _facade().datetime.now(_facade().timezone.utc).timestamp()
    for index, (path, branch, stamp) in enumerate(self._worktree_choices):
        marker = "▶ " if index == self._worktree_cursor else "  "
        label = branch or "(detached)"
        assigned = " ✓" if current == path else ""
        age = self._worktree_age_label(stamp, now)
        lines.append(
            f"{marker}{_facade().os.path.basename(path)} [{label}, {age}]{assigned}"
        )
    lines.append(
        _facade()._join_hint_segments(
            "↑↓-move",
            "→/enter-assign",
            "del-clear",
            "←/esc-back",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_transfer(self):
    """Render the transfer overlay and its configured compact shortcut.

    Parameters: self - controller with the active transfer state.
    Returns: the transfer overlay text.
    """
    print("self=<private>", file=sys.stderr)
    entry = self._entry_by_id(self._transfer_note_id or "")
    preview = _facade()._one_line_preview(entry.text, 40) if entry is not None else ""
    section = self._transfer_section or ""
    title = (
        f"⇄ Transfer continue — {preview}"
        if section == "in_progress"
        else f"⇄ Assign worktree — {preview}"
    )
    lines = [title]
    if self._worktree_message:
        lines.append(f"   {self._worktree_message}")
    current = entry.agent_worktree if entry is not None else None
    now = _facade().datetime.now(_facade().timezone.utc).timestamp()
    for index, (path, branch, stamp) in enumerate(self._worktree_choices):
        marker = "▶ " if index == self._worktree_cursor else "  "
        label = branch or "(detached)"
        assigned = " ✓" if current == path else ""
        age = self._worktree_age_label(stamp, now)
        lines.append(
            f"{marker}{_facade().os.path.basename(path)} [{label}, {age}]{assigned}"
        )
    lines.append(f"prompt: {self._transfer_editor.render()}")
    if section == "in_progress":
        mode_label = "COMPACT" if self._transfer_compact else "FULL"
        lines.append(f"transcript: {mode_label}  ({_facade().TRANSFER_COMPACT_KEY_LABEL} toggles)")
        free_tokens = _facade().estimate_transfer_tokens(self._transfer_editor.buffer)
        body_tokens = self._transfer_token_estimate or free_tokens
        # Context-fill bars for the note's model and a few common windows.
        model_id = entry.agent_model if entry is not None else None
        harness = entry.agent_harness if entry is not None else None
        effort = entry.agent_effort if entry is not None else None
        cfg = " · ".join(
            part
            for part in (
                harness or "no harness",
                model_id or "default model",
                effort or "default effort",
            )
        )
        lines.append(f"agent: {cfg}  (Alt+K/L model · Alt+,/. effort)")
        models = []
        if model_id:
            models.append(model_id)
        for fallback in ("gpt-5.5", "opus-5", "grok-4.7"):
            if fallback not in models:
                models.append(fallback)
        lines.append(f"est. tokens: {body_tokens}")
        for mid in models[:4]:
            window = _facade().model_context_window(mid)
            bar = _facade().context_fill_bar(body_tokens, window)
            lines.append(f"  {mid}: {bar}")
    if self._transfer_message:
        lines.append(f"   {self._transfer_message}")
    if section == "in_progress":
        lines.append(
            _facade()._join_hint_segments(
                "↑↓-worktree",
                "type-prompt",
                f"{_facade().TRANSFER_COMPACT_KEY_LABEL}-compact",
                "Alt+K/L-model",
                "enter-launch",
                "esc-back",
            )
        )
    else:
        lines.append(
            _facade()._join_hint_segments(
                "↑↓-worktree",
                "enter-assign",
                "esc-back",
            )
        )
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_model_catalog(self):
    """Render Ctrl+Shift+M's provider and model enablement menu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    if self._model_catalog_stage == "harness":
        lines = ["🧩 model catalog — choose harness"]
        rows = self._model_catalog_harness_rows()
        for index, (label, cli) in enumerate(rows):
            enabled = len(self._enabled_catalog_options(cli))
            total = len(self._catalog_options_for(cli))
            marker = "▶ " if index == self._model_catalog_harness_cursor else "  "
            lines.append(f"{marker}{_facade().slot_display_number(index)} {label} [{enabled}/{total}]")
        lines.append("↑↓-move  →/enter-models  esc-back")
        print("result=<private rendering>", file=sys.stderr)
        return "\n".join(lines)

    cli = self._model_catalog_harness or ""
    label = next((name for name, value in _facade()._AGENT_CLIS if value == cli), cli)
    rows = self._model_catalog_model_rows()
    lines = [f"🧩 {label} — enable models"]
    if not rows:
        lines.append("   no models discovered")
    for index, option in enumerate(rows):
        checked = "☑" if self.model_catalog_preferences.is_enabled(cli, option.model_id) else "☐"
        marker = "▶ " if index == self._model_catalog_model_cursor else "  "
        effort_names = ",".join(name for name, _flag in option.efforts) or "no reasoning control"
        lines.append(
            f"{marker}{_facade().slot_display_number(index)} {checked} {option.label}"
            f"  [{effort_names}]"
        )
    lines.append("↑↓-move  space-toggle  a-all  n-none  r-refresh  ←/esc-harness")
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

def _impl_NotesRenderingMixin__render_agent_presets(self, *, picking: bool=False):
    """Render the branded preset picker or its management menu.

    Parameters: self - notes controller; picking - whether selecting a preset.
    Returns: marker-encoded menu text.
    """
    print(f"self=<private> picking={picking}", file=sys.stderr)
    title = "🤖 apply agent preset" if picking else "🤖 agent presets"
    lines = [title]
    if not self._agent_presets:
        lines.append("   no presets yet")
    for index, preset in enumerate(self._agent_presets):
        marker = "▶ " if index == self._agent_preset_cursor else "  "
        model, effort = self._resolved_agent_metadata(
            preset.harness, preset.model, preset.effort
        )
        details = " · ".join(
            part for part in (preset.harness, model, effort) if part
        )
        glyph, color = _facade().AGENT_BRANDS.get(preset.harness, _facade().DEFAULT_AGENT_BRAND)
        brand = f"{_facade().AGENT_BADGE_MARKER}{color}"
        lines.append(
            f"{marker}{brand}{glyph}{_facade().TAG_NAME_TERMINATOR} "
            f"{brand}{_facade().slot_display_number(index)} {details}{_facade().TAG_NAME_TERMINATOR}"
        )
    hint = (
        "↑↓-move · →/enter-apply · 1-9,0-pick · esc-back"
        if picking
        else "↑↓-move · alt+↑↓-reorder · a-add · e-edit · del-remove · esc-back"
    )
    lines.append(hint)
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result

def _impl_NotesRenderingMixin__render_agent_menu(self):
    """Return the current stage of the send-to-agent menu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    print("self=<private>", file=sys.stderr)
    handoff = self._handoff_session_id is not None
    # The same selector drives the send flow and the per-note configuration
    # editor; the title prefix tells them apart so the user knows whether
    # confirming will launch the agent or just save the picks to the note.
    prefix = (
        "new worktree instance" if self._agent_worktree_launch
        else "configure note" if self._agent_config_store is not None
        else "edit agent preset" if self._agent_preset_mode
        else "handoff chat" if handoff
        else "send note"
    )
    titles = {
        "project": f"\U0001F916 {prefix} \u2014 pick project",
        "cli": f"\U0001F916 {prefix} \u2014 pick CLI",
        "model": f"\U0001F916 {prefix} \u2014 {self._agent_cli} model",
        "effort": f"\U0001F916 {prefix} \u2014 {self._agent_cli} reasoning effort",
    }
    note = (
        # A worktree launch has no note text, so name the checkout instead
        # of dumping the generated prompt into the title line.
        self._agent_worktree_launch if self._agent_worktree_launch
        else "reusable configuration" if self._agent_preset_mode
        else self._agent_note if self._agent_config_store is None
        else (self._agent_config_note or "")
    )
    lines = [f"{titles[self._agent_stage]} \u2014 {note}"]
    if handoff:
        lines.append(f"extra instructions: {self._handoff_editor.render()}")
    for index, (label, value) in enumerate(self._agent_options()):
        marker = "▶ " if index == self._agent_cursor else "  "
        digit = _facade().slot_display_number(index)  # row 10 is picked with the 0 key
        if self._agent_stage == "project":
            # Mirror the project menu rows: colored square, slot digit,
            # and a repo hint so pathless projects are recognizable.
            entry = next(
                (p for p in self._agent_projects if p.id == value), None
            )
            color = (
                f"{_facade().project_row_prefix(_facade()._color_hex(entry.color), entry.label)}"
                if entry is not None
                else ""
            )
            repo = "" if entry is not None and entry.path else " (no repo)"
            lines.append(f"{color}{marker}{digit} {label}{repo}")
        else:
            lines.append(f"{marker}{digit} {label}")
    hint_segments = (
        ["↑↓-move", "type-extra", "←→-edit", "enter-select", "esc-back"]
        if handoff
        else ["↑↓-move", "→/enter-select", "1-9,0-pick", "←/esc-back"]
    )
    if self._agent_stage == "project":
        hint_segments[1:1] = ["r-tag repo", "saved-to-note"]
    lines.append(_facade()._join_hint_segments(*hint_segments))
    print("result=<private rendering>", file=sys.stderr)
    return "\n".join(lines)

