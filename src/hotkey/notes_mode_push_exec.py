"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_push.py (SRP split): exec.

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


def _impl_NotesPushMixin__start_unpushed_push(self, *, private_only: bool=False):
    """Schedule an unpushed-commit plan off the grabbed input thread.

    Collecting visibility (``gh``) and running ``git push`` must never run
    on the grabbed hotkey/evdev thread. This method only arms a worker via
    :attr:`_unpushed_push_thread_runner` and returns immediately.

    Prefers :attr:`job_coordinator` so the scan shows as a ``Repo scan``
    job in the bottom-right panel (and queues behind running work) instead
    of racing an unrelated background thread.

    Args:
        private_only: When ``True`` (Ctrl+Alt+P), retain only candidates
            whose visibility is verified private.

    Returns:
        A swallow decision; the worker queues eligible current branches.
    """
    self.log_entry(
        "notes_mode.py__start_unpushed_push",
        via_coordinator=self.job_coordinator is not None,
        private_only=private_only,
    )
    if self.job_coordinator is not None:
        def work(progress) -> None:
            """Run the scan/plan step on the queue worker.

            Args:
                progress: ``(percent, message)`` sink from the job queue.
            """
            self._unpushed_push_prepare_worker(
                progress=progress, private_only=private_only
            )

        self.job_coordinator.enqueue(
            kind=_facade().KIND_REPO_SCAN,
            label="Unpushed commits (private)" if private_only
            else "Unpushed commits",
            work=work,
        )
        return False, None, None
    self._unpushed_push_thread_runner(
        lambda: self._unpushed_push_prepare_worker(private_only=private_only)
    )
    return False, None, None


def _impl_NotesPushMixin__project_unpushed_rows_for_push(self):
    """Return ``(name, path)`` rows for visible project repos.

    Returns:
        Rows consumed by :func:`build_local_branch_push_plan`.
    """
    rows: list[tuple[str, str | None]] = []
    for project in self._projects:
        if project.hidden:
            continue
        rows.append((project.name, project.path))
    return rows


def _impl_NotesPushMixin__unpushed_push_prepare_worker(self, progress: Callable[[int, str], None] | None=None, *, private_only: bool=False):
    """Scan and immediately push eligible primary checkouts' current branches.

    Runs as a ``Repo scan`` job or a background worker. The hotkey itself
    authorizes these pushes; no picker, diff review, or confirmation is
    required. Ctrl+Alt+P keeps only verified-private repositories.

    Args:
        progress: Optional queue progress sink.
        private_only: Whether to exclude public and unknown repositories.
    """
    if progress is not None:
        progress(10, "Scanning repos…")
    plan = _facade().build_local_branch_push_plan(
        self._project_unpushed_rows_for_push(),
        runner=self._unpushed_push_runner,
        logger=self.logger,
        current_branch_only=True,
    )
    for candidate in plan.candidates:
        self._project_visibility_cache.put(
            candidate.repo_path, candidate.visibility
        )
    candidates = tuple(
        candidate for candidate in plan.candidates
        if not private_only or candidate.visibility == "private"
    )
    self.log_entry(
        "notes_mode.py__unpushed_push_plan",
        gate=plan.gate,
        branches=len(candidates),
        visibilities=[candidate.visibility for candidate in candidates],
        private_only=private_only,
    )
    if not candidates:
        if progress is not None:
            progress(100, "Nothing to push")
        self._notify_unpushed_push(
            "No private unpushed project commits to push." if private_only
            else "No unpushed project commits to push."
        )
        return
    for candidate in candidates:
        # Already on the scan worker: enqueue a per-project job, or push
        # inline here if no coordinator is installed. Never on evdev.
        self._execute_unpushed_push(candidate)
    if progress is not None:
        progress(100, f"{len(candidates)} branch(es) scheduled")


def _impl_NotesPushMixin__enter_unpushed_push_menu(self, candidates: Sequence[UnpushedPushCandidate], *, private_only: bool=False):
    """Open the single-candidate picker before any push."""
    self._pending_unpushed_push = None
    self._unpushed_push_candidates = tuple(candidates)
    self._unpushed_push_cursor = 0
    self._unpushed_push_reviewed_path = None
    self._unpushed_push_reviewed_paths.clear()
    self._unpushed_private_only_push_menu = private_only
    self.mode = "unpushed_push"
    self.log_entry(
        "notes_mode.py__enter_unpushed_push_menu",
        branches=len(self._unpushed_push_candidates),
    )
    self.overlay.set_color(_facade().NOTES_OVERLAY_COLOR)
    self.overlay.update(self._render_unpushed_push_menu())
    return False, None, None


