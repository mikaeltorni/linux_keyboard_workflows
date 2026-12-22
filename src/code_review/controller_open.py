"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): open.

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
from . import paging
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


def _impl_CodeReviewController__prepare_open_requests(self):
    """Resolve current review requests and ignore cancelled or older ones.

    Parameters: self - review controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    # Runs on the open worker (never the hotkey thread), so the cached
    # RandR query can run synchronously and pick up layout changes before
    # the first review frame is placed.
    self._probe_review_target()
    while True:
        with self._lock:
            request = self._open_request
            self._open_request = None
            if request is None:
                self._open_worker_running = False
                break
        generation, prepare = request
        try:
            # The providers can wait on another Notes process or the X server.
            # They must run without the controller lock held.
            ready = self.review_sessions_ready
            if ready is not None and not ready.wait(timeout=30):
                self._open_scoped(
                    generation, sessions=[], origin="monitor_timeout",
                    empty_message="Session list unavailable. Press Esc and retry.",
                    on_close=self._completion_on_close,
                )
                continue
            if generation == self._generation:
                prepare()(generation)
        except Exception as error:
            self._log("prepare_open_failed", error=type(error).__name__, level="warn")
            self._open_scoped(
                generation, sessions=[], origin="prepare_failed",
                empty_message="Could not load the review. Press Esc to close.",
                on_close=self._completion_on_close,
            )
    print(None)


def _impl_CodeReviewController__prepare_global_review(self, force: bool):
    """Collect the live targets for global review on the worker.

    Parameters: self - review controller; force - include vibe-mode projects.
    Returns: operation that shows the prepared global review.
    """
    print(f"self={object.__repr__(self)} force={force}")
    vibe_names = self._read_vibe_project_names()
    result = _facade().partial(
        self._show_global_review,
        all_sessions=[
            _facade().replace(session, project_path=path)
            for session in self.session_provider()
            for path in (session.review_worktrees if session.review_worktrees is not None
                         else (session.project_path,))
        ],
        vibe_names=vibe_names, force=force,
    )
    print(result)
    return result


def _impl_CodeReviewController__prepare_note_review(self, note_id: str, on_close: Callable[[], object] | None):
    """Collect live sessions and flags for a review scoped to a Notes entry.

    Parameters: self - review controller; note_id - in-progress note to review;
        on_close - optional Notes view restoration.
    Returns: operation that shows the prepared review.
    """
    print(f"self={object.__repr__(self)} note_id={note_id} on_close={on_close}")
    sessions = [
        session
        for session in list(self.session_provider())
        if session.note_id == note_id
    ]
    required = any(session.review_worktrees is not None or _facade()._session_requires_stack_review(session)
                   for session in sessions)
    result = _facade().partial(
        self._open_scoped,
        sessions=[] if required and len(sessions) != 1 else sessions,
        origin="note",
        empty_message=(
            "Use F4 on the exact stack session you want to close."
            if required else "No live agent session is linked to this task."
        ),
        required_close=required,
        on_close=on_close,
        vibe_names=self._read_vibe_project_names(),
    )
    print(result)
    return result


def _impl_CodeReviewController_open_for_title(self, title: str, *, tmux_name: str=''):
    """Resolve §+0 on a worker and open review or the vibe confirmation.

    Parameters: self - review controller; title - console title; tmux_name - exact hovered tmux name, if supplied.
    Returns: a decision swallowing the review shortcut.
    """
    print(f"self={object.__repr__(self)} title={title} tmux_name={tmux_name}")
    result = self._queue_open(_facade().partial(self._prepare_title_review, title, tmux_name=tmux_name))
    print(result)
    return result


def _impl_CodeReviewController__prepare_title_review(self, title: str, *, tmux_name: str=''):
    """Resolve the title against live sessions and Notes on the review worker.

    Parameters: self - review controller; title - console title; tmux_name - exact hovered tmux name, if supplied.
    Returns: operation that shows the scoped review or completion confirmation.
    """
    print(f"self={object.__repr__(self)} title={title} tmux_name={tmux_name}")
    all_sessions = list(self.session_provider())
    compact = " ".join(title.split())
    empty_message = (
        "No live agent session matches the focused kitty window\n"
        f"“{compact[:80]}”."
    )
    vibe_names = self._read_vibe_project_names()
    if tmux_name:
        sessions = self._sessions_for_tmux(all_sessions, tmux_name)
        title_note_ids = [session.note_id for session in sessions if session.note_id]
    else:
        title_note_ids = self._note_ids_for_title(compact)
        sessions = self._sessions_for_title_notes(all_sessions, title_note_ids) if title_note_ids else (
            _facade().match_sessions_for_title(all_sessions, title)
        )
    self._log("focused_target_resolved", title=compact,
              tokens=[s.token for s in sessions], note_ids=[s.note_id for s in sessions])
    vibe_sessions, normal_sessions = _facade()._classify_vibe(sessions, vibe_names)
    sessions_are_vibe = bool(vibe_sessions) and not normal_sessions
    # Recovered vibe notes without edits retain their normal confirmation.
    empty_vibe_note = (
        len(sessions) == 1 and sessions_are_vibe
        and sessions[0].review_worktrees == () and bool(sessions[0].note_id)
    )
    if any((session.review_worktrees is not None and not empty_vibe_note)
           or _facade()._session_requires_stack_review(session) for session in sessions):
        result = _facade().partial(
            self._open_scoped, sessions=sessions if len(sessions) == 1 else [],
            origin="kitty_title", empty_message="Select one exact ACC session to review and close.",
            vibe_names=vibe_names, required_close=True,
            box_center=None if tmux_name else self._read_focused_window_center(),
        )
        print(result)
        return result
    self._log(
        "title_mode_resolved",
        vibe_sessions=len(vibe_sessions),
        normal_sessions=len(normal_sessions),
        source_projects=[session.source_project_path for session in sessions],
    )
    title_only_vibe = (
        not sessions
        and len(title_note_ids) == 1
        and any(key and key in compact.casefold() for key in vibe_names)
    )
    if sessions_are_vibe or title_only_vibe:
        result = _facade().partial(
            self._vibe_confirm_matched_sessions,
            sessions=sessions if sessions else vibe_sessions,
            title=compact,
            note_ids=title_note_ids,
            center=None if tmux_name else self._read_focused_window_center(),
            vibe_names=vibe_names,
        )
    else:
        result = _facade().partial(
            self._open_scoped, sessions=sessions, origin="kitty_title",
            empty_message=empty_message, vibe_names=vibe_names,
            box_center=None if tmux_name else self._read_focused_window_center(),
        )
    print(result)
    return result


def _impl_CodeReviewController_open_for_title_action(self, title: str, action: str, *, tmux_name: str=''):
    """Confirm a window-scoped store action on the focused console's note.

    Entered with a §-prefixed key while a kitty terminal is focused
    (§ + Backspace archives, § + Delete deletes for good, § + Home returns
    the task to the todo list). Stack sessions require review or a deliberate
    skip before the confirmation. The explicit action also closes the linked
    ACC tmux session and Kitty window.

    Parameters: self - review controller; title - console title; action - window note operation;
        tmux_name - exact hovered tmux name, if supplied.
    Returns: a route decision swallowing the trigger key, or ``None`` when the
        action is unknown, its store callback is not configured, or the
        focused window resolves to no in-progress note — the caller then
        falls back to that key's normal handling (so § + Home keeps opening
        the paginated browse list outside an agent console).
    """
    print(f"self={object.__repr__(self)} title={title} action={action} tmux_name={tmux_name}")
    if action not in _facade().WINDOW_NOTE_ACTION_SPECS:
        self._log("window_action_unknown", action=action, level="warn")
        print(None)
        return None
    # An unconfigured action must give the key back rather than run a
    # different one: no destination is better than the wrong destination.
    if self._window_action_callable(action) is None:
        self._log("window_action_unconfigured", action=action, level="warn")
        print(None)
        return None
    compact = " ".join(title.split())
    if tmux_name:
        sessions = self._sessions_for_tmux(list(self.session_provider()), tmux_name)
        note_ids = [session.note_id for session in sessions if session.note_id]
    else:
        note_ids = self._note_ids_for_title(compact)
        sessions = self._sessions_for_title_notes(list(self.session_provider()), note_ids) if note_ids else []
    if not note_ids:
        self._log("window_action_unresolved", action=action, title=compact)
        print(None)
        return None
    result = self._queue_open(_facade().partial(
        self._prepare_window_action, sessions, compact, note_ids, action, tmux_name,
    ))
    print(result)
    return result


def _impl_CodeReviewController__open_scoped(self, generation: int, *, sessions: list[ReviewSession], origin: str, empty_message: str, on_close: Callable[[], object] | None=None, vibe_names: set[str] | None=None, required_close: bool=False, window_action: str=WINDOW_ACTION_COMPLETE, box_center: tuple[int, int] | None=None):
    """Open the overlay restricted to explicitly targeted sessions.

    Unlike :meth:`open`, the caller supplies the exact session instead of
    requesting a global scan. Accepting asks before moving the linked
    feature to Done because completion closes its tmux session. A single
    session with no reported edits goes directly to confirmation because
    an unavailable ACC snapshot can also produce an empty worktree list.

    Parameters: self - review controller; generation - current request id;
        sessions - exact sessions to review;
        origin - shortcut label; empty_message - display text for no matches;
        on_close - optional view restoration; vibe_names - refreshed vibe projects;
        required_close - enforce review for a stack session; window_action - confirmed note operation;
        box_center - screen centre of the compact close box.
    Returns: a decision swallowing the review shortcut.
    """
    print(f"self={object.__repr__(self)} generation={generation} sessions={len(sessions)} origin={origin} empty_message={len(empty_message)} chars on_close={object.__repr__(on_close) if on_close is not None else None} vibe_names={vibe_names} required_close={required_close} window_action={window_action} box_center={box_center}")
    result = (False, None, None)
    with self._lock:
        if generation != self._generation:
            print(result)
            return result
        if vibe_names is not None:
            self.vibe_project_names = vibe_names
        self._cancel_vibe_result_timer()
        self._push_review = False
        self._push_candidate = None
        self._push_on_project = None
        self._push_on_reviewed = None
        self._push_on_close = None
        self._push_review_notified = False
        self._required_close = required_close
        self._window_action = window_action
        self._close_push_candidate = None
        self._accepted_worktrees = set()
        self._scope = _facade().CompletionScope()
        self._scope_progress = {}
        self.workspace = None
        self.sessions = [
            _facade().replace(session, project_path=session.review_worktrees[0])
            if session.review_worktrees else session
            for session in sessions
        ]
        self._included_vibe = bool(
            self.sessions
            and _facade()._classify_vibe(self.sessions, self.vibe_project_names)[0]
        )
        self.session_index = 0
        self.active = True
        self.loading = bool(self.sessions)
        self.accepting = False
        self.confirm_accept = False
        self._confirm_completion = True
        self._completion_review = True
        self._completion_on_close = on_close
        self.pending_completion = None
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self._vibe_confirm_ui = False
        self._vibe_confirm_center = box_center
        self._vibe_result_visible = False
        self.message = (
            "Loading complete task diff…" if self.sessions else empty_message
        )
        if len(self.sessions) == 1 and self.sessions[0].review_worktrees == ():
            session = self.sessions[0]
            self.loading = False
            self._completion_without_review = True
            self.pending_completion = (session.note_id, "", "", "No edited worktrees")
            self.message = f"No edited worktrees reported by ACC. No diff reviewed.\n{self._close_confirmation_text(session)}"
        self._present(reopen=True)
        if self.loading:
            self._queue_initial_load()
        self.preparing_open = False
    self._log("open_scoped", origin=origin, sessions=len(self.sessions))
    print(result)
    return result


def _impl_CodeReviewController__open_close_side_review(self, candidate: UnpushedPushCandidate, *, close_after: bool=False):
    """Review one delivery and resume the original close prompt on exit.

    Parameters: self - review controller; candidate - pinned delivery to review;
        close_after - complete the original task after approving this patch.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate} close_after={close_after}")
    resume = self._push_on_close if self._push_review else None
    pending = self.pending_completion if self._required_close else None
    if pending is not None:
        session = self.sessions[self.session_index]
        origin_close = self._completion_on_close
        origin_action = self._window_action
        origin_center = self._vibe_confirm_center
        original_push = self._close_push_candidate
        original_reviewed = self._close_push_reviewed

        def resume_confirmation() -> None:
            """Restore only the initiating session's pending confirmation.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            with self._lock:
                if not self.active and not self.preparing_open:
                    self.active = True
                    self.sessions = [session]
                    self.session_index = 0
                    self.workspace = None
                    self._required_close = True
                    self._completion_review = True
                    self._confirm_completion = True
                    self._completion_on_close = origin_close
                    self._window_action = origin_action
                    self._vibe_confirm_center = origin_center
                    self.pending_completion = pending
                    _, commit, subject, label = pending
                    self._close_push_candidate = original_push
                    self._close_push_reviewed = original_reviewed
                    self.loading = False
                    self.message = f"✓ {label} {commit[:12]}\n{subject}\n{self._close_confirmation_text(session)}"
                    self._present(reopen=True)
            print(None)

        resume = resume_confirmation

    def push_and_resume(reviewed: _facade().UnpushedPushCandidate) -> None:
        """Queue the selected delivery and restore the pending prompt.

        Parameters: reviewed - delivery approved in the side review.
        Returns: None.
        """
        print(f"reviewed={reviewed}")
        if close_after and pending is not None:
            with self._lock:
                self._queue_note_completion(
                    [session.note_id], session.task_description or session.project_name,
                    tmux_name=session.tmux_name, push_candidate=reviewed,
                )
        else:
            self._queue_side_push(reviewed)
            if resume is not None:
                resume()
        print(None)

    self.open_for_unpushed_project(
        candidate, on_push=push_and_resume,
        on_reviewed=self._record_delivery_review, on_close=resume or (lambda: None),
        closes_task=close_after and pending is not None,
    )
    print(None)


def _impl_CodeReviewController__open_queued_review(self, hinted: UnpushedPushCandidate, generation: int):
    """Recheck the blocker and open its exact range after explicit F5.

    Parameters: self - controller; hinted - selected blocker; generation - originating UI state.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} hinted={hinted} generation={generation}")
    candidate = _facade().next_queued_review(hinted.delivery_repo)
    with self._lock:
        still_current = generation == self._generation
    if still_current and candidate is not None and candidate.delivery_head == hinted.delivery_head:
        self.focus_queued_review(candidate)
        with self._lock:
            if generation == self._generation:
                self._open_close_side_review(candidate)
    elif still_current and candidate is not None:
        self.refresh_queued_review_hint(hinted.delivery_repo, announce=False)
    print(None)


