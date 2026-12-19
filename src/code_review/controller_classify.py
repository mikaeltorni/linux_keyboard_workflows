"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): classify.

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


def visible_diff_rows_for_height(screen_height_px: int | None) -> int:
    """Fit default-size rows within the inset viewport, falling back only without geometry.
    Parameters: screen_height_px - selected monitor height or None before discovery.
    Returns: number of diff lines on each page.
    """
    print(f"{screen_height_px=}")
    if not screen_height_px or screen_height_px <= 0:
        print(_facade().MAX_VISIBLE_DIFF_ROWS)
        return _facade().MAX_VISIBLE_DIFF_ROWS
    height = screen_height_px - 2 * _facade().review_inset(screen_height_px)
    rows = (height - _facade().REVIEW_PADDING_PX) // _facade().DIFF_ROW_PIXELS - _facade().REVIEW_CHROME_ROWS
    result = max(rows, 1)
    print(result)
    return result

def _session_vibe_keys(session: ReviewSession) -> set[str]:
    """Return lower-cased comparison keys linking a session to a project.

    Covers the project display name, its full repository path, and the path's
    final directory component, including the original tracker repository before
    worktree resolution. Humanized tracker names need not match Notes names.
    """
    keys: set[str] = set()
    for raw in (session.project_name, session.project_path, session.source_project_path):
        text = (raw or "").strip()
        if not text:
            continue
        keys.add(text.casefold())
        if "/" in text:
            keys.add(text.rsplit("/", 1)[-1].casefold())
    return keys

def _classify_vibe(
    sessions: list[ReviewSession],
    vibe_project_names: set[str],
) -> tuple[list[ReviewSession], list[ReviewSession]]:
    """Split sessions into vibe-mode and non-vibe groups by project match.

    A session is vibe-mode when any of its name/path/tail keys matches a project
    tagged with vibe mode. The two lists preserve the caller's input ordering;
    the non-vibe list comes first so normal review work is unaffected when
    nothing is tagged.

    Args:
        sessions: Live review sessions to classify.
        vibe_project_names: Lower-cased vibe project names and path tails.

    Returns:
        ``(vibe_sessions, normal_sessions)`` in the original relative order.
    """
    vibe: list[_facade().ReviewSession] = []
    normal: list[_facade().ReviewSession] = []
    for session in sessions:
        if _facade()._session_vibe_keys(session) & vibe_project_names:
            vibe.append(session)
        else:
            normal.append(session)
    return vibe, normal

def _session_requires_stack_review(session: ReviewSession) -> bool:
    """Identify a stack session by its current checkout or tracked project root.

    Parameters: session - selected tracked review session.
    Returns: whether the stack close policy applies.
    """
    print(f"session={session}")
    result = _facade().stack_review_required(session.project_path) or (
        session.source_project_path != session.project_path
        and _facade().stack_review_required(session.source_project_path)
    )
    print(result)
    return result

def _vibe_and_skipped(
    sessions: list[ReviewSession],
    vibe_project_names: set[str],
) -> bool:
    """Return whether every session is vibe-mode (so the review is empty)."""
    if not sessions or not vibe_project_names:
        return False
    vibe, _normal = _facade()._classify_vibe(sessions, vibe_project_names)
    return bool(vibe) and not _normal

def _display_title_for_confirm(
    title: str,
    sessions: list[ReviewSession],
) -> str:
    """Return a short human label for the green vibe confirm body.

    Prefers the AI summary segment of an ACC title; falls back to the session
    task description or project name.

    Args:
        title: Compact focused kitty window title.
        sessions: Matched review sessions (may be empty).

    Returns:
        Display string for “Send … to done”.
    """
    from .sessions import _acc_title_summary

    compact = " ".join((title or "").split())
    summary = _acc_title_summary(compact.casefold())
    # _acc_title_summary returns casefolded text; re-derive from original case.
    if compact:
        parts = compact.rsplit(" - ", 2)
        if len(parts) == 3:
            ai, project, worktree = (part.strip() for part in parts)
            if (
                ai
                and project
                and worktree
                and " " not in project
                and (" " not in worktree or worktree == "no worktree")
            ):
                return ai[:120]
        if summary and summary == compact.casefold():
            return compact[:120]
        if summary:
            # Map casefolded summary length back onto original compact prefix.
            return compact[: len(summary)][:120] if len(summary) <= len(compact) else compact[:120]
    if sessions and sessions[0].task_description:
        return " ".join(sessions[0].task_description.split())[:120]
    if sessions and sessions[0].project_name:
        return sessions[0].project_name
    return compact[:120] or "feature"

