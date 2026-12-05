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


# Cache workers finish in a staggered burst after browse open. Wait for a short
# quiet period, rather than a fixed delay after the first result, so the whole
# burst becomes one repaint instead of rebuilding concurrently with Up/Down.
_BROWSE_GIT_REPAINT_DELAY_SECONDS = 0.1

# Width of the slot column in the compose project/model catalogs. The chord
# prefixes ("LCtrl+"/"RCtrl+"/"Super+") are named once in the hint line instead
# of on every row, so the column only has to fit the widest bare slot number
# ("20"), keeping the names at the same start column in both blocks.
_COMPOSE_SLOT_WIDTH = 2


def _nonpublic_unpushed_total(all_unpushed: int, public_unpushed: int) -> int:
    """Calculate the count outside known public repositories.

    Parameters: all_unpushed - total cached commits; public_unpushed - public subset.
    Returns: nonpublic count, bounded at zero for independently refreshed caches.
    """
    result = max(0, all_unpushed - public_unpushed)
    return result


class NotesRenderingMixin:
    """Overlay screen builders for :class:`NotesModeController`.

    Mixed into the controller; every method here assumes the controller's
    attributes exist on ``self``. Methods return the overlay payload text (or
    write it through the controller's overlay helpers) and must stay free of
    input handling so screens can be rendered in tests.
    """

    def _render_images(self) -> str:
        """Render image controls and pass absolute attachment paths to GTK thumbnails."""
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
            f"{'▶' if index == self._image_cursor else ' '} {Path(name).name}"
            for index, name in enumerate(names)
        )
        if not names:
            rows.append("no images attached")
        rows.append(
            _join_hint_segments(
                "a-add from screenshots",
                "Ctrl+Shift+V-paste",
                "del-remove(confirm)",
                "←/esc-back",
            )
        )
        return image_manager_payload(paths, "\n".join(rows))

    def _render_text_for_mode(self, mode: str) -> str:
        """Return the main-overlay body for ``mode``.

        Args:
            mode: Notes controller mode string (``view``, ``project``, …).

        Returns:
            Overlay text for that mode. Modes that only use a confirm popup
            still get a sensible main-overlay body underneath.
        """
        if mode == "help":
            return self._render_help()
        if mode == "project":
            return self._render_project_menu()
        if mode == "github_activity":
            return self._render_github_activity()
        if mode == "unpushed_overview":
            return self._render_unpushed_overview()
        if mode == "tag":
            return self._render_tag_menu()
        if mode == "filter":
            return self._render_filter()
        if mode == "calendar":
            return self._render_calendar()
        if mode == "recurring":
            return self._render_recurring()
        if mode == "agent":
            return self._render_agent_menu()
        if mode == "agent_presets":
            return self._render_agent_presets(picking=False)
        if mode == "agent_preset_pick":
            return self._render_agent_presets(picking=True)
        if mode == "model_catalog":
            return self._render_model_catalog()
        if mode == "group":
            return self._render_group_menu()
        if mode == "group_config":
            return self._render_group_config()
        if mode == "dispatch_skills":
            return self._render_dispatch_skills()
        if mode == "dispatch_prompt":
            return self._render_dispatch_prompt()
        if mode == "group_members":
            return self._render_group_members()
        if mode == "tag_config":
            return self._render_tag_config()
        if mode == "project_config":
            return self._render_project_config()
        if mode == "project_rename":
            return self._render_project_rename()
        if mode == "project_repo":
            return self._render_project_repo()
        if mode == "trello":
            return self._render_trello_menu()
        if mode == "clone_menu":
            return self._render_clone_menu()
        if mode == "clone_owner":
            return self._render_clone_owner()
        if mode == "clone_favourites":
            return self._render_clone_favourites()
        if mode == "clone_progress":
            return self._render_clone_progress()
        if mode == "clone_setup":
            return self._render_clone_setup()
        if mode == "commit_log":
            return self._render_commit_log()
        if mode == "unpushed_push":
            return self._render_unpushed_push_menu()
        if mode == "codex_instance":
            return self._render_codex_instance_picker()
        if mode == "worktree_diff":
            return self._render_worktree_diff()
        if mode == "worktree":
            return self._render_note_worktree()
        if mode == "project_export":
            return self._render_project_export()
        if mode == "project_prompt":
            return self._render_project_prompt()
        if mode == "goal_refinement":
            return self._render_goal_refinement()
        if mode == "task_split":
            return self._render_task_split()
        if mode == "task_split_prompt":
            return self._render_task_split()
        if mode == "backlog_review":
            return self._render_backlog_review()
        if mode == "retry_prompt":
            return self._render_retry_prompt()
        if mode == "images":
            return self._render_images()
        if mode == "image_confirm":
            return self._render_images()
        if mode == "compose":
            return self._render_compose()
        # view / search / text_edit / deadline / notify_before / event /
        # schedule / recurrence_window share the browse body (+ inline hints).
        return self._render_view()

    def _render_help(self) -> str:
        """Return the current hotkey-help page sized to the primary monitor."""
        return render_help_page(
            self._help_page,
            self._help_row_budget(),
            self._help_search_query,
            self._help_search_active,
        )

    def _render_calendar(self) -> str:
        """Return the month grid for the shown month with its dated notes."""
        return _render_calendar_screen(
            self.store, self._calendar_year, self._calendar_month
        )

    def _render_recurring(self) -> str:
        """Return the recurring tab: repeat rules plus the shown week's agenda."""
        return _render_recurring_screen(self.store, self._recurring_week_offset)

    def _render_retry_prompt(self) -> str:
        """Return the Ctrl+R retry popup: note, agent badge, context editor."""
        entry = self._entry_by_id(self._retry_note_id)
        note_line = entry.text.splitlines()[0] if entry is not None else ""
        badge = self._agent_config_badge(entry) if entry is not None else ""
        header = f"retry {note_line}"
        if badge:
            header = f"{header} {badge}"
        return (
            f"{header}\n"
            f"extra context: {self._retry_editor.render()}\n"
            "enter-send esc-cancel (alt+k/l model, alt+,/. effort before ctrl+r)"
        )

    def _render_filter(self) -> str:
        """Return the unified browse-list filter menu."""
        lines = ["🔎 filter"]
        for index, (category, label) in enumerate(_FILTER_CATEGORY_LABELS):
            active = self._filter_set_for_category(category, draft=True)
            marker = "▶ " if index == self._filter_category else "  "
            badge = f" ☑{len(active)}" if active else ""
            lines.append(f"{marker}{label}{badge}")
        lines.append("—")
        category, _label = _FILTER_CATEGORY_LABELS[self._filter_category]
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
                digit = slot_display_number(slot - 2)
                # Match the project submenu row shape so the display layer
                # renders the colored square instead of leaking raw hex digits.
                lines.append(
                    f"{project_row_prefix(_color_hex(project.color), project.label)}"
                    f"{marker}{digit} - {self._project_metrics_name(project)}{check}"
                )
                continue
            if category == "tags" and kind == "item":
                tag = self._tags[slot - 2]
                # Digit shows the 1-based quick-slot (none row occupies slot 1).
                digit = slot_display_number(slot - 2)
                # Match the tag submenu row shape (name + terminator) so tags
                # render as colored labels rather than stray hex/digit blobs.
                lines.append(
                    f"{TAG_ROW_MARKER}{_color_hex(tag.color)}"
                    f"{marker}{digit} {tag.name}{check}{TAG_NAME_TERMINATOR}"
                )
                continue
            if category == "groups" and kind == "item":
                digit = slot_display_number(slot - 2)
                lines.append(f"{marker}{digit} - {name}{check}")
                continue
            lines.append(f"{marker}{name}{check}")
        lines.append(
            _join_hint_segments(
                "tab-category",
                "↑↓-move",
                "space-toggle",
                "→/enter-apply",
                "1-9,0-show slot",
                "del-clear all",
                "←/esc-back",
            )
        )
        return "\n".join(lines)

    def _render_group_config(self) -> str:
        """Return the group name editor submenu."""
        title = "new group" if self._group_config_id is None else "edit group"
        value = self._group_name_editor.render()
        return "\n".join(
            [
                f"📁 {title}",
                f"name: {value}",
                _join_hint_segments("type-name", "enter-save", "esc-save"),
            ]
        )

    def _render_group_menu(self) -> str:
        """Return the group management submenu."""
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
            _join_hint_segments(
                "↑↓-move",
                "a-add",
                "e-edit",
                "→/enter-projects",
                "del-delete",
                "←/esc-back",
            )
        )
        return "\n".join(lines)

    def _render_dispatch_skills(self) -> str:
        """Return the dispatchable-skill picker overlay text.

        Returns:
            One row per catalog skill with a cursor marker, a ☑ for picked
            skills carrying their 1-based pick order, and the skill title.
        """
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
            _join_hint_segments(
                "↑↓-move",
                "space/→-toggle",
                "enter-save",
                "esc-discard",
            )
        )
        return "\n".join(lines)

    def _render_codex_instance_picker(self) -> str:
        """Return the Codex login picker with live remaining percents.

        Returns:
            A title, one row per ChatGPT login, and the key hints. The
            current/selected account is not marked — identity is the CXN
            tag on each row.
        """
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
        lines.append(_join_hint_segments(*hints))
        return "\n".join(lines)

    def _render_merge_instance_picker(self) -> str:
        """Return the conflict-fix LLM instance picker overlay text.

        Returns:
            A title naming how many worktrees conflicted, one row per live
            instance with a cursor marker, and the key hints.
        """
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
            _join_hint_segments(
                "↑↓-move",
                "enter-send fix prompt",
                "esc-leave conflicted",
            )
        )
        return "\n".join(lines)

    def _render_dispatch_prompt(self) -> str:
        """Return the note-less dispatch-run picker overlay text.

        Returns:
            A title naming the stage, one row per skill (stage 1) or per
            repo-tagged project (stage 2) with ☑ pick-order checkmarks, the
            typed context line with a caret, and the key hints.
        """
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
                color = project_row_prefix(_color_hex(project.color), project.label)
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
            _join_hint_segments(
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
        return "\n".join(lines)

    def _render_group_members(self) -> str:
        """Return the project membership picker for the active group."""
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
                f"{project_row_prefix(_color_hex(entry.color), entry.label)}"
                f"{marker}{entry.name}{check}"
            )
        lines.append(
            _join_hint_segments(
                "↑↓-move",
                "space-toggle",
                "→/enter-toggle",
                "←/esc-back",
            )
        )
        return "\n".join(lines)

    def _render_tag_markers_for_entry(self, entry: NoteEntry) -> str:
        """Return the full trailing tag block for one note entry."""
        user_tags = "".join(
            self._tag_marker_for_id(tag_id)
            for tag_id in entry.tags
            if tag_id in {t.id for t in self._tags}
        )
        system_tags = "".join(
            self._system_tag_marker(tag) for tag in entry.system_tags
        )
        return user_tags + system_tags

    def _render_tag_menu(self) -> str:
        """Return the tag selector submenu shown beside the note text."""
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
        page_count = _slot_page_count(len(self._tags))
        self._tag_page = _clamp_slot_page(self._tag_page, len(self._tags))
        start = self._tag_page * _SLOT_PAGE_SIZE
        page_items = self._tags[start:start + _SLOT_PAGE_SIZE]
        for offset, entry in enumerate(page_items):
            absolute = start + offset
            marker = "▶ " if absolute == self._tag_cursor else "  "
            tagged = " ✓" if entry.id in current else ""
            digit = slot_display_number(offset)  # slot 10 is assigned with the 0 key
            # No space after the hex: the display layer appends the user-named
            # token after the row content, matching the note-list rows.
            lines.append(
                f"{TAG_ROW_MARKER}{_color_hex(entry.color)}"
                f"{marker}{digit} {entry.name}{tagged}{TAG_NAME_TERMINATOR}"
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
        lines.append(_join_hint_segments(*hint_segments))
        return "\n".join(lines)

    def _render_tag_config(self) -> str:
        """Return the tag config submenu with name, RGB fields, and preview."""
        title = "new tag" if self._tag_config_id is None else "edit tag"
        fields = []
        for index, label in enumerate(_PROJECT_CONFIG_FIELDS):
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
        preview = f"{TAG_ROW_MARKER}{_color_hex(color)}← preview{TAG_NAME_TERMINATOR}"
        hint = _join_hint_segments(
            "↑↓-field",
            "type-name",
            "←→-adjust color",
            "digits-set 0-255",
            "r-randomize color",
            "enter-save",
            "esc-save",
        )
        return "\n".join([f"🏷 {title}", *fields, preview, hint])

    def _render_project_repo(self) -> str:
        """Return the repository picker shown for the project being tagged."""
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
                and os.path.join(self.projects_root, relative) == current
                else ""
            )
            lines.append(f"{marker}{relative}{tagged}")
        lines.append(
            _join_hint_segments(
                "↑↓-move",
                "→/enter-tag repo",
                "del-untag",
                "←/esc-back",
            )
        )
        return "\n".join(lines)

    def _paint_clone_rows_from_cache_if_any(self) -> bool:
        """Fill ``_clone_rows`` from the disk cache for an instant first paint.

        Relative ages recompute from cached activity timestamps vs now, so the
        list is never frozen in time even without a network round-trip.

        Returns:
            True when at least one owner's cache contributed rows.
        """
        owners = self._clone_owners_query or [self._clone_owner or CLONE_DEFAULT_OWNER]
        projects = self.store.read_projects()
        remotes = []
        oldest_fetch: float | None = None
        for owner in owners:
            cached = read_owner_repo_cache(owner)
            if cached is None:
                continue
            repos, fetched_at = cached
            remotes.extend(repos)
            if oldest_fetch is None or fetched_at < oldest_fetch:
                oldest_fetch = fetched_at
        if not remotes:
            return False
        # De-dupe by full_name keeping newest pushed_at.
        by_name: dict[str, RemoteRepoInfo] = {}
        for repo in remotes:
            key = repo.full_name.lower()
            prev = by_name.get(key)
            if prev is None or (repo.pushed_at or 0) >= (prev.pushed_at or 0):
                by_name[key] = repo
        merged = list(by_name.values())
        rows = build_clone_menu_rows(
            merged,
            projects_root=self.projects_root,
            projects=projects,
        )
        self._clone_rows = rows
        self._clone_from_cache = True
        if oldest_fetch is not None:
            self._clone_cache_age_seconds = max(time.time() - oldest_fetch, 0.0)
        self._clamp_clone_cursor()
        self.log_entry(
            "notes_mode.py__clone_cache_paint",
            count=len(rows),
            cache_age=self._clone_cache_age_seconds,
        )
        return True

    def _render_clone_menu(self) -> str:
        """Return the GitHub clone browser overlay body (full-monitor list)."""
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
            lines.append(format_clone_fetch_progress_line(progress))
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
            age = format_relative_age(self._clone_cache_age_seconds)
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
        start = _menu_window_start(self._clone_cursor, total, window) if total else 0
        for index in range(start, min(start + window, total)):
            row = visible[index]
            lines.append(
                format_clone_row_label(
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
        hint = _join_hint_segments(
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
        return "\n".join(lines)

    def _render_clone_owner(self) -> str:
        """Return the owner line-editor overlay."""
        lines = [
            "⬇ clone — set GitHub owner",
            f"   {self._clone_owner_editor.render()}",
            _join_hint_segments(
                "type-name",
                "ctrl+v-paste",
                "enter-load",
                "esc-cancel",
            ),
        ]
        return "\n".join(lines)

    def _render_clone_progress(self) -> str:
        """Return the dedicated multi-repo git progress window body."""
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
        overall_bar = format_git_progress_bar(overall, width=28)
        stage_bar = format_git_progress_bar(stage_pct, width=28)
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
                _join_hint_segments("git progress live", "esc-background + back")
            )
        else:
            lines.append(
                _join_hint_segments("finished", "assign project id next or esc")
            )
        return "\n".join(lines)

    def _render_clone_setup(self) -> str:
        """Return the post-clone project name + identifier form."""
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
            f"{project_row_prefix(_color_hex((r, g, b)), label_val or '…')}"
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
            _join_hint_segments(
                "↑↓/tab-field",
                "type-edit",
                "r-random color",
                "enter-create + link path",
                "esc-skip",
            )
        )
        return "\n".join(lines)

    def _render_clone_favourites(self) -> str:
        """Return the favourite-owners submenu body."""
        lines = [f"⭐ favourite owners — load with enter (current: {self._clone_owner})"]
        if not self._clone_favourites:
            lines.append("   no favourites yet — press a to star the current owner")
        for index, name in enumerate(self._clone_favourites):
            marker = "▶ " if index == self._clone_fav_cursor else "  "
            check = "☑ " if name in self._clone_fav_marked else "  "
            lines.append(f"{marker}{check}{name}")
        lines.append(
            _join_hint_segments(
                "↑↓-move",
                "space-mark",
                "enter-load marked/current",
                "a-add current owner",
                "del-remove",
                "←/esc-back",
            )
        )
        return "\n".join(lines)

    def _render_commit_log(self) -> str:
        """Return the commit-log submenu body for the selected project."""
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
        now = time.time()
        rows = log.commits if log else ()
        start = _commit_log_window_start(self._commit_log_cursor, len(rows))
        for index in range(start, min(start + _COMMIT_LOG_ROWS, len(rows))):
            commit = rows[index]
            marker = "▶ " if index == self._commit_log_cursor else "  "
            # ● = local-only (also every row when no upstream is configured),
            # ✓ = already contained in the upstream.
            state = "✓" if commit.pushed else "●"
            age = (
                format_relative_age(max(now - commit.timestamp, 0.0))
                if commit.timestamp
                else "?"
            )
            subject = commit.subject or "(no message)"
            if len(subject) > _COMMIT_LOG_SUBJECT_WIDTH:
                subject = subject[: _COMMIT_LOG_SUBJECT_WIDTH - 1] + "…"
            lines.append(f"{marker}{state} {commit.sha} {age:>5}  {subject}")
        lines.append(
            _join_hint_segments(
                "↑↓-scroll",
                "r-refresh",
                "←/esc-back",
            )
        )
        return "\n".join(lines)

    def _render_unpushed_push_menu(self) -> str:
        """Render a bounded branch picker with the selected commit preview."""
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
            return "\n".join(lines)
        for index, candidate in enumerate(visible, start=start):
            marker = "▶ " if index == self._unpushed_push_cursor else "  "
            visibility = format_visibility_indicator(candidate.visibility)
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
        return "\n".join(lines)

    def _render_worktree_diff(self) -> str:
        """Return the Alt+W breakdown body: one row per known checkout.

        Rows are grouped under a project header line and carry the checkout's
        directory label, its branch, and the same green/red ``+A/-R`` marker
        the projects menu uses, so the numbers add up visibly to the project
        total shown there. Clean checkouts render a ``clean`` word instead of a
        ``+0/-0`` marker, and placeholder rows explain projects that have
        nothing to show yet.
        """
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
            f"{format_diff_stat_suffix(added, removed)}"
            f"{f'  ⟳ {agent_count} agent' if agent_count else ''}"
            f"{'s' if agent_count > 1 else ''}"
        )
        # A screen-wide rule under the header pins the popup at the real
        # monitor width, so the breakdown never shrink-wraps to its longest
        # checkout row; only the overlay helper knows that width, so it ships
        # as a payload line it expands (see :func:`full_width_rule`).
        lines = [header, full_width_rule()]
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
        start = _menu_window_start(self._worktree_diff_cursor, len(rows), budget)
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
            suffix = format_diff_stat_suffix(entry.stat.added, entry.stat.removed)
            # A clean checkout renders no +A/-R marker; say "clean" so the row
            # reads as scanned-and-empty rather than as missing data.
            # ⟳ names the agent harnesses live in this checkout right now, so a
            # dirty worktree says who is writing it, not just how much.
            agents = _worktree_session_tag(row.sessions)
            lines.append(
                f"{marker}  {kind} {entry.label} [{branch}]"
                f"{suffix or '  clean'}{agents}"
            )
            if start + offset == self._worktree_diff_cursor and row.sessions:
                # Only the selected row spends a second line on the AI task
                # description, so the fixed-height overlay never overflows.
                for session in row.sessions[:_WORKTREE_DIFF_SESSION_LINES]:
                    lines.append(f"      ↳ {_worktree_session_line(session)}")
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
        if _slot_page_count(len(self._worktree_diff_projects)) > 1:
            hint_segments.insert(2, "ctrl+←/→-page")
        lines.append(_join_hint_segments(*hint_segments))
        return "\n".join(lines)

    def _render_note_worktree(self) -> str:
        """Return the worktree picker for the selected note."""
        entry = self._entry_at_unified_index(self.cursor)
        preview = _one_line_preview(entry.text, 40) if entry is not None else ""
        lines = [f"⎇ WIP worktree — {preview}"]
        if self._worktree_message:
            lines.append(f"   {self._worktree_message}")
        current = entry.agent_worktree if entry is not None else None
        now = datetime.now(timezone.utc).timestamp()
        for index, (path, branch, stamp) in enumerate(self._worktree_choices):
            marker = "▶ " if index == self._worktree_cursor else "  "
            label = branch or "(detached)"
            assigned = " ✓" if current == path else ""
            age = self._worktree_age_label(stamp, now)
            lines.append(
                f"{marker}{os.path.basename(path)} [{label}, {age}]{assigned}"
            )
        lines.append(
            _join_hint_segments(
                "↑↓-move",
                "→/enter-assign",
                "del-clear",
                "←/esc-back",
            )
        )
        return "\n".join(lines)

    def _render_transfer(self) -> str:
        """Render the transfer overlay and its configured compact shortcut.

        Parameters: self - controller with the active transfer state.
        Returns: the transfer overlay text.
        """
        entry = self._entry_by_id(self._transfer_note_id or "")
        preview = _one_line_preview(entry.text, 40) if entry is not None else ""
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
        now = datetime.now(timezone.utc).timestamp()
        for index, (path, branch, stamp) in enumerate(self._worktree_choices):
            marker = "▶ " if index == self._worktree_cursor else "  "
            label = branch or "(detached)"
            assigned = " ✓" if current == path else ""
            age = self._worktree_age_label(stamp, now)
            lines.append(
                f"{marker}{os.path.basename(path)} [{label}, {age}]{assigned}"
            )
        lines.append(f"prompt: {self._transfer_editor.render()}")
        if section == "in_progress":
            mode_label = "COMPACT" if self._transfer_compact else "FULL"
            lines.append(f"transcript: {mode_label}  ({TRANSFER_COMPACT_KEY_LABEL} toggles)")
            free_tokens = estimate_transfer_tokens(self._transfer_editor.buffer)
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
                window = model_context_window(mid)
                bar = context_fill_bar(body_tokens, window)
                lines.append(f"  {mid}: {bar}")
        if self._transfer_message:
            lines.append(f"   {self._transfer_message}")
        if section == "in_progress":
            lines.append(
                _join_hint_segments(
                    "↑↓-worktree",
                    "type-prompt",
                    f"{TRANSFER_COMPACT_KEY_LABEL}-compact",
                    "Alt+K/L-model",
                    "enter-launch",
                    "esc-back",
                )
            )
        else:
            lines.append(
                _join_hint_segments(
                    "↑↓-worktree",
                    "enter-assign",
                    "esc-back",
                )
            )
        return "\n".join(lines)

    def _render_model_catalog(self) -> str:
        """Render Ctrl+Shift+M's provider and model enablement menu."""
        if self._model_catalog_stage == "harness":
            lines = ["🧩 model catalog — choose harness"]
            rows = self._model_catalog_harness_rows()
            for index, (label, cli) in enumerate(rows):
                enabled = len(self._enabled_catalog_options(cli))
                total = len(self._catalog_options_for(cli))
                marker = "▶ " if index == self._model_catalog_harness_cursor else "  "
                lines.append(f"{marker}{slot_display_number(index)} {label} [{enabled}/{total}]")
            lines.append("↑↓-move  →/enter-models  esc-back")
            return "\n".join(lines)

        cli = self._model_catalog_harness or ""
        label = next((name for name, value in _AGENT_CLIS if value == cli), cli)
        rows = self._model_catalog_model_rows()
        lines = [f"🧩 {label} — enable models"]
        if not rows:
            lines.append("   no models discovered")
        for index, option in enumerate(rows):
            checked = "☑" if self.model_catalog_preferences.is_enabled(cli, option.model_id) else "☐"
            marker = "▶ " if index == self._model_catalog_model_cursor else "  "
            effort_names = ",".join(name for name, _flag in option.efforts) or "no reasoning control"
            lines.append(
                f"{marker}{slot_display_number(index)} {checked} {option.label}"
                f"  [{effort_names}]"
            )
        lines.append("↑↓-move  space-toggle  a-all  n-none  r-refresh  ←/esc-harness")
        return "\n".join(lines)

    def _render_agent_presets(self, *, picking: bool = False) -> str:
        """Render the branded preset picker or its management menu.

        Parameters: self - notes controller; picking - whether selecting a preset.
        Returns: marker-encoded menu text.
        """
        print(f"self={self}, picking={picking}")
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
            glyph, color = AGENT_BRANDS.get(preset.harness, DEFAULT_AGENT_BRAND)
            brand = f"{AGENT_BADGE_MARKER}{color}"
            lines.append(
                f"{marker}{brand}{glyph}{TAG_NAME_TERMINATOR} "
                f"{brand}{slot_display_number(index)} {details}{TAG_NAME_TERMINATOR}"
            )
        hint = (
            "↑↓-move · →/enter-apply · 1-9,0-pick · esc-back"
            if picking
            else "↑↓-move · alt+↑↓-reorder · a-add · e-edit · del-remove · esc-back"
        )
        lines.append(hint)
        result = "\n".join(lines)
        print(result)
        return result

    def _render_agent_menu(self) -> str:
        """Return the current stage of the send-to-agent menu."""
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
            digit = slot_display_number(index)  # row 10 is picked with the 0 key
            if self._agent_stage == "project":
                # Mirror the project menu rows: colored square, slot digit,
                # and a repo hint so pathless projects are recognizable.
                entry = next(
                    (p for p in self._agent_projects if p.id == value), None
                )
                color = (
                    f"{project_row_prefix(_color_hex(entry.color), entry.label)}"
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
        lines.append(_join_hint_segments(*hint_segments))
        return "\n".join(lines)

    def _render_project_export(self) -> str:
        """Return the project features-export progress/result UI."""
        progress = self._project_export_progress
        bar = format_progress_bar(progress.percent, width=24)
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
            return "\n".join(lines)
        if (
            result.status == STATUS_OK
            and self._project_export_clipboard_success is True
        ):
            chars = len(result.document or "")
            tokens = estimate_export_tokens(chars)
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
        return "\n".join(lines)

    def _render_project_prompt(self) -> str:
        """Return the selected-project generation progress/result UI."""
        progress = self._project_prompt_progress
        bar = format_progress_bar(progress.percent, width=24)
        lines = [
            f"🧭 project system prompt — {self._project_metrics_for_name(self._project_prompt_project_name)}",
            f"{bar} {progress.percent}%",
            progress.message,
        ]
        result = self._project_prompt_result
        if result is None:
            lines.append("Reading notes, model output, file writes, and Git run in background.")
            lines.append("←/esc-back (generation continues)")
            return "\n".join(lines)
        if result.status in ("created", "updated", "tracked", "unchanged"):
            lines.append(f"Saved {result.characters} characters")
            if result.master_commit:
                lines.append(f"Local master {result.master_commit[:12]}")
            if result.path is not None:
                lines.append(f"NOTES/{PROJECT_PROMPTS_DIR}/{result.path.name}")
        else:
            lines.append(f"⚠ {self._project_prompt_error_message(result)}")
        lines.append("enter/←/esc-back")
        return "\n".join(lines)

    def _render_goal_refinement(self) -> str:
        """Render progress, all questions, and text-only Goal review."""
        progress = self._goal_refinement_progress
        lines = [
            f"🧭 improve notes toward a Goal — {len(self._goal_refinement_targets)} selected",
            f"{format_progress_bar(progress.percent, width=24)} {progress.percent}%",
            progress.message,
        ]
        if self._goal_refinement_running:
            if self._goal_refinement_applying:
                lines.append("Applying accepted improvement in background.")
                lines.append("Please wait")
            else:
                lines.append("Project summary and Qwen generation run in background.")
                lines.append("esc-cancel")
            return "\n".join(lines)
        result = self._goal_refinement_result
        if result is None:
            return "\n".join(lines)
        if result.status == "questions":
            lines.append("Answer every question together; append any further instructions:")
            lines.extend(
                f"{index}. {question}"
                for index, question in enumerate(result.questions, start=1)
            )
            lines.append(f"Answer: {self._goal_answer_editor.render()}")
            lines.append("enter-refine · esc-cancel")
            return "\n".join(lines)
        if result.status == "ready":
            lines.append("Proposed concise directions:")
            lines.extend(
                f"{index}. {item.text}"
                for index, item in enumerate(result.refined_notes, start=1)
            )
            lines.append("Qwen Flash generated only the improved Goal text.")
            lines.append("Agent model is chosen later when sending the note with Enter.")
            lines.append("enter-apply · esc-cancel")
            return "\n".join(lines)
        lines.append(f"⚠ {result.detail or result.status}")
        lines.append("enter/esc-back")
        return "\n".join(lines)

    def _render_task_split(self) -> str:
        """Render the F12 generation state and proposed child-task texts."""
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
        return "\n".join(lines)

    def _render_backlog_review(self) -> str:
        """Show one todo and its project before any generation is requested."""
        count = len(self._backlog_review_entries)
        index = self._backlog_review_index
        if count == 0:
            return "\n".join(("📋 Backlog review", "No todo tasks to review.", "esc-close"))
        if index >= count:
            return "\n".join(
                ("📋 Backlog review", f"Reviewed {count}/{count} todo tasks.", "←-previous · esc-close")
            )
        target = self._backlog_review_entries[index]
        if target.id in self._backlog_review_unavailable_ids:
            return "\n".join(
                (
                    f"📋 Backlog review {index + 1}/{count}",
                    "This original Todo was split or moved out of Todo.",
                    "→/Enter-next · ←-previous · esc-close",
                )
            )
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
        return "\n".join(lines)

    def _render_task_split_prompt(self) -> str:
        """Render the centered free-text instructions used to revise a split."""
        return "\n".join(
            (
                "Revise task split",
                "Ask for more tasks, extra features, different boundaries, etc.",
                f"> {self._task_split_prompt_editor.render()}",
                "enter-regenerate · esc-keep current proposal",
            )
        )

    def _render_project_menu(self) -> str:
        """Return the project selector submenu shown beside the note text.

        Git age, diff, visibility, and commit-day decorations are read with
        peek. prime and prefetch only schedule workers, so this paint does not
        run Git on the caller. Workspace labels come from one placement map.

        Parameters: self - the notes controller.
        Returns: the projects menu text.
        """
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
        self._project_visibility_cache.prefetch(menu_paths)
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
            slot_label = slot_display_number(absolute)
            slot = f"{slot_label} - " if slot_label else "    "
            hidden = HIDDEN_PROJECT_ROW_MARKER if entry.hidden else ""
            # A vibe-mode project is unmistakable: the name is prefixed with the
            # "VIBE MODE" tag inside the submenu so the user cannot miss it.
            vibe_tag = f"{VIBE_MODE_TAG} " if entry.vibe else ""
            # Project-wide cannot-one-agent default (Ctrl+X): same robot+stop
            # glyphs as the per-note mark so IRL-style projects read at a glance.
            cannot_one_tag = (
                f"{build_cannot_one_agent_badge()} "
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
                visibility_tag = format_visibility_indicator(visibility)
                commit_age_tag = format_commit_age_suffix(
                    self._project_commit_age_cache.peek(entry.path)
                )
                diff_summary = self._project_diff_stat_cache.peek_summary(entry.path)
                diff_stat = None if diff_summary is None else diff_summary.stat
                diff_stat_tag = format_diff_stat_suffix(
                    diff_stat.added if diff_stat else None,
                    diff_stat.removed if diff_stat else None,
                )
                worktree_count_tag = format_dirty_worktree_tag(
                    None if diff_summary is None else diff_summary.dirty_count
                )
            # Each row carries its own compact gauge, trailing the row so the
            # name (which the user scans first) keeps its fixed start column.
            gauge = f" {self._project_menu_gauge(entry.id)}"
            # No space after the hex: the display layer already renders the
            # square as "■ " (square + one space), so the row content follows
            # immediately, matching the note-list rows.
            lines.append(
                f"{project_row_prefix(_color_hex(entry.color), entry.label)}"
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
                        project_prefix_display_width(entry.label)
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
            return self._join_project_menu(lines, graph_slots)
        if pending_merge is not None and pending_merge.get("stage") == "pick_dest":
            source_name = pending_merge.get("source_name", "?")
            pick_segments = [
                f"merge «{self._project_metrics_for_name(source_name)}» — ↑↓ pick destination",
                "→/enter-confirm",
                "esc-cancel",
            ]
            lines.append(_join_hint_segments(*pick_segments))
            return self._join_project_menu(lines, graph_slots)
        # The key catalog renders as aligned columns under the list instead of
        # one long hint line (see notes_help.render_key_grid), so the submenu
        # stays readable without hiding the keys behind F1.
        if self._pending_project_delete is not None and self.confirm_overlay is None:
            lines.append(self._project_delete_confirmation_line())
        else:
            lines.extend(render_key_grid(PROJECT_MENU_HELP_ENTRIES))
        return self._join_project_menu(lines, graph_slots)

    def _render_github_activity(self) -> str:
        """Render recent star and fork additions with their event timestamps."""
        entries = self._github_activity_entries
        lines = ["◷ GitHub activity · newest first"]
        if self._github_activity_refreshing:
            lines.append("   checking GitHub…")
        if not entries and not self._github_activity_refreshing:
            lines.append("   no star or fork activity recorded yet")
        def event_timestamp(entry) -> float:
            """Return a sortable timestamp while tolerating legacy values."""
            try:
                parsed = datetime.fromisoformat(entry.occurred_at.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return parsed.timestamp()
            except ValueError:
                return float("-inf")

        for entry in sorted(entries, key=event_timestamp, reverse=True)[:30]:
            try:
                occurred = datetime.fromisoformat(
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
        return "\n".join(lines)

    def _project_commit_graph_payload(
        self, entry: ProjectEntry, *, indent: int, trace: bool = False
    ) -> str:
        """Render one project's activity from ACC's shared snapshot.

        Parameters: self - Notes rendering controller; entry - selected project; indent - left padding in cells.
            trace - enable synchronous diagnostics.
        Returns: encoded project activity graph payload, or an empty string.
        """
        if trace:
            print(f"self={self} entry={entry} indent={indent} trace={trace}")
        if entry.hidden or not entry.path:
            if trace:
                print("")
            return ""
        shared = getattr(self, "_project_commit_days_cache", None)
        if shared is not None and hasattr(shared, "project"):
            activity = shared.project(entry.path)
            result = commit_graph_row_payload(
                activity.get("commits", {}), indent=indent, star_counts=activity.get("stars", {}),
                token_counts=activity.get("tokens", {}), loss_counts=activity.get("minus_stars", {}),
            )
            if trace:
                print(result)
            return result

        counts = self._project_commit_days_cache.peek(entry.path) or {}
        stats = self._project_github_stats_cache.get(entry.path)
        repositories = (
            {stats.repo_slug}
            if stats is not None and stats.repo_slug
            else set()
        )
        star_counts = (
            github_positive_star_days(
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
                print("")
            return ""
        result = commit_graph_row_payload(
            counts,
            indent=indent,
            star_counts=star_counts,
            token_counts=token_counts,
        )
        if trace:
            print(result)
        return result

    def _project_commit_graph_budget(self, menu_lines: int) -> int:
        """Return how many activity graphs the submenu has room to draw.

        The notes overlay is top-anchored and does not scroll, so every row
        added below the project list pushes the key grid -- and eventually the
        list's own tail -- off the bottom of the monitor where it is simply
        lost. The graphs are therefore treated as an optional decoration that
        may only spend rows the fully-rendered menu has left over.

        Args:
            menu_lines: Rows the submenu already occupies without any graph.

        Returns:
            How many graphs fit, each costing exactly
            :data:`~src.overlay.commit_graph.COMMIT_GRID_LINES` rows (the
            week-number header plus one row per weekday). Zero when
            the menu already fills (or overflows) the monitor.
        """
        spare = self._max_visible_rows - menu_lines
        budget = max(spare, 0) // COMMIT_GRID_LINES
        self.log_verbose(
            "notes_mode.py:project_menu_commit_graph_budget",
            rows=self._max_visible_rows,
            menu_lines=menu_lines,
            budget=budget,
        )
        return budget

    def _join_project_menu(
        self, lines: list[str], graph_slots: list[tuple[int, str]]
    ) -> str:
        """Build and remember the project menu including its visible graph.

        Parameters: self - notes controller; lines - rendered menu rows; graph_slots - graph insertion positions and payloads.
        Returns: the project menu text.
        """
        if graph_slots:
            budget = self._project_commit_graph_budget(len(lines))
            for position, payload in reversed(graph_slots[:budget]):
                lines.insert(position, payload)
        result = "\n".join(lines)
        self._last_project_menu_text = result
        return result

    def _render_project_config(self) -> str:
        """Return the project config submenu with name, RGB fields, and preview."""
        title = "new project" if self._project_config_id is None else "edit project"
        fields = []
        for index, field_name in enumerate(_PROJECT_CONFIG_FIELDS_WITH_LABEL):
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
            f"{project_row_prefix(_color_hex(color), self._project_label_editor.buffer)}"
            "← preview"
        )
        # Live completion of the project being edited (persisted id only when
        # it already has tagged notes). New / empty projects omit the line so
        # a hollow bar does not pad the form.
        completion_line = self._project_completion_line(self._project_config_id)
        hint = _join_hint_segments(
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
        return "\n".join(body)

    def _render_project_rename(self) -> str:
        """Return the focused repository-name editor for the selected project."""
        project = next(
            (p for p in self._projects if p.id == self._project_rename_id),
            None,
        )
        if project is None:
            return "🏷 rename project\nproject no longer exists\nesc-back"
        repo = project.path or "(no repository linked)"
        lines = [
            "🏷 rename repository",
            f"current repo: {Path(repo).name if project.path else '(none)'}",
            f"notes tag: {project.name} (unchanged)",
            f"repo: {repo}",
            f"new name: {self._project_rename_editor.render()}",
        ]
        if self._project_rename_status:
            lines.append(self._project_rename_status)
        lines.append(
            "rename-running…"
            if self._project_rename_running
            else _join_hint_segments("type-new-name", "enter-rename", "esc-cancel")
        )
        return "\n".join(lines)

    def _compose_project_catalog_lines(self) -> list[str]:
        """Return the compose-view project catalog: one row per project + hotkey.

        The compose overlay has vertical room the notes list does not, so the
        projects the draft can be tagged with are shown outright instead of
        hiding behind Ctrl+P. Rows mirror the project submenu
        (:meth:`_render_project_menu`) — color square, hidden marker, name — and
        lead with the bare slot number (1-20). The modifier that picks a bank is
        named once in the hint line (``LCtrl+1-0`` for slots 1-10, ``RCtrl+11-20``
        for the second bank) rather than repeated on every row, and the project
        currently on the draft is marked with a check.

        Returns:
            Header plus one line per project, or an empty list when the store
            holds no projects (nothing to advertise).
        """
        if not self._projects:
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
            slot = slot_display_number(absolute, banks=2)
            hidden = HIDDEN_PROJECT_ROW_MARKER if entry.hidden else ""
            tagged = " ✓" if entry.id == self._compose_project else ""
            cells.append(
                f"{project_row_prefix(_color_hex(entry.color), entry.label)}"
                f"{hidden}{slot.rjust(_COMPOSE_SLOT_WIDTH)} {self._project_metrics_name(entry)}{tagged}"
            )
        # Shipped as a payload line, not a pre-packed grid: only the overlay
        # helper measures the window, so it packs the columns at the real width
        # (see :func:`catalog_columns_payload`).
        return ["projects", catalog_columns_payload(cells)]

    def _compose_model_catalog_lines(self) -> list[str]:
        """Return the compose-view agent-preset catalog: one row per model + hotkey.

        The sibling of :meth:`_compose_project_catalog_lines` for the Super+digit
        agent presets, rendered with the same slot column so the two blocks read
        as one catalog. Row text matches the preset picker
        (:meth:`_render_agent_presets`) — harness · model · effort with fixed
        defaults resolved — and the preset already applied to the draft is
        checked, matching the toggle-off comparison in
        :meth:`_apply_compose_agent_preset_by_slot`.

        Returns:
            Header plus one line per preset, or an empty list when no presets
            are stored.
        """
        if not self._agent_presets:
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
            slot = slot_display_number(index)
            check = " ✓" if applied else ""
            cells.append(f"{slot.rjust(_COMPOSE_SLOT_WIDTH)} {details}{check}")
        return ["models", catalog_columns_payload(cells)]

    def _render_brain_dump(self) -> str:
        """Return the dedicated brain-dump view: a live numbered list of notes.

        A brain dump is many notes at once, so the single-note compose chrome
        (priority, project, deadline, agent badges) does not apply — each typed
        line becomes its own note and the project is assigned afterwards by the
        LLM. This view therefore shows just what is about to be created: one
        numbered row per non-empty line, a running count, and the two keys that
        matter. The caret is preserved inside its row so typing stays trackable.

        Returns:
            The overlay body for the brain dump editor.
        """
        rows: list[str] = []
        count = 0
        for line in self._editor.render().split("\n"):
            if line.replace(CARET, "").strip():
                count += 1
                rows.append(f"{count}. {line}")
            elif CARET in line:
                # A blank line the user is sitting on: show a row so the caret
                # has a home, numbered as the note it is about to become. It is
                # deliberately not counted — blank lines are never saved.
                rows.append(f"{count + 1}. {line}")
        header = (
            f"🧠 Brain dump — {count} note{'' if count == 1 else 's'} · "
            "one line each, projects auto-assigned"
        )
        hint = _join_hint_segments(
            "↑/↓ move lines",
            "Shift+Enter next note",
            "Enter/Esc save all",
        )
        return "\n".join([header, *rows, hint])

    def _render_compose(self) -> str:
        """Return color-marked priority, inline time, note text, and hotkey legend."""
        if self._brain_dump:
            # The brain dump owns its own interface; every compose call site
            # (typing, navigation, save) routes through here, so dispatching
            # once keeps the two views in lockstep without forking callers.
            return self._render_brain_dump()
        project_marker = self._project_marker(self._compose_project)
        priority_marker = PRIORITY_ROW_MARKERS.get(self._compose_priority, "")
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
            event_weekday = _WEEKDAY_ABBREVIATIONS[event_value.weekday()]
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
            weekday = _WEEKDAY_ABBREVIATIONS[value.weekday()]
            time_prefix += (
                f"{bell} {weekday} {rendered[0]}:{rendered[1]} "
                f"{rendered[2]}.{rendered[3]}.{rendered[4]} "
            )
        if self._schedule_value is not None:
            active_schedule = self._schedule_field if self._compose_time_focus == "schedule" else None
            rendered = self._bracketed_duration_fields(self._schedule_value, active_schedule)
            time_prefix = f"Sch: {rendered[0]}:{rendered[1]}:{rendered[2]} " + time_prefix
        pin_badge = f"{build_pin_badge()} " if self._compose_pinned else ""
        daily_badge = "[DAILY] " if self._compose_daily else ""
        night_badge = "\U0001F319 " if self._compose_night_mode else ""
        compose_cannot_one = self._compose_cannot_one_agent or (
            self._project_cannot_one_agent(self._compose_project)
        )
        cannot_one_badge = (
            f"{build_cannot_one_agent_badge()} "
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
                build_agent_config_badge(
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
        # named by the hint's "LCtrl+1-0" / "Super+1-0" segments.
        return "\n".join(
            [
                body,
                *self._compose_project_catalog_lines(),
                *self._compose_model_catalog_lines(),
                self._compose_hint(),
            ]
        )

    def _render_note_row(self, index: int, *, is_history: bool) -> str:
        """Return one formatted browse row for a unified list index."""
        selected = index == self.cursor
        # While editing this note's text inline, its row becomes a live
        # multi-line editor (📝 + caret) but keeps all of its metadata badges
        # (priority colour, project square, agent/model, deadline, …) so a
        # metadata change made with the inline hotkeys shows immediately, and
        # the surrounding notes stay visible the whole time.
        editing_this_row = selected and self.mode == "text_edit"
        # An edited row always uses the expanded caret (▶⤷) so its text wraps
        # onto continuation lines instead of being cut with an ellipsis at the
        # screen edge: as the note grows past the monitor width while typing it
        # stays fully visible without the user having to press X.
        if selected and (self.expanded or editing_this_row):
            marker = "▶⤷ "
        elif selected:
            marker = "▶ "
        else:
            marker = "  "
        entry = self._entry_at_unified_index(index)
        marked = (
            not is_history
            and entry is not None
            and entry.id in self._marked_ids
        )
        mark = "☑ " if marked else ""
        focused_note_id_provider = self._focused_note_id_provider
        focused_note_id = (
            focused_note_id_provider()
            if focused_note_id_provider is not None
            else None
        )
        focused_window_marker = (
            f"{WINDOW_FOCUS_FG_MARKER}┃{WINDOW_FOCUS_FG_END}"
            if (
                not is_history
                and self.list_kind == "active"
                and index < self._in_progress_count()
                and entry is not None
                and entry.id == focused_note_id
            )
            else ""
        )
        if entry is None:
            body = (
                f"📝 {self._editor.render()}"
                if editing_this_row
                else note_first_line(self.notes[index])
            )
            return f"{marker}{mark}{body}"
        deadline = entry.deadline_datetime()
        event_date = entry.event_date_datetime()
        schedule_due = entry.schedule_due_at()
        schedule_duration = entry.schedule_duration_value()
        content = (
            f"📝 {self._editor.render()}"
            if editing_this_row
            else note_first_line(self.notes[index])
        )
        # A note carrying a stored agent config (harness + model/effort) shows a
        # 🤖 badge so the user sees at a glance that Enter will send it
        # straight to that agent without re-picking the harness/model/effort.
        agent_badge = self._agent_config_badge(entry)
        # A note may carry a reasoning effort without a full agent config
        # (the Alt+,/. fast toggle sets exactly that). Surface it inline when no
        # harness is stored — but only while a model is still selected: once the
        # model is cleared (Alt+Backspace) the rung applies to nothing, so the
        # indicator must disappear with it instead of lingering visually.
        effort_badge = (
            build_effort_badge(entry.agent_effort) if entry.agent_model else ""
        )
        image_badge = f"🖼{len(entry.images)}" if entry.images else ""
        prefixes: list[str] = []
        schedule_prefix = ""
        if schedule_duration is not None:
            if schedule_due is None:
                remaining = schedule_duration
                state = "frozen "
            else:
                remaining = max(schedule_due - datetime.now(timezone.utc), timedelta())
                state = ""
            model_id = self._live_agent_model_for_entry(entry) or entry.agent_model or (
                "stealth/ox-alpha" if entry.agent_harness == "oa" else None
            )
            warning = "⚠ model " if not model_id else ""
            if selected and self.mode == "schedule":
                # While tuning the schedule inline, bracket the configured
                # duration (the value being edited), not the live countdown.
                parts = self._bracketed_duration_fields(
                    schedule_duration, self._schedule_field
                )
                schedule_text = f"{parts[0]}:{parts[1]}:{parts[2]}"
            else:
                h, m, s = self._format_duration(remaining)
                schedule_text = f"{h}:{m}:{s}"
            schedule_prefix = f"{warning}Sch: {state}{schedule_text} "
        notify_before = entry.notify_before_duration()
        if notify_before is not None:
            bell = "🔔" if entry.notify else "🔕"
            if selected and self.mode == "notify_before":
                parts = self._bracketed_duration_fields(
                    notify_before, self._notify_before_field
                )
                notify_text = f"{parts[0]}:{parts[1]}:{parts[2]}"
            else:
                h, m, s = self._format_duration(notify_before)
                notify_text = f"{h}:{m}:{s}"
            prefixes.append(f"{bell} {notify_text}")
        if event_date is not None:
            local_event = event_date.astimezone()
            event_weekday = _WEEKDAY_ABBREVIATIONS[local_event.weekday()]
            if selected and self.mode == "event":
                parts = self._bracketed_time_fields(local_event, self._event_field)
                event_text = (
                    f"{event_weekday} {parts[0]}:{parts[1]} "
                    f"{parts[2]}.{parts[3]}.{parts[4]}"
                )
            else:
                event_text = f"{event_weekday} {local_event:%H:%M %d.%m.%Y}"
            prefixes.append(f"📅 {event_text}")
            # A repeat rule only ever accompanies an event date, so its badge
            # rides directly behind the date it repeats.
            repeat = recurrence_label(entry.recurrence)
            if repeat:
                window = recurrence_window_label(
                    entry.recurrence_start, entry.recurrence_end
                )
                # Bounded rules carry their window right behind the weekday
                # badge so a row shows when the repeat starts and stops.
                prefixes.append(f"🔁 {repeat} {window}" if window else f"🔁 {repeat}")
        if deadline is not None:
            bell = "🔔" if entry.notify else "🔕"
            local_deadline = deadline.astimezone()
            weekday = _WEEKDAY_ABBREVIATIONS[local_deadline.weekday()]
            if selected and self.mode == "deadline":
                parts = self._bracketed_time_fields(
                    local_deadline, self._deadline_field
                )
                deadline_text = (
                    f"{weekday} {parts[0]}:{parts[1]} "
                    f"{parts[2]}.{parts[3]}.{parts[4]}"
                )
            else:
                deadline_text = f"{weekday} {local_deadline:%H:%M %d.%m.%Y}"
            prefixes.append(f"{bell} {deadline_text}")
        if prefixes:
            content = f"{'  '.join(prefixes)} — {content}"
        if agent_badge:
            content = f"{agent_badge} {content}"
        elif effort_badge:
            # Effort-only badge (no harness) leads the content; when a full
            # agent-config badge is already present it already embeds the
            # effort, so the standalone badge would be redundant.
            content = f"{effort_badge} {content}"
        if image_badge:
            content = f"{image_badge} {content}"
        if (
            selected
            and not editing_this_row
            and not self.expanded
            and not self.multiline_expanded
            and note_extra_line_count(self.notes[index]) > 0
        ):
            content = f"{content}{COLLAPSED_MULTILINE_PENDING}"
        tag_block = self._render_tag_markers_for_entry(entry)
        # A deadline within the next day (or already past) paints the row with a
        # green→red proximity wash instead of the flat overdue-red text: the
        # background carries the urgency while the row text stays light and
        # readable. The wash supersedes the priority color for in-window notes;
        # further-out or undated notes keep their ordinary priority color.
        row_color_marker = ""
        deadline_bg_prefix = ""
        # A note whose notification toast is on screen right now gets the dark
        # blue wash before anything else is considered, so the row behind a
        # visible alert is easy to find. It outranks the deadline ramp on
        # purpose: an alerting note is overdue, so the red wash would otherwise
        # hide exactly the rows this is meant to surface. Nothing is pinned or
        # reordered — only the background changes.
        if self._notification_is_on_screen(entry, index):
            deadline_bg_prefix = DEADLINE_BG_ROW_MARKER + NOTIFYING_BACKGROUND_HEX
        if not deadline_bg_prefix and self.list_kind == "active" and deadline is not None:
            seconds_remaining = (
                deadline.astimezone() - datetime.now().astimezone()
            ).total_seconds()
            bg_hex = deadline_background_hex(seconds_remaining)
            if bg_hex is not None:
                deadline_bg_prefix = DEADLINE_BG_ROW_MARKER + bg_hex
        # A benched note is only ever on screen while F7 reveal is on; wash it
        # flat grey so the sidelined rows are obvious against the live ones. An
        # in-window deadline wash still wins (a parked task can still be about
        # to blow its deadline), but the grey outranks the AI-rewrite purple.
        if not deadline_bg_prefix and entry.benched:
            deadline_bg_prefix = DEADLINE_BG_ROW_MARKER + BENCHED_BACKGROUND_HEX
        # Worktree-transfer source chats get a light-red row wash so they stand
        # out from ordinary DONE/in-progress rows until archived.
        if not deadline_bg_prefix and getattr(entry, "agent_transferred", False):
            deadline_bg_prefix = DEADLINE_BG_ROW_MARKER + TRANSFERRED_BACKGROUND_HEX
        # A note whose wording came out of an AI rewrite (F8 goal refinement,
        # recognized by the pre-rewrite text it kept) rides the same row
        # background with one fixed purple, so AI-authored text is visible at a
        # glance in every list. An in-window deadline wash still wins the row —
        # urgency outranks provenance — and F9 restoring the original clears
        # ``original_text``, which removes the purple again.
        if not deadline_bg_prefix and entry.original_text is not None:
            deadline_bg_prefix = DEADLINE_BG_ROW_MARKER + AI_REWRITTEN_BACKGROUND_HEX
        if not deadline_bg_prefix and entry.priority in PRIORITY_ROW_MARKERS:
            row_color_marker = PRIORITY_ROW_MARKERS[entry.priority]
        agent_prefix = ""
        agent_title = ""
        if not is_history and index < self._in_progress_count():
            # The lag badge leads the live status badge: both are "state of the
            # work right now" markers, and keeping the number leftmost of the
            # pair lets a column of In Progress rows be scanned for red at a
            # glance without reading any of the status text.
            agent_prefix = self._worktree_behind_badge(
                entry
            ) + self._agent_status_badge_for_entry(entry)
            agent_title = self._agent_title_for_entry(entry)
        elif entry.agent_task:
            # A note that left the in-progress list (marked done, deleted into
            # the used history, or demoted back to todo/scheduled/blocked)
            # keeps rendering its persisted AI summary. Only the live status
            # badge is in-progress-only; the title itself must never
            # disappear when the task is completed or removed.
            agent_title = self._agent_title_for_entry(entry)
        # Keep the ``▶`` caret pinned to the leftmost column. Pin (when set)
        # is the first content glyph after that caret/indent so it reads as the
        # leftmost status marker; the display layer then places the project
        # square after the pin. Night mode follows the pin (and after the
        # square when one is present). After those glyphs, tags come first,
        # then live status, then the AI summary and model/task body. The
        # schedule remains last.
        # One trailing space per glyph keeps spacing even when only one is set;
        # never emit a bare space when both are off (would shift note text).
        pin_part = f"{build_pin_badge()} " if entry.pinned else ""
        night_part = f"{build_night_mode_badge()} " if entry.night_mode else ""
        cannot_one_part = (
            f"{build_cannot_one_agent_badge()} "
            if self._effective_cannot_one_agent(entry)
            else ""
        )
        # The chronotype moon follows the pin/night glyphs: it is a per-note
        # energy band set with F5, and showing it inline is what makes the F11
        # chronotype ordering readable. Unbanded notes emit nothing at all, so
        # their spacing is unchanged.
        chronotype_badge = build_chronotype_badge(entry.chronotype)
        chronotype_part = f"{chronotype_badge} " if chronotype_badge else ""
        status_part = pin_part + night_part + cannot_one_part + chronotype_part
        if tag_block or agent_title or agent_prefix:
            row = marker + focused_window_marker + mark + status_part
            if tag_block:
                row += f"{tag_block} "
            if agent_prefix:
                row += agent_prefix
            if agent_title:
                row += f"{agent_title} "
            row += content
            row += schedule_prefix
        else:
            row = (
                marker
                + focused_window_marker
                + mark
                + status_part
                + schedule_prefix
                + content
            )
        # Project square leads the color marker so the display layer always
        # parses it as the leading (post-caret, post-pin) square: the ``▶``
        # caret stays leftmost, pin (if any) sits immediately right of it, and
        # the square follows before the note text — even when a priority/
        # overdue color marker is also present.
        project_prefix = self._project_marker(entry.project)
        # The deadline wash marker rides at the very front (left of the project
        # square) so the display layer strips it first and wraps the whole row —
        # square, glyphs, and text — in the proximity background span. Pin and
        # night are ordinary text after the selection marker (see status_part).
        # Trailing grey age token: the latest text edit or, for a linked In
        # Progress run, ACC's last observed work (including quota heads-ups).
        # Hide it while a scheduled countdown or linked run clock is active;
        # those clocks already show that the task is live. Otherwise it ships
        # as a marker-wrapped suffix so only the display layer — the only side
        # that knows the real monospace width — right-aligns it into a shared
        # column (see :func:`_apply_age_column`). Editing rows are skipped so
        # the caret is never chased across the row by a live column.
        age_suffix = ""
        task_timer_running = (
            not is_history
            and schedule_due is not None
            and schedule_due > datetime.now(timezone.utc)
        )
        if not editing_this_row:
            latest = entry.edited_at_datetime()
            if not is_history and index < self._in_progress_count():
                provider = self._agent_status_provider
                status = provider(entry.id) if provider is not None else None
                if status is not None:
                    if status.last_worked_at is not None:
                        latest = max(latest, status.last_worked_at)
                    task_timer_running = task_timer_running or (
                        getattr(status.phase, "value", status.phase) == "RUNNING"
                        and status.run_started_at is not None
                        and status.queued_reset_at is None
                    )
            if not task_timer_running:
                elapsed = (datetime.now().astimezone() - latest).total_seconds()
                age_suffix = format_age_suffix(format_relative_age(elapsed))
        return (
            deadline_bg_prefix
            + project_prefix
            + row_color_marker
            + row
            + age_suffix
        )

    def _refresh_worktree_behind_scale(self) -> None:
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
        cache = getattr(self, "_worktree_behind_cache", None)
        entries = getattr(self, "in_progress_entries", [])
        if cache is None or not entries:
            self._behind_by_note_id = {}
            self._behind_scale_max = 0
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

    def _behind_checkout_for_entry(
        self, entry: NoteEntry, project_paths: dict[str, str]
    ) -> str | None:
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

        Args:
            entry: The In Progress note being scored.
            project_paths: Project id → tagged repo path from the caller's
                loaded project metadata.

        Returns:
            A checkout path to measure, or ``None`` when the note has no
            worktree, no live session, no published title, and no usable
            project path.
        """
        if entry.agent_worktree:
            return entry.agent_worktree
        session_path = self._session_checkout_for_note(entry.id)
        if session_path:
            return session_path
        project_path = project_paths.get(getattr(entry, "project", None) or "") or None
        title_path = self._published_title_checkout(entry, project_path)
        if title_path:
            return title_path
        return project_path

    def _published_title_checkout(
        self, entry: NoteEntry, project_path: str | None
    ) -> str | None:
        """Return the worktree named by the note's stored ACC title.

        The title carries a directory *name*, not a path. Worktrees live in the
        shared ``.worktrees`` store, which sits beside the project's own
        checkout (and, failing a tagged project, beside the configured projects
        root), so both roots are tried and the first one that exists on disk
        wins. Resolutions are memoized for the process: a name resolves to the
        same directory every paint, and the miss for a truncated or pruned
        worktree is worth remembering too.

        Args:
            entry: The In Progress note being scored.
            project_path: The note's tagged project path, when it has one.

        Returns:
            An existing worktree directory, or ``None`` when the note publishes
            no worktree or the named directory is gone.
        """
        name = worktree_name_from_title(getattr(entry, "agent_task", None))
        if not name:
            return None
        roots = []
        if project_path:
            roots.append(os.path.dirname(os.path.abspath(os.path.expanduser(project_path))))
        roots.append(self.projects_root)
        cache = self._behind_worktree_path_cache
        key = (name, tuple(roots))
        if key in cache:
            return cache[key]
        resolved: str | None = None
        for root in roots:
            candidate = os.path.join(root, _SHARED_WORKTREES_DIRNAME, name)
            if os.path.isdir(candidate):
                resolved = candidate
                break
        cache[key] = resolved
        return resolved

    def _session_checkout_for_note(self, note_id: str) -> str | None:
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

    def _worktree_behind_badge(self, entry: NoteEntry) -> str:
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
        badge = build_behind_badge(behind, self._behind_scale_max)
        return f"{badge} " if badge else ""

    def _on_browse_git_cache_update(self) -> None:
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
        refresh_project_menu = self.active and self.mode == "project"
        refresh_browse = (
            self.active
            and self.list_kind == "active"
            and self.mode in ("view", "search")
        )
        if not refresh_project_menu and not refresh_browse:
            return
        timer: threading.Timer | None = None
        with self._browse_git_repaint_lock:
            self._browse_git_repaint_pending += 1
            self._browse_git_repaint_last_update_at = time.monotonic()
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
                delay=round(_BROWSE_GIT_REPAINT_DELAY_SECONDS, 4),
            )

    def _new_browse_git_repaint_timer(
        self, delay: float = _BROWSE_GIT_REPAINT_DELAY_SECONDS
    ) -> threading.Timer:
        """Return a daemon timer that flushes after ``delay`` quiet seconds."""
        timer = threading.Timer(
            max(delay, 0.0),
            self._flush_browse_git_cache_repaint,
        )
        timer.daemon = True
        return timer

    def _flush_browse_git_cache_repaint(self) -> None:
        """Render one frame for all cache changes collected by the timer.

        Parameters: self - the notes controller.
        Returns: None.
        """
        timer: threading.Timer | None = None
        with self._browse_git_repaint_lock:
            self._browse_git_repaint_timer = None
            quiet_for = time.monotonic() - self._browse_git_repaint_last_update_at
            remaining = _BROWSE_GIT_REPAINT_DELAY_SECONDS - quiet_for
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
            timer: threading.Timer | None = None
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

    def _cancel_browse_git_repaint(self) -> None:
        """Cancel queued cache repaint work when the browse session closes."""
        with self._browse_git_repaint_lock:
            timer = self._browse_git_repaint_timer
            self._browse_git_repaint_timer = None
            self._browse_git_repaint_pending = 0
            self._browse_git_repaint_generation += 1
            self._browse_git_repaint_last_update_at = 0.0
        if timer is not None:
            timer.cancel()

    def _on_worktree_behind_update(self) -> None:
        """Schedule the shared browse repaint after a behind-count landed."""
        self._on_browse_git_cache_update()

    def _render_active_view(self) -> str:
        """Return active blocks, listing chained tasks in the Blocked table."""
        self._refresh_worktree_behind_scale()
        ip_count = self._in_progress_count()
        scheduled_count = self._scheduled_count()
        blocked_count = len(self.blocked_entries)
        todo_count = len(self.entries)
        total = ip_count + scheduled_count + todo_count + blocked_count
        if total == 0:
            if self.mode == "search":
                # Keep the full-size list chrome (section headers, completion
                # footer, hotkey footer) while a search matches nothing, so the
                # overlay does not collapse into a tiny lone search-box window;
                # the sections simply render empty and the search row stays at
                # its usual spot at the bottom.
                pass
            else:
                label = self._active_filter_label()
                if label:
                    return f"🔎 no notes matching {label} — press s to change the filter"
                empty = self._empty_text(is_history=False)
                # Everything active may simply be benched; say so, otherwise the
                # list looks empty with no way to discover where it all went.
                bench_line = self._bench_footer_line()
                if bench_line is not None:
                    return f"{empty}\n{bench_line}"
                return empty

        start, end_ = self._viewport()
        lines: list[str] = []
        cursor_section = self._cursor_section()

        ip_cursor = self._section_local_index() if cursor_section == "in_progress" else -1
        lines.append(self._in_progress_header(ip_cursor, ip_count))
        if ip_count and start > 0 and start < ip_count:
            lines.append("   ↑ more")
        for index in range(max(0, start), min(end_, ip_count)):
            lines.append(self._chain_marked_row(index))
            self._append_multiline_affordance(lines, index, is_history=False)
            self._append_chain_preview(lines, index)
            self._append_event_edit_help_panel(lines, index)
            # The dashed rule closes the run of tasks belonging to the desktop
            # the overlay was opened on, so this workspace's own work reads as
            # one block at the top of In Progress. It is drawn after the last
            # pinned row (and only when a later row is actually on screen), so
            # it never trails a scrolled-away or empty group.
            top_count = getattr(self, "_workspace_top_count", 0)
            if top_count and index == top_count - 1 and index + 1 < min(end_, ip_count):
                lines.append(workspace_top_rule())

        # The bench belongs to the work-in-flight story, so its count closes the
        # In Progress block rather than trailing the whole list under Blocked,
        # where it read as a footnote about blocked notes.
        bench_line = self._bench_footer_line()
        if bench_line is not None:
            lines.append(bench_line)

        scheduled_cursor = self._section_local_index() if cursor_section == "scheduled" else -1
        lines.append(self._scheduled_header(scheduled_cursor, scheduled_count))
        scheduled_start = ip_count
        scheduled_end = ip_count + scheduled_count
        if scheduled_count and start >= scheduled_start and start > scheduled_start:
            lines.append("   ↑ more")
        for index in range(max(start, scheduled_start), min(end_, scheduled_end)):
            lines.append(self._chain_marked_row(index))
            self._append_multiline_affordance(lines, index, is_history=False)
            self._append_chain_preview(lines, index)
            self._append_event_edit_help_panel(lines, index)

        todo_cursor = self._section_local_index() if cursor_section == "todo" else 0
        lines.append(self._todo_header(todo_cursor, todo_count))
        todo_start = scheduled_end
        todo_end = scheduled_end + todo_count
        if todo_count and start >= todo_start and start > todo_start:
            lines.append("   ↑ more")
        for index in range(max(start, todo_start), min(end_, todo_end)):
            lines.append(self._chain_marked_row(index))
            self._append_multiline_affordance(lines, index, is_history=False)
            self._append_chain_preview(lines, index)
            self._append_event_edit_help_panel(lines, index)

        blocked_cursor = self._section_local_index() if cursor_section == "blocked" else -1
        lines.append(self._blocked_header(blocked_cursor, blocked_count))
        blocked_start = todo_end
        if blocked_count and start >= todo_end and start > blocked_start:
            lines.append("   ↑ more")
        visible_blocked_indices = list(
            range(max(start, blocked_start), min(end_, total))
        )
        has_chained_tasks = any(entry.blocked_on is not None for entry in self.blocked_entries)
        blocked_table = self._blocked_relation_table() if has_chained_tasks else []
        if blocked_table and visible_blocked_indices:
            lines.append(blocked_table[0])
        for index in visible_blocked_indices:
            entry = self._entry_at_unified_index(index)
            if entry is None:
                continue
            if blocked_table:
                lines.append(blocked_table[index - blocked_start + 1])
            else:
                lines.append(self._chain_marked_row(index))
            self._append_multiline_affordance(lines, index, is_history=False)
            self._append_chain_preview(lines, index)
            self._append_event_edit_help_panel(lines, index)

        if end_ < self.revealed or self.revealed < total:
            lines.append("   ↓ more")
        if self._chain_pick is not None:
            lines.append(self._chain_pick_hint())
        if self.mode == "text_edit":
            lines.append(self._text_edit_hint())
        elif self.mode == "deadline":
            lines.append(self._time_edit_hint())
        elif self.mode == "notify_before":
            lines.append(self._notify_before_edit_hint())
        elif self.mode == "event":
            lines.append(self._event_edit_hint())
        elif self.mode == "schedule":
            lines.append(self._schedule_edit_hint())
        lines.extend(self._render_completion_footer())
        if self.mode == "search":
            lines.append(self._render_search_box())
        self._append_view_footer(lines, is_history=False)
        return "\n".join(lines)

    def _render_search_box(self) -> str:
        """Return the temporary Ctrl+F search input row shown at the list bottom.

        The row carries a private-use marker (stripped at the GTK boundary) so it
        is never confused with a note row; the marker also lets the markup pass
        colour it as the input box. The caret is rendered at its current offset.
        """
        query = self._search_query
        caret = self._search_caret
        total = len(self.notes)
        caret = max(0, min(caret, len(query)))
        if total == 0 and query:
            status = " (no matches)"
        elif query:
            status = f" ({total} match{'es' if total != 1 else ''})"
        else:
            status = " (type to filter, esc/enter close)"
        line = f"🔎 {query[:caret]}{CARET}{query[caret:]}{status}"
        return SEARCH_QUERY_MARKER + line

    def _render_view(self) -> str:
        """Return the multi-line list overlay text for the current selection."""
        is_history = self.list_kind not in ("active", "daily")
        if self.list_kind == "active":
            return self._with_event_timeline(self._render_active_view())
        total = len(self.notes)
        if total == 0:
            return self._empty_text(is_history)

        start, end = self._viewport()
        lines = [self._header(total, is_history)]
        if start > 0:
            lines.append("   ↑ more")
        for index in range(start, end):
            lines.append(self._render_note_row(index, is_history=is_history))
            self._append_multiline_affordance(lines, index, is_history=is_history)
            self._append_event_edit_help_panel(lines, index)
        if end < self.revealed or self.revealed < total:
            lines.append("   ↓ more")
        # Legacy inline hint rendering remains available only for compatibility;
        # normal date editing is now rendered by the centered popup.
        if self.mode == "text_edit":
            lines.append(self._text_edit_hint())
        elif self.mode == "deadline":
            lines.append(self._time_edit_hint())
        elif self.mode == "notify_before":
            lines.append(self._notify_before_edit_hint())
        elif self.mode == "event":
            lines.append(self._event_edit_hint())
        elif self.mode == "schedule":
            lines.append(self._schedule_edit_hint())
        # The project completion bars sit at the very bottom of the notes screen
        # like a status strip: every project's done/total with a block gauge and
        # a "NN% done/total" readout. They are shown on the main list (and while
        # composing/editing, which reuse the active list view) but not in the
        # used/done drill-ins, where the header already shows the archived total.
        if self.list_kind == "active":
            lines.extend(self._render_completion_footer())
        if self.mode == "search":
            lines.append(self._render_search_box())
        self._append_view_footer(lines, is_history)
        return "\n".join(lines)

    def _render_completion_footer(self) -> list[str]:
        """Return the bottom-of-screen project completion footer, wrapped to width.

        Returns an empty list when neither project rows nor graph activity are
        available. A notes-only workspace can still show its aggregate Git
        activity graph without project bars. Otherwise the footer has a
        centered top header line (when at least one visible project has
        unpushed commits) followed by one or more rows packing project bars.

        The header carries a red ``unpushed N | P`` counter (the sum
        of positive unpushed-commit counts across the visible, non-hidden
        projects on the footer excluding ``P`` commits on public repos) alongside the aggregate ``TOTAL`` progress bar. The red counter
        is omitted when its total is zero.
        Parameters: self - notes controller.
        Returns: footer payload rows including optional disabled auto-push state.
        """
        # Match the wrap budget the overlay formatter uses so the bars align
        # with the rest of the list instead of being truncated mid-gauge.
        max_line = self._completion_max_line_chars()
        rows = self._project_completion_rows()
        graph_line = self._commit_graph_payload_line()
        if not rows:
            result = [graph_line] if graph_line else []
            return result
        status_budget = completion_footer_status_budget(
            max_line,
            graph_present=bool(graph_line),
        )
        footer_lines = format_completion_footer(
            rows,
            max_line_chars=status_budget,
        )
        # Aggregate unique checkout counts so two project aliases for the same
        # repository do not double-count its commits.
        public_unpushed_total = self._public_unpushed_total()
        unpushed_total = _nonpublic_unpushed_total(
            self._local_unpushed_commit_total(), public_unpushed_total
        )
        total_done = sum(row[4] for row in rows)
        total_total = sum(row[5] for row in rows)
        # Pre-center the header with the best budget we can
        # estimate here. This app process cannot see the overlay's real Pango
        # wrap budget — that cache lives in the separate overlay-helper process,
        # so cached_completion_footer_wrap_budget() is None here and the loose
        # xrandr-derived max_line is used. The overlay re-centers the header
        # across its true full width in format_notes_overlay_text
        # (_recenter_completion_footer_header); this estimate only needs to be
        # positive so the header is emitted at all, and keeps centering correct
        # for headless/test renders that never reach the overlay.
        overlay_budget = cached_completion_footer_wrap_budget()
        pack_budget = completion_footer_status_budget(
            overlay_budget if overlay_budget else max_line,
            graph_present=bool(graph_line),
        )
        block_width = completion_footer_block_width(
            footer_lines, budget=pack_budget
        )
        header = format_completion_footer_header(
            unpushed_total,
            total_done=total_done,
            total_total=total_total,
            block_width=block_width,
            public_unpushed_total=public_unpushed_total,
            auto_push_disabled=self._notes_auto_push_disabled(),
        )
        if header is not None:
            footer_lines = [header, *footer_lines]
        # The activity graph rides one payload line immediately *before* the
        # footer block, so the overlay helper (the only process that can measure
        # the font) sees it adjacent to the bars and can draw it in the unused
        # width to their right, or drop it when that width is too small.
        if graph_line:
            footer_lines = [graph_line, *footer_lines]
        return footer_lines

    def _notes_auto_push_disabled(self) -> bool:
        """Read cached effective sync state and start an asynchronous settings watcher.

        Parameters: self - notes controller.
        Returns: True when Git-backed notes have automatic pushing disabled.
        """
        sync = getattr(self.store, "sync", None)
        config = getattr(sync, "config", None)
        if getattr(config, "mode", None) != "git":
            return False
        start = False
        with self._browse_git_repaint_lock:
            disabled = getattr(self, "_notes_auto_push_disabled_cached", not config.auto_push)
            if self.active and not getattr(self, "_notes_auto_push_refresh_running", False):
                self._notes_auto_push_refresh_running = True
                start = True
        if start:
            worker = threading.Thread(
                target=self._watch_notes_auto_push,
                args=(sync,), name="notes-auto-push-status", daemon=True,
            )
            worker.start()
        return disabled

    def _watch_notes_auto_push(self, sync) -> None:
        """Refresh configuration off the input thread and queue coalesced repaints.

        Parameters: self - notes controller; sync - configured notes Git synchronizer.
        Returns: None.
        """
        print(f"self={self}, sync={sync}")
        pause = threading.Event()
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

    def _commit_graph_payload_line(self, *, trace=False) -> str:
        """Render the ACC-owned workspace activity payload.

        Parameters: self - Notes rendering controller.
            trace - enable synchronous diagnostics.
        Returns: encoded activity graph payload, or an empty string.
        """
        if trace:
            print(f"self={self} trace={trace}")
        shared = getattr(self, "_acc_activity_cache", None) or getattr(self, "_project_commit_days_cache", None)
        if shared is not None and hasattr(shared, "workspace"):
            activity = shared.workspace()
            result = commit_graph_payload(
                activity.get("commits", {}), star_counts=activity.get("stars", {}),
                token_counts=activity.get("tokens", {}), runtime_cells=activity.get("runtime"),
                loss_counts=activity.get("minus_stars", {}),
            )
            if trace:
                print(result)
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
            github_positive_star_days(
                getattr(self, "_github_activity_entries", ()),
                repositories=repositories,
            )
            if repositories
            else {}
        )
        token_cache = getattr(self, "_daily_token_cache", None)
        result = commit_graph_payload(
            totals, star_counts=star_totals,
            token_counts=token_cache.peek() if token_cache is not None else None,
        )
        if trace:
            print(result)
        return result

    def _notes_git_repository_path(self) -> Path | None:
        """Return the separately configured notes repository in Git mode.

        Local-file notes have no Git history to add. Reading the already-loaded
        store/sync configuration avoids inspecting or mutating the notes file.
        """
        sync = getattr(getattr(self, "store", None), "sync", None)
        config = getattr(sync, "config", None)
        if getattr(config, "mode", None) != "git":
            return None
        repo_dir = getattr(config, "repo_dir", None)
        if repo_dir is None or not str(repo_dir).strip():
            return None
        return Path(repo_dir)

    def _workspace_commit_graph_repo_paths(self) -> list[str | Path | None]:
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
            str(Path(path).expanduser().resolve(strict=False))
            for path in paths
            if path
        }
        if notes_key not in project_keys:
            paths.append(notes_path)
        return paths
