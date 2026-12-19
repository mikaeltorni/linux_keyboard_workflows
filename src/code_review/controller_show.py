"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): show.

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

from .controller_constants import RouteDecision, WINDOW_ACTION_COMPLETE


def _impl_CodeReviewController__vibe_confirm_matched_sessions(self, generation: int | None, *, sessions: list[ReviewSession], title: str, note_ids: list[str] | None=None, action: str=WINDOW_ACTION_COMPLETE, center: tuple[int, int] | None=None, vibe_names: set[str] | None=None):
    """Show an on-window confirm before running a window-scoped action.

    Does not open the worktree diff. Enter runs the action's store callback
    (the same :attr:`complete_note` path as review acceptance for § + 0);
    Esc cancels.

    Parameters: self - review controller; generation - queued request id or
        None for a direct confirmation; sessions - matched vibe sessions;
        title - compact Kitty title; note_ids - optional exact linked note ids;
        action - confirmation kind; center - optional window center;
        vibe_names - optional refreshed vibe project set.
    Returns: a swallow decision with the confirmation active.
    """
    print(f"self={object.__repr__(self)} generation={generation} sessions={sessions} title={title} note_ids={note_ids} action={action} center={center} vibe_names={vibe_names}")
    spec = _facade().WINDOW_NOTE_ACTION_SPECS[action]
    resolved: list[str] = []
    seen: set[str] = set()
    for note_id in note_ids or []:
        normalized = (note_id or "").strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            resolved.append(normalized)
    # Fallback only when the title matched exactly one linked session note
    # (never bulk-complete every session on the project path).
    if not resolved:
        session_ids = [
            (session.note_id or "").strip()
            for session in sessions
            if (session.note_id or "").strip()
        ]
        unique = list(dict.fromkeys(session_ids))
        if len(unique) == 1:
            resolved = unique
    # Only the focused window's note — never every session on the project.
    display = _facade()._display_title_for_confirm(title, sessions)
    self._log(
        "vibe_confirm_title",
        action=action,
        title=title,
        display=display,
        note_count=len(resolved),
        center=center,
    )
    result = (False, None, None)
    with self._lock:
        if generation is not None and generation != self._generation:
            print(result)
            return result
        if vibe_names is not None:
            self.vibe_project_names = vibe_names
        self._window_action = action
        self._cancel_vibe_result_timer()
        # Empty sessions so _render cannot show multi-session review chrome.
        self._generation += 1
        self._completion_without_review = False
        self._vibe_push_session = sessions[0] if sessions else None
        self.sessions = []
        self._included_vibe = True
        self.session_index = 0
        self.active = True
        self.loading = False
        self.accepting = False
        self.confirm_accept = False
        self._confirm_completion = False
        self._completion_review = False
        self._required_close = False
        self._completion_on_close = None
        self.pending_completion = None
        self.workspace = None
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self._vibe_confirm_ui = True
        self._vibe_confirm_center = center
        self._vibe_confirm_display_title = display
        self._vibe_result_visible = False
        if resolved:
            self.pending_vibe_complete = tuple(resolved)
            self.message = (
                f"{spec.prompt.format(display=display)}\n"
                f"Enter = confirm · {self._side_push_hint()}Esc = cancel"
            )
        else:
            self.pending_vibe_complete = None
            self.message = (
                f"No in-progress note for this window:\n“{display}”\n"
                f"{self._side_push_hint()}Esc closes."
            )
        self._present(reopen=True, vibe_confirm=True)
        self.preparing_open = False
    print(result)
    return result


def _impl_CodeReviewController__summary_step(self):
    """Identify a publication or external import card with a continue action.

    Parameters: self - review controller with its current selection.
    Returns: whether Right or Enter can leave this summary.
    """
    print(f"self={object.__repr__(self)}")
    result = bool(
        self._required_close and self.workspace
        and (self.workspace.published_ref or self.workspace.external_delta)
        and not self.workspace.files and self.pending_completion is None
        and self._multiple_cli_worktrees()
    )
    print(result)
    return result


