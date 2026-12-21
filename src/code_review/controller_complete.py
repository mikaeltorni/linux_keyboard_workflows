"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): complete.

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
from .inline_delivery import delivery_action, final_delivery, is_push_copy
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


def _impl_CodeReviewController__handle_vibe_complete_confirm_key(self, code: int):
    """Accept or cancel the on-window §-action confirm (lock held).

    Args:
        code: Evdev keycode.

    Returns:
        Swallow decision; may schedule the confirmed store work.
    """
    pending = self.pending_vibe_complete
    if pending is None:  # pragma: no cover - guarded by caller
        return False, None, None
    action = self._window_action
    spec = _facade().WINDOW_NOTE_ACTION_SPECS[action]
    if code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        note_ids = list(pending)
        display = self._vibe_confirm_display_title or "feature"
        # Only completion is long-running (backup, commit walk, Done move),
        # so only it hands off to the shared background job panel. The other
        # actions are single store moves and report inline.
        if action == _facade().WINDOW_ACTION_COMPLETE and self.job_coordinator is not None:
            return self._queue_note_completion(note_ids, display)
        self.pending_vibe_complete = None
        self.accepting = True
        self.message = spec.progress.format(display=display)
        self._present(vibe_confirm=True)
        self._submit(
            lambda: self._run_window_action(note_ids, display, action),
            name="phrase-automation-vibe-complete-title",
        )
        self._log(
            "vibe_confirm_accepted", action=action, note_count=len(note_ids)
        )
        return False, None, None
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE, _facade().ecodes.KEY_LEFT):
        self.pending_vibe_complete = None
        self._vibe_confirm_center = None
        self._log("vibe_confirm_cancelled", action=action)
        return self.close()
    return False, None, None


