"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): restart.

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
from .checkout_loader import load_concurrently
from .completion_scope import CompletionScope, SummaryAction, advance_summary, completion_label, settled
from .dismissed_merge import apply_close_dismissal
from .inline_delivery import reload_task
from .target_resolver import target_resolver
from .worktree_scroll import SCROLL_BAR_CELLS
from .worktree_sidebar import (
    close_prompt, empty_review_frame, format_worktree_row, presentation_style, session_worktree_features,
    worktree_rows,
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
from .state import ReviewStateStore
from .resume import initial_target, matching_position, saved_positions

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "controller")

from .controller_constants import RouteDecision


def _impl_CodeReviewController_set_session_provider(self, provider: Callable[[], list[ReviewSession]]):
    """Replace the cached live-session provider after monitor wiring."""
    self.session_provider = provider


def _impl_CodeReviewController__show_global_review(self, generation: int, *, all_sessions: list[ReviewSession], vibe_names: set[str], force: bool):
    """Open immediately with a loading state and scan Git on a worker.

    Parameters: self - review controller; generation - current request id;
        all_sessions - resolved live sessions;
        vibe_names - refreshed vibe projects; force - include vibe-mode projects.
    Returns: a decision swallowing the review shortcut.
    """
    print(f"self={object.__repr__(self)} generation={generation} all_sessions={all_sessions} vibe_names={vibe_names} force={force}")
    result = (False, None, None)
    with self._lock:
        if generation != self._generation:
            print(result)
            return result
        self.vibe_project_names = vibe_names
        self._cancel_vibe_result_timer()
        self._push_review = False
        self._push_candidate = None
        self._push_on_project = None
        self._push_on_reviewed = None
        self._push_on_close = None
        self._push_review_notified = False
        if force:
            vibe_sessions, normal_sessions = _facade()._classify_vibe(
                all_sessions, self.vibe_project_names
            )
            # Honor vibe ordering but keep matched sessions reachable.
            self.sessions = normal_sessions + vibe_sessions
            self._included_vibe = bool(vibe_sessions)
        else:
            _vibe, self.sessions = _facade()._classify_vibe(all_sessions, self.vibe_project_names)
            self._included_vibe = False
        self.session_index = 0
        self.active = True
        self.loading = bool(self.sessions)
        self.accepting = False
        self.confirm_accept = False
        self._confirm_completion = False
        self._completion_review = False
        self._required_close = False
        self._completion_on_close = None
        self.pending_completion = None
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self._vibe_confirm_ui = False
        self._vibe_confirm_center = None
        self._vibe_result_visible = False
        if not self.sessions:
            if _facade()._vibe_and_skipped(all_sessions, self.vibe_project_names):
                self.message = (
                    "No reviewable sessions — vibe-mode projects are skipped. "
                    "Hold Ctrl + Right to force a review."
                )
            else:
                self.message = "No live in-progress agent sessions to review."
        else:
            self.message = "Loading exact worktree diff…"
        self._present(reopen=True)
        if self.sessions:
            self._queue_initial_load()
        self.preparing_open = False
    self._log("open", sessions=len(self.sessions), force=force)
    print(result)
    return result


def _impl_CodeReviewController__sessions_for_tmux(self, sessions: list[ReviewSession], tmux_name: str):
    """Resolve only a uniquely owned tmux session for taskbar review.

    Parameters: self - review controller; sessions - live review sessions; tmux_name - exact tmux name.
    Returns: one session, or an empty list when missing or ambiguous.
    """
    print(f"self={object.__repr__(self)} sessions={sessions} tmux_name={tmux_name}")
    matches = [session for session in sessions if session.tmux_name == tmux_name]
    result = matches if len(matches) == 1 else []
    print(result)
    return result


def _impl_CodeReviewController__sessions_for_title_notes(self, all_sessions: list[ReviewSession], title_note_ids: list[str]):
    """Return the single live session owned by the focused window's note.

    A note identified by the focused title is authoritative: never fall back
    to another task just because its project name matches. An ambiguous
    match (several notes, or one note claimed by sessions in different
    checkouts) resolves to nothing so no action can hit the wrong task.

    Args:
        all_sessions: Every live review session in the snapshot.
        title_note_ids: Note ids resolved from the focused window title.

    Returns:
        A list holding at most one session.
    """
    linked = [s for s in all_sessions if s.note_id in title_note_ids]
    identities = {(s.note_id, s.project_path) for s in linked}
    if len(title_note_ids) == 1 and len(identities) == 1:
        return linked[:1]
    return []