def _impl_CodeReviewController__task_review_worktrees(self, workspace: ReviewWorkspace):
    """Limit completion navigation to checkouts belonging to the selected tasks.

    Parameters: self - review controller; workspace - currently loaded checkout and its siblings.
    Returns: exact task worktrees for the navigation bar.
    """
    print(f"self={object.__repr__(self)} workspace.root={workspace.root}")
    if self.sessions and self.sessions[self.session_index].review_worktrees:
        paths = self.sessions[self.session_index].review_worktrees
        result = tuple(
            _facade().WorktreeInfo(_facade().Path(path), workspace.branch if _facade().Path(path) == workspace.root else _facade().Path(path).name)
            for path in paths
        )
        print(result)
        return result
    registered = {
        item.path.resolve(): item
        for item in workspace.worktrees
    }
    task_worktrees: list[_facade().WorktreeInfo] = []
    seen: set[_facade().Path] = set()
    for session in self.sessions:
        session_path = _facade().Path(session.project_path).resolve()
        containing = [
            path
            for path in registered
            if session_path == path or session_path.is_relative_to(path)
        ]
        worktree_path = (
            max(containing, key=lambda path: len(path.parts))
            if containing
            else session_path
        )
        if worktree_path in seen:
            continue
        seen.add(worktree_path)
        task_worktrees.append(
            registered.get(worktree_path)
            or _facade().WorktreeInfo(worktree_path, worktree_path.name or str(worktree_path))
        )
    result = tuple(task_worktrees) or (_facade().WorktreeInfo(workspace.root, workspace.branch),)
    print(result)
    return result


def _impl_CodeReviewController__switch_session(self, offset: int):
    """Select another live session and load its checkout.

    Parameters: self - review controller; offset - signed selection step.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} offset={offset}")
    if len(self.sessions) < 2:
        print(None)
        return
    self._stage_current_review()
    self.session_index = (self.session_index + offset) % len(self.sessions)
    self.confirm_accept = False
    self.reviewed_files.clear()
    self.visited_pages.clear()
    self._review_notice = ""
    self.loading = True
    self.workspace = None
    self.message = "Loading session worktree diff…"
    self._present()
    self._queue_load(self.sessions[self.session_index].project_path)
    print(None)


def _impl_CodeReviewController__stage_current_review(self):
    """Hand off progress for the next load worker without input-thread I/O.

    Parameters: self - controller before changing checkout.
    Returns: captured position or None if no review can be saved.
    """
    print(f"self={object.__repr__(self)}")
    position = None if self._edits else self._position()
    if position and isinstance(self.state_store, _facade().ReviewStateStore):
        self.state_store.stage(position)
    print(position)
    return position


def _impl_CodeReviewController__switch_worktree(self, offset: int):
    """Select a linked checkout and schedule its diff.
    Parameters: self - review controller; offset - signed movement in checkout order.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} offset={offset}")
    if self._push_review:
        if self._multiple_cli_worktrees():
            position = self._stage_current_review()
            plan = self._session_plan
            if self.workspace is not None:
                plan.patches[plan.index].baseline = self._baseline
                plan.remember(self._push_candidate, self.workspace, position,
                              self.confirm_accept, self._push_review_notified)
            self._load_push_candidate(*plan.select(offset), reopen=False)
        print(None)
        return
    scoped = self._multiple_cli_worktrees()
    if scoped:
        self._remember_scoped_review(self._stage_current_review())
        session = self.sessions[self.session_index]
        paths = session.review_worktrees
        self.worktree_index = (paths.index(session.project_path) + offset) % len(paths)
        target = paths[self.worktree_index]
        self.sessions[self.session_index] = _facade().replace(session, project_path=target)
    elif self.workspace and len(self.workspace.worktrees) > 1:
        self._stage_current_review()
        worktrees = self.workspace.worktrees
        self.worktree_index = (self.worktree_index + offset) % len(worktrees)
        target = worktrees[self.worktree_index].path
    else:
        print(None)
        return
    self.confirm_accept = False
    self.workspace = None
    self.reviewed_files.clear()
    self.visited_pages.clear()
    self._review_notice = ""
    self.loading = True
    self.message = "Loading linked worktree diff…"
    self._present()
    if self._required_close and scoped:
        self._queue_initial_load(resume=False, summary_action="browse")
    else:
        self._queue_load(target)
    print(None)


