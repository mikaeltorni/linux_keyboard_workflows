"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): prepare.

The facade controller.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import bisect
from collections import deque
from dataclasses import dataclass, replace
from functools import partial
import re
import subprocess
import threading
from pathlib import Path
from typing import Callable
from evdev import ecodes
from ..notes.default_branch_review import approved_session_delivery, record_default_review
from ..notes.default_review_queue import (
    advance_review_push_queue, next_queued_review, request_review_push,
)
from ..notes.project_unpushed import (
    UnpushedPushCandidate, build_session_review_candidates, build_unpushed_push_plan,
    compute_unpushed_count, push_unpushed_repos,
)
from ..notes.job_panel import JobCoordinator
from ..notes.job_queue import KIND_TASK_COMPLETE, KIND_REPO_PUSH
from ..notes.stack_review_policy import stack_review_required
from ..overlay.review_button import (
    CODE_REVIEW_OVERLAY_COLOR, DECLINE_BUTTON, EDITOR_BUTTON, REVIEW_FOOTER,
    review_frame, review_inset,
)
from ..overlay.notes_display import (
    REVIEW_ADDED_ROW_MARKER,
    REVIEW_CONTEXT_ROW_MARKER,
    REVIEW_HUNK_ROW_MARKER,
    REVIEW_REMOVED_ROW_MARKER,
    display_width_cut,
    format_review_map_text,
    text_display_width,
)
from . import editor_changes
from .decline import decline_file
from .progress import Totals, already_reviewed, external_summary, progress_row
from .session_review import SessionReview
from .local_range import LocalRange
from .session_completion import save_requests, SessionDelivery
from .completion_scope import CompletionScope, SummaryAction, advance_summary, completion_label, settled
from .dismissed_merge import apply_close_dismissal
from .worktree_sidebar import close_prompt, empty_review_frame, presentation_style, worktree_rows
from .commit_message import OpenRouterCommitMessageGenerator
from .review_monitor import ReviewTarget, probe_review_target
from .models import (
    DiffFile,
    DiffLine,
    ReviewPosition,
    ReviewSession,
    ReviewWorkspace,
    WorktreeInfo,
)
from .repository import CompletionReviewUnavailableError, GitReviewRepository, WorktreeChangedError
from .sessions import match_note_ids_for_agent_title, match_sessions_for_title
from .progress import walkthrough_range
from .state import ReviewStateStore
from .resume import initial_target, matching_position, saved_positions

import importlib as _importlib


def _facade():
    """Return the facade module code_review.controller (lazy import avoids a cycle).

    Parameters: none.
    Returns: the code_review.controller module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'controller')

from .controller_constants import RouteDecision


def _impl_CodeReviewController__probe_review_target(self):
    """Cache the review monitor target for placement and the row budget.

    Parameters: self - review controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    try:
        target = _facade().probe_review_target(logger=self.logger)
    except Exception as error:
        # Placement is optional. Keep the last target so a failed refresh
        # cannot strand the review worker with keyboard input bypassed.
        self._log("review_target_failed", level="warn", error=type(error).__name__)
        print(None)
        return
    with self._lock:
        self._review_target = target
        # A failed probe keeps the last known height (falling back to
        # MAX_VISIBLE_DIFF_ROWS only when no probe ever succeeded).
        if target.geometry is not None:
            self._screen_height_px = target.geometry[3]
    self._log(
        "review_target_probed",
        mode=target.mode,
        monitor_source=target.source,
        geometry=target.geometry,
        anchor=target.anchor_center,
    )
    print(None)


def _impl_CodeReviewController__queue_open(self, prepare: Callable[[], Callable[[int], RouteDecision]], *, on_close: Callable[[], object] | None=None):
    """Queue the latest review preparation without waiting for its data.

    Parameters: self - review controller; prepare - worker operation returning
        an in-memory state update; on_close - optional underlying view restoration.
    Returns: a decision swallowing the review shortcut.
    """
    print(f"self={object.__repr__(self)} prepare={prepare} on_close={on_close}")
    with self._lock:
        self._cancel_vibe_result_timer()
        self._generation += 1
        self._edits = self._baseline = None
        self.pending_completion = None
        self._open_request = (self._generation, prepare)
        self.preparing_open = True
        self.active = True
        self.loading = True
        self._push_review = False
        self._completion_on_close = on_close
        start_worker = not self._open_worker_running
        self._open_worker_running = True
        if self.review_sessions_ready is not None and not self.review_sessions_ready.is_set():
            self._present(reopen=True)
    if start_worker:
        self._submit(self._prepare_open_requests, name="phrase-automation-review-open")
    result = (False, None, None)
    print(result)
    return result