def _impl_CodeReviewController__run_window_action(self, note_ids: list[str], display: str, action: str, *, tmux_name: str=''):
    """Worker: run one confirmed window-scoped action and show the result.

    Parameters: self - review controller; note_ids - confirmed note ids;
        display - confirmation label; action - requested note operation;
        tmux_name - exact reviewed session, if supplied.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} note_ids={note_ids} display={display} action={action} tmux_name={tmux_name}")
    moved: list[str] = []
    errors: list[str] = []
    for note_id in note_ids:
        try:
            if self._apply_confirmed_note(action, note_id, tmux_name):
                moved.append(note_id)
            else:
                errors.append(f"{note_id}: already absent from In Progress")
        except Exception as error:
            errors.append(f"{note_id}: {error}")
            self._log(
                "window_action_note_failed",
                action=action,
                note_id=note_id,
                error=str(error),
                level="warn",
            )
    self._apply_vibe_complete_result(display, moved, errors, action=action)
    print(None)


def _impl_CodeReviewController__schedule_vibe_result_auto_close(self):
    """Arm the background timer that closes a completed F4 result.

    The timer is cancellable so a manual close or a new review cannot be
    interrupted by a stale completion callback. It runs outside the
    grabbed input thread and only invokes the controller's nonblocking
    close path.
    """
    self._cancel_vibe_result_timer()
    timer: _facade().threading.Timer

    def close_result() -> None:
        self._auto_close_vibe_result(timer)

    timer = _facade().threading.Timer(_facade().VIBE_COMPLETE_RESULT_HIDE_SECONDS, close_result)
    timer.daemon = True
    self._vibe_result_timer = timer
    timer.start()
    self._log(
        "vibe_complete_result_auto_close_scheduled",
        delay_seconds=_facade().VIBE_COMPLETE_RESULT_HIDE_SECONDS,
    )


def _impl_CodeReviewController__scan_scope_files(self, scope: CompletionScope, paths: tuple[str, ...], positions: tuple[ReviewPosition, ...], required: bool):
    """Index sibling task files on the load worker while this review owns the checklist.

    Parameters: self - review controller; scope - originating review; paths - sibling roots;
        positions - saved task progress; required - enforce stack review.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} scope={object.__repr__(scope)} paths={paths} "
          f"positions={len(positions)} required={required}")
    with self._lock:
        pending = [path for path in map(_facade().Path, paths) if path not in scope.files]
    for path, workspace in load_concurrently(
        pending, lambda path: self._load_selected_review(path, True, required),
        lambda: scope is self._scope and self.active,
    ):
        with self._lock:
            if scope is self._scope and self.active and path not in scope.files:
                scope.index(path, workspace)
                if workspace and workspace.files:
                    saved = _facade().matching_position(positions, workspace)
                    if saved and saved.mode and self._scope_progress is not None:
                        self._scope_progress[path] = saved
                self._present()
    print(None)


def _impl_CodeReviewController__restore_file_position(self, workspace: ReviewWorkspace, restore: ReviewPosition):
    """Restore file checks, valid pages and cursor for the matching snapshot.
    Parameters: self - review controller; workspace - loaded patch; restore - verified cursor.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} workspace={workspace.root} restore={restore}")
    if restore.mode and restore.page_size != self._visible_diff_rows():
        restore = _facade().replace(restore, visited_pages=())
    if restore.mode:
        self.confirm_accept = bool(workspace.files) and all(
            file.path in restore.reviewed_files for file in workspace.files
        )
    self.reviewed_files = set(restore.reviewed_files)
    restored_pages = {path: set(pages) for path, pages in restore.visited_pages}
    self.visited_pages = {
        file.path: {
            page
            for page in restored_pages.get(file.path, set())
            if 0 <= page < self._page_count(file)
        }
        for file in workspace.files
        if file.path in restored_pages
    }
    # Positions saved before page tracking only carried a reviewed
    # file set. Treat those files as fully seen so the additive
    # state format never revokes an earlier completed review.
    for file in workspace.files:
        if (
            file.path in self.reviewed_files
            and file.path not in self.visited_pages
        ):
            self.visited_pages[file.path] = set(
                range(self._page_count(file))
            )
    file_index = next(
        (i for i, item in enumerate(workspace.files) if item.path == restore.file_path),
        None,
    )
    if file_index is not None:
        self.file_index = file_index
        self.line_index = min(
            restore.line_index,
            max(len(workspace.files[file_index].lines) - 1, 0),
        )
    print(None)


def _impl_CodeReviewController__save_batch_request(self, generation, candidate, save, advance):
    """Hand off to the publisher only after local persistence succeeds.
    Parameters: self - review controller; generation - original review; candidate - submitted range;
        save - optional durable submission callback; advance - schedule publication and the next patch.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} generation={generation} candidate={candidate} save={save} advance={advance}")
    try:
        if save:
            save(candidate)
    except Exception as error:
        with self._lock:
            if generation == self._generation:
                self.accepting = False
                self._review_notice = f"Could not save submission: {error}"
                self._present()
    else:
        with self._lock:
            if generation == self._generation:
                self.accepting = False
                advance(candidate)
                if generation == self._generation:
                    if self._session_plan and len(self._session_plan.patches) > 1:
                        self._load_push_candidate(*self._session_plan.select(0, submitted=True), reopen=False)
                    else:
                        self.close()
    print(None)