def _impl_CodeReviewController__skip_review(self):
    """Offer the close confirmation immediately without Git or state-file I/O.

    Parameters: self - the scoped review controller with a selected session.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    session = self.sessions[self.session_index]
    if self.workspace is not None:
        self.sessions[self.session_index] = _facade().replace(
            session, project_path=str(self.workspace.root),
        )
    self._generation += 1
    self._completion_without_review = True
    self.pending_completion = (
        session.note_id, "", "No Git review performed", "Review skipped",
    )
    self.workspace = None
    self.confirm_accept = False
    self.accepting = False
    self.loading = False
    self.message = (
        "Review skipped; nothing committed or pushed.\n"
        "Existing checkout changes are left in place.\n"
        f"{self._close_confirmation_text(session)}"
    )
    self._present()
    self._log("review_skipped", note_id=session.note_id, git_work=False)
    print(None)


def _impl_CodeReviewController__side_push_hint(self):
    """Return the separate push control when a target and job panel exist."""
    if self._completion_without_review or not self._window_action_allows_push():
        return ""
    target = self._vibe_push_session if self._vibe_confirm_ui else (
        self.sessions[self.session_index] if self.sessions else None
    )
    return "P = push committed changes · " if target and self.job_coordinator else ""


def _impl_CodeReviewController__start_side_push(self):
    """Prepare one session checkout's push off-thread; never complete its note.

    Called with the controller lock held. Vibe P explicitly approves a push;
    non-vibe P opens the shared upstream-diff reviewer even for private repos.
    Missing upstreams are reported, never invented. Esc invalidates the scan.
    """
    if self._completion_without_review or not self._window_action_allows_push():
        return False, None, None
    session = self._vibe_push_session if self._vibe_confirm_ui else (
        self.sessions[self.session_index] if self.sessions else None
    )
    if session is None or self.job_coordinator is None:
        return False, None, None
    path = str(self.workspace.root) if self.workspace else session.project_path
    vibe = bool(_facade()._classify_vibe([session], self.vibe_project_names)[0])
    self._generation += 1
    generation = self._generation
    self.loading = True
    self.message = f"Preparing push for {path}…\nEsc = cancel"
    self._present()
    self._log("side_push_requested", path=path, vibe=vibe)

    def prepare() -> None:
        try:
            count = _facade().compute_unpushed_count(path)
            if count is None:
                raise RuntimeError("Checkout or upstream unavailable; configure its upstream before pushing.")
            if count == 0:
                raise RuntimeError("No unpushed commits in this checkout. Uncommitted changes are not pushed.")
            plan = _facade().build_unpushed_push_plan(
                [(session.project_name, path, count)], logger=self.logger,
            )
            if len(plan.candidates) != 1:
                raise RuntimeError("Unable to prepare this checkout for push.")
            candidate = plan.candidates[0]
            with self._lock:
                if not self.active or generation != self._generation:
                    return
                self.loading = False
                if vibe:
                    self.close()
                    self._queue_side_push(candidate)
                else:
                    origin_close = self._completion_on_close
                    self.open_for_unpushed_project(
                        candidate,
                        on_push=self._queue_side_push,
                        on_reviewed=lambda item: None,
                        on_close=origin_close or (lambda: None),
                    )
        except Exception as error:
            with self._lock:
                if self.active and generation == self._generation:
                    self.loading = False
                    self.message = f"Push not started: {error}\n{self._side_push_hint()}Enter = continue completion · Esc = close"
                    self._present()
            self._log("side_push_prepare_failed", path=path, error=str(error), level="warn")

    self._submit(prepare, name="phrase-automation-side-push-prepare")
    return False, None, None


def _impl_CodeReviewController__verify_push(self, generation: int, baseline: editor_changes.Snapshot):
    """Resume the normal push action only for unchanged reviewed files.
    Parameters: self - controller; generation - request; baseline - displayed checkout.
    Returns: None.
    """
    print(f"{self=} {generation=} {baseline=}")
    try:
        if not self._redirect_saved_changes(generation, baseline):
            with self._lock:
                if generation == self._generation:
                    self.accepting = False
                    if self._push_after_check:
                        self._request_unpushed_push()
                    else:
                        self._notify_unpushed_reviewed()
    except Exception as error:
        self._editor_error(generation, error)
    print(None)


def _impl_CodeReviewController__show_edits(self, *, combined: bool):
    """Start a fresh file and page walk of the editor changes.
    Parameters: self - controller; combined - include conflicting earlier work.
    Returns: None.
    """
    print(f"{self=} {combined=}")
    self._combined = combined
    files = self._edits.combined if combined else self._edits.files
    self.workspace = _facade().replace(self.workspace, files=files)
    self._warm_visual_cache()
    self.reviewed_files.clear()
    self.visited_pages.clear()
    self.file_index = self.line_index = 0
    self.confirm_accept = False
    self._review_notice = self.message = ""
    self._mark_current_page_visited()
    self._present(reopen=not combined)
    print(None)


def _impl_CodeReviewController__suspend_for_editor(self, target: Path, target_line: int):
    """Preserve the review selection independently of the editor destination.
    Parameters: self - review, target - file to open, target_line - one-based line.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} {target=} {target_line=}")
    position = self._stage_current_review()
    generation = self._generation
    self._suspended_generation = generation
    self.active = False
    self._present(visible=False)

    def work() -> None:
        """Save position and launch editor.
        Parameters: none.
        Returns: None.
        """
        print(f"parameters=none")
        try:
            if position is not None:
                if isinstance(self.state_store, _facade().ReviewStateStore):
                    self.state_store.flush()
                else:
                    self.state_store.save(position)
            self.cursor_launcher(target, target_line)
        except Exception as error:
            with self._lock:
                if self._suspended_generation == generation:
                    self._review_notice = f"Cannot open editor: {error}"
                    self.return_to_review()
        print(None)

    self._submit(work, name="phrase-automation-review-cursor")
    self._log("cursor_open", path=str(target), line=target_line)
    print(None)