def _impl_CodeReviewController__prepare_window_action(self, sessions: list[ReviewSession], title: str, note_ids: list[str], action: str, tmux_name: str):
    """Determine off-thread whether an exact console action requires review.

    Parameters: self - review controller; sessions - resolved session matches;
        title - console title; note_ids - linked note identities;
        action - requested note operation; tmux_name - exact hovered target if supplied.
    Returns: an operation that opens review or the ordinary confirmation.
    """
    print(f"self={object.__repr__(self)} sessions={sessions} title={title} note_ids={note_ids} action={action} tmux_name={tmux_name}")
    if any(session.review_worktrees is not None or _facade()._session_requires_stack_review(session)
                   for session in sessions):
        result = _facade().partial(
            self._open_scoped, sessions=sessions if len(sessions) == 1 else [],
            origin="kitty_title", empty_message="Select one exact ACC session to review and close.",
            required_close=True, window_action=action,
            box_center=None if tmux_name else self._read_focused_window_center(),
        )
    else:
        result = _facade().partial(
            self._vibe_confirm_matched_sessions, sessions=sessions, title=title,
            note_ids=note_ids, action=action,
            center=None if tmux_name else self._read_focused_window_center(),
        )
    print(result)
    return result


def _impl_CodeReviewController__queue_initial_load(self, *, resume: bool=True, summary_action: SummaryAction='auto'):
    """Load the selected worktree and restore safe navigation state on a worker.

    Parameters: self - review controller with the selected sessions; resume - select last active checkout;
        summary_action - traverse automatically, browse a checkout or continue after rechecking it.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} resume={resume} summary_action={summary_action}")
    scope = self._scope if resume and self._multiple_cli_worktrees() else None
    self._completion_without_review = False
    self._generation += 1
    generation = self._generation
    sessions = tuple(self.sessions)
    completion_review = self._completion_review
    required_close = self._required_close

    def work() -> None:
        """Load the intended checkout for this review generation.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        positions = _facade().saved_positions(self.state_store, "task" if completion_review else "working")
        if required_close:
            positions = tuple(item for item in positions if item.mode)
        session_index, requested = _facade().initial_target(sessions, positions if resume else (), completion_review)
        paths = sessions[session_index].review_worktrees or ()
        siblings = tuple(path for path in paths if path != str(requested)) if scope else ()
        try:
            workspace = self._load_selected_review(requested, completion_review, required_close)
        except Exception as error:
            self._apply_load_error(generation, error)
            if scope:
                self._scan_scope_files(scope, siblings, positions, required_close)
            print(None)
            return
        # A settled first checkout can bypass navigation only after we know
        # whether the whole scope is settled. Pending diffs display immediately.
        scan_first = required_close and _facade().settled(workspace) and not workspace.external_delta
        if scope and scan_first:
            self._scan_scope_files(scope, siblings, positions, required_close)
        self._apply_workspace(
            generation,
            requested,
            workspace,
            restore=_facade().matching_position(positions, workspace),
            session_index=session_index,
            continue_published=_facade().advance_summary(workspace, summary_action),
            selected=summary_action == "browse",
        )
        if scope and not scan_first:
            self._scan_scope_files(scope, siblings, positions, required_close)
        print(None)

    self._submit(work, name="phrase-automation-review-initial-load")
    print(None)


def _impl_CodeReviewController__queue_load(self, path: str | Path):
    """Load the selected checkout on a worker.

    Parameters: self - review controller; path - target checkout.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} path={path}")
    self._completion_without_review = False
    self._generation += 1
    generation = self._generation
    completion_review = self._completion_review
    required_close = self._required_close

    def work() -> None:
        """Run the scheduled review operation away from the input thread.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        positions = _facade().saved_positions(self.state_store, "task" if completion_review else "working")
        requested = _facade().Path(path).resolve()
        try:
            workspace = self._load_selected_review(requested, completion_review, required_close)
        except Exception as error:  # worker boundary; error is surfaced in UI/log
            self._apply_load_error(generation, error)
            print(None)
            return
        self._apply_workspace(
            generation, requested, workspace, restore=_facade().matching_position(positions, workspace),
        )
        print(None)

    self._submit(work, name="phrase-automation-review-load")
    print(None)


def _impl_CodeReviewController__queue_unpushed_load(self, candidate: UnpushedPushCandidate | LocalRange):
    """Load a pinned outgoing or local branch diff on a background worker.

    Parameters: self - review controller; candidate - selected committed review range.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate.repo_path}")
    self._completion_without_review = False
    self._generation += 1
    generation = self._generation

    def work() -> None:
        """Load and publish the reviewed commit range.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        try:
            requested = _facade().Path(candidate.repo_path).resolve()
            base, head, count = walkthrough_range(candidate)
            ref = {"head_ref": head} if head else {}
            workspace = self.repository.load_unpushed_workspace(
                requested,
                branch=candidate.branch_name,
                base_ref=base,
                **ref,
            )
            if getattr(candidate, "walkthrough", None):
                workspace = replace(workspace, local_commits=count)
        except Exception as error:
            self._apply_load_error(generation, error)
            print(None)
            return
        positions = _facade().saved_positions(self.state_store, "push")
        self._apply_workspace(
            generation, requested, workspace, restore=_facade().matching_position(positions, workspace),
        )
        print(None)

    self._submit(work, name="phrase-automation-push-review-load")
    print(None)


