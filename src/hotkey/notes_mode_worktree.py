"""Worktree diff breakdown and note/worktree assignment for the notes overlay.

These methods back the worktree-diff menu (collecting per-project changed-line
rows, fitting them to the overlay's row budget, and toggling the project
filter) plus the small assignment screen that pins a note to a worktree. They
live on :class:`NotesWorktreeMixin`, which
:class:`~src.hotkey.notes_mode.NotesModeController` inherits, and they operate
on the controller's own attributes, so the mixin is a readability seam rather
than a standalone component.
"""

from __future__ import annotations

from ..overlay.notes_display import slot_display_number
from .notes_keymap import _SLOT_PAGE_SIZE, _clamp_slot_page, _slot_page_count
from .notes_mode_constants import (
    _WORKTREE_DIFF_MIN_ROWS,
    _WORKTREE_DIFF_SESSION_LINES,
    RouteDecision,
    WorktreeBreakdownRow,
)


class NotesWorktreeMixin:
    """Worktree diff menu and note/worktree assignment mixed into the controller."""

    def _collect_worktree_diff_rows(self) -> None:
        """Rebuild the flat breakdown row list for the Alt+W submenu.

        Every non-hidden project in the store contributes, in the store's own
        order, so the submenu mirrors the projects menu the user just came
        from instead of showing only whichever repos happen to be dirty. A
        project with no repo tag, no scanned summary yet, or no checkout at
        all still gets one placeholder row explaining that, and each scanned
        project lists *all* of its checkouts — clean ones included — so the
        totals are auditable rather than a filtered subset.

        When the digit filter holds project ids (see
        :meth:`_toggle_worktree_diff_filter`) only those projects contribute
        rows; the vertical project list keeps showing every project so the
        filter can always be widened again.

        Reads only the cached per-project summaries; the cache keeps Git off
        the evdev thread and refreshes in the background.
        """
        rows: list[WorktreeBreakdownRow] = []
        partial: list[str] = []
        # Cached tmux snapshot: names the agent session assigned to each
        # worktree, keyed by the checkout's directory name.
        sessions_by_label = self._worktree_session_cache.by_worktree()
        visible = [project for project in self.store.read_projects() if not project.hidden]
        self._worktree_diff_projects = visible
        selected = self._worktree_diff_filter
        for project in visible:
            if selected and project.id not in selected:
                continue
            if not project.path:
                rows.append(
                    WorktreeBreakdownRow(
                        project_name=project.name,
                        project_id=project.id,
                        status="no repo tagged",
                    )
                )
                continue
            summary = self._project_diff_stat_cache.get_summary(project.path)
            if summary is None:
                rows.append(
                    WorktreeBreakdownRow(
                        project_name=project.name,
                        project_id=project.id,
                        status="scanning…",
                    )
                )
                continue
            if summary.partial:
                partial.append(project.name)
            if not summary.entries:
                rows.append(
                    WorktreeBreakdownRow(
                        project_name=project.name,
                        project_id=project.id,
                        status="no readable checkout",
                    )
                )
                continue
            for entry in summary.entries:
                rows.append(
                    WorktreeBreakdownRow(
                        project_name=project.name,
                        project_id=project.id,
                        entry=entry,
                        sessions=sessions_by_label.get(entry.label, ()),
                    )
                )
        self._worktree_diff_rows = rows
        self._worktree_diff_partial = tuple(partial)
        if self._worktree_diff_cursor >= len(rows):
            self._worktree_diff_cursor = max(0, len(rows) - 1)


    def _worktree_diff_row_budget(self, head_lines: int, footer_lines: int) -> int:
        """Return how many rendered lines the Alt+W checkout block may use.

        The breakdown fills the monitor, so the budget is the overlay's row
        budget for this screen minus the submenu chrome drawn around the
        checkouts. Everything below the block (project list, hint row) would be
        clipped off the bottom of the top-anchored overlay if the block
        overflowed, so those lines are reserved up front.

        Args:
            head_lines: Lines already emitted above the block (header, notices).
            footer_lines: Lines the project list will add below the block.

        Returns:
            Line budget for the checkout block, never below
            :data:`_WORKTREE_DIFF_MIN_ROWS`.
        """
        # +1 for the trailing hint row appended after the project list.
        chrome = head_lines + footer_lines + 1
        budget = self._max_visible_rows - chrome
        self.logger.debug(
            "worktree diff row budget",
            rows=self._max_visible_rows,
            chrome=chrome,
            budget=budget,
        )
        return max(budget, _WORKTREE_DIFF_MIN_ROWS)

    def _fit_worktree_diff_rows(
        self, rows: list[WorktreeBreakdownRow], start: int, budget: int
    ) -> list[WorktreeBreakdownRow]:
        """Return the rows from ``start`` whose rendered lines fit ``budget``.

        A checkout row is not always one line: the first row of each project
        adds a group header, and the selected row may add task detail lines. So
        the visible slice is packed by rendered cost rather than by row count.
        The selected row is always included, even when it alone overflows, so
        the cursor can never scroll out of the drawn block.

        Args:
            rows: All breakdown rows, in render order.
            start: Index of the first row of the current scroll window.
            budget: Line budget from :meth:`_worktree_diff_row_budget`.

        Returns:
            The contiguous rows to render, beginning at ``start``.
        """
        fitted: list[WorktreeBreakdownRow] = []
        used = 0
        last_project: str | None = None
        for offset, row in enumerate(rows[start:], start=start):
            cost = 1
            if row.project_name != last_project:
                cost += 1
            if offset == self._worktree_diff_cursor and row.sessions:
                cost += min(len(row.sessions), _WORKTREE_DIFF_SESSION_LINES)
            if used + cost > budget and offset > self._worktree_diff_cursor:
                break
            used += cost
            last_project = row.project_name
            fitted.append(row)
        return fitted

    def _worktree_diff_project_lines(self) -> list[str]:
        """Return the vertical project list drawn under the Alt+W breakdown.

        The same projects the main notes footer lists horizontally are stacked
        vertically here, one per line, each prefixed with the number-row digit
        that toggles it into the filter and with a ``✓`` when it is selected.
        Only the current slot page is drawn so the ten digit keys always
        address the visible rows; Ctrl+←/→ cycles the pages exactly like the
        projects submenu does.

        Returns:
            Rendered lines (empty when no visible project exists).
        """
        projects = self._worktree_diff_projects
        if not projects:
            return []
        page_count = _slot_page_count(len(projects))
        self._worktree_diff_page = _clamp_slot_page(
            self._worktree_diff_page, len(projects)
        )
        start = self._worktree_diff_page * _SLOT_PAGE_SIZE
        page_items = projects[start : start + _SLOT_PAGE_SIZE]
        selected = self._worktree_diff_filter
        lines = [
            "  filter: all projects"
            if not selected
            else f"  filter: {len(selected)}/{len(projects)} projects"
        ]
        for offset, project in enumerate(page_items):
            digit = slot_display_number(offset)  # slot 10 is toggled with the 0 key
            mark = "✓" if project.id in selected else " "
            lines.append(f"  {mark} {digit} - {project.name}")
        if page_count > 1:
            lines.append(
                self._slot_page_indicator(
                    self._worktree_diff_page, page_count, "ctrl+←/→"
                )
            )
        return lines

    def _toggle_worktree_diff_filter(self, index: int) -> RouteDecision:
        """Toggle the project at ``index`` in and out of the Alt+W filter.

        The filter starts empty (every project shown); the first digit press
        narrows the breakdown to that one project and further presses add or
        remove projects, so 4 then 1 shows exactly those two. Emptying the set
        again is identical to pressing ``r`` and shows everything.

        Args:
            index: Absolute zero-based index into the visible project list.

        Returns:
            A route decision swallowing the key.
        """
        projects = self._worktree_diff_projects
        if index < 0 or index >= len(projects):
            return False, None, None
        project = projects[index]
        if project.id in self._worktree_diff_filter:
            self._worktree_diff_filter.discard(project.id)
        else:
            self._worktree_diff_filter.add(project.id)
        self._worktree_diff_cursor = 0
        self._collect_worktree_diff_rows()
        self.logger.info(
            "notes_mode.py:worktree_diff_filter_toggle",
            project=project.name,
            selected=len(self._worktree_diff_filter),
            rows=len(self._worktree_diff_rows),
        )
        self.overlay.update(self._render_worktree_diff())
        return False, None, None



    def _leave_worktree_diff_menu(self) -> RouteDecision:
        """Return from the worktree breakdown to the browse list."""
        self._worktree_diff_rows = []
        self._worktree_diff_partial = ()
        self._worktree_diff_cursor = 0
        self._worktree_diff_filter = set()
        self._worktree_diff_projects = []
        self._worktree_diff_page = 0
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None

    # -- Shift+W: assign a work-in-progress worktree to a note ---------------



    def _assign_note_worktree(self, worktree: str | None) -> RouteDecision:
        """Persist the picked worktree (or clear it) on the selected note."""
        if self.notes:
            index = min(self.cursor, len(self.notes) - 1)
            updated = self._active_store_for_cursor().set_agent_worktree_at(
                self._store_index(index), worktree
            )
            self.log_entry(
                "notes_mode.py__assign_note_worktree",
                note_id=updated.id if updated is not None else "",
                worktree=worktree or "",
            )
            self._reload_preserving_selection()
        return self._leave_note_worktree()

    def _leave_note_worktree(self) -> RouteDecision:
        """Return from the worktree picker to the browse list."""
        self._worktree_choices = []
        self._worktree_message = None
        self.mode = "view"
        self.overlay.update(self._render_view())
        return False, None, None

    @staticmethod
    def _worktree_age_label(stamp: int, now: float) -> str:
        """Return a compact age for a last-commit epoch (``?`` when unknown)."""
        if stamp <= 0:
            return "?"
        seconds = max(0, int(now) - stamp)
        if seconds < 3600:
            return f"{seconds // 60}m"
        if seconds < 86400:
            return f"{seconds // 3600}h"
        return f"{seconds // 86400}d"
