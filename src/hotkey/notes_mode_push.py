"""Push flow for repositories with unpushed commits, driven from the notes overlay.

The methods here cover one user gesture end to end: gathering the projects that
have unpushed commits, preparing and immediately queueing
the push jobs on the background job coordinator, and reporting the result. They
live on :class:`NotesPushMixin`, which
:class:`~src.hotkey.notes_mode.NotesModeController` inherits; they are written
against the controller's own attributes, so the mixin is a readability seam
rather than a standalone component.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Lock
from ..code_review.progress import ReviewPlan, patch_inventory, review_plan
from ..code_review.repository import LocalRange, local_range
from ..code_review.resume import saved_positions
from ..code_review.resume import ReviewStateStore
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

from .notes_mode_push_acc import _impl_NotesPushMixin__acc_candidate_is_vibe, _impl_NotesPushMixin__load_acc_session_review, _impl_NotesPushMixin__open_acc_review, _impl_NotesPushMixin__push_acc_reviewed_candidate, _impl_NotesPushMixin__record_acc_review, _impl_NotesPushMixin__save_acc_session_submission, _impl_NotesPushMixin__session_ranges, _impl_NotesPushMixin__submit_acc_session_submissions, _impl_NotesPushMixin_open_acc_session_review
from .notes_mode_push_exec import _impl_NotesPushMixin__candidate_requires_push_review, _impl_NotesPushMixin__current_unpushed_push_candidate, _impl_NotesPushMixin__enqueue_unpushed_push_job, _impl_NotesPushMixin__enter_unpushed_push_menu, _impl_NotesPushMixin__execute_unpushed_push, _impl_NotesPushMixin__finish_unpushed_pushes, _impl_NotesPushMixin__leave_unpushed_push_menu, _impl_NotesPushMixin__mark_unpushed_push_reviewed, _impl_NotesPushMixin__open_unpushed_push_review, _impl_NotesPushMixin__project_unpushed_rows_for_push, _impl_NotesPushMixin__push_reviewed_candidate, _impl_NotesPushMixin__queue_approved_unpushed_push, _impl_NotesPushMixin__return_from_unpushed_push_review, _impl_NotesPushMixin__start_unpushed_push, _impl_NotesPushMixin__unpushed_push_prepare_worker
from .notes_mode_push_result import _impl_NotesPushMixin__footer_primary_unpushed_cache, _impl_NotesPushMixin__local_unpushed_commit_total, _impl_NotesPushMixin__notify_unpushed_push, _impl_NotesPushMixin__public_unpushed_total, _impl_NotesPushMixin__show_push_result_popup, _impl_NotesPushMixin__unpushed_push_confirmation_line
from .notes_mode_push_review import _impl_NotesPushMixin__clear_failed_jobs_worker, _impl_NotesPushMixin__load_queued_reviews, _impl_NotesPushMixin__open_queued_patch, _impl_NotesPushMixin__publish_approved_patches, _impl_NotesPushMixin__publish_submissions, _impl_NotesPushMixin__resolve_empty_review_queue, _impl_NotesPushMixin__submit_queued_patch, _impl_NotesPushMixin_clear_failed_jobs, _impl_NotesPushMixin_open_queued_push_review
from .notes_mode_push_scan import _impl_NotesPushMixin__claim_unpushed_overview_scan, _impl_NotesPushMixin__open_unpushed_overview, _impl_NotesPushMixin__prefetch_unpushed_overview, _impl_NotesPushMixin__render_unpushed_overview, _impl_NotesPushMixin__schedule_unpushed_overview_scan
from .notes_mode_push_summary import review_summary



class NotesPushMixin:
    """Unpushed-commit push flow mixed into the notes controller."""

    _failed_clear_pending = False

    _publication_lock = Lock()

    _approved_patches: deque[UnpushedPushCandidate] | None = None

    def clear_failed_jobs(self):
        return _impl_NotesPushMixin_clear_failed_jobs(self)
    def _clear_failed_jobs_worker(self, paths: tuple[str, ...]):
        return _impl_NotesPushMixin__clear_failed_jobs_worker(self, paths)
    def open_queued_push_review(self):
        return _impl_NotesPushMixin_open_queued_push_review(self)
    def _load_queued_reviews(self, rows, token: int):
        return _impl_NotesPushMixin__load_queued_reviews(self, rows, token)
    def _resolve_empty_review_queue(self, rows):
        return _impl_NotesPushMixin__resolve_empty_review_queue(self, rows)
    def _open_queued_patch(self, candidates: ReviewPlan, total: int):
        return _impl_NotesPushMixin__open_queued_patch(self, candidates, total)
    def _submit_queued_patch(self, candidate, remaining, total: int):
        return _impl_NotesPushMixin__submit_queued_patch(self, candidate, remaining, total)
    def _publish_submissions(self, candidates):
        return _impl_NotesPushMixin__publish_submissions(self, candidates)
    def _publish_approved_patches(self):
        return _impl_NotesPushMixin__publish_approved_patches(self)
    def open_acc_session_review(self, outline_id: str):
        return _impl_NotesPushMixin_open_acc_session_review(self, outline_id)
    def _load_acc_session_review(self, outline_id: str, token: int):
        return _impl_NotesPushMixin__load_acc_session_review(self, outline_id, token)
    def _session_ranges(self, paths, candidates, *, runner=None):
        """Build eligible pushable and local-range entries in session worktree order.

        Parameters: self - Notes controller; paths - edited checkout paths;
            candidates - pushable session candidates; runner - optional Git subprocess runner.
        Returns: ordered tuple of eligible pushable or local ranges.
        """
        print(f"self={object.__repr__(self)} paths={len(paths)} candidates={len(candidates)} runner={runner}")
        result = _impl_NotesPushMixin__session_ranges(self, paths, candidates, runner=runner)
        print(len(result))
        return result
    def _acc_candidate_is_vibe(self, candidate: UnpushedPushCandidate | LocalRange):
        return _impl_NotesPushMixin__acc_candidate_is_vibe(self, candidate)
    def _open_acc_review(self, candidates: tuple[UnpushedPushCandidate | LocalRange, ...], tmux_name: str):
        return _impl_NotesPushMixin__open_acc_review(self, candidates, tmux_name)
    def _save_acc_session_submission(self, candidate: UnpushedPushCandidate):
        """Persist one delivery-backed CLI session submission before background publication.

        Parameters: self - Notes controller; candidate - eligible session candidate.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate.repo_path}")
        result = _impl_NotesPushMixin__save_acc_session_submission(self, candidate)
        print(result)
        return result
    def _submit_acc_session_submissions(self, candidates: tuple[UnpushedPushCandidate, ...]):
        """Queue background publication for skipped CLI session submissions.

        Parameters: self - Notes controller; candidates - saved session candidates.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidates={len(candidates)}")
        result = _impl_NotesPushMixin__submit_acc_session_submissions(self, candidates)
        print(result)
        return result
    def _record_acc_review(self, candidate: UnpushedPushCandidate):
        return _impl_NotesPushMixin__record_acc_review(self, candidate)
    def _push_acc_reviewed_candidate(self, candidate: UnpushedPushCandidate):
        return _impl_NotesPushMixin__push_acc_reviewed_candidate(self, candidate)
    def _open_unpushed_overview(self):
        return _impl_NotesPushMixin__open_unpushed_overview(self)
    def _prefetch_unpushed_overview(self):
        return _impl_NotesPushMixin__prefetch_unpushed_overview(self)
    def _claim_unpushed_overview_scan(self):
        return _impl_NotesPushMixin__claim_unpushed_overview_scan(self)
    def _schedule_unpushed_overview_scan(self, projects: tuple[tuple[str, str | None], ...], generation: int):
        return _impl_NotesPushMixin__schedule_unpushed_overview_scan(self, projects, generation)
    def _render_unpushed_overview(self):
        return _impl_NotesPushMixin__render_unpushed_overview(self)
    def _start_unpushed_push(self, *, private_only: bool=False):
        return _impl_NotesPushMixin__start_unpushed_push(self, private_only=private_only)
    def _project_unpushed_rows_for_push(self):
        return _impl_NotesPushMixin__project_unpushed_rows_for_push(self)
    def _unpushed_push_prepare_worker(self, progress: Callable[[int, str], None] | None=None, *, private_only: bool=False):
        return _impl_NotesPushMixin__unpushed_push_prepare_worker(self, progress, private_only=private_only)
    def _enter_unpushed_push_menu(self, candidates: Sequence[UnpushedPushCandidate], *, private_only: bool=False):
        return _impl_NotesPushMixin__enter_unpushed_push_menu(self, candidates, private_only=private_only)
    def _current_unpushed_push_candidate(self):
        return _impl_NotesPushMixin__current_unpushed_push_candidate(self)
    def _open_unpushed_push_review(self):
        return _impl_NotesPushMixin__open_unpushed_push_review(self)
    def _mark_unpushed_push_reviewed(self, candidate: UnpushedPushCandidate):
        return _impl_NotesPushMixin__mark_unpushed_push_reviewed(self, candidate)
    def _return_from_unpushed_push_review(self):
        return _impl_NotesPushMixin__return_from_unpushed_push_review(self)
    def _leave_unpushed_push_menu(self):
        return _impl_NotesPushMixin__leave_unpushed_push_menu(self)
    def _push_reviewed_candidate(self, candidate: UnpushedPushCandidate):
        return _impl_NotesPushMixin__push_reviewed_candidate(self, candidate)
    def _candidate_requires_push_review(self, candidate: UnpushedPushCandidate):
        return _impl_NotesPushMixin__candidate_requires_push_review(self, candidate)
    def _queue_approved_unpushed_push(self, candidate: UnpushedPushCandidate):
        return _impl_NotesPushMixin__queue_approved_unpushed_push(self, candidate)
    def _execute_unpushed_push(self, candidate: UnpushedPushCandidate):
        return _impl_NotesPushMixin__execute_unpushed_push(self, candidate)
    def _enqueue_unpushed_push_job(self, candidate: UnpushedPushCandidate):
        return _impl_NotesPushMixin__enqueue_unpushed_push_job(self, candidate)
    def _finish_unpushed_pushes(self, candidates: tuple[UnpushedPushCandidate, ...] | list[UnpushedPushCandidate], results: Sequence[tuple[str, bool, str]]):
        return _impl_NotesPushMixin__finish_unpushed_pushes(self, candidates, results)
    def _show_push_result_popup(self, body: str):
        return _impl_NotesPushMixin__show_push_result_popup(self, body)
    def _unpushed_push_confirmation_line(self):
        return _impl_NotesPushMixin__unpushed_push_confirmation_line(self)
    def _notify_unpushed_push(self, message: str):
        return _impl_NotesPushMixin__notify_unpushed_push(self, message)
    def _footer_primary_unpushed_cache(self):
        return _impl_NotesPushMixin__footer_primary_unpushed_cache(self)
    def _public_unpushed_total(self):
        return _impl_NotesPushMixin__public_unpushed_total(self)
    def _local_unpushed_commit_total(self):
        return _impl_NotesPushMixin__local_unpushed_commit_total(self)