def _impl_CodeReviewController__queue_side_push(self, candidate: UnpushedPushCandidate):
    """Queue an explicitly approved checkout on the shared corner job panel.

    Parameters: self - review controller; candidate - explicitly approved checkout or delivery.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate}")
    coordinator = self.job_coordinator
    if coordinator is None:
        print(None)
        return

    def work(progress) -> None:
        """Publish the explicitly approved target.

        Parameters: progress - progress reporting callback.
        Returns: None.
        """
        print(f"progress={progress}")
        progress(10, f"Pushing {candidate.identity}…")
        if candidate.delivery_repo:
            detail = _facade().request_review_push(candidate)
            progress(100, detail)
            if detail.startswith("Queued"):
                self.refresh_queued_review_hint(candidate.delivery_repo, waiting=detail, announce=False)
            print(None)
            return
        results = _facade().push_unpushed_repos((candidate,), logger=self.logger)
        if not results or not all(ok for _path, ok, _detail in results):
            detail = next((detail for _path, ok, detail in results if not ok), "No push result")
            raise RuntimeError(detail)
        progress(100, "Pushed; task remains in progress")
        self._log("side_push_done", path=candidate.repo_path)
        print(None)

    def enqueue() -> None:
        """Post the approved push to the background job coordinator.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        try:
            coordinator.enqueue(kind=_facade().KIND_REPO_PUSH, label=candidate.identity, work=work)
            self._log("side_push_queued", path=candidate.repo_path)
        except Exception as error:
            self._log("side_push_enqueue_failed", error=str(error), level="warn")
        print(None)

    self._submit(enqueue, name="phrase-automation-side-push-enqueue")
    print(None)


def _impl_CodeReviewController__push_review_ready(self):
    """Return whether the visible committed diff has been fully reviewed."""
    if self.loading or self._push_candidate is None or self.workspace is None:
        return False
    return not self.workspace.files or self.confirm_accept


def _impl_CodeReviewController__push_from_close_confirmation(self, candidate: UnpushedPushCandidate, *, close_after: bool=False):
    """Submit a reviewed delivery or show the exact patch for approval.

    Parameters: self - active review controller; candidate - pinned delivery;
        close_after - complete the original task when the request is saved.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate} close_after={close_after}")
    if not self._close_push_reviewed:
        self._open_close_side_review(candidate, close_after=close_after)
    elif close_after:
        session = self.sessions[self.session_index]
        self._queue_note_completion(
            [session.note_id], session.task_description or session.project_name,
            tmux_name=session.tmux_name, push_candidate=candidate,
        )
    else:
        self._queue_side_push(candidate)
    print(None)


def _impl_CodeReviewController__queue_note_completion(self, note_ids: list[str], display: str, *, tmux_name: str='', push_candidate: UnpushedPushCandidate | SessionDelivery | None=None):
    """Release review input and enqueue confirmed notes in the shared panel.

    Called with the controller lock held. Enqueue/panel I/O runs on a
    worker. Jobs capture only their note ids and never repaint or reset a
    later review. Duplicate confirmations share the existing in-flight job.

    Parameters: self - review controller; note_ids - confirmed notes;
        display - job label; tmux_name - captured reviewed terminal, if known;
        push_candidate - approved delivery or session group to persist before closing.
    Returns: key routing decision after scheduling completion.
    """
    print(f"self={object.__repr__(self)} note_ids={note_ids} display=<redacted> tmux_name={tmux_name} push_candidate={object.__repr__(push_candidate) if push_candidate else None}")
    coordinator = self.job_coordinator
    assert coordinator is not None
    pending = [note_id for note_id in dict.fromkeys(note_ids) if (note_id or tmux_name) not in self._completion_jobs]
    self._completion_jobs.update(note_id or tmux_name for note_id in pending)
    self.pending_completion = None
    self.pending_vibe_complete = None
    self.accepting = False
    if self.active:
        self.close()

    def enqueue() -> None:
        """Enqueue each confirmed note without waiting on the input thread.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        for note_id in pending:
            def work(progress, target=note_id) -> None:
                """Complete one note and close its chosen session.

                Parameters: progress - progress callback; target - confirmed note.
                Returns: None.
                """
                print(f"progress={progress} target={target}")
                try:
                    requests = save_requests(push_candidate, _facade().request_review_push)
                    if target:
                        progress(10, "Backing up notes and moving task to Done…")
                        if not self._apply_confirmed_note(_facade().WINDOW_ACTION_COMPLETE, target, tmux_name):
                            raise RuntimeError("Task is no longer in In Progress")
                    elif not self.close_session(tmux_name):
                        raise RuntimeError("The reviewed session could not be closed")
                    self._log("completion_job_done", note_id=target, tmux_name=tmux_name)
                    for primary, waiting in requests.items():
                        published = _facade().advance_review_push_queue(primary)
                        self.refresh_queued_review_hint(primary, waiting="" if published else waiting, announce=False)
                    progress(100, "Moved to Done" if target else "Session closed")
                finally:
                    with self._lock:
                        self._completion_jobs.discard(target or tmux_name)
                print(None)

            try:
                coordinator.enqueue(kind=_facade().KIND_TASK_COMPLETE, label=display, work=work)
            except Exception as error:
                with self._lock:
                    self._completion_jobs.discard(note_id or tmux_name)
                self._log("completion_enqueue_failed", note_id=note_id, error=str(error), level="warn")
        print(None)

    self._submit(enqueue, name="phrase-automation-review-queue-completion")
    self._log("completion_jobs_requested", count=len(pending))
    print(False, None, None)
    return False, None, None


