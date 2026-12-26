"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): apply.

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
from .completion_scope import CompletionScope, SummaryAction, advance_summary, completion_label, settled
from .dismissed_merge import apply_close_dismissal
from .inline_delivery import delivery_diff, is_push_copy
from .target_resolver import target_resolver
from .review_map import sibling_rows
from .worktree_scroll import requested_offset
from .worktree_sidebar import (
    close_prompt, empty_review_frame, presentation_style, session_worktree_features, worktree_rows,
)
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
from .resume import ReviewStateStore
from .resume import initial_target, matching_position, saved_positions

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "controller")

from .controller_constants import RouteDecision


def _impl_CodeReviewController_close(self):
    """Cancel preparation or save the current position and hide.

    Parameters: self - review controller.
    Returns: a decision swallowing the close shortcut.
    """
    print(f"self={object.__repr__(self)}")
    with self._lock:
        self._cancel_vibe_result_timer()
        self._generation += 1
        position = None
        if not (self.preparing_open or self.loading or self.accepting):
            position = self._stage_current_review()
        self._edits = self._baseline = None
        self.preparing_open = False
        self._open_request = None
        self._scan_message = ""
        self._scan_handoff = False
        self._completion_without_review = False
        self.active = False
        self.pending_vibe_complete = None
        self._vibe_confirm_center = None
        self._vibe_confirm_ui = False
        self._window_action = _facade().WINDOW_ACTION_COMPLETE
        self._vibe_result_visible = False
        on_close = (
            self._push_on_close
            if self._push_review
            else self._completion_on_close
        )
        self._session_plan = None
        self._queue_skip = None
        self._scope = None
        self._scope_progress = None
        self._push_review = False
        self._push_candidate = None
        self._push_on_project = None
        self._push_on_reviewed = None
        self._push_on_close = None
        self._push_review_notified = False
        self._completion_review = False
        self._required_close = False
        self._close_push_candidate = None
        self._completion_on_close = None
        self._present(visible=False, after=on_close)
    if position is not None:
        self._submit(
            self.state_store.flush if isinstance(self.state_store, _facade().ReviewStateStore)
            else lambda: self._save_position_worker(position),
            name="phrase-automation-review-state-save",
        )
    self._log("close")
    result = (False, None, None)
    print(result)
    return result


def _impl_CodeReviewController__auto_close_vibe_result(self, timer: threading.Timer):
    """Close the still-current F4 result when its read window expires."""
    with self._lock:
        if (
            self._vibe_result_timer is not timer
            or not self.active
            or not self._vibe_confirm_ui
            or self.pending_vibe_complete is not None
            or self.accepting
        ):
            return
        self._vibe_result_timer = None
        self.close()
    self._log("vibe_complete_result_auto_closed")


def _impl_CodeReviewController__cancel_vibe_result_timer(self):
    """Cancel any pending F4 result auto-close callback."""
    timer = self._vibe_result_timer
    self._vibe_result_timer = None
    if timer is not None:
        timer.cancel()


def _impl_CodeReviewController__approved_close_delivery(self, root: Path, reviewed_files: tuple[DiffFile, ...]):
    """Match a reviewed close diff to an immutable default-branch delivery.

    Parameters: self - review controller; root - selected checkout;
        reviewed_files - exact diff files accepted in the close review.
    Returns: the pinned push candidate, if available, and whether its complete diff was reviewed.
    """
    print(f"self={object.__repr__(self)} root={root} reviewed_files={len(reviewed_files)}")
    result = (None, False)
    try:
        candidate, files = delivery_diff(
            self.repository, root, target_resolver(_facade().build_session_review_candidates)((root,)),
        )
        if candidate:
            approved = all(file in reviewed_files for file in files)
            if approved and candidate.delivery_head:
                self._record_delivery_review(candidate)
            result = (candidate, approved)
    except (OSError, RuntimeError) as error:
        self._log("close_push_candidate_unavailable", error=str(error), level="warn")
    print(result)
    return result


def _impl_CodeReviewController__block_unpushed_push(self):
    """Keep an early push gesture in the reviewer and explain the gate."""
    self.message = "Review every file with → before pushing."
    self._present()
    self._log(
        "unpushed_push_blocked_unreviewed",
        project=(self._push_candidate.project_name if self._push_candidate else ""),
    )