def _impl_NotesPushMixin__current_unpushed_push_candidate(self):
    """Return the highlighted candidate, or ``None`` for an empty menu."""
    candidates = self._unpushed_push_candidates
    if not candidates:
        return None
    self._unpushed_push_cursor %= len(candidates)
    return candidates[self._unpushed_push_cursor]


def _impl_NotesPushMixin__open_unpushed_push_review(self):
    """Open the shared code reviewer for the highlighted push candidate."""
    candidate = self._current_unpushed_push_candidate()
    reviewer = self.review_controller
    if candidate is None or reviewer is None:
        self.log_entry(
            "notes_mode.py:unpushed_push_review_unavailable",
            candidate=candidate is not None,
            reviewer=reviewer is not None,
        )
        return False, None, None
    self.log_entry(
        "notes_mode.py__open_unpushed_push_review",
        project=candidate.project_name,
        path=candidate.repo_path,
        branch=candidate.branch_name or "",
    )
    return reviewer.open_for_unpushed_project(
        candidate,
        on_push=self._push_reviewed_candidate,
        on_reviewed=self._mark_unpushed_push_reviewed,
        on_close=self._return_from_unpushed_push_review,
    )


def _impl_NotesPushMixin__mark_unpushed_push_reviewed(self, candidate: UnpushedPushCandidate):
    """Record a candidate only after its reviewer reaches the final file."""
    self._unpushed_push_reviewed_path = candidate.push_key
    self._unpushed_push_reviewed_paths.add(candidate.push_key)
    self.log_entry(
        "notes_mode.py__unpushed_push_review_completed",
        project=candidate.project_name,
        path=candidate.repo_path,
        branch=candidate.branch_name or "",
    )


def _impl_NotesPushMixin__return_from_unpushed_push_review(self):
    """Restore the candidate menu after the shared reviewer closes."""
    if not self.active:
        return
    self.mode = "unpushed_push"
    self.overlay.set_color(_facade().NOTES_OVERLAY_COLOR)
    self.overlay.show("", centered=True)
    self.overlay.update(self._render_unpushed_push_menu())
    self.log_entry(
        "notes_mode.py__return_from_unpushed_push_review",
        reviewed_path=self._unpushed_push_reviewed_path or "",
    )


def _impl_NotesPushMixin__leave_unpushed_push_menu(self):
    """Leave the candidate picker without scheduling any push."""
    self._pending_unpushed_push = None
    self._unpushed_push_candidates = ()
    self._unpushed_push_cursor = 0
    self._unpushed_push_reviewed_path = None
    self._unpushed_push_reviewed_paths.clear()
    self._unpushed_private_only_push_menu = False
    self.mode = "view"
    self.overlay.set_color(_facade().NOTES_OVERLAY_COLOR)
    self.overlay.update(self._render_view())
    self.log_entry("notes_mode.py__leave_unpushed_push_menu")
    return False, None, None


def _impl_NotesPushMixin__push_reviewed_candidate(self, candidate: UnpushedPushCandidate):
    """Queue the one candidate reviewed in the shared code screen."""
    if self._candidate_requires_push_review(candidate) and (
        candidate.push_key not in self._unpushed_push_reviewed_paths
    ):
        self.log_entry(
            "notes_mode.py:unpushed_push_candidate_blocked_unreviewed",
            project=candidate.project_name,
            path=candidate.repo_path,
            branch=candidate.branch_name or "",
        )
        return
    self._queue_approved_unpushed_push(candidate)


def _impl_NotesPushMixin__candidate_requires_push_review(self, candidate: UnpushedPushCandidate):
    """Require review unless every linked project for this repo is Vibe."""
    projects = tuple(
        item
        for item in self._projects
        if item.name == candidate.project_name
        or (item.path and item.path == candidate.repo_path)
    )
    return not projects or any(not item.vibe for item in projects)


