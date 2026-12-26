"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): accept.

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
from .inline_delivery import reload_task, review_changed, reviewed_changes, submit_delivery
from .target_resolver import target_resolver
from .review_map import file_deltas
from .session_completion import confirm_local_commit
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
from .resume import ReviewStateStore
from .resume import initial_target, matching_position, saved_positions

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "controller")

from .controller_constants import WINDOW_ACTION_COMPLETE


def _impl_CodeReviewController__apply_confirmed_note(self, action: str, note_id: str, tmux_name: str):
    """Apply a note action and retain the selected tmux identity when known.

    Parameters: self - review controller; action - note operation;
        note_id - confirmed note; tmux_name - captured reviewed terminal.
    Returns: the operation's result, or None without a configured callback.
    """
    print(f"self={object.__repr__(self)} action={action} note_id={note_id} tmux_name={tmux_name}")
    if tmux_name and self.apply_reviewed_note is not None:
        result = self.apply_reviewed_note(action, note_id, tmux_name)
    else:
        run = self._window_action_callable(action)
        result = run(note_id) if run is not None else None
    print(result)
    return result


def _impl_CodeReviewController__apply_vibe_complete_result(self, display: str, completed: list[str], errors: list[str], *, action: str=WINDOW_ACTION_COMPLETE):
    """Render the outcome of one window-scoped § action.

    Args:
        display: Human-facing task/title string shown in the confirm.
        completed: Note ids successfully moved out of In Progress.
        errors: Human-readable failures for ids that did not move.
        action: Key of :data:`WINDOW_NOTE_ACTION_SPECS`.
    """
    spec = _facade().WINDOW_NOTE_ACTION_SPECS[action]
    with self._lock:
        if not self.active:
            return
        self.accepting = False
        self.pending_vibe_complete = None
        self._vibe_result_visible = True
        dismiss_hint = (
            f"Auto-closes in {_facade().VIBE_COMPLETE_RESULT_HIDE_SECONDS:g} seconds · "
            "Input remains available · § reopens the notes menu."
        )
        headline = spec.success.format(display=display)
        if completed and not errors:
            self.message = (
                f"{headline} "
                f"({len(completed)} task(s); session closed).\n"
                f"{dismiss_hint}"
            )
        elif completed and errors:
            self.message = (
                f"{headline} ({len(completed)} task(s)).\n"
                f"Also: {'; '.join(errors)}\n{dismiss_hint}"
            )
        else:
            self.message = (
                f"{spec.failure.format(display=display)}\n"
                f"{'; '.join(errors) or 'No linked note moved.'}\n"
                f"{dismiss_hint}"
            )
        self._present(vibe_confirm=True)
        self._schedule_vibe_result_auto_close()
    self._log(
        "vibe_complete_title_done",
        action=action,
        display=display,
        completed=len(completed),
        errors=len(errors),
    )


