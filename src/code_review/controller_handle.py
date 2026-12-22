"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): handle.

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
import time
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
from ..notes.skipped_reviews import remember_skipped_worktrees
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
from .inline_delivery import include_delivery
from .target_resolver import target_resolver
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


def _impl_CodeReviewController_open(self, *, force: bool=False):
    """Open global review after fetching live targets and project flags.

    Parameters: self - review controller; force - include vibe-mode projects.
    Returns: a decision swallowing the review shortcut.
    """
    print(f"self={object.__repr__(self)} force={force}")
    result = self._queue_open(_facade().partial(self._prepare_global_review, force))
    print(result)
    return result


def _impl_CodeReviewController_open_for_note(self, note_id: str, *, on_close: Callable[[], object] | None=None):
    """Open a review scoped to the session linked to one in-progress note.

    Entered with Right from the notes menu after the caller has excluded
    vibe-mode projects. Completion asks for confirmation because moving
    the feature to Done also closes its tmux session.

    Parameters: self - review controller; note_id - in-progress note to review;
        on_close - optional callback restoring the notes list after review.
    Returns: a decision swallowing the review shortcut.
    """
    print(f"self={object.__repr__(self)} note_id={note_id} on_close={on_close}")
    result = self._queue_open(_facade().partial(self._prepare_note_review, note_id, on_close), on_close=on_close)
    print(result)
    return result


def _impl_CodeReviewController_open_for_unpushed_project(self, candidate: UnpushedPushCandidate | LocalRange, *, on_push: Callable[[UnpushedPushCandidate], object], on_reviewed: Callable[[UnpushedPushCandidate], object], on_close: Callable[[], object], closes_task: bool=False, batch_position: tuple[int, int] | None=None, following: Totals=Totals(), session_plan: SessionReview | None=None, save_submission: Callable[[UnpushedPushCandidate], object] | None=None, queue_skip=None):
    """Open the exact committed patch on the shared review worker.

    Parameters: self - review controller; candidate - pinned push or review-only range;
        on_push - callback for the approved target; on_reviewed - callback for the reviewed range;
        on_close - restore the caller on exit; closes_task - submitting also closes the initiating CLI;
        batch_position - optional current and total queued patch counts; following - later workload;
        session_plan - ordered ranges for one terminal, including the first candidate;
        save_submission - optional worker callback to persist a batch request before advancing;
        queue_skip - taskbar batch access that enables skipping every queued review.
    Returns: the key routing decision after scheduling the review.
    """
    print(f"self={object.__repr__(self)} candidate={candidate.repo_path} on_push={on_push} on_reviewed={on_reviewed} on_close={on_close} closes_task={closes_task} batch_position={batch_position} following={following} session_plan={object.__repr__(session_plan) if session_plan else None} save_submission={save_submission} queue_skip={queue_skip}")
    with self._lock:
        self._cancel_vibe_result_timer()
        self.preparing_open = False
        self._open_request = None
        self._edits = self._baseline = None
        self._push_review = True
        self._push_closes_task = closes_task
        self._save_submission = save_submission
        self._queue_skip = queue_skip
        self._batch_position = batch_position
        self._session_plan = session_plan
        self._push_on_project = on_push
        self._push_on_reviewed = on_reviewed
        self._push_on_close = on_close
        self._load_push_candidate(candidate, following, reopen=not batch_position or batch_position[0] == 1)
    self._log(
        "open_unpushed_project",
        project=candidate.project_name,
        path=candidate.repo_path,
        branch=candidate.branch_name or "",
        commits=candidate.count,
    )
    print(False, None, None)
    return False, None, None


