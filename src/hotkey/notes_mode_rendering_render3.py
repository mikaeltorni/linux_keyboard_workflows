"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_rendering.py (SRP split): render3.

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


def _impl_NotesRenderingMixin__render_note_row(self, index: int, *, is_history: bool):
    """Return one formatted browse row for a unified list index.
    Parameters: self, index, is_history
    Returns: formatted screen text.
    """
    print(f"self=<private> index={index} is_history={is_history}", file=sys.stderr)
    h = None  # pre-bound: assigned in a loop/branch below
    m = None  # pre-bound: assigned in a loop/branch below
    marker = None  # pre-bound: assigned in a loop/branch below
    parts = None  # pre-bound: assigned in a loop/branch below
    row = None  # pre-bound: assigned in a loop/branch below
    s = None  # pre-bound: assigned in a loop/branch below
    editing_this_row, entry, focused_window_marker, mark, marker, selected = _render_note_row_0(self, index, is_history)
    if entry is None:
        body = (
            f"📝 {self._editor.render()}"
            if editing_this_row
            else _facade().note_first_line(self.notes[index])
        )
        result = f"{marker}{mark}{body}"
        print("result=<private rendering>", file=sys.stderr)
        return result
    agent_badge, content, deadline, effort_badge, event_date, h, image_badge, m, notify_before, parts, prefixes, s, schedule_due, schedule_prefix = _render_note_row_1(self, index, is_history, editing_this_row, entry, selected)
    content = _render_note_row_2(self, index, is_history, content, deadline, entry, event_date, h, m, notify_before, parts, prefixes, s, selected)
    content, deadline_bg_prefix, row_color_marker, tag_block = _render_note_row_3(self, index, is_history, agent_badge, content, deadline, editing_this_row, effort_badge, entry, image_badge, selected)
    agent_prefix, agent_title, cannot_one_part, chronotype_part, deadline_bg_prefix, night_part, pin_part, row_color_marker = _render_note_row_4(self, index, is_history, deadline_bg_prefix, entry, row_color_marker)
    age_suffix, project_prefix, row, task_timer_running = _render_note_row_5(self, index, is_history, agent_prefix, agent_title, cannot_one_part, chronotype_part, content, entry, focused_window_marker, mark, marker, night_part, pin_part, schedule_due, schedule_prefix, tag_block)
    age_suffix = _render_note_row_6(self, index, is_history, editing_this_row, entry, task_timer_running, age_suffix)
    result = (deadline_bg_prefix
        + project_prefix
        + row_color_marker
        + row
        + age_suffix)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _render_note_row_0(self, index, is_history):
    """Choose selection and focus markers.
    Parameters: self, index, is_history
    Returns: editing_this_row, entry, focused_window_marker, mark, marker, selected.
    """
    print(f"self=<private> index={index} is_history={is_history}", file=sys.stderr)
    marker = None  # pre-bound: assigned in a loop/branch below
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
        f"{_facade().WINDOW_FOCUS_FG_MARKER}┃{_facade().WINDOW_FOCUS_FG_END}"
        if (
            not is_history
            and self.list_kind == "active"
            and index < self._in_progress_count()
            and entry is not None
            and entry.id == focused_note_id
        )
        else ""
    )
    result = editing_this_row, entry, focused_window_marker, mark, marker, selected
    print("result=<private rendering>", file=sys.stderr)
    return result



