"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): visible.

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


def _impl_CodeReviewController__visible_diff_rows(self):
    """Return the current diff row budget for the overlay window.
    Parameters: self - review controller with monitor geometry.
    Returns: visible diff rows after accounting for the worktree header.
    """
    print(f"self={object.__repr__(self)}")
    rows = _facade().visible_diff_rows_for_height(self._screen_height_px)
    if self.workspace is None or self._push_review or self._multiple_cli_worktrees():
        print(rows)
        return rows
    indicator_rows = len(self._review_worktree_indicator())
    extra_rows = max(indicator_rows - 1, 0)
    result = max(rows - extra_rows, 1)
    print(result)
    return result


def _impl_CodeReviewController__window_action_callable(self, action: str):
    """Return the store callback backing one window-scoped action.

    Args:
        action: Key of :data:`WINDOW_NOTE_ACTION_SPECS`.

    Returns:
        The bound callback, or ``None`` when the consumer did not configure
        it (an archive-less build must not fall back to completion).
    """
    if action == _facade().WINDOW_ACTION_ARCHIVE:
        return self.archive_note
    if action == _facade().WINDOW_ACTION_DELETE:
        return self.delete_note
    if action == _facade().WINDOW_ACTION_TODO:
        return self.todo_note
    return self.complete_note


def _impl_CodeReviewController__window_action_allows_push(self):
    """Check whether the current menu permits a side push.

    Parameters: self - review controller with the current menu state.
    Returns: whether the menu's P action is available.
    """
    print(f"self={object.__repr__(self)}")
    result = not self._required_close and (
        not self._vibe_confirm_ui or _facade().WINDOW_NOTE_ACTION_SPECS[self._window_action].allows_push
    )
    print(result)
    return result


def _impl_CodeReviewController__worktree_path(self):
    if self.workspace and self.workspace.worktrees:
        return self.workspace.worktrees[self.worktree_index].path
    if self.workspace:
        return self.workspace.root
    return _facade().Path(self.sessions[self.session_index].project_path).resolve()


def _impl_CodeReviewController__worktree_branch(self):
    if self.workspace and self.workspace.worktrees:
        return self.workspace.worktrees[self.worktree_index].branch
    return self.workspace.branch if self.workspace else "loading"


def _impl_CodeReviewController__warm_visual_cache(self):
    """Precompute wrapped rows for every file of the current workspace.

    Warming runs on the loading worker, not on the presentation render
    path, so the first painted page never pays the whole-file wrap cost.

    Parameters: self - review controller owning the wrap cache.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    workspace = self.workspace
    if workspace is None:
        print(None)
        return
    for file in workspace.files:
        self._visual_diff_rows(file)
    print(None)


def _impl_CodeReviewController__visual_diff_rows(self, file: DiffFile):
    """Wrap every diff line of ``file`` into column-fitted visual rows, memoized.

    Parameters: self - review controller owning the per-workspace wrap cache; file - diff file to segment.
    Returns: fitted visual rows and the logical diff-line index owning each row.
    """
    print(f"self={object.__repr__(self)} file={file.path}")
    workspace = self.workspace
    cached_workspace, cache = self._visual_cache
    if cached_workspace is not workspace:
        cache = {}
        self._visual_cache = (workspace, cache)
    cached = cache.get(file.path)
    if cached is not None and cached[0] is file:
        print("cache_hit=True")
        return cached[1], cached[2]
    if file.binary and file.status != "deleted":
        rows: tuple[str, ...] = ("▶ binary file changed",)
        owners: tuple[int, ...] = (0,)
    else:
        rows, owners = self._fit_diff_rows(file.lines)
    if len(cache) > 128:
        cache.clear()
    cache[file.path] = (file, rows, owners)
    print(f"visual_rows={len(rows)}")
    return rows, owners


def _impl_CodeReviewController__visited_page_summary(visited: set[int], page_count: int):
    """Return compact exact page coverage for one review-map file row."""
    if page_count <= 12:
        return "".join("●" if page in visited else "○" for page in range(page_count))
    ordered = sorted(page + 1 for page in visited if 0 <= page < page_count)
    ranges: list[str] = []
    start = previous = None
    for page in ordered:
        if start is None:
            start = previous = page
            continue
        if page == previous + 1:
            previous = page
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = page
    if start is not None:
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
    return f"seen {','.join(ranges) or 'none'}"