def _impl_CodeReviewController__restart_full_review(self, generation: int, before: editor_changes.Snapshot):
    """Reload from the original base and clear all approval and navigation state.
    Parameters: self - review controller; generation - returning request; before - initial checkout.
    Returns: None.
    """
    print(f"{self=} {generation=} {before=}")
    with self._lock:
        if generation != self._generation:
            print(None)
            return
        base = self.workspace.review_base or before.head
        candidate = self._push_candidate if self._push_review else None
        self._edits = None
        self.active = self.loading = True
        self.accepting = self.confirm_accept = self._push_review_notified = False
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self.message = "Refreshing full review…"
        self._present(reopen=True)
    try:
        if candidate:
            revised = _facade().editor_changes.revised_candidate(candidate, before, base)
            with self._lock:
                if generation == self._generation:
                    self._select_push_candidate(revised)
                    self._queue_unpushed_load(revised)
        else:
            offer_push = self._required_close and self._window_action == _facade().WINDOW_ACTION_COMPLETE
            workspace = reload_task(self.repository, before.root, base, offer_push, target_resolver(_facade().build_session_review_candidates))
            self._apply_workspace(generation, before.root, workspace)
    except Exception as error:
        self._apply_load_error(generation, error)
    print(None)


def _impl_CodeReviewController_return_to_review(self):
    """Reopen only the exact review suspended for the editor or agent.
    Parameters: self - controller holding the review selection and callbacks.
    Returns: whether a suspended review resumed.
    """
    print(f"{self=}")
    with self._lock:
        resumed = not self.active and self._suspended_generation == self._generation
        if resumed:
            self._suspended_generation = None
            if self._baseline:
                self._submit(_facade().partial(self._inspect_return, self._generation, self._baseline),
                             name="review-editor-changes")
            else:
                self.active = True
                self._present(reopen=True)
    print(resumed)
    return resumed


def _impl_CodeReviewController__save_position_worker(self, position: ReviewPosition):
    """Persist one captured position on a background worker."""
    try:
        self.state_store.save(position)
    except OSError as error:
        self._log("state_save_failed", error=str(error), level="warn")


def _impl_CodeReviewController__selected_line(self):
    lines = self._file().lines
    if not lines:
        return _facade().DiffLine("context", "", 1, 1)
    return lines[min(self.line_index, len(lines) - 1)]


def _impl_CodeReviewController__short_review_path(path: str, *, width: int=28):
    """Leading-truncate a review-map path while preserving its basename."""
    if len(path) <= width:
        return path
    tail = path[-(width - 1) :]
    return f"…{tail}"


def _review_map_row(self, index: int, number: int, grouped: bool) -> str:
    """Build one file's review map row.
    Parameters: self - active review; index - file position; number - displayed file number;
        grouped - whether the row is in the scrollable multi-worktree sidebar.
    Returns: a formatted row with the file's changes and page coverage.
    """
    print(f"self={object.__repr__(self)} index={index} number={number} grouped={grouped}")
    file = self.workspace.files[index]
    visited = self.visited_pages.get(file.path, set())
    page_count = self._page_count(file)
    pointer = "▶" if index == self.file_index else " "
    reviewed = "✓" if file.path in self.reviewed_files else " "
    coverage = self._visited_page_summary(visited, page_count)
    delta = "binary" if file.binary else f"+{file.additions} -{file.deletions}"
    row = (
        f"    {pointer}{reviewed} {number:02} {self._short_review_path(file.path, width=24):<24} "
        f"{delta:>11}  {len(visited)}/{page_count} {coverage}"
    )
    width = _facade().REVIEW_MAP_COLUMN_CHARS - (SCROLL_BAR_CELLS if grouped else 0)
    if text_display_width(row) > width:
        while text_display_width(row) >= width:
            row = row[:-1]
        row += "…"
    result = _facade().format_review_map_text(row, reviewed=file.path in self.reviewed_files)
    print(result)
    return result