def _impl_CodeReviewController__load_push_candidate(self, candidate: UnpushedPushCandidate | LocalRange, following: Totals, *, reopen: bool):
    """Reset patch-specific state and load one pinned range in this overlay.
    Parameters: self - review controller; candidate - selected range; following - remaining totals;
        reopen - show the overlay for a new review.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate.repo_path} following={following} reopen={reopen}")
    self._edits = self._baseline = None
    self._following = following
    self._select_push_candidate(candidate)
    self._push_review_notified = False
    self.sessions = [
        _facade().ReviewSession(
            token=f"push:{candidate.repo_path}:{candidate.branch_name or 'HEAD'}",
            note_id="",
            project_path=candidate.repo_path,
            project_name=candidate.project_name,
            kind="push",
            instance_number=0,
            task_description="",
        )
    ]
    self.session_index = 0
    self.active = True
    self.loading = True
    self.accepting = False
    self.confirm_accept = False
    self._confirm_completion = False
    self._completion_review = False
    self._required_close = False
    self._completion_on_close = None
    self.pending_completion = None
    self.pending_vibe_complete = None
    self._included_vibe = False
    self._vibe_confirm_ui = False
    self._vibe_confirm_center = None
    self._vibe_result_visible = False
    self.workspace = None
    self.reviewed_files.clear()
    self.visited_pages.clear()
    self._review_notice = ""
    self.message = "Loading committed branch diff…"
    # Leave the previous frame visible until the next diff or load error replaces it.
    if reopen:
        self._present(reopen=True)
    self._queue_unpushed_load(candidate)
    print(None)


def _impl_CodeReviewController__note_ids_for_title(self, title: str):
    """Resolve in-progress note ids for the focused kitty window title.

    Uses :attr:`resolve_note_ids_for_title` only (``agent_task`` / live
    window title → one note). Does **not** expand to every session on the
    same project path — that produced multi-task cycle UIs for § + 0.

    Args:
        title: Compact focused window title.

    Returns:
        Ordered unique note ids for this window only, possibly empty.
    """
    note_ids: list[str] = []
    seen: set[str] = set()
    if self.resolve_note_ids_for_title is not None:
        try:
            resolved = self.resolve_note_ids_for_title(title)
        except Exception as error:  # pragma: no cover - defensive
            self._log(
                "title_note_resolve_failed",
                error=str(error),
                level="warn",
            )
            resolved = []
        for note_id in resolved or []:
            normalized = str(note_id or "").strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                note_ids.append(normalized)
    return note_ids


def _impl_CodeReviewController__handle_empty_review(self, code: int, *, plain: bool):
    """Recheck empty task diffs before continuing without accepting published files.

    Parameters: self - review controller; code - pressed key; plain - no modifiers held.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} code={code} plain={plain}")
    if self.workspace is not None and self._completion_review:
        enter = code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        if self._summary_step():
            if plain and (enter or code == _facade().ecodes.KEY_RIGHT):
                self.loading = True
                self._queue_initial_load(resume=False, summary_action="continue")
        elif enter and (self.sessions[self.session_index].note_id or self._required_close):
            self._log("empty_completion_requested", note_id=self.sessions[self.session_index].note_id)
            self._accept()
    print(None)


def _impl_CodeReviewController_input_passthrough(self):
    """Return whether the visible result card must leave input untouched."""
    return self.active and self._vibe_result_visible


def _impl_CodeReviewController__load_selected_review(self, root: Path, completion: bool, required_close: bool):
    """Load the selected worktree without sweeping older default-branch deliveries into it.

    Parameters: self - review controller; root - selected checkout;
        completion - include task history; required_close - enforce the stack scope.
    Returns: the worktree review and snapshot.
    """
    print(f"self={object.__repr__(self)} root={root} completion={completion} required_close={required_close}")
    options = {}
    resolve = target_resolver(_facade().build_session_review_candidates)
    if required_close and (root / ".git").is_dir():
        candidates = resolve((root,))
        if candidates and candidates[0].delivery_head and candidates[0].delivery_repo == str(root):
            options["base_ref"] = candidates[0].review_base
    result = (
        self.repository.load_completion_workspace(root, **options)
        if completion else self.repository.load_workspace(root)
    )
    if required_close and completion:
        result = _facade().apply_close_dismissal(result)
        if self._window_action == _facade().WINDOW_ACTION_COMPLETE:
            if result.reviewed_head and not result.files and self.job_coordinator is not None:
                candidate = _facade().approved_session_delivery(
                    result.root, result.reviewed_head, runner=resolve.keywords["runner"],
                )
                result = _facade().replace(result, close_delivery=candidate)
            else:
                result = include_delivery(result, self.repository, resolve)
    print(f"root={result.root} snapshot={result.snapshot} files={len(result.files)} published={len(result.published_files)}")
    return result


