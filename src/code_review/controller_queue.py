"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): queue.

The facade controller.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import bisect
from .. import native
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
from .queue_confirmation import confirmation_open, render_confirmation
from .progress import task_progress, Totals, already_reviewed, committed_progress, external_summary, progress_row
from .session_review import SessionReview
from .models import LocalRange
from .completion_scope import CompletionScope, SummaryAction, advance_summary, completion_label, settled
from .dismissed_merge import apply_close_dismissal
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

from .close_box import CloseBoxAnchor
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "controller")


def _impl_CodeReviewController__read_vibe_project_names(self):
    """Read current project flags off the input thread.

    Parameters: self - review controller.
    Returns: refreshed names or the last known set if the provider fails.
    """
    print(f"self={object.__repr__(self)}")
    result = self.vibe_project_names
    if self._vibe_project_provider is not None:
        try:
            refreshed = self._vibe_project_provider()
            if isinstance(refreshed, (set, frozenset, list, tuple)):
                result = {str(item).casefold() for item in refreshed}
        except Exception:  # pragma: no cover - best-effort live refresh
            pass
    print(result)
    return result


def _impl_CodeReviewController__read_focused_window_center(self):
    """Probe the desktop placement for a focused-window confirmation.

    Parameters: self - review controller.
    Returns: the window center when available.
    """
    print(f"self={object.__repr__(self)}")
    center = None
    if self.focused_window_center_provider is not None:
        try:
            center = self.focused_window_center_provider()
        except Exception as error:  # pragma: no cover - best-effort geometry
            self._log("vibe_confirm_center_failed", error=str(error), level="warn")
    print(center)
    return center


def _impl_CodeReviewController__read_close_box_anchor(self, tmux_name: str):
    """Locate the console or taskbar tile that started a close.

    Parameters: self - review controller; tmux_name - exact taskbar target, empty for the focused console.
    Returns: the close-box anchor when available.
    """
    print(f"self={object.__repr__(self)} tmux_name={tmux_name}")
    anchor = None
    if not tmux_name:
        anchor = self._read_focused_window_center()
    elif self.pointer_position_provider is not None:
        try:
            point = self.pointer_position_provider()
        except Exception as error:  # pragma: no cover - best-effort geometry
            self._log("close_box_pointer_failed", error=str(error), level="warn")
        else:
            anchor = CloseBoxAnchor(*point, above_taskbar=True) if point is not None else None
    print(anchor)
    return anchor


def _impl_CodeReviewController__remember_scoped_review(self, position: ReviewPosition | None):
    """Keep the current task checklist visible in the worktree sidebar.

    Parameters: self - review controller; position - outgoing checkout selection.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} position={position}")
    if position and self._scope_progress is not None:
        self._scope_progress[_facade().Path(position.worktree_path)] = position
    print(None)


def _impl_CodeReviewController__record_delivery_review(self, candidate: UnpushedPushCandidate):
    """Record completed review and wake any already-authorized push.

    Parameters: self - review controller; candidate - reviewed delivery.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} candidate={candidate}")

    def work() -> None:
        """Persist approval and recheck blocked requests.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        if _facade().record_default_review(candidate):
            published = _facade().advance_review_push_queue(candidate.delivery_repo)
            self.refresh_queued_review_hint(candidate.delivery_repo, published=bool(published), announce=False)
        print(None)

    if candidate.delivery_head:
        self._submit(work, name="phrase-automation-save-delivery-review")
    print(None)


def _impl_CodeReviewController_refresh_queued_review_hint(self, primary: str, *, waiting: str='', published: bool=False, announce: bool=True, runner=subprocess.run):
    """Arm the first blocker after a push request or a completed review, optionally presenting the toast.

    Parameters: self - controller; primary - owning checkout; waiting - queue result;
        published - whether a push succeeded; announce - whether to draw the corner toast
            (the F5 target and expiry timer are armed either way); runner - Git subprocess runner.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} primary={primary} waiting={waiting} published={published} announce={announce} runner={runner}")
    panel = getattr(self.job_coordinator, "panel", None)
    if panel is not None:
        panel.sync_review_push(primary)
    hint = self.queued_review_hint
    if hint is not None:
        candidate = _facade().next_queued_review(primary, runner=runner)
        if candidate is not None:
            summary = candidate.commits[0].subject if candidate.commits else candidate.branch_name
            hint.show(
                f"Push queued · next review for {candidate.display_target}\n"
                f"{candidate.project_name} · {summary}\n{candidate.repo_path}",
                candidate,
                present=announce,
            )
        elif waiting or published:
            hint.show(waiting or f"Queued push published · {_facade().Path(primary).name}", None, present=announce)
    print(None)


