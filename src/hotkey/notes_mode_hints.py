"""Overlay chrome text composition for the notes overlay.

Everything the controller renders *around* the note rows lives here: the mode
hint line, the pinned-top headers (in-progress, todo, scheduled, blocked, chain
preview, inline-edit help), the per-view footers, the delete/restore
confirmation popups, and :meth:`NotesHintsMixin._viewport`, which decides which
slice of the list is visible once those pinned blocks have claimed their rows.

The overlay is full-height and top-anchored with no vertical scrolling, so a
pinned block that does not reserve its rows in ``_viewport`` silently clips off
the top of the screen. Keep the row accounting in ``_viewport`` in sync with any
new pinned block added to ``_pinned_top_lines``.
"""

from __future__ import annotations

import os
import re
import subprocess

from ..notes.notes_store import (
    NoteEntry,
    recurrence_label,
)
from ..overlay.notes_display import (
    build_agent_config_badge,
    note_first_line,
    pack_display_columns,
    text_display_width,
    timeline_line_count,
)
from .notes_help import (
    HELP_HINT,
    INLINE_EDIT_HELP_MODES,
    render_inline_edit_help_lines,
)
from ..notes.xrandr_current import xrandr_current_argv
from .notes_mode_constants import (
    CONFIRM_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    _CHAIN_PREVIEW_MAX_CHARS,
    _join_hint_segments,
)


# Completed-bar footer wrap budget, derived once from the overlay monitor width
# (see :meth:`NotesHintsMixin._completion_max_line_chars`). It lives in this
# module because ``_completion_max_line_chars`` rebinds it with ``global``.
_COMPLETION_MAX_LINE_CACHE: int | None = None