def _render_note_row_1(self, index, is_history, editing_this_row, entry, selected):
    """Prepare schedule and agent metadata.
    Parameters: self, index, is_history, editing_this_row, entry, selected
    Returns: agent_badge, content, deadline, effort_badge, event_date, h, image_badge, m, notify_before, parts, prefixes, s, schedule_due, schedule_prefix.
    """
    print(f"self=<private> index={index} is_history={is_history} editing_this_row={editing_this_row} entry=<private> selected={selected}", file=sys.stderr)
    h = None  # pre-bound: assigned in a loop/branch below
    m = None  # pre-bound: assigned in a loop/branch below
    parts = None  # pre-bound: assigned in a loop/branch below
    s = None  # pre-bound: assigned in a loop/branch below
    deadline = entry.deadline_datetime()
    event_date = entry.event_date_datetime()
    schedule_due = entry.schedule_due_at()
    schedule_duration = entry.schedule_duration_value()
    content = (
        f"📝 {self._editor.render()}"
        if editing_this_row
        else _facade().note_first_line(self.notes[index])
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
        _facade().build_effort_badge(entry.agent_effort) if entry.agent_model else ""
    )
    image_badge = f"🖼{len(entry.images)}" if entry.images else ""
    prefixes: list[str] = []
    schedule_prefix = ""
    if schedule_duration is not None:
        if schedule_due is None:
            remaining = schedule_duration
            state = "frozen "
        else:
            remaining = max(schedule_due - _facade().datetime.now(_facade().timezone.utc), _facade().timedelta())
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
    result = agent_badge, content, deadline, effort_badge, event_date, h, image_badge, m, notify_before, parts, prefixes, s, schedule_due, schedule_prefix
    print("result=<private rendering>", file=sys.stderr)
    return result



def _render_note_row_2(self, index, is_history, content, deadline, entry, event_date, h, m, notify_before, parts, prefixes, s, selected):
    """Format reminders and deadlines.
    Parameters: self, index, is_history, content, deadline, entry, event_date, h, m, notify_before, parts, prefixes, s, selected
    Returns: content.
    """
    print(f"self=<private> index={index} is_history={is_history} content=<private> deadline=<private> entry=<private> event_date=<private> h=<private> m=<private> notify_before=<private> parts=<private> prefixes=<private> s=<private> selected={selected}", file=sys.stderr)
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
        event_weekday = _facade()._WEEKDAY_ABBREVIATIONS[local_event.weekday()]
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
        repeat = _facade().recurrence_label(entry.recurrence)
        if repeat:
            window = _facade().recurrence_window_label(
                entry.recurrence_start, entry.recurrence_end
            )
            # Bounded rules carry their window right behind the weekday
            # badge so a row shows when the repeat starts and stops.
            prefixes.append(f"🔁 {repeat} {window}" if window else f"🔁 {repeat}")
    if deadline is not None:
        bell = "🔔" if entry.notify else "🔕"
        local_deadline = deadline.astimezone()
        weekday = _facade()._WEEKDAY_ABBREVIATIONS[local_deadline.weekday()]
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
    result = content
    print("result=<private rendering>", file=sys.stderr)
    return result



def _render_note_row_3(self, index, is_history, agent_badge, content, deadline, editing_this_row, effort_badge, entry, image_badge, selected):
    """Attach badges and choose deadline color.
    Parameters: self, index, is_history, agent_badge, content, deadline, editing_this_row, effort_badge, entry, image_badge, selected
    Returns: content, deadline_bg_prefix, row_color_marker, tag_block.
    """
    print(f"self=<private> index={index} is_history={is_history} agent_badge=<private> content=<private> deadline=<private> editing_this_row={editing_this_row} effort_badge=<private> entry=<private> image_badge=<private> selected={selected}", file=sys.stderr)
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
        and _facade().note_extra_line_count(self.notes[index]) > 0
    ):
        content = f"{content}{_facade().COLLAPSED_MULTILINE_PENDING}"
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
        deadline_bg_prefix = _facade().DEADLINE_BG_ROW_MARKER + _facade().NOTIFYING_BACKGROUND_HEX
    if not deadline_bg_prefix and self.list_kind == "active" and deadline is not None:
        seconds_remaining = (
            deadline.astimezone() - _facade().datetime.now().astimezone()
        ).total_seconds()
        bg_hex = _facade().deadline_background_hex(seconds_remaining)
        if bg_hex is not None:
            deadline_bg_prefix = _facade().DEADLINE_BG_ROW_MARKER + bg_hex
    # A benched note is only ever on screen while F7 reveal is on; wash it
    # flat grey so the sidelined rows are obvious against the live ones. An
    # in-window deadline wash still wins (a parked task can still be about
    # to blow its deadline), but the grey outranks the AI-rewrite purple.
    if not deadline_bg_prefix and entry.benched:
        deadline_bg_prefix = _facade().DEADLINE_BG_ROW_MARKER + _facade().BENCHED_BACKGROUND_HEX
    # Worktree-transfer source chats get a light-red row wash so they stand
    # out from ordinary DONE/in-progress rows until archived.
    if not deadline_bg_prefix and getattr(entry, "agent_transferred", False):
        deadline_bg_prefix = _facade().DEADLINE_BG_ROW_MARKER + _facade().TRANSFERRED_BACKGROUND_HEX
    result = content, deadline_bg_prefix, row_color_marker, tag_block
    print("result=<private rendering>", file=sys.stderr)
    return result



