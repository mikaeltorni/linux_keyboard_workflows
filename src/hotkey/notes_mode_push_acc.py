"""Sibling module of src/hotkey/notes_mode_push.py (SRP split): acc.

The facade notes_mode_push.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
import subprocess
from threading import Lock
from .. import native
from ..code_review.controller_skip_session import SessionSkip
from ..code_review.progress import ReviewPlan, patch_inventory, review_plan
from ..code_review.repository import LocalRange, local_range
from ..code_review.resume import saved_positions
from ..code_review.resume import ReviewStateStore
from ..code_review.session_review import SessionPatch, SessionReview
from ..agent_monitor.published_status import edited_worktrees, read_published_snapshot, snapshot_is_fresh
from ..notes.git_scan_cache import scan_runner
from ..notes.default_branch_review import (
    approval_prefix,
    approved_default_reviews,
    read_default_branch,
    record_default_review,
)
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
    _run_git,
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

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_mode_push")


def _impl_NotesPushMixin_open_acc_session_review(self, outline_id: str):
    """Schedule committed-change review for one tracked ACC terminal.

    Parameters: self - notes controller; outline_id - frame identity from ACC.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} outline_id={outline_id}")
    reviewer = self.review_controller
    if not self.active and reviewer is not None and not reviewer.active:
        token = reviewer.begin_scan("Checking this terminal's commits…")
        if token:
            self._unpushed_push_thread_runner(lambda: self._load_acc_session_review(outline_id, token))
    print(None)


def _impl_NotesPushMixin__load_acc_session_review(self, outline_id: str, token: int):
    """Resolve the ACC frame and prepare its eligible committed diffs.

    Parameters: self - notes controller; outline_id - frame identity from ACC;
        token - scan window opened by the click.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} outline_id={outline_id} token={token}")
    reviewer = self.review_controller
    runner = scan_runner(self._unpushed_push_runner)
    try:
        snapshot = _facade().read_published_snapshot()
        matches = [
            row for row in snapshot.get("entries", ())
            if isinstance(row, dict) and row.get("tmux_name")
            and outline_id == (row.get("note_id") or row["tmux_name"])
        ] if _facade().snapshot_is_fresh(snapshot) else []
        if len(matches) == 1:
            paths = _facade().edited_worktrees(matches[0])
            if not paths:
                self._notify_unpushed_push("No edited worktrees recorded for this session.")
                print(None)
                return
            candidates = _facade().build_session_review_candidates(
                paths, runner=runner, exact_checkout=True,
            )
            eligible = self._session_ranges(paths, candidates, runner=runner)
            if self.active or not reviewer.claim_scan(token):
                pass  # Cancelled, or Notes took the keyboard while Git was read.
            elif eligible:
                self._open_acc_review(eligible, matches[0]["tmux_name"])
            elif not candidates:
                # An edited task can have a diff without its own push destination.
                name = matches[0]["tmux_name"]
                reviewer.open_for_title(name, tmux_name=name, source="badge")
            else:
                reviewer.close()
                self._notify_unpushed_push("No outgoing commits with a push target outside vibe mode.")
    finally:
        reviewer.cancel_scan(token)
    print(None)


def _local_range_reviewed(item: LocalRange, runner) -> bool:
    """Check whether a read-only local range is already covered by a Git review approval.

    Parameters: item - pinned local range; runner - Git subprocess runner.
    Returns: True when the primary repository holds a verified approval ref covering review_head.
    """
    print(f"item={item.repo_path} runner={runner}")
    reviewed = False
    try:
        if item.review_head and _facade().Path(item.repo_path).is_dir():
            primary = _facade().primary_review_checkout(item.repo_path, runner=runner)
            default = read_default_branch(primary, runner=runner) if primary else None
            if default is not None:
                approved = approved_default_reviews(default, runner=runner)
                if approved:
                    if item.review_head in approved:
                        reviewed = True
                    else:
                        prefix = approval_prefix(default)
                        containing = _run_git(
                            runner, primary,
                            ["for-each-ref", "--format=%(objectname)", "--contains", item.review_head, prefix],
                        ).splitlines()
                        reviewed = any(oid in approved for oid in containing)
    except (OSError, ValueError, subprocess.SubprocessError):
        reviewed = False
    print(reviewed)
    return reviewed


def _impl_NotesPushMixin__session_ranges(self, paths, candidates, *, runner=None):
    """Keep session order and include verifiable local ranges without enabling pushes.
    Parameters: self - Notes controller; paths - exact ACC edit scope; candidates - pushable ranges;
        runner - optional Git subprocess runner for checking existing approvals.
    Returns: eligible committed reviews for this CLI.
    """
    print(f"self={object.__repr__(self)} paths={paths} candidates={len(candidates)} runner={runner}")
    git_runner = runner or self._unpushed_push_runner
    by_path = {item.repo_path: item for item in candidates}
    ranges = []
    for path in paths:
        item = by_path.get(path)
        if item is None and len(paths) > 1:
            item = _facade().local_range(path)
            if isinstance(item, _facade().LocalRange) and not item.delivery_already_reviewed:
                if _local_range_reviewed(item, git_runner):
                    item = replace(item, delivery_already_reviewed=True)
        if item is None:
            continue
        if (getattr(item, "delivery_repo", "") or
                (isinstance(item, _facade().LocalRange) and native.call("stack_required", text=str(path or ""))) or
                not self._acc_candidate_is_vibe(item)):
            ranges.append(item)
    result = tuple(ranges)
    print([item.repo_path for item in result])
    return result


def _impl_NotesPushMixin__acc_candidate_is_vibe(self, candidate: UnpushedPushCandidate | LocalRange):
    """Read the repository's current vibe preference without touching Notes data.

    Parameters: self - notes controller; candidate - selected repository branch.
    Returns: whether all project tags for that repository enable vibe mode.
    """
    print(f"self={object.__repr__(self)} candidate={candidate.repo_path}")
    repo = _facade().primary_review_checkout(candidate.repo_path, runner=self._unpushed_push_runner)
    matches = [
        project for project in _facade().read_projects_safe(self.store)
        if project.path and str(_facade().Path(project.path).expanduser().resolve()) == repo
    ]
    result = bool(matches) and all(project.vibe for project in matches)
    print(result)
    return result


def _impl_NotesPushMixin__open_acc_review(self, candidates: tuple[UnpushedPushCandidate | LocalRange, ...], tmux_name: str):
    """Open the eligible session branches in one review overlay.

    Parameters: self - notes controller; candidates - eligible pinned session patches; tmux_name - originating terminal.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidates={len(candidates)} {tmux_name=}")
    runner = scan_runner(self._unpushed_push_runner)
    plan = _facade().SessionReview([
        _facade().SessionPatch(item, *_facade().patch_inventory(item, runner))
        for item in candidates
    ], tmux_name=tmux_name)
    if candidates and not self.active and not self.review_controller.active:
        store = getattr(self.review_controller, "state_store", None)
        if isinstance(store, _facade().ReviewStateStore):
            plan.resume(_facade().saved_positions(store, "push"))
        current, following = plan.select(0)
        self.review_controller.open_for_unpushed_project(
            current, following=following,
            session_plan=plan,
            on_push=lambda item: self._unpushed_push_thread_runner(
                lambda: self._push_acc_reviewed_candidate(item)
            ),
            on_reviewed=self._record_acc_review,
            on_close=lambda: None,
            save_submission=self._save_acc_session_submission,
            session_skip=SessionSkip(
                submit=self._submit_acc_session_submissions,
                advance=lambda: None,
            ),
        )
    print(None)