def _impl_CodeReviewController__present(self, *, visible: bool=True, reopen: bool=False, vibe_confirm: bool=False, after: Callable[[], object] | None=None):
    """Queue the latest overlay frame without flushing on the hotkey thread.

    Parameters: self - review controller; visible - show or hide the overlay;
        reopen - force first-frame setup; vibe_confirm - use confirmation chrome;
        after - callback invoked after the overlay is hidden.
    Returns: None.

    The full-screen review centres on the resolved review monitor when the
    default or explicit vertical mode selects a detected vertical monitor;
    otherwise the overlay helper keeps its primary-monitor placement. The
    compact close box instead uses the place the close was started from.
    """
    print(f"self={object.__repr__(self)} visible={visible} reopen={reopen} vibe_confirm={vibe_confirm} after={after}")
    if self._scan_handoff and visible:
        # The scan already shows this window; repaint it instead of blanking it.
        reopen = reopen and vibe_confirm
        self._scan_handoff = False
    self._presentation_generation += 1
    generation = self._presentation_generation
    use_vibe = bool(vibe_confirm or self._vibe_confirm_ui)
    box_center = self._vibe_confirm_center
    target = self._review_target
    review_center = target.anchor_center if target is not None else None
    action_color = _facade().WINDOW_NOTE_ACTION_SPECS[self._window_action].color

    def work() -> None:
        """Apply this frame and release the presentation lock before callbacks.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        with self._presentation_lock:
            with self._lock:
                if generation != self._presentation_generation:
                    print(None)
                    return
                text = self._render() if visible else ""
                color, refresh = _facade().presentation_style(
                    text, self._presented_color, required=self._required_close, confirming=use_vibe, action_color=action_color,
                )
            compact = color != CODE_REVIEW_OVERLAY_COLOR
            # A close box without a known origin stays where its review was.
            center = box_center if use_vibe or (compact and box_center is not None) else review_center
            if not visible:
                self._overlay_presented = False
                self.overlay.hide()
                self.overlay.set_color(None)
            else:
                if reopen:
                    self._overlay_presented = False
                if not self._overlay_presented:
                    if center is not None and hasattr(self.overlay, "set_center_at"):
                        self.overlay.set_center_at(center[0], center[1])
                    self.overlay.set_color(color)
                    self.overlay.show("", centered=True)
                    self._overlay_presented = True
                elif refresh and center is None and self._presented_center is not None:
                    # Only hiding drops the helper's anchor, so the primary monitor applies again.
                    self.overlay.hide()
                    self.overlay.set_color(color)
                    self.overlay.show("", centered=True)
                elif refresh:
                    self.overlay.set_color(color)
                    if center is not None and hasattr(self.overlay, "set_center_at"):
                        self.overlay.set_center_at(center[0], center[1])
                self._presented_color = color
                self._presented_center = center
                self.overlay.update(text)
        if not visible and after is not None:
            after()
        print(None)

    if self.submit is not None:
        self._submit(work, name="phrase-automation-review-overlay")
        print(None)
        return
    barrier = bool(not visible or reopen or after is not None)
    self._queue_presentation(work, barrier=barrier)
    print(None)


def _impl_CodeReviewController__presentation_loop(self):
    """Drain coalesced overlay frames on the controller's sole UI worker."""
    while True:
        with self._presentation_condition:
            while not self._presentation_queue:
                self._presentation_condition.wait()
            work, _barrier = self._presentation_queue.popleft()
        try:
            work()
        except Exception as error:  # overlay boundary must not kill input
            self._log("presentation_failed", error=str(error), level="warn")