def _impl_CodeReviewController_open_editor(self):
    """Apply the same selection guards to keyboard and pointer requests.
    Parameters: self - controller.
    Returns: None.
    """
    print(f"{self=}")
    with self._lock:
        if self._can_suspend_for_editor():
            self._open_cursor()
    print(None)


def _impl_CodeReviewController__open_cursor(self):
    """Suspend for editing.
    Parameters: self - controller.
    Returns: None.
    """
    print(f"{self=}")
    line = self._selected_line()
    target = self._worktree_path() / self._file().path
    target_line = line.new_line or line.old_line or 1
    self._suspend_for_editor(target, target_line)
    print(None)


def _impl_CodeReviewController_open_located_line(self, target: Path, target_line: int):
    """Save the current review before opening an independently located line.
    Parameters: self - review, target - validated file, target_line - one-based destination.
    Returns: whether the review took responsibility for launching the editor.
    """
    print(f"self={object.__repr__(self)} {target=} {target_line=}")
    with self._lock:
        handled = self.active
        if handled and not self._can_suspend_for_editor():
            raise ValueError("Finish the current review decision before opening the editor")
        if handled:
            self._suspend_for_editor(target, target_line)
    print(handled)
    return handled


def _impl_CodeReviewController__page_count(self, file: DiffFile):
    """Count the fixed pages needed for a file's wrapped rows.

    Parameters: self - review controller; file - diff to measure.
    Returns: the page count, at least one.
    """
    print(f"self={object.__repr__(self)} file={file.path}")
    rows, _owners = self._visual_diff_rows(file)
    result = paging.count_pages(len(rows), self._visible_diff_rows())
    print(result)
    return result


