"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): accept.

The facade controller.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from .. import native

import bisect
from .progress import file_deltas
from collections import deque
from dataclasses import dataclass, replace
from functools import partial
import re
import subprocess
import sys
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
from .progress import Totals, already_reviewed, external_summary, progress_row
from .session_review import SessionReview
from .models import LocalRange
from .completion_scope import CompletionScope, SummaryAction, advance_summary, completion_label, settled
from .dismissed_merge import apply_close_dismissal
from .inline_delivery import reload_task, review_changed, reviewed_changes, submit_delivery
from .checkout_loader import target_resolver
from .session_completion import confirm_local_commit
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
    """Show the result of a window-scoped action.
    Parameters: self - controller; display - task name; completed - moved ids; errors - failures; action - selected command.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} display=<private> completed={len(completed)} errors={len(errors)} action={action}")
    spec = _facade().WINDOW_NOTE_ACTION_SPECS[action]
    with self._lock:
        if not self.active:
            print(None)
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
    print(None)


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
            self._scope.index(requested, workspace, file_deltas(workspace))
        self.loading = False
        self.message = ""
        self.worktree_index = next(
            (i for i, item in enumerate(workspace.worktrees) if item.path == requested),
            next((i for i, item in enumerate(workspace.worktrees) if item.path == workspace.root), 0),
        )
        self.reader.select(0)
        if (self._required_close and self._completion_review and _facade().settled(workspace)
                and self._advance_settled_workspace(workspace, push_candidate, continue_published, selected)):
            print(None)
            return
        if self._push_review and self._session_plan:
            patch = self._session_plan.patches[self._session_plan.index]
            if patch.candidate == self._push_candidate:
                patch.changes = file_deltas(workspace)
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
            self.reader.approve_only([file.path for file in workspace.files])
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
    result = native.review_module().advance_settled(
        self, _facade(), workspace, push_candidate, continue_published, selected,
    )
    print(result)
    return result


def _impl_CodeReviewController__apply_load_error(self, generation: int, error: Exception):
    """Report a load failure and retain the explicit skip gate for stack sessions.

    Parameters: self - review controller; generation - request being loaded;
        error - exception from the review worker.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} generation={generation} error=<private>")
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
    result = native.review_module().advance_completed(self, _facade(), automatic)
    print(result)
    return result


def _impl_CodeReviewController__advance_or_accept(self):
    """Review one fully seen file and advance to the next unchecked file.

    Parameters: self - review controller with the current file selection.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    native.review_module().advance_or_accept(self)
    print(None)


def _impl_CodeReviewController__accept(self, action=None, *, advance_only=False):
    """Verify and accept the current review on a background worker.

    Parameters: self - review controller with the selected workspace; action - final delivery choice;
        advance_only - verify an intermediate checkout without authorizing a commit.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} action={action} advance_only={advance_only}")
    native.review_module().accept(self, _facade(), sys.modules[__name__], action, advance_only)
    print(None)


def _impl_CodeReviewController__apply_review_refresh(self, root: Path, workspace: ReviewWorkspace, message: str):
    """Replace a stale review after concurrent worktree edits are detected.
    Parameters: self - review controller; root - checkout; workspace - new diff; message - change notice.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} root={root} workspace=<private> message=<private>")
    with self._lock:
        if not self.active:
            print(None)
            return
        self.workspace = workspace
        self._warm_visual_cache()
        self.accepting = False
        self.loading = False
        self.confirm_accept = False
        self.reader.clear()
        self._review_notice = ""
        self.reader.select(0)
        self.worktree_index = next(
            (i for i, item in enumerate(workspace.worktrees) if item.path == root),
            0,
        )
        self._mark_current_page_visited()
        self.message = message
        self._present()
    self._log("review_refreshed", worktree=str(root), files=len(workspace.files))
    print(None)