def _render_note_row_4(self, index, is_history, deadline_bg_prefix, entry, row_color_marker):
    """Choose status indicators and fallback colors.
    Parameters: self, index, is_history, deadline_bg_prefix, entry, row_color_marker
    Returns: agent_prefix, agent_title, cannot_one_part, chronotype_part, deadline_bg_prefix, night_part, pin_part, row_color_marker.
    """
    print(f"self=<private> index={index} is_history={is_history} deadline_bg_prefix=<private> entry=<private> row_color_marker=<private>", file=sys.stderr)
    # A note whose wording came out of an AI rewrite (F8 goal refinement,
    # recognized by the pre-rewrite text it kept) rides the same row
    # background with one fixed purple, so AI-authored text is visible at a
    # glance in every list. An in-window deadline wash still wins the row —
    # urgency outranks provenance — and F9 restoring the original clears
    # ``original_text``, which removes the purple again.
    if not deadline_bg_prefix and entry.original_text is not None:
        deadline_bg_prefix = _facade().DEADLINE_BG_ROW_MARKER + _facade().AI_REWRITTEN_BACKGROUND_HEX
    if not deadline_bg_prefix and entry.priority in _facade().PRIORITY_ROW_MARKERS:
        row_color_marker = _facade().PRIORITY_ROW_MARKERS[entry.priority]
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
    pin_part = f"{_facade().build_pin_badge()} " if entry.pinned else ""
    night_part = f"{_facade().build_night_mode_badge()} " if entry.night_mode else ""
    cannot_one_part = (
        f"{_facade().build_cannot_one_agent_badge()} "
        if self._effective_cannot_one_agent(entry)
        else ""
    )
    # The chronotype moon follows the pin/night glyphs: it is a per-note
    # energy band set with F5, and showing it inline is what makes the F11
    # chronotype ordering readable. Unbanded notes emit nothing at all, so
    # their spacing is unchanged.
    chronotype_badge = _facade().build_chronotype_badge(entry.chronotype)
    chronotype_part = f"{chronotype_badge} " if chronotype_badge else ""
    result = agent_prefix, agent_title, cannot_one_part, chronotype_part, deadline_bg_prefix, night_part, pin_part, row_color_marker
    print("result=<private rendering>", file=sys.stderr)
    return result



def _render_note_row_5(self, index, is_history, agent_prefix, agent_title, cannot_one_part, chronotype_part, content, entry, focused_window_marker, mark, marker, night_part, pin_part, schedule_due, schedule_prefix, tag_block):
    """Assemble the row and determine timer activity.
    Parameters: self, index, is_history, agent_prefix, agent_title, cannot_one_part, chronotype_part, content, entry, focused_window_marker, mark, marker, night_part, pin_part, schedule_due, schedule_prefix, tag_block
    Returns: age_suffix, project_prefix, row, task_timer_running.
    """
    print(f"self=<private> index={index} is_history={is_history} agent_prefix=<private> agent_title=<private> cannot_one_part=<private> chronotype_part=<private> content=<private> entry=<private> focused_window_marker=<private> mark=<private> marker=<private> night_part=<private> pin_part=<private> schedule_due=<private> schedule_prefix=<private> tag_block=<private>", file=sys.stderr)
    row = None  # pre-bound: assigned in a loop/branch below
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
        and schedule_due > _facade().datetime.now(_facade().timezone.utc)
    )
    result = age_suffix, project_prefix, row, task_timer_running
    print("result=<private rendering>", file=sys.stderr)
    return result