def _impl_CodeReviewController__position(self):
    """Capture the current review without disk access.

    Parameters: self - review controller.
    Returns: the selection or None if unavailable.
    """
    print(f"self={object.__repr__(self)}")
    if not self.sessions or not self.workspace or not self.workspace.files or self.workspace.viewing_published:
        print(None)
        return None
    pending = [
        file for file in self.workspace.files if file.path not in self.reviewed_files
    ] if self._push_review else []
    result = _facade().ReviewPosition(
        session_token=self.sessions[self.session_index].token,
        worktree_path=str(self.workspace.root),
        session_path=self.sessions[self.session_index].project_path,
        mode="push" if self._push_review else "task" if self._completion_review else "working",
        branch=self.workspace.branch,
        snapshot=self.workspace.snapshot,
        review_base=self.workspace.review_base,
        page_size=self._visible_diff_rows(),
        remaining_additions=sum(file.additions for file in pending),
        remaining_deletions=sum(file.deletions for file in pending),
        file_path=self._file().path,
        line_index=self.line_index,
        reviewed_files=tuple(sorted(self.reviewed_files)),
        visited_pages=tuple(
            (path, tuple(sorted(pages)))
            for path, pages in sorted(self.visited_pages.items())
        ),
    )
    print(result)
    return result