def _impl_CodeReviewController_handle_key(self, code: int, *, ctrl_down: bool=False, alt_down: bool=False, shift_down: bool=False):
    """Handle a review key press without synchronous external work.

    Parameters: self - the review controller; code - evdev key code;
    ctrl_down - whether Ctrl is held; alt_down - whether Alt is held;
    shift_down - whether Shift is held.
    Returns: whether the event was consumed, its optional binding, and keycodes.
    """
    print(
        f"self={object.__repr__(self)} code={code} ctrl_down={ctrl_down} "
        f"alt_down={alt_down} shift_down={shift_down}"
    )
    # hotkey.__init__ imports this controller; resolve the catalog lazily.
    from ..hotkey.notes_keymap import (
        REVIEW_AGENT_KEYCODE, REVIEW_DECLINE_KEYCODE, REVIEW_CLOSE_KEYCODE,
        REVIEW_PUBLISHED_KEYCODE, REVIEW_PUSH_KEYCODE, REVIEW_SUBJECT_KEYCODE,
        REVIEW_WORKTREE_DIRECTIONS,
    )

    with self._lock:
        if not self.active:
            print(False, None, None)
            return False, None, None
        from .controller_skip import current_prompt, handle_skip_key

        prompt = current_prompt(self)
        if prompt:
            result = handle_skip_key(self, prompt, code, not (ctrl_down or alt_down or shift_down))
            print(result)
            return result
        if self.preparing_open:
            if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
                self.close()
            print(False, None, None)
            return False, None, None
        if self._decline_generation == self._generation:
            if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_BACKSPACE):
                self._decline_generation = None
                self._present()
            elif code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER) and not (alt_down or ctrl_down or shift_down):
                self._decline_generation = None
                self.confirm_accept = False
                self.accepting = True
                self.message = "Committing file revert…"
                self._present()
                self._submit(_facade().partial(self._commit_decline, self._generation, self.workspace,
                                     self._baseline, self._file()), name="review-decline")
            print(False, None, None)
            return False, None, None
        if self._edits:
            enter = code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
            if self.accepting or enter or code not in (
                _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE, _facade().ecodes.KEY_PAGEUP, _facade().ecodes.KEY_PAGEDOWN,
                _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN,
            ) or (alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN)):
                if enter and self.confirm_accept and not (self.accepting or ctrl_down or alt_down or shift_down):
                    self._approve_edits()
                print(False, None, None)
                return False, None, None
        workspace = self.workspace
        preview = bool(workspace and workspace.viewing_published)
        history_key = code == REVIEW_PUBLISHED_KEYCODE and not (ctrl_down or alt_down or shift_down)
        if workspace and (
            (preview and (history_key or code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE)))
            or (
                history_key and workspace.published_files and not workspace.files
                and not (self.loading or self.accepting)
            )
        ):
            self.workspace = _facade().replace(
                workspace,
                files=() if preview else workspace.published_files,
                viewing_published=not preview,
            )
            self._warm_visual_cache()
            self.file_index = self.line_index = 0
            self._present()
            print(False, None, None)
            return False, None, None
        if preview and not (
            (code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN) and not alt_down)
            or code in (_facade().ecodes.KEY_PAGEUP, _facade().ecodes.KEY_PAGEDOWN)
            or (code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT) and alt_down)
        ):
            print(False, None, None)
            return False, None, None
        if (self.confirm_accept and not self.accepting and not self.loading and self.sessions
                and final_delivery(workspace, self.sessions[self.session_index].review_worktrees,
                                   self._accepted_worktrees, self.job_coordinator)):
            action = delivery_action(code, ctrl_down, alt_down, shift_down)
            if action:
                if action != "ignore":
                    self._accept(action)
                print(False, None, None)
                return False, None, None
        ordered_candidate = (
            self._push_candidate if self._push_review else self._final_review_push_candidate()
        )
        if self._push_review and not self._edits:
            if code == REVIEW_SUBJECT_KEYCODE and not (alt_down or ctrl_down or shift_down):
                self._next_subject()
                print(False, None, None)
                return False, None, None
            if alt_down and code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
                print(False, None, None)
                return False, None, None
            if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
                result = self.close()
                print(result)
                return result
            enter = code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
            if isinstance(ordered_candidate, _facade().LocalRange) and (enter or code == REVIEW_PUSH_KEYCODE):
                print(False, None, None)
                return False, None, None
            ordered = bool(ordered_candidate and not isinstance(ordered_candidate, _facade().LocalRange)
                           and ordered_candidate.delivery_repo)
            if enter and ordered and (ctrl_down or alt_down or shift_down):
                print(False, None, None)
                return False, None, None
            if (enter and not alt_down) or (
                ordered and code == REVIEW_PUSH_KEYCODE and not (ctrl_down or alt_down or shift_down)
            ):
                if self._push_review_ready():
                    self._check_push_approval(push=True)
                else:
                    self._block_unpushed_push()
                print(False, None, None)
                return False, None, None
        if self._vibe_result_visible:
            print(True, None, None)
            return True, None, None
        if not self._push_review and code == REVIEW_PUSH_KEYCODE and not (ctrl_down or alt_down or shift_down):
            if ordered_candidate is not None:
                if not self.loading and not self.accepting:
                    self._push_from_close_confirmation(ordered_candidate)
                print(False, None, None)
                return False, None, None
            if not self.loading and not self.accepting:
                result = self._start_side_push()
                print(result)
                return result
            print(False, None, None)
            return False, None, None
        if (
            ctrl_down and not alt_down and not shift_down
            and code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
            and self._required_close and self.sessions
            and self.pending_completion is None and not self.accepting
        ):
            self._skip_review()
            print(False, None, None)
            return False, None, None
        if self.loading:
            if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
                result = self.close()
                print(result)
                return result
            print(False, None, None)
            return False, None, None
        # Green F4 confirmation owns only its confirm/cancel keys; the
        # completed result returns earlier so it cannot capture input.
        if self._vibe_confirm_ui:
            if self.pending_vibe_complete is not None:
                result = self._handle_vibe_complete_confirm_key(code)
                print(result)
                return result
            if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
                result = self.close()
                print(result)
                return result
            print(False, None, None)
            return False, None, None
        if self.pending_completion is not None:
            plain = not (ctrl_down or alt_down or shift_down)
            if ordered_candidate is not None and code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
                if plain:
                    self._push_from_close_confirmation(ordered_candidate, close_after=True)
                print(False, None, None)
                return False, None, None
            if ordered_candidate is not None and plain and code == REVIEW_CLOSE_KEYCODE:
                code = _facade().ecodes.KEY_ENTER
            result = self._handle_pending_completion_key(code)
            print(result)
            return result
        if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
            result = self.close()
            print(result)
            return result
        if self.accepting or self.loading:
            print(False, None, None)
            return False, None, None
        if (
            ctrl_down
            and not alt_down
            and not shift_down
            and code in (_facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
            and self._completion_review
            and self.workspace is not None
            and self.sessions
            and self.sessions[self.session_index].note_id
        ):
            self._skip_review()
            print(False, None, None)
            return False, None, None
        if (ctrl_down and code in REVIEW_WORKTREE_DIRECTIONS
                and (alt_down or (not shift_down and self._multiple_cli_worktrees()))):
            self._switch_worktree(REVIEW_WORKTREE_DIRECTIONS[code])
            print(False, None, None)
            return False, None, None
        if alt_down and code in (_facade().ecodes.KEY_UP, _facade().ecodes.KEY_DOWN):
            self._switch_session(-1 if code == _facade().ecodes.KEY_UP else 1)
            print(False, None, None)
            return False, None, None
        if self.workspace is None or not self.workspace.files:
            self._handle_empty_review(code, plain=not (ctrl_down or alt_down or shift_down))
            print(False, None, None)
            return False, None, None
        if code == REVIEW_DECLINE_KEYCODE and not (alt_down or ctrl_down or shift_down):
            self.request_decline()
            print(False, None, None)
            return False, None, None
        if code == REVIEW_AGENT_KEYCODE and not (alt_down or ctrl_down or shift_down):
            self._jump_to_agent()
            print(False, None, None)
            return False, None, None
        if alt_down and code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_RIGHT):
            self._switch_file(-1 if code == _facade().ecodes.KEY_LEFT else 1)
            if not preview:
                self._mark_current_page_visited()
            self._present()
            print(False, None, None)
            return False, None, None
        last_line = len(self._file().lines) - 1
        if ctrl_down and shift_down and code == _facade().ecodes.KEY_UP:
            self.line_index = 0
        elif ctrl_down and shift_down and code == _facade().ecodes.KEY_DOWN:
            self.line_index = max(last_line, 0)
        elif ctrl_down and code == _facade().ecodes.KEY_UP:
            self.line_index = max(self.line_index - _facade().FAST_SCROLL_LINES, 0)
        elif ctrl_down and code == _facade().ecodes.KEY_DOWN:
            self.line_index = min(self.line_index + _facade().FAST_SCROLL_LINES, max(last_line, 0))
        elif code == _facade().ecodes.KEY_UP:
            self.line_index = max(self.line_index - 1, 0)
        elif code == _facade().ecodes.KEY_DOWN:
            self.line_index = min(self.line_index + 1, len(self._file().lines) - 1)
        elif code == _facade().ecodes.KEY_PAGEUP:
            if shift_down:
                self._jump_hunk(-1)
            else:
                self._jump_page(-1)
        elif code == _facade().ecodes.KEY_PAGEDOWN:
            if shift_down:
                self._jump_hunk(1)
            else:
                self._jump_page(1)
        elif code == _facade().ecodes.KEY_LEFT:
            if self.confirm_accept:
                self.confirm_accept = False
            else:
                self.file_index = max(self.file_index - 1, 0)
                self.line_index = 0
        elif self.confirm_accept and code in (
            _facade().ecodes.KEY_ENTER,
            _facade().ecodes.KEY_KPENTER,
        ):
            # Enter is reserved for finishing after every file/page has
            # been reviewed; Cursor uses its own deliberate chord below.
            self._accept()
            print(False, None, None)
            return False, None, None
        elif code == _facade().ecodes.KEY_RIGHT:
            self._advance_or_accept()
            print(False, None, None)
            return False, None, None
        elif (
            code == _facade().ecodes.KEY_E
            and ctrl_down
            and shift_down
            and not alt_down
        ):
            self.open_editor()
            print(False, None, None)
            return False, None, None
        if not preview:
            self._mark_current_page_visited()
            if self._current_file_pages_complete():
                self._review_notice = ""
        self._present()
    print(False, None, None)
    return False, None, None


