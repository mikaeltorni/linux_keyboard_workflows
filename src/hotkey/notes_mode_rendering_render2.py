"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_rendering.py (SRP split): render2.

The facade notes_mode_rendering.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import sys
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


def _impl_NotesRenderingMixin__render_project_export(self):
    """Return the project features-export progress/result UI.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    progress = self._project_export_progress
    bar = _facade().format_progress_bar(progress.percent, width=24)
    lines = [
        f"📋 project features export — {self._project_metrics_for_name(self._project_export_project_name)}",
        f"{bar} {progress.percent}%",
        progress.message,
    ]
    result = self._project_export_result
    if result is None:
        lines.append(
            "Collecting notes and compressing with Qwen Flash in the background."
        )
        lines.append("←/esc-back (compression continues)")
        result = "\n".join(lines)
        print("result=<private rendering>", file=sys.stderr)
        return result
    if (
        result.status == _facade().STATUS_OK
        and self._project_export_clipboard_success is True
    ):
        chars = len(result.document or "")
        tokens = _facade().estimate_export_tokens(chars)
        lines.append(
            f"Copied {result.note_count} note"
            f"{'' if result.note_count == 1 else 's'} as a features list "
            f"({chars} characters · ~{tokens} tokens)"
        )
    else:
        lines.append(
            f"⚠ {self._project_export_error_message(result, self._project_export_clipboard_success)}"
        )
    lines.append("enter/←/esc-back")
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_prompt(self):
    """Return the selected-project generation progress/result UI.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    progress = self._project_prompt_progress
    bar = _facade().format_progress_bar(progress.percent, width=24)
    lines = [
        f"🧭 project system prompt — {self._project_metrics_for_name(self._project_prompt_project_name)}",
        f"{bar} {progress.percent}%",
        progress.message,
    ]
    result = self._project_prompt_result
    if result is None:
        lines.append("Reading notes, model output, file writes, and Git run in background.")
        lines.append("←/esc-back (generation continues)")
        result = "\n".join(lines)
        print("result=<private rendering>", file=sys.stderr)
        return result
    if result.status in ("created", "updated", "tracked", "unchanged"):
        lines.append(f"Saved {result.characters} characters")
        if result.master_commit:
            lines.append(f"Local master {result.master_commit[:12]}")
        if result.path is not None:
            lines.append(f"NOTES/{_facade().PROJECT_PROMPTS_DIR}/{result.path.name}")
    else:
        lines.append(f"⚠ {self._project_prompt_error_message(result)}")
    lines.append("enter/←/esc-back")
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_goal_refinement(self):
    """Render progress, all questions, and text-only Goal review.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    progress = self._goal_refinement_progress
    lines = [
        f"🧭 improve notes toward a Goal — {len(self._goal_refinement_targets)} selected",
        f"{_facade().format_progress_bar(progress.percent, width=24)} {progress.percent}%",
        progress.message,
    ]
    if self._goal_refinement_running:
        if self._goal_refinement_applying:
            lines.append("Applying accepted improvement in background.")
            lines.append("Please wait")
        else:
            lines.append("Project summary and Qwen generation run in background.")
            lines.append("esc-cancel")
        result = "\n".join(lines)
        print("result=<private rendering>", file=sys.stderr)
        return result
    result = self._goal_refinement_result
    if result is None:
        result = "\n".join(lines)
        print("result=<private rendering>", file=sys.stderr)
        return result
    if result.status == "questions":
        lines.append("Answer every question together; append any further instructions:")
        lines.extend(
            f"{index}. {question}"
            for index, question in enumerate(result.questions, start=1)
        )
        lines.append(f"Answer: {self._goal_answer_editor.render()}")
        lines.append("enter-refine · esc-cancel")
        result = "\n".join(lines)
        print("result=<private rendering>", file=sys.stderr)
        return result
    if result.status == "ready":
        lines.append("Proposed concise directions:")
        lines.extend(
            f"{index}. {item.text}"
            for index, item in enumerate(result.refined_notes, start=1)
        )
        lines.append("Qwen Flash generated only the improved Goal text.")
        lines.append("Agent model is chosen later when sending the note with Enter.")
        lines.append("enter-apply · esc-cancel")
        result = "\n".join(lines)
        print("result=<private rendering>", file=sys.stderr)
        return result
    lines.append(f"⚠ {result.detail or result.status}")
    lines.append("enter/esc-back")
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_task_split(self):
    """Render the F12 generation state and proposed child-task texts.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    lines = ["✂ split task with AI"]
    if self._task_split_running:
        if self._task_split_applying:
            lines.extend(("Applying accepted tasks…", "Please wait"))
        else:
            lines.extend(("Generating tasks in background…", "esc-cancel"))
    elif (result := self._task_split_result) is None:
        lines.append("No proposal available.")
    elif result.status == "ready":
        if self._task_split_target is not None:
            lines.extend(("Original task:", self._task_split_target.text, ""))
        lines.append(f"{len(result.tasks)} proposed tasks:")
        lines.extend(f"{index}. {task}" for index, task in enumerate(result.tasks, 1))
        lines.append("enter-replace parent · r-reprompt · esc-cancel")
    else:
        lines.extend((f"⚠ {result.detail or result.status}", "esc-back"))
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_backlog_review(self):
    """Show one todo and its project before any generation is requested.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    count = len(self._backlog_review_entries)
    index = self._backlog_review_index
    if count == 0:
        result = "\n".join(("📋 Backlog review", "No todo tasks to review.", "esc-close"))
        print("result=<private rendering>", file=sys.stderr)
        return result
    if index >= count:
        result = "\n".join(
            ("📋 Backlog review", f"Reviewed {count}/{count} todo tasks.", "←-previous · esc-close")
        )
        print("result=<private rendering>", file=sys.stderr)
        return result
    target = self._backlog_review_entries[index]
    if target.id in self._backlog_review_unavailable_ids:
        result = "\n".join(
            (
                f"📋 Backlog review {index + 1}/{count}",
                "This original Todo was split or moved out of Todo.",
                "→/Enter-next · ←-previous · esc-close",
            )
        )
        print("result=<private rendering>", file=sys.stderr)
        return result
    project = next(
        (item for item in self._projects if item.id == target.project), None
    )
    lines = [
        f"📋 Backlog review {index + 1}/{count}",
        f"Project: {project.name if project else 'No project'}",
        "",
        target.text,
        "",
        "F8-improve with project context · F12-split with project context",
        "→/Enter-next · ←-previous · esc-close",
    ]
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_task_split_prompt(self):
    """Render the centered free-text instructions used to revise a split.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    result = "\n".join(
        (
            "Revise task split",
            "Ask for more tasks, extra features, different boundaries, etc.",
            f"> {self._task_split_prompt_editor.render()}",
            "enter-regenerate · esc-keep current proposal",
        )
    )
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_menu(self):
    """Return the project selector submenu shown beside the note text.

    Git age, diff, visibility, and commit-day decorations are read with
    peek. prime and prefetch only schedule workers, so this paint does not
    run Git on the caller. Workspace labels come from one placement map.
    Parameters: self - notes controller
    Returns: the projects menu text.
    """
    print("self=<private>", file=sys.stderr)
    if self._project_return == "compose":
        target_text = self._editor.buffer or "(empty note)"
        current = self._compose_project
    else:
        index = min(self.cursor, max(len(self.notes) - 1, 0))
        target_text = self.notes[index] if self.notes else "(no note)"
        current = self._selected_entry_project()
    lines = [f"🏷 project — {target_text}"]
    if not self._projects:
        lines.append("   no projects yet — press a to add one")
    # The hovered project's activity graph, collected as ``(row index,
    # payload)`` while the rows are built and inserted only at the very
    # end, once the menu's full height is known (see
    # :meth:`_join_project_menu`). At most one entry ever lands here.
    graph_slots: list[tuple[int, str]] = []
    menu_paths = [project.path for project in self._projects]
    self._project_commit_age_cache.prime(menu_paths)
    self._project_diff_stat_cache.prime(menu_paths)
    self._project_visibility_cache.prime(menu_paths)
    # Hidden rows stay on the menu but do not draw a graph, so they must
    # not schedule a commit-day walk.
    self._project_commit_days_cache.prime(
        [project.path for project in self._projects if not project.hidden]
    )
    placements = self.store.read_workspace_placements()
    # Every project is listed on one page — the overlay has the room, and
    # paging used to hide rows behind Ctrl+←/→. Only the first ten rows get
    # a number-row quick-assign slot (slot 10 = the 0 key); later rows are
    # reached with the cursor.
    for absolute, entry in enumerate(self._projects):
        marker = "▶ " if absolute == self._project_cursor else "  "
        tagged = " ✓" if entry.id == current else ""
        # Slot 10 reads "10" even though its key is 0; unreachable rows
        # keep the column width without advertising a chord.
        slot_label = _facade().slot_display_number(absolute)
        slot = f"{slot_label} - " if slot_label else "    "
        hidden = _facade().HIDDEN_PROJECT_ROW_MARKER if entry.hidden else ""
        # A vibe-mode project is unmistakable: the name is prefixed with the
        # "VIBE MODE" tag inside the submenu so the user cannot miss it.
        vibe_tag = f"{_facade().VIBE_MODE_TAG} " if entry.vibe else ""
        # Project-wide cannot-one-agent default (Ctrl+X): same robot+stop
        # glyphs as the per-note mark so IRL-style projects read at a glance.
        cannot_one_tag = (
            f"{_facade().build_cannot_one_agent_badge()} "
            if entry.cannot_one_agent
            else ""
        )
        cx_tag = f" CX{entry.agent_codex_instance}" if entry.agent_codex_instance else ""
        placement_labels = self._workspace_placement_labels(
            entry.workspace, placements
        )
        placement = f" [{placement_labels}]" if placement_labels else ""
        # Colored private/public indicator when the project has a tagged
        # git repo and classification is available (best-effort cache;
        # never invents "private" for untagged or unknown-cold rows).
        visibility_tag = ""
        # Time since the last commit on the tagged checkout, muted so it
        # reads as context rather than as an alert. Only repo-tagged rows
        # can produce one; the cache keeps Git off the evdev thread.
        commit_age_tag = ""
        # Green ``+A``/red ``-R`` size of the project's uncommitted diff —
        # summed across the checkout and its task worktrees — so a row
        # shows at a glance how much work is sitting unsaved, preceded by a
        # green ``[N]`` when more than one checkout is being written in.
        # Clean checkouts render nothing (see format_diff_stat_suffix).
        diff_stat_tag = ""
        worktree_count_tag = ""
        if entry.path:
            visibility = self._project_visibility_cache.peek(entry.path)
            visibility_tag = _facade().format_visibility_indicator(visibility)
            commit_age_tag = _facade().format_commit_age_suffix(
                self._project_commit_age_cache.peek(entry.path)
            )
            diff_summary = self._project_diff_stat_cache.peek(entry.path)
            diff_stat = None if diff_summary is None else diff_summary.stat
            diff_stat_tag = _facade().format_diff_stat_suffix(
                diff_stat.added if diff_stat else None,
                diff_stat.removed if diff_stat else None,
            )
            worktree_count_tag = _facade().format_dirty_worktree_tag(
                None if diff_summary is None else diff_summary.dirty_count
            )
        # Each row carries its own compact gauge, trailing the row so the
        # name (which the user scans first) keeps its fixed start column.
        gauge = f" {self._project_menu_gauge(entry.id)}"
        # No space after the hex: the display layer already renders the
        # square as "■ " (square + one space), so the row content follows
        # immediately, matching the note-list rows.
        lines.append(
            f"{_facade().project_row_prefix(_facade()._color_hex(entry.color), entry.label)}"
            f"{hidden}{marker}{slot}{vibe_tag}{cannot_one_tag}{self._project_metrics_name(entry)}{cx_tag}"
            f"{visibility_tag}{commit_age_tag}{worktree_count_tag}{diff_stat_tag}"
            f"{placement}{tagged}{gauge}"
        )
        # The hovered project's own commit-activity graph, drawn directly
        # beneath its row and indented to the row's text column, so the
        # grid reads as belonging to that entry rather than floating at the
        # screen edge. Only the cursor row gets one: a grid under every
        # project turned the list into a wall of squares that buried the
        # rows themselves, and the graph is a detail view of the project
        # being looked at, not a column of the list. The colored square
        # (plus optional label) is consumed by the markup pass and
        # re-rendered at a fixed width, so its contribution is measured
        # with project_prefix_display_width, not len(); the caret and slot
        # columns behind it are plain ASCII and count as written.
        if absolute == self._project_cursor:
            graph_payload = self._project_commit_graph_payload(
                entry,
                indent=(
                    _facade().project_prefix_display_width(entry.label)
                    + len(marker)
                    + len(slot)
                ),
            )
            if graph_payload:
                graph_slots.append((len(lines), graph_payload))
    # The selected project's completion bar sits between the list and the
    # hint when it has real progress. Skip the hollow 0/0 placeholder —
    # every row already carries a compact gauge, and an empty bar only
    # opened a blank-looking gap above the key grid.
    selected_id = current if current is not None else (
        self._projects[self._project_cursor].id
        if self._projects else None
    )
    selected_completion = self._project_completion_line(selected_id)
    if selected_completion:
        lines.append(selected_completion)
    pending_merge = self._pending_project_merge
    if (
        pending_merge is not None
        and pending_merge.get("stage") == "confirm"
        and self.confirm_overlay is None
    ):
        lines.append(self._project_merge_confirmation_line())
        result = self._join_project_menu(lines, graph_slots)
        print("result=<private rendering>", file=sys.stderr)
        return result
    if pending_merge is not None and pending_merge.get("stage") == "pick_dest":
        source_name = pending_merge.get("source_name", "?")
        pick_segments = [
            f"merge «{self._project_metrics_for_name(source_name)}» — ↑↓ pick destination",
            "→/enter-confirm",
            "esc-cancel",
        ]
        lines.append(_facade()._join_hint_segments(*pick_segments))
        result = self._join_project_menu(lines, graph_slots)
        print("result=<private rendering>", file=sys.stderr)
        return result
    # The key catalog renders as aligned columns under the list instead of
    # one long hint line (see notes_help.render_key_grid), so the submenu
    # stays readable without hiding the keys behind F1.
    if self._pending_project_delete is not None and self.confirm_overlay is None:
        lines.append(self._project_delete_confirmation_line())
    else:
        lines.extend(_facade().render_key_grid(_facade().PROJECT_MENU_HELP_ENTRIES))
    result = self._join_project_menu(lines, graph_slots)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_github_activity(self):
    """Render recent star and fork additions with their event timestamps.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    entries = self._github_activity_entries
    lines = ["◷ GitHub activity · newest first"]
    if self._github_activity_refreshing:
        lines.append("   checking GitHub…")
    if not entries and not self._github_activity_refreshing:
        lines.append("   no star or fork activity recorded yet")
    def event_timestamp(entry) -> float:
        """Return a sortable timestamp while tolerating legacy values.
        Parameters: entry
        Returns: event time in seconds or negative infinity.
        """
        print(f"entry=<private>", file=sys.stderr)
        try:
            parsed = _facade().datetime.fromisoformat(entry.occurred_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_facade().timezone.utc)
            result = parsed.timestamp()
            print("result=<private rendering>", file=sys.stderr)
            return result
        except ValueError:
            result = float("-inf")
            print("result=<private rendering>", file=sys.stderr)
            return result

    for entry in sorted(entries, key=event_timestamp, reverse=True)[:30]:
        try:
            occurred = _facade().datetime.fromisoformat(
                entry.occurred_at.replace("Z", "+00:00")
            ).astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            occurred = entry.occurred_at
        glyph = {
            "starred": "★",
            "forked": "⑂",
            "unstarred": "-★",
        }.get(entry.kind, "·")
        label = {
            "unstarred": "REDSTAR",
        }.get(entry.kind, entry.kind)
        lines.append(
            f"{occurred}  {glyph} @{entry.username} {label} "
            f"{entry.repository}"
        )
    lines.append("← / Enter / Esc  back to projects")
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_config(self):
    """Return the project config submenu with name, RGB fields, and preview.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    title = "new project" if self._project_config_id is None else "edit project"
    fields = []
    for index, field_name in enumerate(_facade()._PROJECT_CONFIG_FIELDS_WITH_LABEL):
        selected = index == self._project_field
        marker = "▶ " if selected else "  "
        if index in (0, 1):
            editor = (
                self._project_name_editor
                if index == 0
                else self._project_label_editor
            )
            value = editor.render() if selected else editor.buffer
            fields.append(f"{marker}{field_name}: {value}")
        else:
            channel = self._project_color[index - 2]
            rendered = f"[{channel}]" if selected else f"{channel}"
            fields.append(f"{marker}{field_name}: {rendered}")
    color = (
        self._project_color[0],
        self._project_color[1],
        self._project_color[2],
    )
    preview = (
        f"{_facade().project_row_prefix(_facade()._color_hex(color), self._project_label_editor.buffer)}"
        "← preview"
    )
    # Live completion of the project being edited (persisted id only when
    # it already has tagged notes). New / empty projects omit the line so
    # a hollow bar does not pad the form.
    completion_line = self._project_completion_line(self._project_config_id)
    hint = _facade()._join_hint_segments(
        "↑↓-field",
        "type-name",
        "←→-adjust color",
        "digits-set 0-255",
        "r-randomize color",
        "enter-save",
        "esc-save",
    )
    body = [f"🏷 {title}", *fields, preview]
    if completion_line:
        body.append(completion_line)
    body.append(hint)
    result = "\n".join(body)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_project_rename(self):
    """Return the focused repository-name editor for the selected project.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    project = next(
        (p for p in self._projects if p.id == self._project_rename_id),
        None,
    )
    if project is None:
        result = "🏷 rename project\nproject no longer exists\nesc-back"
        print("result=<private rendering>", file=sys.stderr)
        return result
    repo = project.path or "(no repository linked)"
    lines = [
        "🏷 rename repository",
        f"current repo: {_facade().Path(repo).name if project.path else '(none)'}",
        f"notes tag: {project.name} (unchanged)",
        f"repo: {repo}",
        f"new name: {self._project_rename_editor.render()}",
    ]
    if self._project_rename_status:
        lines.append(self._project_rename_status)
    lines.append(
        "rename-running…"
        if self._project_rename_running
        else _facade()._join_hint_segments("type-new-name", "enter-rename", "esc-cancel")
    )
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_brain_dump(self):
    """Return the dedicated brain-dump view: a live numbered list of notes.

    A brain dump is many notes at once, so the single-note compose chrome
    (priority, project, deadline, agent badges) does not apply — each typed
    line becomes its own note and the project is assigned afterwards by the
    LLM. This view therefore shows just what is about to be created: one
    numbered row per non-empty line, a running count, and the two keys that
    matter. The caret is preserved inside its row so typing stays trackable.
    Parameters: self - notes controller
    Returns: The overlay body for the brain dump editor.
    """
    print("self=<private>", file=sys.stderr)
    rows: list[str] = []
    count = 0
    for line in self._editor.render().split("\n"):
        if line.replace(_facade().CARET, "").strip():
            count += 1
            rows.append(f"{count}. {line}")
        elif _facade().CARET in line:
            # A blank line the user is sitting on: show a row so the caret
            # has a home, numbered as the note it is about to become. It is
            # deliberately not counted — blank lines are never saved.
            rows.append(f"{count + 1}. {line}")
    header = (
        f"🧠 Brain dump — {count} note{'' if count == 1 else 's'} · "
        "one line each, projects auto-assigned"
    )
    hint = _facade()._join_hint_segments(
        "↑/↓ move lines",
        "Shift+Enter next note",
        "Enter/Esc save all",
    )
    result = "\n".join([header, *rows, hint])
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_compose(self):
    """Return color-marked priority, inline time, note text, and hotkey legend.
    Parameters: self - notes controller
    Returns: rendered draft.
    """
    print("self=<private>", file=sys.stderr)
    if self._brain_dump:
        # The brain dump owns its own interface; every compose call site
        # (typing, navigation, save) routes through here, so dispatching
        # once keeps the two views in lockstep without forking callers.
        result = self._render_brain_dump()
        print("result=<private rendering>", file=sys.stderr)
        return result
    project_marker = self._project_marker(self._compose_project)
    priority_marker = _facade().PRIORITY_ROW_MARKERS.get(self._compose_priority, "")
    time_prefix = ""
    if self._notify_before_value is not None:
        active_nb = (
            self._notify_before_field
            if self._compose_time_focus == "notify_before"
            else None
        )
        rendered = self._bracketed_duration_fields(
            self._notify_before_value, active_nb
        )
        bell = "🔔" if self._compose_notify else "🔕"
        time_prefix = f"{bell} {rendered[0]}:{rendered[1]}:{rendered[2]} "
    if self._event_value is not None:
        event_value = self._event_value.astimezone()
        event_weekday = _facade()._WEEKDAY_ABBREVIATIONS[event_value.weekday()]
        active_field = (
            self._event_field
            if self._compose_time_focus == "event"
            else None
        )
        rendered = self._bracketed_time_fields(event_value, active_field)
        time_prefix += (
            f"📅 {event_weekday} {rendered[0]}:{rendered[1]} "
            f"{rendered[2]}.{rendered[3]}.{rendered[4]} "
        )
    if self._deadline_value is not None:
        value = self._deadline_value.astimezone()
        active_dl = (
            self._deadline_field
            if self._compose_time_focus == "deadline"
            else None
        )
        rendered = self._bracketed_time_fields(value, active_dl)
        bell = "🔔" if self._compose_notify else "🔕"
        weekday = _facade()._WEEKDAY_ABBREVIATIONS[value.weekday()]
        time_prefix += (
            f"{bell} {weekday} {rendered[0]}:{rendered[1]} "
            f"{rendered[2]}.{rendered[3]}.{rendered[4]} "
        )
    if self._schedule_value is not None:
        active_schedule = self._schedule_field if self._compose_time_focus == "schedule" else None
        rendered = self._bracketed_duration_fields(self._schedule_value, active_schedule)
        time_prefix = f"Sch: {rendered[0]}:{rendered[1]}:{rendered[2]} " + time_prefix
    pin_badge = f"{_facade().build_pin_badge()} " if self._compose_pinned else ""
    daily_badge = "[DAILY] " if self._compose_daily else ""
    night_badge = "\U0001F319 " if self._compose_night_mode else ""
    compose_cannot_one = self._compose_cannot_one_agent or (
        self._project_cannot_one_agent(self._compose_project)
    )
    cannot_one_badge = (
        f"{_facade().build_cannot_one_agent_badge()} "
        if compose_cannot_one
        else ""
    )
    # The agent badge mirrors the browse-list row badge
    # (:meth:`_agent_config_badge`): a brand logo glyph, the full model
    # name ALL-CAPS, and the reasoning effort on the green->red heat ramp.
    # It intentionally omits the harness label (which otherwise reads like a
    # bare env-variable name) and the robot glyph, so the edit-note view
    # and the notes-browse view show exactly the same model display.
    agent_badge = ""
    if self._compose_agent_harness:
        # Resolve fixed defaults the same way the browse row badge does
        # (:meth:`_agent_config_badge`), so a legacy harness-only note
        # (e.g. oa with model/effort unset) shows the identical badge
        # in the edit view and the browse list.
        model, effort = self._resolved_agent_metadata(
            self._compose_agent_harness,
            self._compose_agent_model,
            self._compose_agent_effort,
        )
        agent_badge = (
            _facade().build_agent_config_badge(
                self._compose_agent_harness,
                model,
                effort,
            )
            + " "
        )
    # Ctrl+Left quick-add banner: a one-line reminder shown above the note
    # text explaining where the draft lands. Plain compose (§+Left) keeps
    # the historical editor-only layout. (Alt+Left brain dumps never reach
    # here — they render through ``_render_brain_dump``.)
    if self._todo_quick:
        banner = "↳ add straight to the In Progress list\n"
    else:
        banner = ""
    # Compose tags ride between the project square and the bell/📝 body,
    # mirroring the browse-list placement (after the project marker).
    tag_block = "".join(
        self._tag_marker_for_id(tag_id) for tag_id in self._compose_tags
    )
    # The 📝 marker leads the note body. A single space separates it
    # from the note text *only when there is text*: with an empty
    # buffer the caret (█) is the only content, and a trailing space
    # would render as a confusing blank gap sitting in front of the
    # typing indicator (█). So the separator is conditional on the
    # buffer, not the rendered string (the caret glyph alone is truthy).
    note_text = self._editor.render()
    if self._editor.buffer:
        note_prefix = "📝 "
    else:
        note_prefix = "📝"
    # The live duplicate preview sits directly under the typing field so
    # the closest existing notes (1.00 == exact re-add) are visible while
    # the note is still being written — it is the only similarity surface.
    body = (
        f"{banner}{project_marker}{priority_marker}{tag_block}{pin_badge}{note_prefix}"
        f"{daily_badge}{night_badge}{cannot_one_badge}{agent_badge}"
        f"{time_prefix}{note_text}"
        f"{self._live_duplicate_block()}"
    )
    # The project and agent-preset catalogs sit between the draft and the
    # hint line: the compose overlay has the vertical room the notes list
    # lacks, so both slot catalogs are shown outright instead of only being
    # named by the hint's "LCtrl+1-0" / "Ctrl+Super+1-0" segments.
    result = "\n".join(
        [
            body,
            *self._compose_project_catalog_lines(),
            *self._compose_model_catalog_lines(),
            self._compose_hint(),
        ]
    )
    print("result=<private rendering>", file=sys.stderr)
    return result


