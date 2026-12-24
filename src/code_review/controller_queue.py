"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): queue.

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
from .queue_confirmation import confirmation_open, render_confirmation
from .progress import task_progress, Totals, already_reviewed, committed_progress, external_summary, progress_row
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
    print(f"{self=}")
    title = "Review commit including earlier edits to overlapping files" if self._combined else "Review saved edits"
    action = "Enter commit" if self._edits.subject else "Enter continue"
    if self._edits.combined and not self._combined:
        action = "Enter review overlapping files"
    lines = [title, self._edits.subject or "Already committed or reverted", self.message,
             *self._render_page_with_map(), self._review_notice]
    controls = (action if self.confirm_accept else "↑/↓ scroll · PgUp/PgDn pages · → review/next") + " · Esc cancel"
    result = "\n".join(filter(None, lines)) + _facade().REVIEW_FOOTER + controls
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
    """Render one complete page of wrapped diff rows and pad it to full height."""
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
        code = row if row else " " * _facade().REVIEW_DIFF_COLUMN_CHARS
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

    prompt = current_prompt(self)
    if prompt:
        print(f"review_chars={len(prompt.text)}")
        return prompt.text
    if self._scan_message:
        result = f"{self._scan_message}{_facade().REVIEW_FOOTER}Esc = cancel"
        print(f"review_chars={len(result)}")
        return result
    if (self.preparing_open and self.loading and self.review_sessions_ready is not None
            and not self.review_sessions_ready.is_set()):
        result = f"Waiting for live sessions…{_facade().REVIEW_FOOTER}Esc = cancel"
        print(f"review_chars={len(result)}")
        return result
    if self._decline_generation == self._generation:
        result = (f"Decline {self._file().path}?\n{self.workspace.branch} · {self.workspace.root}{_facade().REVIEW_FOOTER}"
                  "Enter creates a commit reverting this file to the review base · Esc cancels")
        print(f"review_chars={len(result)}")
        return result
    if self._edits:
        result = self._render_edits()
        print(f"review_chars={len(result)}")
        return result
    if self._push_review:
        result = self._render_unpushed_review()
        print(f"review_chars={len(result)}")
        return result
    # F4 vibe confirm is a single green card for the focused console only.
    if self._vibe_confirm_ui:
        body = (self.message or "").strip()
        if body:
            print(f"message_chars={len(body)}")
            return body
        result = "Completion result unavailable."
        print(f"review_chars={len(result)}")
        return result
    if not self.sessions:
        result = f"🔎 worktree review\n{self.message}{_facade().REVIEW_FOOTER}Esc-close"
        print(f"review_chars={len(result)}")
        return result
    prompt = _facade().close_prompt(
        self.workspace, self.message, self._scope, required=self._required_close,
        loading=self.loading, pending=self.pending_completion is not None,
        review_visible=self._overlay_presented and self._presented_color == _facade().CODE_REVIEW_OVERLAY_COLOR,
    )
    if prompt:
        print(f"review_chars={len(prompt)}")
        return prompt
    session = self.sessions[self.session_index]
    lines = [
        f"🔎 review session {self.session_index + 1}/{len(self.sessions)} · "
        f"{session.project_name} · {session.kind} #{session.instance_number}",
    ]
    if session.task_description:
        lines.append(session.task_description)
    controls = []
    if not (self.workspace and self.workspace.viewing_published):
        if hint := self._side_push_hint():
            controls.append(hint.removesuffix(" · "))
        if self.message:
            messages = self.message.splitlines()
            if self.pending_completion:
                while messages and messages[-1].startswith(("Enter =", "C =")):
                    controls.insert(0, messages.pop())
            lines.extend(messages)
    if self.loading or self.workspace is None:
        lines.extend(self._standalone_sidebar())
        if self._required_close and self.pending_completion is None:
            controls.append("Ctrl+Enter skip review · Esc-close")
        else:
            controls.append("Alt+↑/↓ sessions · Esc-close")
        result = _facade().review_frame(lines, controls)
        print(f"review_chars={len(result)}")
        return result
    if not self._multiple_cli_worktrees():
        lines.extend(self._review_worktree_indicator())
    lines.append(f"{self._worktree_branch()} · {self._worktree_path()}")
    lines.extend(_facade().external_summary(self.workspace.external_delta))
    if self.workspace.viewing_published:
        lines.append("Published task diff (read-only)")
        lines.extend(self._render_page_with_map())
        controls.append("↑/↓ or wheel scroll · PgUp/PgDn pages · Alt+←/→ files · H / Esc = back")
        result = _facade().review_frame(lines, controls)
        print(f"review_chars={len(result)}")
        return result
    if not self.workspace.files:
        result = _facade().empty_review_frame(
            lines, controls, self._standalone_sidebar(), self.workspace,
            pending=self.pending_completion is not None,
            completion=self._completion_review and bool(session.note_id or self._required_close),
            required=self._required_close, published_step=self._summary_step(),
        )
        print(f"review_chars={len(result)}")
        return result
    lines.append(_facade().REVIEW_HUNK_ROW_MARKER + task_progress(
        self.workspace, self.reviewed_files, _facade().REVIEW_DIFF_COLUMN_CHARS,
        session.review_worktrees, self._scope, self._scope_progress,
    ))
    lines.extend(self._render_page_with_map())
    if self._review_notice:
        lines.append(self._review_notice)
    controls.extend(self._file_controls(session))
    result = _facade().review_frame(lines, controls)
    print(f"review_chars={len(result)}")
    return result