def _impl_CodeReviewController_focus_queued_review(self, candidate: UnpushedPushCandidate):
    """Focus the unique live terminal for the selected checkout, when available.

    Parameters: self - controller; candidate - exact blocker and worktree.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate}")
    self._focus_agent(_facade().Path(candidate.repo_path), "")
    print(None)


def _impl_CodeReviewController__focus_agent(self, root: Path, preferred: str, *, frame: str=''):
    """Activate a live owner of the displayed checkout without title matching.
    Parameters: self - review controller; root - displayed Git root; preferred - selected tmux identity; frame - exact ACC review source.
    Returns: whether the matching terminal was activated.
    """
    print(f"{self=} {root=} {preferred=} {frame=}")
    from ..notes.workspace_monitor_placement import activate_window
    from ..notes.workspace_runtime import resolve_tmux_kitty_platform_window_id

    name = frame
    if not name:
        path = root.resolve()
        names = {
            session.tmux_name for session in self.session_provider()
            if session.tmux_name.startswith("acc-") and any(
                _facade().Path(checkout).resolve() == path for checkout in (
                    session.review_worktrees if session.review_worktrees is not None
                    else (session.project_path,) if session.project_path else ()
                )
            )
        }
        name = preferred if preferred in names else ""
        if not preferred and len(names) == 1:
            name = next(iter(names))
    window = name and resolve_tmux_kitty_platform_window_id(name, logger=self.logger)
    focused = bool(window and activate_window(str(window), logger=self.logger))
    print(focused)
    return focused


def _impl_CodeReviewController__continue_scoped_worktree_review(self, session: ReviewSession):
    """Load the next edited checkout before offering to close a multi-repo session.

    Parameters: self - review controller; session - selected tracked session.
    Returns: whether another checkout review was opened.
    """
    print(f"self={object.__repr__(self)} session=<redacted>")
    if not session.review_worktrees or self.workspace is None or self._accepted_worktrees is None:
        print(False)
        return False
    self._accepted_worktrees.add(str(self.workspace.root))
    next_path = next((path for path in session.review_worktrees if path not in self._accepted_worktrees), "")
    if not next_path:
        print(False)
        return False
    self._remember_scoped_review(self._position())
    self.confirm_accept = False
    self.sessions[self.session_index] = _facade().replace(session, project_path=next_path)
    self.reviewed_files.clear()
    self.visited_pages.clear()
    self.loading = True
    self.workspace = None
    self.message = f"Loading next edited worktree: {next_path}"
    self._present()
    self._queue_initial_load(resume=False)
    print(True)
    return True


def _impl_CodeReviewController__final_review_push_candidate(self):
    """Get the delivery that the current final close review can submit.

    Parameters: self - active review controller.
    Returns: the pinned delivery when the push job is available.
    """
    print(f"self={object.__repr__(self)}")
    result = self._close_push_candidate if (
        self._required_close and self.pending_completion is not None
        and self.job_coordinator is not None
    ) else None
    print(result)
    return result


def _impl_CodeReviewController__complete_pending_note(self, note_id: str, commit: str, subject: str, *, result_label: str, tmux_name: str=''):
    """Move the confirmed feature to Done and report the outcome.

    Parameters: self - review controller; note_id - confirmed note; commit - reviewed revision;
        subject - summary; result_label - acceptance label; tmux_name - captured terminal.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} note_id={note_id} commit={commit} subject=<redacted> result_label={result_label} tmux_name={tmux_name}")
    note_completed = False
    note_error = ""
    try:
        note_completed = bool(self._apply_confirmed_note(_facade().WINDOW_ACTION_COMPLETE, note_id, tmux_name))
    except Exception as error:
        note_error = str(error)
        self._log("note_completion_failed", error=note_error, level="warn")
    self._apply_accept_success(
        commit,
        subject,
        linked_note=True,
        note_completed=note_completed,
        note_error=note_error,
        result_label=result_label,
    )
    print(None)