def _impl_CodeReviewController__request_unpushed_push(self):
    """Submit only the selected candidate, keeping a continuing batch visible.

    Parameters: self - review controller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    self._notify_unpushed_reviewed()
    candidate = self._push_candidate
    callback = self._push_on_project
    if self._batch_position and candidate is not None and callback is not None:
        self.accepting = True
        self._submit(
            _facade().partial(self._save_batch_request, self._generation, candidate, self._save_submission, callback),
            name="review-save-request",
        )
    elif self._session_plan and len(self._session_plan.patches) > 1 and candidate is not None and callback is not None:
        callback(candidate)
        self._load_push_candidate(*self._session_plan.select(0, submitted=True), reopen=False)
    else:
        self._push_on_close = (
            (lambda: callback(candidate))
            if candidate is not None and callback is not None
            else None
        )
        self.close()
    if candidate is not None and callback is not None:
        self._log(
            "unpushed_push_project_requested",
            project=candidate.project_name,
            path=candidate.repo_path,
        )
    print(None)


def _impl_CodeReviewController__redirect_saved_changes(self, generation: int, baseline: editor_changes.Snapshot):
    """Send intervening saves through the same review as an editor return.
    Parameters: self - controller; generation - review request; baseline - displayed checkout.
    Returns: whether to abandon the previous acceptance.
    """
    print(f"{self=} {generation=} {baseline=}")
    current = _facade().editor_changes.capture(baseline.root)
    with self._lock:
        if generation != self._generation:
            print(True)
            return True
        changed = current != baseline
        if changed:
            self.active = self.accepting = False
            self._present(visible=False)
    if changed:
        self._inspect_return(generation, baseline, current)
    print(changed)
    return changed


def _impl_CodeReviewController__render_edits(self):
    """Display only actions available in the isolated review.
    Parameters: self - controller.
    Returns: editor review text.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().render_edits(self, _facade())
    print(f"review_chars={len(result)}")
    return result


def _impl_CodeReviewController_request_decline(self):
    """Request confirmation from a click or keyboard without touching Git.
    Parameters: self - review controller.
    Returns: None.
    """
    print(f"{self=}")
    with self._lock:
        if self._can_decline():
            self._decline_generation = self._generation
            self._present()
    print(None)


def _impl_CodeReviewController__render_fixed_page(self, file: DiffFile):
    """Render one complete page of wrapped diff rows and pad it to full height.
    Parameters: self - review controller; file - selected diff file.
    Returns: padded rows with the selected line marked.
    """
    print(f"self={object.__repr__(self)} file=<private>")
    page_size = self._visible_diff_rows()
    rows, owners = self._visual_diff_rows(file)
    start, end, _page, _page_count = self._page_metrics(file)
    page = list(rows[start:end])
    position = _facade().bisect.bisect_left(owners, self.line_index) if owners else 0
    # A line begun on an earlier page is marked on the first row shown here.
    position = max(position, start)
    # The memoized rows carry the unselected caret; stamp the selected one
    # on the selected line's first visual row (always on the current page).
    if start <= position < end and page[position - start][:1] in _facade().REVIEW_ROW_MARKERS:
        row = page[position - start]
        page[position - start] = row[:1] + "▶ " + row[3:]
    page.extend("" for _ in range(max(page_size - len(page), 0)))
    print(f"page_rows={len(page)}")
    return page


def _impl_CodeReviewController__render_page_with_map(self):
    """Pair the selected file and map, keeping multi-page navigation steady.

    Parameters: self - active controller with the selected file.
    Returns: paired diff and map rows.
    """
    print(f"self={object.__repr__(self)}")
    file = self._file()
    left = self._render_fixed_page(file)
    right = self._review_map_lines()
    rows, _owners = self._visual_diff_rows(file)
    # A short last page keeps the same height as the first one.
    height = min(len(left), max(1, len(rows), len(right) - 1))
    result = [f"{self._file_page_header()} │ {right[0]}"]
    for index, row in enumerate(left[:height]):
        cell = right[index + 1] if index + 1 < len(right) else ""
        # Rows from _render_fixed_page are already wrapped and padded.
        code = row if row else " " * self.reader.DIFF_COLUMN_CHARS
        result.append(f"{code} │ {cell}" if cell else code.rstrip())
    print(f"page_rows={len(result)}")
    return result


def _impl_CodeReviewController__render(self):
    """Build the visible review text and its active keyboard controls.

    Parameters: self - the review controller and its current screen state.
    Returns: review overlay text with display markers.
    """
    print(f"self={object.__repr__(self)}")
    from .controller_skip import current_prompt
    result = native.review_module().render_review(
        self, _facade(), current_prompt(self), task_progress,
    )
    print(f"review_chars={len(result)}")
    return result


def _impl_CodeReviewController__render_unpushed_review(self):
    """Render the committed project diff and its push controls.

    Parameters: self - review controller with the selected committed range.
    Returns: visible review, progress, and keyboard instructions.
    """
    print(f"self={object.__repr__(self)}")
    result = native.review_module().render_push(
        self, _facade(), confirmation_open, render_confirmation, committed_progress,
    )
    print(f"review_chars={len(result)}")
    return result


def _impl_CodeReviewController__queue_presentation(self, work: Callable[[], None], *, barrier: bool):
    """Queue one frame, replacing only the latest non-barrier repaint.

    Args:
        work: Deferred render/transport closure for the requested state.
        barrier: Whether ordering must be preserved for show/hide/callback
            behavior. Plain navigation updates are latest-wins.
    """
    with self._presentation_condition:
        if (
            not barrier
            and self._presentation_queue
            and not self._presentation_queue[-1][1]
        ):
            self._presentation_queue[-1] = (work, False)
        else:
            self._presentation_queue.append((work, barrier))
        self._presentation_condition.notify()