def _impl_CodeReviewController__apply_accept_pending(self, session: ReviewSession, commit: str, subject: str, *, result_label: str='Committed', generation: int | None=None, push_candidate: UnpushedPushCandidate | None=None, push_reviewed: bool=False):
    """Display the close confirmation for an accepted review.

    Parameters: self - review controller; session - reviewed target;
        commit - accepted revision; subject - commit subject; result_label - acceptance label;
        generation - review request that produced the result, if tracked;
        push_candidate - pinned delivery when available; push_reviewed - whether the delivery diff was reviewed.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} session=<redacted> commit={commit} subject=<redacted> result_label={result_label} generation={generation} push_candidate={object.__repr__(push_candidate) if push_candidate else None} push_reviewed={push_reviewed}")
    with self._lock:
        if not self.active or (generation is not None and generation != self._generation):
            print(None)
            return
        self.accepting = False
        if self._continue_scoped_worktree_review(session):
            print(None)
            return
        self._close_push_candidate = push_candidate
        self._close_push_reviewed = push_reviewed
        # Preserve a manually selected sibling checkout after clearing the
        # diff below, so P cannot accidentally push the original session.
        if self.workspace is not None:
            from dataclasses import replace

            self.sessions[self.session_index] = replace(
                session, project_path=str(self.workspace.root),
            )
        self.workspace = None
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self.pending_completion = (
            session.note_id,
            commit,
            subject,
            result_label,
        )
        self.message = (
            f"✓ {result_label} {commit[:12]}\n{subject}\n"
            f"{self._close_confirmation_text(session)}"
        )
        self._present()
    self._log(
        "accept_pending_completion",
        commit=commit,
        note_id=session.note_id,
    )
    print(None)


def _impl_CodeReviewController_close_session(self, tmux_name: str):
    """Deactivate one explicitly confirmed ACC session.

    Parameters: self - review controller; tmux_name - exact ACC tmux session.
    Returns: whether the session was deactivated.
    """
    print(f"self={object.__repr__(self)} tmux_name={tmux_name}")
    from ..notes.workspace_runtime import deactivate_session_by_id

    result = deactivate_session_by_id(tmux_name, logger=self.logger)
    print(result)
    return result


def _impl_CodeReviewController__close_confirmation_text(self, session: ReviewSession):
    """Describe closing the selected session or completing its linked task.

    Parameters: self - active review controller; session - selected session.
    Returns: confirmation and cancellation controls.
    """
    print(f"self={object.__repr__(self)} session={object.__repr__(session)}")
    name = session.task_description or session.project_name
    push_hint = self._side_push_hint()
    candidate = self._session_delivery() if self._final_review_push_candidate() else None
    if self._window_action != _facade().WINDOW_ACTION_COMPLETE:
        spec = _facade().WINDOW_NOTE_ACTION_SPECS[self._window_action]
        result = f"{spec.prompt.format(display=name)}\nEnter = confirm and close session · Esc = cancel"
    elif candidate is not None:
        push_action = "push or queue" if self._close_push_reviewed else "review push to"
        close_action = "move to Done and close session" if session.note_id else "close session"
        result = (
            f"Enter = {push_action} {candidate.display_target} and close · P = push only\n"
            f"C = {close_action} · Esc = cancel"
        )
    elif session.note_id:
        result = (
            f"Move “{name}” from In Progress to Done?\n"
            "Enter = move to Done (closes its tmux session) · "
            f"{push_hint}"
            "←/Backspace = keep in progress · Esc = keep & close"
        )
    else:
        result = f"Close “{name}”?\nEnter = close session · {push_hint}Esc = cancel"
    print(f"confirmation_chars={len(result)}")
    return result


def _impl_CodeReviewController__complete_scoped_session(self, session: ReviewSession, *, commit: str='', subject: str='', result_label: str='', silent: bool=False):
    """Complete or close one reviewed session after its confirmation.

    Parameters: self - review controller; session - selected session; commit - reviewed revision;
        subject - review summary; result_label - acceptance label; silent - close without presenting progress or result.
    Returns: key routing decision after scheduling completion or closing.
    """
    print(f"self={object.__repr__(self)} session={object.__repr__(session)} commit={commit} subject=<redacted> result_label=<redacted> silent={silent}")
    if not session.note_id:
        result = self.close()
        if session.tmux_name.startswith("acc-"):
            self._submit(_facade().partial(self.close_session, session.tmux_name), name="review-close-session")
        print(result)
        return result
    tmux_name = session.tmux_name if self._required_close else ""
    if self.job_coordinator is not None:
        result = self._queue_note_completion(
            [session.note_id], session.task_description or session.project_name,
            tmux_name=tmux_name,
        )
        print(result)
        return result
    self.pending_completion = None
    if silent:
        result = self.close()
    else:
        self.accepting = True
        self.message = "Moving the feature to Done…"
        self._present()
        result = (False, None, None)
    self._submit(
        lambda: self._complete_pending_note(
            session.note_id,
            commit,
            subject,
            result_label=result_label,
            tmux_name=tmux_name,
        ),
        name="phrase-automation-review-complete-note",
    )
    self._log("pending_completion_confirmed", note_id=session.note_id)
    print(result)
    return result


def _impl_CodeReviewController__apply_accept_success(self, commit: str, subject: str, *, linked_note: bool, note_completed: bool, note_error: str, result_label: str='Committed'):
    """Render the commit result and accurately report linked-note movement.

    Parameters: self - review controller; commit - reviewed revision; subject - review summary;
        linked_note - whether a note was linked; note_completed - whether the task moved to Done;
        note_error - completion error text; result_label - acceptance label.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} commit={commit} subject={subject} linked_note={linked_note} note_completed={note_completed} note_error={note_error} result_label={result_label}")
    if note_error:
        note_result = f"Commit succeeded, but moving the linked feature to Done failed: {note_error}"
    elif note_completed:
        note_result = "Feature moved to done."
    elif linked_note:
        note_result = "Linked feature was already absent from In Progress."
    else:
        note_result = "No Phrase Automation feature was linked to this session."
    with self._lock:
        self.accepting = False
        self.workspace = None
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self.message = (
            f"✓ {result_label} {commit[:12]}\n{subject}\n{note_result} "
            "Esc closes; Alt+↑/↓ reviews another session."
        )
        if self.active:
            self._present()
    self._log("accept_complete", commit=commit, subject=subject)
    print(None)