def _impl_CodeReviewController__apply_workspace(self, generation: int, requested: Path, workspace: ReviewWorkspace, *, restore: ReviewPosition | None=None, session_index: int | None=None, continue_published: bool=False, selected: bool=False):
    """Display the selected worktree.
    Parameters: self - controller; generation - request; requested - path; workspace - diff; restore - position; session_index - selected session;
        continue_published - advance past revalidated published history; selected - explicit checkout choice.
    Returns: None.
    """
    print(f"{self=} {generation=} {requested=} workspace={workspace.root} {restore=} {session_index=} {continue_published=} {selected=}")
    baseline = None
    push_candidate = workspace.close_delivery
    if isinstance(self.repository, _facade().GitReviewRepository) and workspace.files:
        try:
            baseline = _facade().editor_changes.capture(workspace.root)
        except Exception as error:
            self._apply_load_error(generation, error)
            print(None)
            return
    with self._lock:
        if generation != self._generation or not self.active:
            print(None)
            return
        self._baseline = baseline
        self._edits = None
        if session_index is not None:
            self.session_index = session_index
            session = self.sessions[session_index]
            if session.review_worktrees and str(requested) in session.review_worktrees:
                self.sessions[session_index] = _facade().replace(session, project_path=str(requested))
        if self._completion_review:
            workspace = _facade().replace(
                workspace,
                worktrees=self._task_review_worktrees(workspace),
            )
        self.workspace = workspace
        self._warm_visual_cache()
        if self._completion_review and self._scope is not None:
            if requested in self._scope.published and workspace.files:
                self._accepted_worktrees.discard(str(requested))
            self._scope.index(requested, workspace, file_deltas(workspace, self._visual_diff_rows))
        self.loading = False
        self.message = ""
        self.worktree_index = next(
            (i for i, item in enumerate(workspace.worktrees) if item.path == requested),
            next((i for i, item in enumerate(workspace.worktrees) if item.path == workspace.root), 0),
        )
        self.file_index = 0
        self.line_index = 0
        if (self._required_close and self._completion_review and _facade().settled(workspace)
                and self._advance_settled_workspace(workspace, push_candidate, continue_published, selected)):
            print(None)
            return
        if self._push_review and self._session_plan:
            patch = self._session_plan.patches[self._session_plan.index]
            if patch.candidate == self._push_candidate:
                patch.changes = file_deltas(workspace, self._visual_diff_rows)
                if patch.position:
                    restore = _facade().matching_position((patch.position,), workspace)
                self.confirm_accept = patch.ready and restore is not None
                self._push_review_notified = patch.notified
                # A save while viewing another checkout still needs the editor check.
                self._baseline = patch.baseline or baseline
        if self._completion_review and self._multiple_cli_worktrees() and self._scope_progress is not None:
            saved = self._scope_progress.pop(requested, None)
            if saved:
                restore = _facade().matching_position((saved,), workspace)
                if restore is None and self._accepted_worktrees is not None:
                    self._accepted_worktrees.discard(str(requested))
        if restore and restore.worktree_path == str(workspace.root):
            self._restore_file_position(workspace, restore)
        # A matching Git approval survives a missing or partial cursor cache.
        if self._push_review and _facade().already_reviewed(self._push_candidate):
            self.reviewed_files = {file.path for file in workspace.files}
            self.confirm_accept = True
            self.message = "Already reviewed · confirm publication"
        self._mark_current_page_visited()
        self._present()
    self._log(
        "loaded",
        worktree=str(requested),
        files=len(workspace.files),
        deleted_files=sum(file.status == "deleted" for file in workspace.files),
    )
    print(None)


def _impl_CodeReviewController__advance_settled_workspace(self, workspace: ReviewWorkspace, push_candidate: UnpushedPushCandidate | None, continue_published: bool, selected: bool=False):
    """Keep import summaries and published history selectable before moving to the next task or confirmation.

    Parameters: self - review controller; workspace - verified clean checkout;
        push_candidate - previously approved delivery; continue_published - skip this revalidated summary;
        selected - keep an explicitly chosen checkout open while others remain.
    Returns: whether the next checkout started loading.
    """
    print(f"self={object.__repr__(self)} workspace={workspace.root} "
          f"push_candidate={push_candidate.repo_path if push_candidate else None} "
          f"continue_published={continue_published} selected={selected}")
    session = self.sessions[self.session_index]
    if selected and self._remaining_worktrees():
        print(False)
        return False
    if not continue_published and workspace.external_delta and self._multiple_cli_worktrees():
        print(False)
        return False
    if not continue_published and self._scope and self._scope.offer_history(
        workspace.root, session.review_worktrees or (), self._accepted_worktrees or set(),
    ):
        print(False)
        return False
    advanced = self._continue_scoped_worktree_review(session)
    if not advanced:
        label = _facade().completion_label(workspace)
        self.pending_completion = (session.note_id, workspace.review_base, "", label)
        if self._window_action == _facade().WINDOW_ACTION_COMPLETE:
            self._close_push_candidate = push_candidate
            self._close_push_reviewed = push_candidate is not None
        self.message = self._close_confirmation_text(session)
    print(advanced)
    return advanced