class NotesHintsMixin:
    """Compose the overlay's hint line, pinned headers, footers, and viewport."""

    def _compose_hint(self) -> str:
        """Return only the compose hotkeys available for the current state.
        Parameters: self - Notes controller.
        Returns: hint text.
        """
        metadata = _join_hint_segments(
            "Ctrl+H/M/L priority",
            "Ctrl+J pin",
            "Ctrl+P project",
            "LCtrl+1-0 / RCtrl+11-20",
            "Ctrl+Shift+D daily",
            "Ctrl+D daily",
            "Ctrl+K night mode",
            "Ctrl+U agent preset",
            "Ctrl+Super+1-0 model",
            "Alt+K/L model",
            "Alt+I/O provider",
            "Alt+,/. effort",
            "Ctrl+I images",
            "Ctrl+Y schedule",
            "Ctrl+Shift+G tag",
            "Alt+1-0 tag slot",
        )
        if self._todo_quick:
            finish = "Shift+Enter newline  Enter/Esc add to in progress"
        else:
            finish = "Shift+Enter newline  Enter/Esc save"
        if self._compose_time_focus == "schedule" and self._schedule_value is not None:
            time_hint = _join_hint_segments(
                "F4 edit schedule popup",
                "Ctrl+Y remove schedule",
            )
        elif self._event_value is not None:
            if self._notify_before_value is not None:
                if self._compose_time_focus == "notify_before":
                    time_hint = _join_hint_segments(
                        "F4 edit notify popup",
                        "Ctrl+T remove notify-before",
                        "Ctrl+N notification",
                    )
                else:
                    time_hint = _join_hint_segments(
                        "Ctrl+T remove notify-before",
                        "Ctrl+N notification",
                    )
            else:
                time_hint = "Ctrl+T add notify-before"
        elif self._deadline_value is not None:
            time_hint = _join_hint_segments(
                "F4 edit deadline popup",
                "Ctrl+T remove time",
                "Ctrl+N notification",
            )
        else:
            time_hint = "Ctrl+T add time"
        if self._event_value is not None:
            if self._compose_time_focus == "event":
                event_hint = _join_hint_segments(
                    "F4 edit event popup",
                    "Ctrl+V remove event",
                )
            else:
                event_hint = "Ctrl+V remove event"
        else:
            event_hint = "Ctrl+V add event"
        return _join_hint_segments(
            "↑/↓ move lines (top/bottom: show notes)",
            metadata,
            time_hint,
            event_hint,
            finish,
        )

    def _in_progress_header(self, local_cursor: int, total: int) -> str:
        """Return the In Progress block header for the active browse list."""
        if total == 0:
            return "⚡ In Progress — empty"
        position = local_cursor + 1 if local_cursor >= 0 else 0
        return f"⚡ In Progress {position}/{total}"

    def _todo_header(self, local_cursor: int, total: int) -> str:
        """Return the compact Todo block header for the active browse list.

        The active filter still controls which notes appear, but its project
        summary is intentionally omitted here to keep the main menu compact.
        """
        base = f"📋 Todo {local_cursor + 1}/{total}" if total else "📋 Todo — empty"
        if self._last_edited_sort:
            # Rows look ordinary while the F10 sort is on, so name it in the
            # header rather than leaving the user guessing why pins moved.
            base = f"{base} · 🕒 last edited"
        if self._chronotype_sort:
            # Same reasoning as the F10 badge: name the ordering in the header
            # so the reshuffled rows are explained rather than mysterious.
            base = f"{base} · 🌓 {self._current_sort_band()} first"
        label = self._active_filter_label(include_projects=False)
        if label:
            base = f"{base} · 🔎 {label}"
        marked = len(self._marked_ids)
        if marked:
            base = f"{base} · ☑ {marked}"
        return base

    def _agent_config_badge(self, entry: NoteEntry | None) -> str:
        """Return a short agent-config badge for a pre-configured note.

        Args:
            entry: The note being rendered, or None for a missing row.

        Returns:
            A marker-encoded agent-config badge — brand logo glyph, an optional
            CX account override before the ALL-CAPS model, and effort colored
            on the low→max green→red heat ramp (model/effort omitted when
            absent) — or ``""`` when the note has no stored agent
            configuration.
        """
        if entry is None or not entry.agent_harness:
            return ""
        live_model = self._live_agent_model_for_entry(entry)
        model, effort = self._resolved_agent_metadata(
            entry.agent_harness, live_model or entry.agent_model, entry.agent_effort
        )
        return build_agent_config_badge(
            entry.agent_harness,
            model,
            effort,
            self._effective_codex_instance(entry),
        )

    def _scheduled_header(self, local_cursor: int, total: int) -> str:
        """Return the Scheduled block header for the active browse list."""
        if total == 0:
            return "⏳ Scheduled — empty"
        position = local_cursor + 1 if local_cursor >= 0 else 0
        return f"⏳ Scheduled {position}/{total}"

    def _blocked_header(self, local_cursor: int, total: int) -> str:
        """Return the Blocked block header for the active browse list."""
        if total == 0:
            return "⛔ Blocked — empty"
        position = local_cursor + 1 if local_cursor >= 0 else 0
        return f"⛔ Blocked {position}/{total}"

    @staticmethod
    def _truncate_column_cell(text: str, width: int) -> str:
        """Fit plain note text inside one half of a dependency table row."""
        if text_display_width(text) <= width:
            return text
        budget = max(width - 1, 1)
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if text_display_width(text[:middle]) <= budget:
                low = middle
            else:
                high = middle - 1
        return text[:low].rstrip() + "…"

    def _blocked_relation_table(self) -> list[str]:
        """Render blocked tasks as aligned task/dependency columns.

        Chained entries remain in the blocked store until their parent is
        released. When at least one chain exists, show the full blocked section
        in a flat table so each dependency is explicit and no row is nested
        under another task. The selected row uses the regular renderer while
        editing so its live caret and editable metadata remain visible.
        """
        column_width = max((self._completion_max_line_chars() - 5) // 2, 12)
        cells = ["WAITING TASK", "│", "STARTS AFTER"]
        blocked_start = (
            self._in_progress_count() + self._scheduled_count() + len(self.entries)
        )
        visible_by_id = {
            entry.id: entry
            for entry in (
                self.in_progress_entries
                + self.scheduled_entries
                + self.entries
                + self.blocked_entries
            )
        }
        for local_index, entry in enumerate(self.blocked_entries):
            index = blocked_start + local_index
            if index == self.cursor and self.mode in (
                "text_edit", "deadline", "notify_before", "event", "schedule"
            ):
                task = self._render_note_row(index, is_history=False)
            else:
                marker = "▶ " if index == self.cursor else "  "
                if entry.id in self._marked_ids:
                    marker += "☑ "
                if self._chain_pick is not None and entry.id == self._chain_pick.id:
                    marker += "⛓ "
                title = self._agent_title_for_entry(entry)
                label = note_first_line(entry.text)
                if title:
                    label = f"{title} {label}"
                task = self._truncate_column_cell(marker + label, column_width)
            parent = visible_by_id.get(entry.blocked_on or "")
            if parent is not None:
                dependency = note_first_line(parent.text)
            elif entry.blocked_on is None:
                dependency = "Manually blocked"
            else:
                dependency = "Hidden dependency"
            cells.extend(
                [task, "│", self._truncate_column_cell(dependency, column_width)]
            )
        return pack_display_columns(cells, columns=3, gutter=2)

    def _chain_marked_row(self, index: int) -> str:
        """Return the active-view row at ``index``, tagging the picked-up note.

        Args:
            index: Unified browse-list index of the row.

        Returns:
            The rendered row, suffixed with a pick-up marker while the note at
            ``index`` is hovering for chaining.
        """
        row = self._render_note_row(index, is_history=False)
        picked = self._chain_pick
        if picked is not None:
            entry = self._entry_at_unified_index(index)
            if entry is not None and entry.id == picked.id:
                row = f"{row}  ⛓·picked up"
        return row

    def _append_chain_preview(self, lines: list[str], index: int) -> None:
        """Append the hovering picked-up note preview under the cursor row.

        The preview is the temporary chain-mode affordance: an echo of the
        picked note follows the highlighted row so Enter's drop target is clear.

        Args:
            lines: Output row list being built.
            index: Unified browse-list index of the row just rendered.
        """
        picked = self._chain_pick
        if picked is None or index != self.cursor:
            return
        text = note_first_line(picked.text)
        if len(text) > _CHAIN_PREVIEW_MAX_CHARS:
            text = text[: _CHAIN_PREVIEW_MAX_CHARS - 1] + "…"
        if picked.id == (
            entry.id if (entry := self._entry_at_unified_index(index)) else ""
        ):
            lines.append("       ⛓↳ (pick a different note to chain after)")
            return
        lines.append(f"       ⛓↳ {text}")

    def _append_event_edit_help_panel(self, lines: list[str], index: int) -> None:
        """Append the F4 inline-edit hotkey panel under the edited note row.

        Draws for event / deadline / notify-before / schedule when the F4 panel
        is toggled on and ``index`` is the selected note so the list stays
        non-intrusive (not a full-screen F1 sheet).

        Args:
            lines: Output row list being built.
            index: Unified browse-list index of the row just rendered.
        """
        if (
            self.mode not in INLINE_EDIT_HELP_MODES
            or not self._inline_edit_help_visible
            or index != self.cursor
        ):
            return
        lines.extend(render_inline_edit_help_lines(self.mode))

    @staticmethod
    def _chain_pick_hint() -> str:
        """Return the temporary hint row shown while a note hovers for chaining."""
        return _join_hint_segments(
            "⛓ ↑/↓/wheel-hover",
            "enter-chain after highlighted",
            "esc-cancel",
        )

    def _pinned_top_lines(self) -> list[str]:
        """Return the full pinned top block: shutdown banner then event timeline.

        The armed auto-shutdown countdown (when any) sits above the next-24h
        event timeline so the most urgent, time-critical indicator is at the very
        top of the notes menu. Either part may be empty.
        """
        lines = list(self._shutdown_banner_lines())
        if self._event_timeline_text:
            lines.extend(self._event_timeline_text.split("\n"))
        return lines

    def _event_timeline_line_count(self) -> int:
        """Return how many rows the pinned top block occupies (0 when empty).

        Covers both the auto-shutdown banner and the event timeline so the
        viewport reserves the exact rows the pinned block draws and the list
        never scrolls off the top under it (see the notes-overlay top-anchor
        constraint). The banner ships as literal lines, so it is counted
        directly; the timeline ships as a single payload line that the overlay
        helper expands, so its on-screen height comes from the item count (or
        the empty titled frame when the user has cycled to a window with no
        items) rather than the payload's own line count.
        """
        rows = len(self._shutdown_banner_lines())
        if self._event_timeline_text:
            rows += timeline_line_count(
                self._event_timeline_items,
                show_empty=self._event_timeline_items == 0,
            )
        return rows

    def _with_event_timeline(self, body: str) -> str:
        """Prefix the active-list body with the pinned top block.

        The pinned block (armed-shutdown countdown banner, then the cached
        rolling event timeline — see :meth:`_pinned_top_lines` and
        :meth:`_refresh_event_timeline`) is drawn as the first lines of the notes
        overlay itself so it stays fixed at the very top of the menu across
        navigation, rather than a separate top-center window that the tall
        centred list would occlude. Returns ``body`` unchanged when the pinned
        block is empty.

        Args:
            body: The rendered active-list overlay text to sit below the block.

        Returns:
            The pinned block joined above ``body``, or ``body`` alone when empty.
        """
        pinned = self._pinned_top_lines()
        if not pinned:
            return body
        header = "\n".join(pinned)
        if not body:
            return header
        return f"{header}\n{body}"

    @staticmethod
    def _text_edit_hint() -> str:
        """Return the hint row shown while editing a note's text inline in the list.
        Parameters: none.
        Returns: hint text.
        """
        return _join_hint_segments(
            "📝 editing",
            "Shift+Enter newline",
            "↑/↓/←/→ move",
            "Ctrl+H/M/L priority",
            "LCtrl+1-0 / RCtrl+11-20",
            "Ctrl+Super+1-0 model",
            "Alt+1-0 tag",
            "Alt+K/L model",
            "Alt+I/O provider",
            "Alt+,/. effort",
            "Enter/Esc save & stop",
        )

    @staticmethod
    def _time_edit_hint() -> str:
        """Return the compatibility hint for a deadline editor state."""
        return _join_hint_segments(
            "⏰ ←/→ time field",
            "↑/↓ edit time",
            "del-clear",
            "F4-keys",
            "t/enter-done",
        )

    @staticmethod
    def _notify_before_edit_hint() -> str:
        """Return the compatibility hint for a notify-before editor state."""
        return _join_hint_segments(
            "⏰ ←/→ H:M:S field",
            f"↑/↓ edit field ({NOTIFY_BEFORE_MINUTE_STEP} min steps)",
            "del-clear",
            "F4-keys",
            "t/enter-done",
        )

    def _event_edit_hint(self) -> str:
        """Return the compatibility hint shown while editing an event.

        Surfaces the current start and end times and which one arrows adjust, so
        the user can set an event's duration without leaving the browse list.
        """
        start = self._event_value.strftime("%H:%M") if self._event_value else "--:--"
        end = (
            self._event_end_value.strftime("%H:%M")
            if self._event_end_value is not None
            else "none"
        )
        editing = "END" if self._event_editing_end else "START"
        # Echo the live repeat rule so the weekday picker gives instant feedback
        # even when the note row itself is scrolled out of the visible window.
        # Read the stored rule rather than rebuilding a weekly one, so monthly
        # and yearly rules show their own wording here too.
        entry = self._entry_at_unified_index(self.cursor)
        repeat = recurrence_label(entry.recurrence if entry is not None else None)
        return _join_hint_segments(
            f"📅 start {start} → end {end}",
            f"editing {editing}",
            f"🔁 {repeat}" if repeat else "🔁 once",
            "←/→ field",
            "↑/↓ adjust",
            "e-start/end",
            "1-7 weekdays",
            "m-monthly",
            "y-yearly",
            "0-no repeat",
            "del-clear",
            "F4-keys",
            "enter-done",
        )

    @staticmethod
    def _schedule_edit_hint() -> str:
        """Return the compatibility hint for a schedule editor state."""
        return _join_hint_segments(
            "⏰ ←/→ H:M:S field",
            "↑/↓ edit field",
            "del/ctrl+y-clear",
            "F4-keys",
            "y/enter-done",
        )

    def _completion_max_line_chars(self) -> int:
        """Return the character budget for the completion footer rows.

        Mirrors the GTK overlay's own wrap budget: the overlay monitor width
        minus its edge margins, divided by the estimated monospace cell width.
        Cached for the process lifetime like :func:`visible_rows_for_primary_monitor`
        so the footer wraps exactly where the rest of the list wraps. Falls back
        to a generous fixed budget when the geometry cannot be determined (tests
        or headless renders), so every bar still fits on one line in practice.
        """
        global _COMPLETION_MAX_LINE_CACHE
        if _COMPLETION_MAX_LINE_CACHE is not None:
            return _COMPLETION_MAX_LINE_CACHE
        budget = os.environ.get("KBW_COMPLETION_MAX_CHARS")
        if budget:
            try:
                _COMPLETION_MAX_LINE_CACHE = max(int(budget), 40)
                return _COMPLETION_MAX_LINE_CACHE
            except ValueError:
                pass
        try:
            result = subprocess.run(
                xrandr_current_argv("--query"),
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            match = re.search(r"\bprimary (\d+)x(\d+)", result.stdout)
            if match:
                monitor_width = int(match.group(1))
                # The overlay's wrap cap is the monitor width minus a 24px edge
                # margin on each side; divide by the ~8px monospace cell the
                # overlay measures to land on the same character budget.
                wrap_px = max(monitor_width - 2 * 24, 1)
                _COMPLETION_MAX_LINE_CACHE = max(wrap_px // 8, 40)
                return _COMPLETION_MAX_LINE_CACHE
        except (OSError, subprocess.SubprocessError):
            pass
        _COMPLETION_MAX_LINE_CACHE = 400
        return _COMPLETION_MAX_LINE_CACHE

    def _empty_text(self, is_history: bool) -> str:
        """Return the placeholder text for an empty list.

        Args:
            is_history: Whether the empty list is a drill-in (used/done) view.

        Returns:
            A hint telling the user how to populate the empty view.
        """
        if self.list_kind == "daily":
            return "★ no daily tasks — flag one with Ctrl+Shift+D while composing (d/←/esc back)"
        if is_history:
            if self.list_kind == "done":
                return "✔ no done notes yet — paste a note to mark it done (home/← back)"
            return "🗂 no archived notes yet — paste or delete a note (PgDn/← back)"
        return "📋 no todo tasks yet — press ← to write one"

    def _header(self, total: int, is_history: bool) -> str:
        """Return the list header showing the selection position.

        Args:
            total: Total number of stored notes.
            is_history: Whether the used-notes history is being shown.

        Returns:
            A compact header like ``📝 notes 2/15`` or ``🗂 archive 2/15``. When a
            project filter is active the active list header shows its name, for
            example ``📝 notes 1/3 · 🔎 work``.
        """
        if self.list_kind == "daily":
            return f"★ daily {self.cursor + 1}/{total}"
        if is_history:
            if self.list_kind == "done":
                return f"✔ done {self.cursor + 1}/{total}"
            return f"🗂 archive {self.cursor + 1}/{total}"
        base = (
            f"📝 notes {self.cursor + 1}/{total} · I features · "
            f"Ctrl+I history · Shift+I images"
        )
        label = self._active_filter_label()
        if label:
            base = f"{base} · 🔎 {label}"
        marked = len(self._marked_ids)
        if marked:
            base = f"{base} · ☑ {marked}"
        return base

    def _append_view_footer(self, lines: list[str], is_history: bool) -> None:
        """Append the browse hint or a pending confirmation prompt to ``lines``.

        When a dedicated confirmation popup overlay is wired, delete and
        clipboard-import confirmations are shown there (centred, as a popup
        window) instead of as footer lines at the bottom of the notes list, so
        the main window keeps its normal browse hints while the prompt stands
        alone. Inline prompts are only used as a fallback when no popup overlay
        is configured.
        """
        if self._pending_reset_warning is not None and self.confirm_overlay is None:
            lines.append(self._pending_reset_warning)
        elif self._pending_push_result is not None and self.confirm_overlay is None:
            lines.append(self._pending_push_result)
        elif self._pending_project_delete is not None and self.confirm_overlay is None:
            lines.append(self._project_delete_confirmation_line())
        elif (
            self._pending_project_merge is not None
            and self._pending_project_merge.get("stage") == "confirm"
            and self.confirm_overlay is None
        ):
            lines.append(self._project_merge_confirmation_line())
        elif self._pending_delete is not None and self.confirm_overlay is None:
            lines.append(self._delete_confirmation_line())
        elif self._pending_paste is not None and self.confirm_overlay is None:
            lines.append(self._paste_confirmation_line())
        elif self._pending_prompt_copy is not None and self.confirm_overlay is None:
            lines.append(self._prompt_copy_confirmation_line())
        elif self._pending_agent_untagged is not None and self.confirm_overlay is None:
            lines.append(self._agent_untagged_confirmation_line())
        elif (
            self._pending_cannot_one_agent is not None and self.confirm_overlay is None
        ):
            lines.append(self._cannot_one_agent_confirmation_line())
        elif (
            self._pending_original_restore is not None and self.confirm_overlay is None
        ):
            lines.append(self._original_restore_confirmation_line())
        elif self._pending_unpushed_push is not None and self.confirm_overlay is None:
            lines.append(self._unpushed_push_confirmation_line())
        else:
            lines.append(self._hint(is_history))

    def _delete_confirmation_line(self) -> str:
        """Return the in-overlay prompt for a pending permanent delete."""
        preview = self._pending_delete["preview"]
        return _join_hint_segments(
            f"⚠ permanently delete «{preview}»?",
            "enter-confirm",
            "esc-cancel",
        )

    def _show_confirm_popup(self) -> None:
        """Render the pending permanent-delete prompt in the centred popup overlay.

        No-op when no confirmation popup overlay is wired (the inline footer
        prompt is used instead). The popup is colour-coded as a danger
        confirmation and the notes list behind it keeps its normal browse hint.
        """
        if self.confirm_overlay is None or self._pending_delete is None:
            return
        preview = self._pending_delete["preview"]
        body = _join_hint_segments(
            f"⚠ permanently delete «{preview}»?",
            "enter-confirm",
            "esc-cancel",
        )
        self._show_confirmation_popup(body)

    def _show_confirmation_popup(
        self, body: str, *, color: str | None = None
    ) -> None:
        """Show a centered confirmation/info popup in the shared overlay.

        Args:
            body: Fully formatted prompt text, including its key hints.
            color: Optional CSS ``rgba(...)`` background; defaults to the
                danger-red confirmation color. Success toasts (push result)
                pass a darkened green so white text stays readable.
        """
        if self.confirm_overlay is None:
            return
        # Bump before showing: a timed popup's auto-hide tick uses this counter
        # to tell whether the surface is still the one it put up.
        self._confirm_popup_generation += 1
        self.confirm_overlay.set_color(color or CONFIRM_OVERLAY_COLOR)
        self.confirm_overlay.show("", centered=True)
        self.confirm_overlay.update(body)

    def _hide_confirm_popup(self) -> None:
        """Hide the confirmation popup overlay if it is currently shown."""
        if self.confirm_overlay is None:
            return
        self._confirm_popup_generation += 1
        self.confirm_overlay.hide()

    def _hint(self, is_history: bool) -> str:
        """Return the trailing key-hint line for the current view.

        The full binding catalog lives on the F1 help screen
        (:mod:`.notes_help`), so this line stays a short pointer plus the few
        hints whose text depends on live state (a pending draft, an active
        filter, a selection, the expand toggle, and where Home/Del lead).

        Args:
            is_history: Whether the used-notes history is being shown.

        Returns:
            The compact one-line legend of available keys.
        """
        expand_hint = (
            "x-collapse"
            if self.expanded or self.multiline_expanded
            else "x-expand"
        )
        if is_history:
            delete_hint = (
                "del-delete(confirm)"
                if self.list_kind == "history"
                else "del-drop"
            )
            segments = [
                "↑↓-move",
                "→paste",
                delete_hint,
                expand_hint,
            ]
            if self.list_kind == "history":
                segments.append("PgDn-back")
            segments.extend(["home/←-back", "esc-back", HELP_HINT])
            return _join_hint_segments(*segments)
        back_hint = "←draft" if self._draft_pending else "←new"
        filter_hint = "s-clear filter" if self._any_filter_active() else "s-filter"
        select_hint = (
            "enter-send all/esc-unselect"
            if self._marked_ids
            else "space/shift+↑↓-select"
        )
        home_label = "done" if self.done_store is not None else "archive"
        return _join_hint_segments(
            "↑↓-move",
            select_hint,
            back_hint,
            filter_hint,
            expand_hint,
            f"home-{home_label}",
            "esc-close",
            HELP_HINT,
        )

    def _viewport(self) -> tuple[int, int]:
        """Return the ``[start, end)`` slice of revealed notes to render.

        The window holds as many rows as fit the overlay monitor's height and
        is scrolled to keep the selected note visible. When the next-24h event
        timeline is pinned above the list, its lines are reserved out of the row
        budget so the total render still fits the monitor and the timeline stays
        visible at the very top instead of scrolling the list off under it.

        Returns:
            The inclusive start and exclusive end indices into ``self.notes``.
        """
        budget = self._max_visible_rows - self._event_timeline_line_count()
        window = min(self.revealed, max(budget, 1))
        if window <= 0:
            return 0, 0
        start = self.cursor - window // 2
        start = max(0, min(start, self.revealed - window))
        return start, start + window

    def _resolve_char(
        self, keycode: int, shift_down: set[int], caps_lock: bool = False
    ) -> str | None:
        """Resolve the character for a keycode given Shift and Caps Lock state.

        Mirrors the command overlay so composed notes honour shifted symbols and
        Caps Lock the same way the command overlay does.

        Args:
            keycode: The pressed evdev key code to resolve.
            shift_down: The set of Shift key codes currently held.
            caps_lock: Whether Caps Lock is toggled on.

        Returns:
            The resolved character, or ``None`` when the key produces no text.
        """
        base = self.translator.keycode_to_char(keycode)
        shifted = self.translator.keycode_to_shifted_char(keycode)

        if caps_lock and base is not None and base.isalpha():
            upper = shifted if shifted is not None else base.upper()
            return base if shift_down else upper

        if shift_down and shifted:
            return shifted
        return base