def _impl_CodeReviewController__apply_accept_error(self, error: Exception):
    with self._lock:
        self.accepting = False
        self.message = f"Acceptance failed; changes remain for retry.\n{error}"
        self._present()
    self._log("accept_failed", error=str(error), level="warn")


def _impl_CodeReviewController__check_push_approval(self, *, push: bool):
    """Check for saves before recording approval or forwarding a push.
    Parameters: self - controller; push - whether Enter also requested publication.
    Returns: None.
    """
    print(f"{self=} {push=}")
    if isinstance(self._push_candidate, _facade().LocalRange):
        print(None)
        return
    if self.accepting:
        self._push_after_check |= push
    elif self._baseline:
        self._push_after_check = push
        self.accepting = True
        self._submit(_facade().partial(self._verify_push, self._generation, self._baseline),
                     name="review-verify-saves")
    elif push:
        self._request_unpushed_push()
    else:
        self._notify_unpushed_reviewed()
    print(None)


def _impl_CodeReviewController__approve_edits(self):
    """Require a second review for overlapping changes, then commit asynchronously.
    Parameters: self - controller with a completed edit review.
    Returns: None.
    """
    print(f"{self=}")
    if self._edits.combined and not self._combined:
        self._show_edits(combined=True)
    else:
        self.accepting = True
        self.message = "Checking saved changes…"
        self._present()
        self._submit(_facade().partial(self._commit_edits, self._generation, self._edits),
                     name="review-commit-edits")
    print(None)


def _impl_CodeReviewController__commit_edits(self, generation: int, edits: editor_changes.Edits):
    """Commit reviewed changes or restart review if content drifted.
    Parameters: self - controller; generation - current request; edits - approved tree.
    Returns: None.
    """
    print(f"{self=} {generation=} {edits=}")
    try:
        before = self._baseline
        _facade().editor_changes.commit(edits)
        self._restart_full_review(generation, before)
    except _facade().WorktreeChangedError:
        with self._lock:
            if generation == self._generation:
                self.active = self.accepting = False
                self._present(visible=False)
            else:
                print(None)
                return
            before = self._baseline
        self._inspect_return(generation, before)
    except Exception as error:
        self._editor_error(generation, error)
    print(None)


