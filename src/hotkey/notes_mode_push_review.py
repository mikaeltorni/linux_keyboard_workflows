"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_push.py (SRP split): review.

The facade notes_mode_push.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from collections import deque
from dataclasses import replace
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Lock
from ..code_review.controller_skip_queue import QueueSkip
from ..code_review.progress import ReviewPlan, patch_inventory, review_plan
from ..code_review.local_range import LocalRange, local_range
from ..notes.stack_review_policy import stack_review_required
from ..code_review.resume import saved_positions
from ..code_review.state import ReviewStateStore
from ..notes.running_review_filter import live_published_sessions
from ..agent_monitor.published_status import edited_worktrees, read_published_snapshot, snapshot_is_fresh
from ..notes.git_scan_cache import scan_runner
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


def _impl_NotesPushMixin_clear_failed_jobs(self):
    """Schedule background cleanup of failed queue jobs and diverged push requests.

    Parameters: self - Notes controller sharing the jobs panel.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    panel = self.job_coordinator.panel if self.job_coordinator else None
    if panel is not None and not self._failed_clear_pending:
        self._failed_clear_pending = True
        paths = panel.failed_review_paths()
        self._unpushed_push_thread_runner(lambda: self._clear_failed_jobs_worker(paths))
    print(None)


def _impl_NotesPushMixin__clear_failed_jobs_worker(self, paths: tuple[str, ...]):
    """Delete failed diverged push requests and drop failed transient queue jobs.

    Parameters: self - Notes controller; paths - failed review-push repository paths.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} paths={paths}")
    try:
        panel = self.job_coordinator.panel if self.job_coordinator else None
        cleared = panel.clear_failed_queue_jobs() if panel is not None else 0
        for path in paths:
            try:
                removed = _facade().clear_failed_review_push_requests(path, runner=self._unpushed_push_runner)
                if panel is not None:
                    removed = not panel.sync_review_push(
                        path, runner=self._unpushed_push_runner, dismiss=True,
                    ) or removed
                cleared += int(removed)
            except Exception:
                continue
        if cleared:
            self._notify_unpushed_push(f"Cleared {cleared} failed job(s).")
        else:
            self._notify_unpushed_push("No failed jobs to clear.")
    finally:
        self._failed_clear_pending = False
    print(None)


def _impl_NotesPushMixin_open_queued_push_review(self):
    """Start the jobs indicator review without blocking input forwarding.

    Parameters: self - Notes controller sharing the jobs panel and reviewer.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    panel = self.job_coordinator.panel if self.job_coordinator else None
    reviewer = self.review_controller
    if (panel and reviewer and not self.active and not reviewer.active
            and not reviewer.preparing_open and self._approved_patches is None):
        rows = panel.review_order()
        token = reviewer.begin_scan("Checking queued reviews…")
        if token:
            self._unpushed_push_thread_runner(lambda: self._load_queued_reviews(rows, token))
    print(None)


def _impl_NotesPushMixin__load_queued_reviews(self, rows, token: int):
    """Collect every queued project's missing patches in panel order.

    Parameters: self - Notes controller; rows - immutable jobs captured at invocation;
        token - scan window opened by the click.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} rows={len(rows)} token={token}")
    reviewer = self.review_controller
    runner = scan_runner(self._unpushed_push_runner)
    try:
        panel = self.job_coordinator.panel
        panel.sync_review_batch(
            [path for path, job in rows if getattr(job, "review_destination", "")], runner=runner,
        )
        if not reviewer.scan_is_current(token):
            print(None)
            return
        # Refresh status, but never expand the clicked request or delivery set.
        current = dict(panel.review_order())
        rows = [(path, job) for path, job in rows if path in current]
        sessions = live_published_sessions()
        candidates = tuple(
            item for path, job in rows if getattr(current[path], "status", None) != _facade().STATUS_FAILED
            for item in _facade().queued_review_candidates(path, snapshot=job, sessions=sessions, runner=runner)
        )
        if not reviewer.scan_is_current(token):
            pass  # The user cancelled; leave the queue untouched.
        elif candidates:
            warnings = [
                f"{_facade().Path(path).name}: {current[path].message}" for path, _ in rows
                if getattr(current[path], "status", None) == _facade().STATUS_FAILED
                or "conflict" in getattr(current[path], "message", "").lower()
                or "refresh failed" in getattr(current[path], "message", "").lower()
            ]
            if warnings:
                self._notify_unpushed_push("Review warnings — " + _facade().review_summary(warnings))
            plans = _facade().review_plan(candidates, runner, sessions)
            if not self.active and reviewer.claim_scan(token):
                self._batch_submissions = {}
                self._open_queued_patch(plans, len(plans))
        else:
            self._notify_unpushed_push(self._resolve_empty_review_queue(rows))
    finally:
        reviewer.cancel_scan(token)
    print(None)