def _impl_CodeReviewController__multiple_cli_worktrees(self):
    """Check whether the current CLI owns multiple selectable ranges.
    Parameters: self - review controller.
    Returns: whether Ctrl arrows should switch checkouts.
    """
    print(f"self={object.__repr__(self)}")
    if self._push_review:
        result = bool(self._session_plan and len(self._session_plan.patches) > 1)
    else:
        result = bool(self._completion_review and self.sessions and
                      len(self.sessions[self.session_index].review_worktrees or ()) > 1)
    result = result and not self._edits
    print(result)
    return result


def _impl_CodeReviewController__navigation_hint(self):
    """Show the Ctrl arrow action for the current review.
    Parameters: self - review controller.
    Returns: navigation legend.
    """
    print(f"self={object.__repr__(self)}")
    result = _facade().REVIEW_NAVIGATION
    if self._multiple_cli_worktrees():
        result = result.replace("Ctrl+↑/↓ ×10", "Ctrl+↑/↓ worktrees")
    print(result)
    return result


def _impl_CodeReviewController_handle_queued_review_hint(self, code: int, *, allow_open: bool=True):
    """Dismiss a hint or open its current blocker when the keyboard is available.

    Parameters: self - controller; code - unmodified key press;
        allow_open - whether surrounding UI permits opening a review.
    Returns: whether the hint consumed F5.
    """
    print(f"self={object.__repr__(self)} code={code} allow_open={allow_open}")
    from ..hotkey.notes_keymap import QUEUED_REVIEW_OPEN_KEYCODE

    hint = self.queued_review_hint
    if hint is not None and code == _facade().ecodes.KEY_ESC:
        hint.dismiss()
    elif hint is not None and code == QUEUED_REVIEW_OPEN_KEYCODE and allow_open:
        with self._lock:
            can_open = not self.preparing_open and (
                not self.active or self._push_review_ready() or self.pending_completion is not None
            ) and not (self.active and (self.loading or self.accepting))
            candidate = hint.take() if can_open else None
            generation = self._generation
        if candidate is not None:
            self._submit(
                _facade().partial(self._open_queued_review, candidate, generation),
                name="phrase-automation-open-queued-review",
            )
            print(True)
            return True
    print(False)
    return False