def _impl_CodeReviewController__can_decline(self):
    """Gate both the clickable action and D to editable committed reviews.
    Parameters: self - review controller.
    Returns: whether a file can be offered for decline.
    """
    print(f"{self=}")
    allowed = bool(self.active and self.workspace and self.workspace.files and self.workspace.review_base
                   and self._baseline and self.workspace.branch == self._baseline.branch
                   and self.workspace.review_base != self._baseline.head
                   and not is_push_copy(self.workspace, self.file_index)
                   and not self.workspace.viewing_published and not isinstance(self._push_candidate, _facade().LocalRange)
                   and not (self._edits or self.loading or self.accepting or self.pending_completion
                            or self.preparing_open or self._vibe_confirm_ui))
    print(allowed)
    return allowed


def _impl_CodeReviewController__commit_decline(self, generation: int, workspace: ReviewWorkspace, before: editor_changes.Snapshot, file: DiffFile):
    """Commit the confirmed file on the worker and renew the review range.
    Parameters: self - controller; generation - request identity; workspace - loaded diff;
        before - checkout baseline; file - confirmed change.
    Returns: None.
    """
    print(f"{self=} {generation=} workspace={workspace.root} {before=} file={file.path}")
    try:
        _facade().decline_file(workspace, before, file)
    except Exception as error:
        self._editor_error(generation, RuntimeError(f"Cannot decline {file.path}: {error}"))
    else:
        self._restart_full_review(generation, before)
    print(None)


def _impl_CodeReviewController__can_suspend_for_editor(self):
    """Protect read-only ranges and pending review decisions from editor handoffs.
    Parameters: self - review controller with the lock held.
    Returns: whether the current review can be suspended safely.
    """
    print(f"self={object.__repr__(self)}")
    result = bool(self.active and self._decline_generation != self._generation
                  and not self._edits and self.workspace and self.workspace.files
                  and not isinstance(self._push_candidate, _facade().LocalRange)
                  and not is_push_copy(self.workspace, self.file_index)
                  and not self.workspace.viewing_published
                  and not (self.loading or self.accepting or self.pending_completion or self._vibe_confirm_ui))
    print(result)
    return result


def _impl_CodeReviewController__cli_sidebar(self, active_rows: list[str] | None=None):
    """Group the active checklist with other files from this CLI.
    Parameters: self - review controller; active_rows - selected checkout coverage cells.
    Returns: marked rows for a multi-worktree review.
    """
    print(f"self={object.__repr__(self)} active_rows={active_rows}")
    rows = []
    if self._multiple_cli_worktrees():
        published = set()
        first = {}
        if self._push_review:
            plan = self._session_plan
            paths = plan.sidebar_paths()
            selected = plan.index
            inventory = {path: patch.paths for path, patch in zip(paths, plan.patches)}
            details = {path: patch.changes for path, patch in zip(paths, plan.patches)}
            positions = {path: patch.position for path, patch in zip(paths, plan.patches) if patch.position}
            named = session_worktree_features(self)
            features = {path: named.get(str(patch.candidate.repo_path), "")
                        for path, patch in zip(paths, plan.patches)}
        else:
            session = self.sessions[self.session_index]
            paths = tuple(map(_facade().Path, session.review_worktrees))
            named = session_worktree_features(self)
            features = {path: named.get(str(path), "") for path in paths}
            selected = session.review_worktrees.index(session.project_path)
            scope = self._scope or _facade().CompletionScope()
            inventory = scope.files
            published = scope.published
            first, _ = scope.file_numbers(paths)
            details = scope.changes
            positions = self._scope_progress or {}
        checked = {path: set(saved.reviewed_files) for path, saved in positions.items()}
        if not self._push_review:
            for path in scope.reviewed:
                checked[path] = set(inventory[path])
        if active_rows and self.workspace:
            inventory = {**inventory, paths[selected]: tuple(file.path for file in self.workspace.files)}
            checked[paths[selected]] = self.reviewed_files
        rows, self._sidebar_offset = _facade().worktree_rows(
            paths, selected, _facade().REVIEW_MAP_COLUMN_CHARS, self._visible_diff_rows() + 1,
            inventory, active_rows or [], checked, published,
            # Notices may precede the files, which always end the active rows.
            focus=len(active_rows) - len(self.workspace.files) + self.file_index if active_rows else 0,
            requested=requested_offset(self), features=features,
            siblings=partial(sibling_rows, self, details, positions, first, self._visible_diff_rows()),
        )
    print(rows)
    return rows