def _impl_NotesPushMixin__resolve_empty_review_queue(self, rows):
    """Advance ready pushes and summarize why no patches are open for review.

    Parameters: self - Notes controller; rows - queued panel rows captured at invocation.
    Returns: user-facing status summary explaining published or blocked repositories.
    """
    print(f"self={object.__repr__(self)} rows={rows}")
    panel = self.job_coordinator.panel if self.job_coordinator else None
    parts = []
    for path, job in rows:
        try:
            if job.review_requests and job.status != _facade().STATUS_FAILED and _facade().advance_review_push_queue(
                path, allowed=job.review_requests, runner=self._unpushed_push_runner,
            ):
                parts.append(f"Published {_facade().Path(path).name}")
            if panel is not None:
                if job.review_requests and job.status != _facade().STATUS_FAILED:
                    panel.sync_review_push(path, runner=self._unpushed_push_runner)
                updated = panel.review_push_jobs.get(path)
                if updated:
                    parts.append(f"{_facade().Path(path).name}: {updated.message}")
        except Exception:
            parts.append(f"Could not check {_facade().Path(path).name}")
    result = _facade().review_summary(parts) if parts else "No queued patches are ready for review."
    print(result)
    return result


def _impl_NotesPushMixin__open_queued_patch(self, candidates: ReviewPlan, total: int):
    """Open one committed diff and advance only after explicit submission.

    Parameters: self - Notes controller; candidates - remaining session plans; total - original group count.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidates={len(candidates)} total={total}")
    reviewer = self.review_controller
    # Continuations run inside the current review's submission callback.
    continuing = len(candidates) < total
    if candidates and not self.active and (continuing or not reviewer.active) and not reviewer.preparing_open:
        plan = candidates[0]
        current, following = plan.select(0)
        reviewer.open_for_unpushed_project(
            current, following=following, session_plan=plan,
            batch_position=(total - len(candidates) + 1, total),
            on_reviewed=lambda item: None, on_close=lambda: None,
            save_submission=lambda item: _facade().request_review_push(item, publish=False, runner=self._unpushed_push_runner),
            on_push=lambda item: self._submit_queued_patch(item, candidates, total),
            queue_skip=QueueSkip(
                # Submitted patches leave their live plan, so only queued work remains.
                remaining=lambda: tuple(patch.candidate for item in candidates for patch in item.patches),
                submit=self._publish_submissions,
            ),
        )
    print(None)


def _impl_NotesPushMixin__submit_queued_patch(self, candidate, remaining, total: int):
    """Queue an approval in submission order and advance the visible review immediately.

    Parameters: self - Notes controller; candidate - approved patch; remaining - current and later sessions; total - original group count.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate.repo_path} remaining={len(remaining)} total={total}")
    self._publish_submissions((candidate,))
    if len(remaining[0].patches) == 1:
        self._open_queued_patch(remaining[1:], total)
    print(None)


def _impl_NotesPushMixin__publish_submissions(self, candidates):
    """Hand saved approvals to the single publication worker in order.

    Parameters: self - Notes controller; candidates - approved patches with saved requests.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidates={len(candidates)}")
    with self._publication_lock:
        start_worker = self._approved_patches is None
        if start_worker:
            self._approved_patches = _facade().deque()
        for candidate in candidates:
            # A session may submit a later tip before another CLI clears its blocker.
            # Only replay heads actually saved in this click, never newer requests.
            if candidate.queued_request_heads is not None:
                saved = self._batch_submissions.setdefault(candidate.delivery_repo, [])
                candidate = replace(candidate, queued_request_heads=(*candidate.queued_request_heads, *saved))
                saved.append(candidate.review_head)
            self._approved_patches.append(candidate)
    if start_worker:
        self._unpushed_push_thread_runner(self._publish_approved_patches)
    print(None)


def _impl_NotesPushMixin__publish_approved_patches(self):
    """Serialize Git and panel updates without holding the submission lock during I/O.

    Parameters: self - Notes controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    while True:
        with self._publication_lock:
            if not self._approved_patches:
                self._approved_patches = None
                break
            candidate = self._approved_patches.popleft()
        try:
            detail = _facade().advance_saved_submission(candidate, runner=self._unpushed_push_runner)
            self._notify_unpushed_push(detail)
            self.job_coordinator.panel.sync_review_push(candidate.delivery_repo)
        except Exception as error:
            self._notify_unpushed_push(f"Review update failed for {candidate.project_name}: {error}")
    print(None)