def _impl_CodeReviewController__review_map_lines(self):
    """Build independently colored file/page coverage cells for this page.

    Parameters: self - active review and its page coverage.
    Returns: formatted map rows aligned with the visible diff.
    """
    print(f"self={object.__repr__(self)}")
    assert self.workspace is not None
    files = self.workspace.files
    grouped = self._multiple_cli_worktrees()
    page_size = self._visible_diff_rows()
    done = sum(file.path in self.reviewed_files for file in files)
    lines = [_facade().format_review_map_text(
        f"REVIEW MAP   ✓ {done}/{len(files)} reviewed    ● seen  ○ unseen"
    )]
    if not files:
        print(lines)
        return lines
    notices = ()
    if self.workspace.push_files:
        notices = (
            _facade().format_review_map_text("After merging, the push patch differs from the task diff."),
            _facade().format_review_map_text("Check [push] to verify what will be published."),
        )
    if grouped:
        # The list scrolls over every file, so only its visible rows are built.
        first, _ = self._file_number(0)
        active = [*notices, *(partial(_review_map_row, self, index, first + index, True) for index in range(len(files)))]
        result = self._cli_sidebar(active)
        print(result)
        return result
    label = self.workspace.root.name or self.workspace.branch or str(self.workspace.root)
    lines.append(format_worktree_row(
        label, _facade().REVIEW_MAP_COLUMN_CHARS, selected=True, complete=done == len(files),
    ))
    feature = session_worktree_features(self).get(str(self.workspace.root))
    if feature:
        lines.append(_facade().format_review_map_text(f"    Feature: {feature}"))
    lines.extend(notices)
    slots = max(page_size - len(lines) - 2, 1)
    start = min(
        max(self.file_index - slots // 2, 0),
        max(len(files) - slots, 0),
    )
    end = min(start + slots, len(files))
    if start:
        lines.append(_facade().format_review_map_text(f"    ↑ {start} files"))
    first, _ = self._file_number(start)
    lines.extend(_review_map_row(self, index, first + index - start, False) for index in range(start, end))
    if end < len(files):
        lines.append(_facade().format_review_map_text(f"    ↓ {len(files) - end} files"))
    result = lines[:page_size]
    print(result)
    return result


def _impl_CodeReviewController__review_action_hint(self):
    """Describe what Right will do at the current page coverage.
    Parameters: self - active review controller.
    Returns: the next review action with its key.
    """
    print(f"self={object.__repr__(self)}")
    action = "check file" if self._current_file_pages_complete() else "next unseen page"
    result = _facade().REVIEW_HUNK_ROW_MARKER + f"Review     ← previous file · → {action}"
    print(result)
    return result


def _impl_CodeReviewController__review_worktree_indicator(self):
    """Name every checkout in the review scope and mark the active one."""
    assert self.workspace is not None
    worktrees = self.workspace.worktrees
    if not worktrees:
        label = self.workspace.root.name or self.workspace.branch
        return [f"Review worktree: {label}"]

    labels = [item.path.name or item.branch or str(item.path) for item in worktrees]
    if len(set(labels)) != len(labels):
        labels = [f"{item.path.parent.name}/{item.path.name}" for item in worktrees]
    labels = [self._short_review_path(label, width=32) for label in labels]
    selected = min(max(self.worktree_index, 0), len(worktrees) - 1)
    entries = [
        f"▶ {label}" if index == selected else label
        for index, label in enumerate(labels)
    ]
    prefix = f"Review worktrees {selected + 1}/{len(worktrees)}: "
    rows: list[str] = []
    current = prefix
    for entry in entries:
        separator = "" if current == prefix else " · "
        if (
            current != prefix
            and len(current) + len(separator) + len(entry)
            > _facade().REVIEW_WORKTREE_INDICATOR_WIDTH
        ):
            rows.append(current)
            current = f"  {entry}"
        else:
            current += separator + entry
    rows.append(current)
    return rows


def _impl_CodeReviewController__select_push_candidate(self, candidate: UnpushedPushCandidate | LocalRange):
    """Reset the log preview when opening or reloading a committed patch.
    Parameters: self - review controller; candidate - current range and subjects.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate.repo_path}")
    self._push_candidate = candidate
    self._subject_page = 0
    self._subject_pages = []
    width = _facade().REVIEW_DIFF_COLUMN_CHARS - 32
    for item in (() if isinstance(candidate, _facade().LocalRange) else candidate.commits):
        text = f"{item.sha} {item.subject}"
        self._subject_pages.extend(text[i:i + width] for i in range(0, len(text), width))
    print(None)


