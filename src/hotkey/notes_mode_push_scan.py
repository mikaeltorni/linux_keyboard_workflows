"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_push.py (SRP split): scan.

The facade notes_mode_push.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Lock
from ..code_review.progress import ReviewPlan, patch_inventory, review_plan
from ..code_review.local_range import LocalRange, local_range
from ..notes.stack_review_policy import stack_review_required
from ..code_review.resume import saved_positions
from ..code_review.state import ReviewStateStore
from ..code_review.session_review import SessionPatch, SessionReview
from ..agent_monitor.published_status import edited_worktrees, read_published_snapshot, snapshot_is_fresh
from ..notes.default_branch_review import record_default_review
from ..notes.default_review_queue import (
    advance_review_push_queue,
    advance_saved_submission,
    clear_failed_review_push_requests,
    queued_review_candidates,
    request_review_push,
)
from ..notes.job_queue import KIND_REPO_PUSH, KIND_REPO_SCAN, STATUS_FAILED
from ..notes.project_unpushed import (
    UnpushedPushCandidate,
    build_local_branch_push_plan,
    build_session_review_candidates,
    format_public_push_preview,
    format_push_result_body,
    primary_review_checkout,
    push_session_review_candidate,
    push_unpushed_repos,
    scan_unpushed_repos,
)
from ..notes.vibe_auto_push import read_projects_safe
from ..overlay.notes_display import format_visibility_indicator
from .notes_mode_constants import (
    NOTES_OVERLAY_COLOR,
    PUSH_RESULT_OVERLAY_COLOR,
    RouteDecision,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_push (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_push module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_push')


def _impl_NotesPushMixin__open_unpushed_overview(self):
    """Open a read-only overview and scan repositories off the evdev thread."""
    self.mode = "unpushed_overview"
    self._unpushed_overview_page = 0
    projects = tuple((project.name, project.path) for project in self._projects)
    scan_state, generation = self._claim_unpushed_overview_scan()
    self.log_entry(
        "notes_mode.py:unpushed_overview_open",
        projects=len(projects),
        cached=scan_state == "ready",
        reused_scan=scan_state == "loading",
    )
    self.overlay.set_color(_facade().NOTES_OVERLAY_COLOR)
    if scan_state == "ready":
        self.overlay.update(self._render_unpushed_overview())
    else:
        self.overlay.update("↑ unpushed repositories · scanning… · Esc back")
        if scan_state == "started":
            assert generation is not None
            self._schedule_unpushed_overview_scan(projects, generation)
        else:
            # A very fast worker can finish between the state check and
            # painting "scanning". Repaint its result instead of leaving
            # the completed recap covered by stale progress text.
            with self._unpushed_overview_lock:
                ready = self._unpushed_overview_ready
            if ready:
                self.overlay.update(self._render_unpushed_overview())
    return False, None, None


def _impl_NotesPushMixin__prefetch_unpushed_overview(self):
    """Warm the recap snapshot after browse opens without blocking input."""
    projects = tuple((project.name, project.path) for project in self._projects)
    scan_state, generation = self._claim_unpushed_overview_scan()
    if scan_state != "started":
        return
    self.log_entry(
        "notes_mode.py:unpushed_overview_prefetch_started",
        projects=len(projects),
    )
    assert generation is not None
    self._schedule_unpushed_overview_scan(projects, generation)


def _impl_NotesPushMixin__claim_unpushed_overview_scan(self):
    """Atomically reuse a pending recap or claim one new background scan."""
    with self._unpushed_overview_lock:
        if self._unpushed_overview_ready:
            return "ready", None
        if self._unpushed_overview_loading:
            return "loading", None
        self._unpushed_overview_rows = ()
        self._unpushed_overview_loading = True
        self._unpushed_overview_ready = False
        self._unpushed_overview_generation += 1
        return "started", self._unpushed_overview_generation


def _impl_NotesPushMixin__schedule_unpushed_overview_scan(self, projects: tuple[tuple[str, str | None], ...], generation: int):
    """Run a claimed recap scan and publish only its current result."""

    def scan() -> None:
        rows = _facade().scan_unpushed_repos(
            projects, runner=self._unpushed_push_runner, logger=self.logger
        )
        with self._unpushed_overview_lock:
            current = (
                self.active
                and generation == self._unpushed_overview_generation
            )
            if current:
                self._unpushed_overview_rows = rows
                self._unpushed_overview_loading = False
                self._unpushed_overview_ready = True
                show_result = self.mode == "unpushed_overview"
            else:
                show_result = False
        if not current:
            return
        if show_result:
            self.overlay.update(self._render_unpushed_overview())
        self.log_entry(
            "notes_mode.py:unpushed_overview_ready", repositories=len(rows)
        )

    self._unpushed_push_thread_runner(scan)


def _impl_NotesPushMixin__render_unpushed_overview(self):
    """Render a bounded page so numerous repositories remain readable."""
    rows = self._unpushed_overview_rows
    page_size = 5
    pages = max(1, (len(rows) + page_size - 1) // page_size)
    self._unpushed_overview_page = min(self._unpushed_overview_page, pages - 1)
    lines = [
        f"↑ unpushed repositories · {len(rows)} repo(s) · "
        f"page {self._unpushed_overview_page + 1}/{pages}"
    ]
    if self._unpushed_overview_loading:
        return "↑ unpushed repositories · scanning… · Esc back"
    if not rows:
        lines.append("No local-only project commits found.")
    start = self._unpushed_overview_page * page_size
    for row in rows[start:start + page_size]:
        lines.append(
            f"• {row.name} — {row.identity}"
            f"{_facade().format_visibility_indicator(row.visibility)} "
            f"· local-only {row.ahead} · ↓{row.behind}"
        )
        lines.append(
            f"  {row.branch} → {row.upstream} · "
            f"{'modified' if row.dirty else 'clean'}"
        )
        lines.append(f"  last: {row.latest}")
        lines.append(f"  {row.path}")
    lines.append("←/→ page · Esc back · local tracking refs (no fetch)")
    return "\n".join(lines)