def _impl_CodeReviewController__jump_to_agent(self):
    """Release keyboard capture for prompting and restore review on failure.
    Parameters: self - controller with an active file.
    Returns: None.
    """
    print(f"{self=}")
    root = self.workspace.root
    preferred = self.sessions[self.session_index].tmux_name if self.sessions else ""
    frame = self._session_plan.tmux_name if self._push_review and self._session_plan else ""
    generation = self._generation
    self._suspended_generation = generation
    self.active = False
    self._present(visible=False)

    def work() -> None:
        """Resolve the live window off the input thread.
        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        try:
            focused = self._focus_agent(root, preferred, frame=frame)
        except Exception:
            focused = False
        with self._lock:
            if not focused and self._suspended_generation == generation == self._generation:
                self._review_notice = "Cannot focus a unique live agent for this worktree."
                self.return_to_review()
        print(None)

    self._submit(work, name="review-focus-agent")
    print(None)


def _impl_CodeReviewController__notify_unpushed_reviewed(self):
    """Record one completed candidate review exactly once per open."""
    candidate = self._push_candidate
    callback = self._push_on_reviewed
    if self._push_review_notified or candidate is None or callback is None:
        return
    self._push_review_notified = True
    callback(candidate)
    self._log(
        "unpushed_review_completed",
        project=candidate.project_name,
        path=candidate.repo_path,
    )


def _impl_CodeReviewController__handle_pending_completion_key(self, code: int):
    """Resolve the move-to-Done confirmation shown after a scoped commit.

    Called with the lock held. Enter completes the linked feature on
    a worker; Left/Backspace keeps it in progress and stays open; Esc keeps
    it in progress and closes the overlay.

    Parameters: self - review controller; code - pressed evdev key.
    Returns: key routing decision after confirmation or cancellation.
    """
    print(f"self={object.__repr__(self)} code={code}")
    pending = self.pending_completion
    if pending is None:  # pragma: no cover - guarded by caller
        print(False, None, None)
        return False, None, None
    note_id, commit, subject, result_label = pending
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        session = self.sessions[self.session_index]
        tmux_name = session.tmux_name if self._required_close else ""
        if self._window_action != _facade().WINDOW_ACTION_COMPLETE:
            action = self._window_action
            self.pending_completion = None
            self._vibe_confirm_ui = True
            self.accepting = True
            self.message = _facade().WINDOW_NOTE_ACTION_SPECS[action].progress.format(display=session.task_description)
            self._present(vibe_confirm=True)
            self._submit(
                _facade().partial(
                    self._run_window_action, [note_id], session.task_description, action,
                    tmux_name=tmux_name,
                ),
                name="phrase-automation-reviewed-window-action",
            )
            print(False, None, None)
            return False, None, None
        if self._required_close and self._completion_without_review:
            paths = session.review_worktrees if session.review_worktrees is not None else (session.project_path,)
            self._submit(partial(remember_skipped_worktrees, paths, time.time()), name="review-save-skip")
        result = self._complete_scoped_session(
            session, commit=commit, subject=subject, result_label=result_label,
        )
        print(result)
        return result
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_BACKSPACE, _facade().ecodes.KEY_ESC):
        self.pending_completion = None
        self._close_push_candidate = None
        self.message = (
            f"✓ {result_label} {commit[:12]}\n{subject}\n"
            "Feature kept in In Progress; its session stays live. "
            "Esc closes; Alt+↑/↓ reviews another session."
        )
        self._present()
        self._log("pending_completion_declined", note_id=note_id)
        if code == _facade().ecodes.KEY_ESC:
            result = self.close()
            print(result)
            return result
        print(False, None, None)
        return False, None, None
    print(False, None, None)
    return False, None, None


def _impl_CodeReviewController__inspect_return(self, generation: int, before: editor_changes.Snapshot, current: editor_changes.Snapshot | None=None):
    """Check saved work and obtain a subject outside the input loop.
    Parameters: self - controller; generation - suspended request; before - review baseline; current - optional fresh checkout.
    Returns: None.
    """
    print(f"{self=} {generation=} {before=} {current=}")
    try:
        current = current or _facade().editor_changes.capture(before.root)
        with self._lock:
            if generation != self._generation:
                print(None)
                return
        changed = current != before
        if current.tree == before.tree and (changed or self._edits):
            _facade().editor_changes.require_branch(before, current)
            self._restart_full_review(generation, before)
            print(None)
            return
        edits = _facade().editor_changes.prepare(before, current) if changed else None
        with self._lock:
            if generation == self._generation:
                if changed and edits is None:
                    self._suspended_generation = generation
                else:
                    self.active = True
                    self.accepting = False
                    if edits and edits.files:
                        self._edits = edits
                        self._show_edits(combined=False)
                    else:
                        self._present(reopen=True)
    except Exception as error:
        self._editor_error(generation, error)
    print(None)


def _impl_CodeReviewController__jump_hunk(self, offset: int):
    hunks = [i for i, line in enumerate(self._file().lines) if line.kind == "hunk"]
    if not hunks:
        return
    if offset > 0:
        self.line_index = next((i for i in hunks if i > self.line_index), hunks[-1])
    else:
        self.line_index = next((i for i in reversed(hunks) if i < self.line_index), hunks[0])


def _impl_CodeReviewController__jump_page(self, offset: int):
    """Move to the previous or next fixed diff page.

    Parameters: self - review controller; offset - pages to move, negative for back.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} offset={offset}")
    _start, _end, page, page_count = self._page_metrics()
    self._open_page(min(max(page + offset, 0), page_count - 1))
    print(None)


def _impl_CodeReviewController__mark_current_page_visited(self):
    """Record the selected page as displayed without external I/O."""
    if self.workspace is None or not self.workspace.files:
        return
    file = self._file()
    _start, _end, page, _page_count = self._page_metrics(file)
    self.visited_pages.setdefault(file.path, set()).add(page)


def _impl_CodeReviewController__next_subject(self):
    """Cycle the compact commit preview independently of file review.
    Parameters: self - active committed review.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    if len(self._subject_pages) > 1:
        self._subject_page = (self._subject_page + 1) % len(self._subject_pages)
        self._present()
    print(None)


def _impl_CodeReviewController__log(self, event: str, *, level: str='info', **fields):
    if self.logger is None:
        return
    getattr(self.logger, level)(f"code_review/controller.py:{event}", **fields)