def _impl_CodeReviewController__page_metrics(self, file: DiffFile | None=None):
    """Measure the selected page over wrapped rows.

    ``start``/``end`` index visual (wrapped) rows, not logical diff lines,
    so a page never overflows its row budget when long lines wrap.

    Parameters: self - review controller; file - diff to measure, or None for the selected file.
    Returns: ``(start, end, page, count)`` for the selected page.
    """
    print(f"self={object.__repr__(self)} file={file.path if file else None}")
    selected = file or self._file()
    page_size = self._visible_diff_rows()
    rows, owners = self._visual_diff_rows(selected)
    row_count = len(rows)
    page_count = paging.count_pages(row_count, page_size)
    opened_path, opened_line, opened_page = self._opened_page
    opened = (opened_path, opened_line) == (selected.path, self.line_index)
    page = paging.page_for_line(
        owners, self.line_index, page_size, opened_page if opened else None
    )
    start = page * page_size
    end = min(start + page_size, row_count)
    result = start, end, page, page_count
    print(result)
    return result


def _impl_CodeReviewController__open_page(self, page: int):
    """Select a page of the current file, even one filled by a single long line.

    Parameters: self - review controller; page - zero-based page to display.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} page={page}")
    file = self._file()
    _rows, owners = self._visual_diff_rows(file)
    self.line_index = paging.line_for_page(owners, page, self._visible_diff_rows())
    self._opened_page = (file.path, self.line_index, page)
    print(None)