def _impl_NotesPushMixin__save_acc_session_submission(self, candidate: UnpushedPushCandidate):
    """Persist approval and push request locally for delivery-backed CLI patches.

    Parameters: self - Notes controller; candidate - eligible session candidate.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate.repo_path}")
    if getattr(candidate, "delivery_repo", ""):
        _facade().request_review_push(candidate, publish=False, runner=self._unpushed_push_runner)
    print(None)


def _impl_NotesPushMixin__submit_acc_session_submissions(self, candidates: tuple[UnpushedPushCandidate, ...]):
    """Publish skipped CLI session submissions sequentially without blocking the review UI.

    Parameters: self - Notes controller; candidates - saved delivery and direct branch candidates.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidates={len(candidates)}")
    delivery = tuple(item for item in candidates if getattr(item, "delivery_repo", ""))
    direct = tuple(item for item in candidates if not getattr(item, "delivery_repo", ""))
    if delivery:
        self._publish_submissions(delivery)
    if direct:
        def publish_direct() -> None:
            """Push direct session branches in order on one background worker.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            for item in direct:
                self._push_acc_reviewed_candidate(item)
            print(None)

        self._unpushed_push_thread_runner(publish_direct)
    print(None)


def _impl_NotesPushMixin__record_acc_review(self, candidate: UnpushedPushCandidate):
    """Save completion and wake any previously requested push.

    Parameters: self - Notes controller; candidate - completed committed review.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate}")

    def work() -> None:
        """Record the exact approval and recheck queued requests.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        if _facade().record_default_review(candidate, runner=self._unpushed_push_runner):
            published = _facade().advance_review_push_queue(candidate.delivery_repo, runner=self._unpushed_push_runner)
            if published:
                self._notify_unpushed_push(f"Published queued review to {candidate.display_target}")
            refresh = getattr(self.review_controller, "refresh_queued_review_hint", None)
            if refresh is not None:
                refresh(candidate.delivery_repo, published=bool(published), runner=self._unpushed_push_runner)
        print(None)

    if getattr(candidate, "delivery_head", ""):
        self._unpushed_push_thread_runner(work)
    print(None)


def _impl_NotesPushMixin__push_acc_reviewed_candidate(self, candidate: UnpushedPushCandidate):
    """Recheck vibe mode and publish one explicitly approved session branch.

    Parameters: self - notes controller; candidate - approved commit and destination.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate}")
    if getattr(candidate, "delivery_repo", ""):
        try:
            detail = _facade().request_review_push(candidate, runner=self._unpushed_push_runner)
        except RuntimeError as error:
            detail = str(error)
        refresh = getattr(self.review_controller, "refresh_queued_review_hint", None)
        if (
            refresh is not None and getattr(self.review_controller, "queued_review_hint", None) is not None
            and detail.startswith("Queued")
        ):
            refresh(candidate.delivery_repo, waiting=detail, runner=self._unpushed_push_runner)
        else:
            self._notify_unpushed_push(detail)
        print(None)
        return
    if self._acc_candidate_is_vibe(candidate):
        results = [(candidate.push_key, False, "Vibe mode was enabled during review.")]
    else:
        results = _facade().push_session_review_candidate(candidate, runner=self._unpushed_push_runner)
    self._finish_unpushed_pushes((candidate,), results)
    print(None)