def _impl_CodeReviewController__switch_file(self, offset: int):
    """Cycle files without marking the current file reviewed."""
    if self.workspace is None or len(self.workspace.files) < 2:
        return
    self.file_index = (self.file_index + offset) % len(self.workspace.files)
    self.line_index = 0
    self.confirm_accept = False
    self._log(
        "file_switched",
        file_index=self.file_index,
        file_count=len(self.workspace.files),
    )


def _impl_CodeReviewController__show_next_unvisited_page(self):
    """Open the first unseen page and show a reminder while more pages remain.
    Parameters: self - active review and its tracked page visits.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    file = self._file()
    visited = self.visited_pages.get(file.path, set())
    unseen = next(
        (page for page in range(self._page_count(file)) if page not in visited),
        None,
    )
    if unseen is None:
        print(None)
        return
    _rows, owners = self._visual_diff_rows(file)
    self.line_index = owners[min(unseen * self._visible_diff_rows(), len(owners) - 1)] if owners else 0
    self._mark_current_page_visited()
    seen = len(self.visited_pages.get(file.path, set()))
    total = self._page_count(file)
    self._review_notice = (
        "" if self._current_file_pages_complete()
        else f"⚠ Visit every page before review ({seen}/{total} seen)."
    )
    self._present()
    self._log(
        "file_review_blocked_unseen_pages",
        path=file.path,
        seen=seen,
        pages=total,
    )
    print(None)


def _impl_CodeReviewController__standalone_sidebar(self):
    """Keep the selector visible when a checkout has no diff rows.
    Parameters: self - review controller.
    Returns: right-aligned rows alongside a blank diff column.
    """
    print(f"self={object.__repr__(self)}")
    result = [f"{' ' * _facade().REVIEW_DIFF_COLUMN_CHARS} │ {cell}" for cell in self._cli_sidebar()]
    print(result)
    return result


def _impl_CodeReviewController__submit(self, work: Callable[[], None], *, name: str):
    if self.submit is not None:
        self.submit(work)
        return
    _facade().threading.Thread(target=work, name=name, daemon=True).start()