def _impl_CodeReviewController__editor_error(self, generation: int, error: Exception):
    """Keep failed Git and dialog operations retryable.
    Parameters: self - controller; generation - request; error - worker failure.
    Returns: None.
    """
    print(f"{self=} {generation=} {error=}")
    with self._lock:
        if generation == self._generation:
            self.active = True
            self.accepting = self.confirm_accept = False
            self.message = str(error)
            self._present(reopen=True)
    print(None)


def _impl_CodeReviewController__current_file_pages_complete(self):
    """Return whether every page of the selected file has been displayed."""
    if self.workspace is None or not self.workspace.files:
        return False
    file = self._file()
    expected = set(range(self._page_count(file)))
    return expected.issubset(self.visited_pages.get(file.path, set()))


def _impl_CodeReviewController__file(self):
    assert self.workspace is not None and self.workspace.files
    return self.workspace.files[self.file_index]


def _impl_CodeReviewController__fit_diff_rows(self, lines: tuple[DiffLine, ...]):
    """Fit one file to the diff column with indented continuation segments.
    Parameters: self - review renderer; lines - logical lines in the private patch.
    Returns: padded visual rows paired with their source line indices.
    """
    print(f"self={object.__repr__(self)} lines={len(lines)}")
    segments: list[str] = []
    owners: list[int] = []
    for index, line in enumerate(lines):
        row = self._render_diff_line(line, selected=False)
        marker = row[:1] if row[:1] in _facade().REVIEW_ROW_MARKERS else ""
        body = (row[1:] if marker else row).expandtabs(4)
        width = _facade().text_display_width(body)
        if width <= _facade().REVIEW_DIFF_COLUMN_CHARS:
            segments.append(marker + body + " " * (_facade().REVIEW_DIFF_COLUMN_CHARS - width))
            owners.append(index)
            continue
        remaining = body
        continuation = False
        while remaining:
            indent = ("\t" * _facade().REVIEW_WRAP_TABS).expandtabs(4) if continuation else ""
            budget = _facade().REVIEW_DIFF_COLUMN_CHARS - len(indent)
            cut = _facade().display_width_cut(remaining, budget)
            if cut < len(remaining):
                # Reserve one cell for the continuation ellipsis and prefer a
                # space boundary so words are not split when avoidable.
                cut = _facade().display_width_cut(remaining, budget - 1)
                boundary = remaining.rfind(" ", max(0, cut - 40), cut)
                if boundary > 0:
                    cut = boundary
            chunk = remaining[:cut].rstrip() or remaining[:cut]
            if cut < len(remaining):
                chunk += "…"
            remaining = remaining[cut:].lstrip()
            segment_width = _facade().text_display_width(indent + chunk)
            segments.append(marker + indent + chunk + " " * (_facade().REVIEW_DIFF_COLUMN_CHARS - segment_width))
            owners.append(index)
            continuation = True
    result = tuple(segments), tuple(owners)
    print(f"visual_rows={len(segments)} source_indices={len(owners)}")
    return result