def _impl_NotesPushMixin__queue_approved_unpushed_push(self, candidate: UnpushedPushCandidate):
    """Return to the notes list and queue exactly one approved branch."""
    self._pending_unpushed_push = None
    self._unpushed_push_candidates = ()
    self._unpushed_push_cursor = 0
    self._unpushed_push_reviewed_path = None
    self._unpushed_push_reviewed_paths.clear()
    self._unpushed_private_only_push_menu = False
    self.mode = "view"
    self.overlay.set_color(_facade().NOTES_OVERLAY_COLOR)
    self.overlay.show("", centered=True)
    self.overlay.update(self._render_view())
    self.log_entry(
        "notes_mode.py__queue_approved_unpushed_push",
        branch=candidate.branch_name or "",
    )
    if self.job_coordinator is not None:
        self._execute_unpushed_push(candidate)
        return
    self._unpushed_push_thread_runner(
        lambda: self._execute_unpushed_push(candidate)
    )


def _impl_NotesPushMixin__execute_unpushed_push(self, candidate: UnpushedPushCandidate):
    """Push one hotkey or manual-review candidate (worker only).

    Prefers :attr:`job_coordinator` so the target shows as a
    ``Git push`` job in the bottom-right panel. Without a coordinator the
    push runs inline on the calling worker.

    Args:
        candidate: One branch authorized by a hotkey or manual review.
    """
    if self.job_coordinator is not None:
        self._enqueue_unpushed_push_job(candidate)
        return
    results = _facade().push_unpushed_repos(
        (candidate,),
        runner=self._unpushed_push_runner,
        logger=self.logger,
    )
    self._finish_unpushed_pushes((candidate,), results)


def _impl_NotesPushMixin__enqueue_unpushed_push_job(self, candidate: UnpushedPushCandidate):
    """Queue one branch's ``Git push`` job on the shared queue.

    The final job reports the result popup after the push completes.

    Args:
        candidate: One branch authorized by a hotkey or manual review.
    """
    coordinator = self.job_coordinator
    if coordinator is None:  # pragma: no cover - guarded by the caller
        return
    self.log_entry(
        "notes_mode.py__enqueue_unpushed_push_job",
        branch=candidate.branch_name or "",
    )

    def work(progress) -> None:
        """Run the selected branch push on the job worker."""
        progress(10, f"Pushing {candidate.job_label}…")
        pushed = _facade().push_unpushed_repos(
            (candidate,),
            runner=self._unpushed_push_runner,
            logger=self.logger,
        )
        ok = all(state for _path, state, _detail in pushed)
        progress(100, "Pushed" if ok else "Push failed")
        self._finish_unpushed_pushes((candidate,), pushed)
        if not ok:
            # Surface the failure on the job row (queue marks it red).
            raise RuntimeError(f"Push failed: {candidate.job_label}")

    coordinator.enqueue(
        kind=_facade().KIND_REPO_PUSH,
        label=candidate.job_label,
        work=work,
    )


def _impl_NotesPushMixin__finish_unpushed_pushes(self, candidates: tuple[UnpushedPushCandidate, ...] | list[UnpushedPushCandidate], results: Sequence[tuple[str, bool, str]]):
    """Report push results: cache refresh, logging, and the result popup.

    Args:
        candidates: Branches that were attempted (drives the result body).
        results: ``(candidate_key, ok, detail)`` rows from the push helper.
    """
    ok_count = sum(1 for _path, ok, _detail in results if ok)
    fail_count = len(results) - ok_count
    successful = {key for key, ok, _detail in results if ok}
    successful_paths = {
        candidate.repo_path
        for candidate in candidates
        if candidate.push_key in successful
    }
    for path in successful_paths:
        self._project_unpushed_cache.invalidate(path, recompute=True)
    self.log_entry(
        "notes_mode.py__unpushed_push_results",
        ok=ok_count,
        failed=fail_count,
        total=len(results),
    )
    body = _facade().format_push_result_body(candidates, results)
    # Prefer the dismissible green result popup (lists what was pushed).
    # Fall back to a short corner toast when notes mode is closed or no
    # confirm overlay is wired.
    if self.active and self.mode == "view":
        self._show_push_result_popup(body)
        try:
            self.overlay.update(self._render_view())
        except Exception as error:  # pragma: no cover - defensive UI boundary
            self.logger.warn(
                "notes_mode.py:unpushed_push_redraw", error=str(error)
            )
        return
    if fail_count == 0:
        self._notify_unpushed_push(
            f"Pushed unpushed branches ({ok_count} target(s))."
        )
    else:
        self._notify_unpushed_push(
            f"Push finished: {ok_count} ok, {fail_count} failed."
        )