def _impl_CodeReviewController__apply_load_error(self, generation: int, error: Exception):
    """Report a load failure and retain the explicit skip gate for stack sessions.

    Parameters: self - review controller; generation - request being loaded;
        error - exception from the review worker.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} generation={generation} error={error}")
    with self._lock:
        if generation != self._generation or not self.active:
            print(None)
            return
        self.loading = False
        self.workspace = None
        self.message = f"Could not load worktree: {error}"
        if isinstance(error, _facade().CompletionReviewUnavailableError):
            self._completion_without_review = True
            session = self.sessions[self.session_index] if self.sessions else None
            if self._completion_review and not self._required_close and session is not None and session.note_id:
                self.pending_completion = (
                    session.note_id, "", "No Git review performed", "Not reviewed",
                )
                self.message = (
                    f"{error}\nNo Git review performed; nothing committed or pushed.\n"
                    f"Move “{session.task_description or session.project_name}” to Done anyway?\n"
                    "Enter = move to Done (closes its tmux session) · Esc = cancel"
                )
                self._log("completion_without_review_offered", note_id=session.note_id,
                          reason=str(error))
        self._present()
    self._log("load_failed", error=str(error), level="warn")
    print(None)


def _impl_CodeReviewController__advance_completed_worktree(self, *, automatic=False):
    """Continue a checked worktree without implicitly authorizing a push or commit.

    Parameters: self - review controller; automatic - triggered by checking the final file.
    Returns: whether a transition or its verification started.
    """
    print(f"self={object.__repr__(self)} automatic={automatic}")
    started = False
    if self._multiple_cli_worktrees():
        if self._push_review:
            if isinstance(self._push_candidate, _facade().LocalRange):
                self._switch_worktree(1)
                started = True
            elif not automatic:
                self._check_push_approval(push=True)
                started = True
        elif self._remaining_worktrees() and not self._session_delivery():
            self._accept(advance_only=automatic)
            started = True
    print(started)
    return started


def _impl_CodeReviewController__advance_or_accept(self):
    """Review one fully seen file and advance to the next unchecked file.

    Parameters: self - review controller with the current file selection.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    if self.workspace is None or not self.workspace.files:
        print(None)
        return
    if self.confirm_accept:
        self._advance_completed_worktree()
        print(None)
        return
    if not self._current_file_pages_complete():
        self._show_next_unvisited_page()
        print(None)
        return

    current = self._file()
    self.reviewed_files.add(current.path)
    self._log("file_reviewed", path=current.path, push_review=self._push_review)
    files = self.workspace.files
    indices = (*range(self.file_index + 1, len(files)), *range(self.file_index))
    next_file = next((index for index in indices if files[index].path not in self.reviewed_files), None)
    if next_file is None:
        self.confirm_accept = True
        if self._advance_completed_worktree(automatic=True):
            print(None)
            return
        if self._push_review and not self._edits:
            self._check_push_approval(push=False)
    else:
        self.file_index = next_file
        self.line_index = 0
        self._mark_current_page_visited()
    self._present()
    print(None)