def _impl_CodeReviewController__file_page_header(self):
    """Return the file/page/line status row shared by review variants.

    Parameters: self - active controller with the selected file.
    Returns: file navigation and change summary.
    """
    print(f"self={object.__repr__(self)}")
    file = self._file()
    _start, _end, page, page_count = self._page_metrics(file)
    line_count = len(file.lines)
    line = min(self.line_index + 1, line_count) if line_count else 0
    reviewed = " · reviewed ✓" if file.path in self.reviewed_files else ""
    status = " · DELETED" if file.status == "deleted" else ""
    assert self.workspace is not None
    name = f"{file.path}   +{file.additions} -{file.deletions}{status}{reviewed}"
    position = (
        f"file {self.file_index + 1}/{len(self.workspace.files)} · "
        f"page {page + 1}/{page_count} · line {line}/{line_count}"
    )
    gap = _facade().REVIEW_DIFF_COLUMN_CHARS - _facade().text_display_width(name + position)
    if gap < 2:
        name += "\n"
        gap = _facade().REVIEW_DIFF_COLUMN_CHARS - _facade().text_display_width(position)
    result = name + " " * gap + _facade().format_review_map_text(position)
    print(result)
    return result


def _impl_CodeReviewController__file_controls(self, session: ReviewSession):
    """Build the action rows for the selected file and completion state.
    Parameters: self - review controller; session - selected task session.
    Returns: ordered keyboard and pointer actions.
    """
    print(f"self={object.__repr__(self)} session={object.__repr__(session)}")
    lines = [] if is_push_copy(self.workspace, self.file_index) else [_facade().EDITOR_BUTTON]
    if self._can_decline():
        lines.append(_facade().DECLINE_BUTTON)
    if self.confirm_accept:
        candidate = final_delivery(self.workspace, session.review_worktrees,
                                   self._accepted_worktrees, self.job_coordinator)
        if candidate:
            close = "move to Done and close session" if session.note_id else "close session"
            lines.extend((
                f"Enter = push or queue {candidate.display_target} and close · P = push only",
                f"C = {close} · Esc = cancel",
            ))
        elif self._completion_review:
            lines.append(
                "✓ review complete · Enter continue to close confirmation · ← cancels"
                if self._required_close else
                "✓ review complete · Enter finish reviewed task; next confirm chooses whether to move the linked feature to Done · ← cancels"
            )
        else:
            lines.append(
                "✓ review complete · Enter commit all changes and move the linked feature to Done · ← cancels"
            )
    else:
        lines.extend(
            [
                self._navigation_hint(),
                self._review_action_hint() + "    Alt+↑/↓ sessions · Ctrl+Alt+↑/↓ worktrees    Esc close",
            ]
        )
        if self._completion_review and (session.note_id or self._required_close):
            lines.append("Ctrl+Enter skip review and finish task")
    print(lines)
    return lines