def _impl_CodeReviewController__render_unpushed_review(self):
    """Render the committed project diff and its push controls.

    Parameters: self - review controller with the selected committed range.
    Returns: visible review, progress, and keyboard instructions.
    """
    print(f"self={object.__repr__(self)}")
    candidate = self._push_candidate
    if candidate is None:
        result = f"🔎 push review\nNo project selected.{_facade().REVIEW_FOOTER}Esc-close"
        print(f"review_chars={len(result)}")
        return result
    if confirmation_open(self):
        result = render_confirmation(self)
        print(f"review_chars={len(result)}")
        return result
    branch = candidate.branch_name or "HEAD"
    title = "CLI review" if self._multiple_cli_worktrees() else "Single review"
    if self._batch_position:
        current, total = self._batch_position
        title = f"Queued review {current}/{total}"
        if self._session_plan and self._session_plan.tmux_name:
            title += f" · {self._session_plan.tmux_name}"
    local = isinstance(candidate, _facade().LocalRange)
    destination = "review only" if local else f"→ {candidate.display_target}"
    lines = [
        f"{title} · {candidate.project_name}     {branch} {destination}",
        _facade().REVIEW_CONTEXT_ROW_MARKER + (candidate.repo_path if local else f"{candidate.identity} · {candidate.repo_path}"),
    ]
    controls = []
    if self._subject_pages:
        pages = len(self._subject_pages)
        if pages > 1:
            controls.append("Tab next")
        hint = f" {self._subject_page + 1}/{pages}" if pages > 1 else ""
        lines.append(f"Log{hint}   {self._subject_pages[self._subject_page]}")
    if self.message:
        lines.extend(self.message.splitlines())
    if self.loading or self.workspace is None:
        lines.extend(self._standalone_sidebar())
        controls.append("Esc-close")
    else:
        skipped = getattr(candidate, "walkthrough", None)
        lines.extend(committed_progress(
            candidate, self.workspace, self.reviewed_files, self._following, _facade().REVIEW_DIFF_COLUMN_CHARS,
        ))
        ready = not self.workspace.files or self.confirm_accept
        if not self.workspace.files:
            lines.append("No files left to walk through." if skipped else "No code changes found in the reviewed commits.")
            lines.extend(self._standalone_sidebar())
        else:
            lines.extend(self._render_page_with_map())
            if local:
                controls.append("A agent · Ctrl+Super+J return")
            else:
                controls.append(_facade().EDITOR_BUTTON)
            if self._can_decline():
                controls.append(_facade().DECLINE_BUTTON)
        if self._review_notice:
            lines.append(self._review_notice)
        if local:
            if not ready:
                controls.extend([self._navigation_hint(), self._review_action_hint()])
            controls.append("Local commits · review only · Esc close")
        elif ready:
            if self._push_closes_task:
                controls.append(_facade().REVIEW_HUNK_ROW_MARKER + "✓ reviewed · P / Enter = push or queue and close task · Esc = cancel")
            elif self._batch_position:
                status = "Includes skipped changes" if skipped else "✓ reviewed"
                controls.append(_facade().REVIEW_HUNK_ROW_MARKER + status + " · P / Enter = push and continue · Esc = end review")
            elif candidate.delivery_repo:
                controls.append(_facade().REVIEW_HUNK_ROW_MARKER + "✓ reviewed · P / Enter = push or queue · Esc-close")
            else:
                controls.append(_facade().REVIEW_HUNK_ROW_MARKER + "✓ all files reviewed · Enter push this branch · Esc close")
        else:
            controls.extend([
                self._navigation_hint(),
                self._review_action_hint() + "    Enter after all files are checked    "
                + ("Esc end review" if self._batch_position else "Esc close"),
            ])
    if self.queue_skip_enabled():
        controls.append("Ctrl+Enter skip this session")
        controls.append("Skip all queued - Ctrl+Left Alt+Enter")
    result = _facade().review_frame(lines, controls)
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


def _impl_CodeReviewController__render_diff_line(line: DiffLine, *, selected: bool):
    marker = {
        "added": _facade().REVIEW_ADDED_ROW_MARKER,
        "removed": _facade().REVIEW_REMOVED_ROW_MARKER,
        "deleted": _facade().REVIEW_REMOVED_ROW_MARKER,
        "context": _facade().REVIEW_CONTEXT_ROW_MARKER,
        "hunk": _facade().REVIEW_HUNK_ROW_MARKER,
    }.get(line.kind, _facade().REVIEW_CONTEXT_ROW_MARKER)
    caret = "▶ " if selected else "  "
    if line.kind == "deleted":
        return f"{marker}{caret}{line.text}"
    if line.kind == "hunk":
        return f"{marker}{caret}         {line.text}"
    if line.kind == "removed":
        numbers = f"{line.old_line or '':>4}{'':>4}│"
    elif line.kind == "context":
        # Unchanged rows have no additions/removals, so show the single
        # new-file line number (same column as added rows) instead of the
        # old/new pair — even when the two differ after a shift.
        numbers = f"{'':>4}{(line.new_line or line.old_line or ''):>4} │"
    else:
        numbers = f"{line.old_line or '':>4}{line.new_line or '':>4} │"
    prefix = {"added": "+", "removed": "-", "context": " "}.get(line.kind, " ")
    return f"{marker}{caret}{numbers} {prefix}{line.text}"