def _impl_CodeReviewController__accept(self, action=None, *, advance_only=False):
    """Verify and accept the current review on a background worker.

    Parameters: self - review controller with the selected workspace; action - final delivery choice;
        advance_only - verify an intermediate checkout without authorizing a commit.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} action={action} advance_only={advance_only}")
    pinned = self.workspace.close_delivery if action else None
    session = self.sessions[self.session_index]
    root = self._worktree_path()
    baseline = self._baseline
    full_base = self.workspace.review_base if self.workspace else ""
    accepted = self._position()
    reviewed_snapshot = self.workspace.snapshot if self.workspace is not None else ""
    reviewed_files = self.workspace.files if self.workspace is not None else ()
    completion_review = self._completion_review
    required_close = self._required_close
    offer_push = required_close and self._window_action == _facade().WINDOW_ACTION_COMPLETE
    generation = self._generation
    self.accepting = True
    self.confirm_accept = False
    self.message = (
        "Verifying the reviewed task diff…"
        if completion_review
        else "Qwen is generating a conventional commit message…"
    )
    self._present()

    def work() -> None:
        """Recheck the reviewed content and report acceptance.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        note_completed = False
        note_error = ""
        result_label = "Committed"
        try:
            if baseline and self._redirect_saved_changes(generation, baseline):
                print(None)
                return
            refreshed = (
                reload_task(self.repository, root, full_base, offer_push, target_resolver(_facade().build_session_review_candidates))
                if full_base else self._load_selected_review(root, completion_review, required_close)
            )
            reason = review_changed(refreshed, reviewed_snapshot, reviewed_files, required_close, pinned)
            if reason:
                with self._lock:
                    if generation == self._generation:
                        self._apply_review_refresh(root, refreshed, reason)
                print(None)
                return
            dirty = self.repository.load_workspace(root)
            if advance_only and confirm_local_commit(self, generation, dirty):
                print(None)
                return
            if pinned and dirty.files:
                raise _facade().WorktreeChangedError("Checkout changed. Review it again.")
            if (completion_review or full_base) and not dirty.files:
                commit, subject = self.repository.head_identity(root)
                result_label = "Reviewed"
            else:
                diff = self.repository.diff_for_commit_message(root)
                subject = self.commit_message_generator.generate(root, diff)
                commit = self.repository.commit_all(
                    root,
                    subject,
                    expected_snapshot=refreshed.task_snapshot or refreshed.snapshot or None,
                )
        except _facade().WorktreeChangedError as error:
            try:
                refreshed = self._load_selected_review(root, completion_review, required_close)
            except Exception as reload_error:
                self._apply_accept_error(reload_error)
                print(None)
                return
            self._apply_review_refresh(root, refreshed, str(error))
            print(None)
            return
        except Exception as error:  # Git/Qwen boundary; changes remain retryable
            self._apply_accept_error(error)
            print(None)
            return
        if accepted is not None and isinstance(self.state_store, _facade().ReviewStateStore):
            try:
                if session.review_worktrees and completion_review and not dirty.files:
                    # Enter may advance to another checkout before the user closes the task.
                    self.state_store.save(accepted)
                else:
                    self.state_store.discard(accepted)
            except OSError as error:
                self._log("state_clear_failed", error=str(error), level="warn")
        if pinned:
            with self._lock:
                if self.active and generation == self._generation:
                    submit_delivery(
                        action, pinned, session, self._record_delivery_review, self.close,
                        self._queue_side_push, self._queue_note_completion,
                    )
            print(None)
            return
        if (session.note_id or required_close) and self._confirm_completion:
            # Scoped entry (F4 / notes-menu Right): completing the feature
            # also closes its tmux session, so ask before moving it to Done.
            push_candidate, push_reviewed = (
                self._approved_close_delivery(root, reviewed_changes(refreshed)) if offer_push else (None, False)
            )
            self._apply_accept_pending(
                session,
                commit,
                subject,
                result_label=result_label,
                generation=generation,
                push_candidate=push_candidate,
                push_reviewed=push_reviewed,
            )
            print(None)
            return
        if session.note_id and session.review_worktrees is None:
            if self.job_coordinator is not None:
                with self._lock:
                    self._queue_note_completion(
                        [session.note_id], session.task_description or session.project_name,
                    )
                print(None)
                return
            try:
                note_completed = bool(self.complete_note(session.note_id))
            except Exception as error:  # Commit already exists; report note failure accurately
                note_error = str(error)
                self._log("note_completion_failed", error=note_error, level="warn")
        self._apply_accept_success(
            commit,
            subject,
            linked_note=bool(session.note_id and session.review_worktrees is None),
            note_completed=note_completed,
            note_error=note_error,
        )
        print(None)

    self._submit(work, name="phrase-automation-review-accept")
    self._log("accept_started", worktree=str(root), note_id=session.note_id)
    print(None)


def _impl_CodeReviewController__apply_review_refresh(self, root: Path, workspace: ReviewWorkspace, message: str):
    """Replace a stale review after concurrent worktree edits are detected."""
    with self._lock:
        if not self.active:
            return
        self.workspace = workspace
        self._warm_visual_cache()
        self.accepting = False
        self.loading = False
        self.confirm_accept = False
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self.file_index = 0
        self.line_index = 0
        self.worktree_index = next(
            (i for i, item in enumerate(workspace.worktrees) if item.path == root),
            0,
        )
        self._mark_current_page_visited()
        self.message = message
        self._present()
    self._log("review_refreshed", worktree=str(root), files=len(workspace.files))