def _render_note_row_6(self, index, is_history, editing_this_row, entry, task_timer_running, age_suffix):
    """Format age when no timer is running.
    Parameters: self, index, is_history, editing_this_row, entry, task_timer_running, age_suffix
    Returns: age_suffix.
    """
    print(f"self=<private> index={index} is_history={is_history} editing_this_row={editing_this_row} entry=<private> task_timer_running={task_timer_running} age_suffix=<private>", file=sys.stderr)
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
            elapsed = (_facade().datetime.now().astimezone() - latest).total_seconds()
            age_suffix = _facade().format_age_suffix(_facade().format_relative_age(elapsed))
    result = age_suffix
    print("result=<private rendering>", file=sys.stderr)
    return result



def _impl_NotesRenderingMixin__render_active_view(self):
    """Return active blocks, listing chained tasks in the Blocked table.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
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
                result = f"🔎 no notes matching {label} — press s to change the filter"
                print("result=<private rendering>", file=sys.stderr)
                return result
            empty = self._empty_text(is_history=False)
            # Everything active may simply be benched; say so, otherwise the
            # list looks empty with no way to discover where it all went.
            bench_line = self._bench_footer_line()
            if bench_line is not None:
                result = f"{empty}\n{bench_line}"
                print("result=<private rendering>", file=sys.stderr)
                return result
            result = empty
            print("result=<private rendering>", file=sys.stderr)
            return result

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
            lines.append(_facade().workspace_top_rule())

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
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_search_box(self):
    """Return the temporary Ctrl+F search input row shown at the list bottom.

    The row carries a private-use marker (stripped at the GTK boundary) so it
    is never confused with a note row; the marker also lets the markup pass
    colour it as the input box. The caret is rendered at its current offset.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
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
    line = f"🔎 {query[:caret]}{_facade().CARET}{query[caret:]}{status}"
    result = _facade().SEARCH_QUERY_MARKER + line
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_view(self):
    """Return the multi-line list overlay text for the current selection.
    Parameters: self - notes controller
    Returns: formatted screen text.
    """
    print("self=<private>", file=sys.stderr)
    is_history = self.list_kind not in ("active", "daily")
    if self.list_kind == "active":
        result = self._with_event_timeline(self._render_active_view())
        print("result=<private rendering>", file=sys.stderr)
        return result
    total = len(self.notes)
    if total == 0:
        result = self._empty_text(is_history)
        print("result=<private rendering>", file=sys.stderr)
        return result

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
    result = "\n".join(lines)
    print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_completion_footer(self):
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
    Parameters: self - notes controller
    Returns: footer payload rows including optional disabled auto-push state.
    """
    print("self=<private>", file=sys.stderr)
    # Match the wrap budget the overlay formatter uses so the bars align
    # with the rest of the list instead of being truncated mid-gauge.
    max_line = self._completion_max_line_chars()
    rows = self._project_completion_rows()
    graph_line = self._commit_graph_payload_line()
    if not rows:
        result = [graph_line] if graph_line else []
        print("result=<private rendering>", file=sys.stderr)
        return result
    status_budget = _facade().completion_footer_status_budget(
        max_line,
        graph_present=bool(graph_line),
    )
    footer_lines = _facade().format_completion_footer(
        rows,
        max_line_chars=status_budget,
    )
    # Aggregate unique checkout counts so two project aliases for the same
    # repository do not double-count its commits.
    public_unpushed_total = self._public_unpushed_total()
    unpushed_total = _facade()._nonpublic_unpushed_total(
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
    overlay_budget = _facade().cached_completion_footer_wrap_budget()
    pack_budget = _facade().completion_footer_status_budget(
        overlay_budget if overlay_budget else max_line,
        graph_present=bool(graph_line),
    )
    block_width = _facade().completion_footer_block_width(
        footer_lines, budget=pack_budget
    )
    header = _facade().format_completion_footer_header(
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
    result = footer_lines
    print("result=<private rendering>", file=sys.stderr)
    return result


