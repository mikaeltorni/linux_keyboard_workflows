"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/code_review/controller.py (SRP split): constants.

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

from .controller_WindowNoteActionSpec import WindowNoteActionSpec


# Darkened green for the F4 vibe "send to done" confirm (readable white text;
# matches the done-toast family without a bright neon fill).
VIBE_COMPLETE_OVERLAY_COLOR = "rgba(22, 110, 55, 0.94)"

# Darkened amber for the §+Backspace "move to archive" confirm: clearly not
# the green completion, without the red reserved for destructive deletes.
VIBE_ARCHIVE_OVERLAY_COLOR = "rgba(140, 92, 16, 0.94)"

# Darkened red reserved for the §+Delete warning: the only window-scoped action
# that destroys the note instead of moving it somewhere it can be found again.
VIBE_DELETE_OVERLAY_COLOR = "rgba(140, 26, 26, 0.94)"

# The notes overlay's own blue for §+Home: the task simply returns to the todo
# list it came from, so the card reads as a move rather than an ending.
VIBE_TODO_OVERLAY_COLOR = "rgba(24, 62, 126, 0.94)"

# Keep the completed F4 result visible long enough to read, then close it
# without making the user dismiss the review window manually.
VIBE_COMPLETE_RESULT_HIDE_SECONDS = 5.0

# Window-scoped actions on the in-progress note linked to the focused kitty
# console. Each is confirmed on the window itself before it runs, because every
# one of them also kills the task's ACC tmux session and closes its window.
WINDOW_ACTION_COMPLETE = "complete"

WINDOW_ACTION_ARCHIVE = "archive"

WINDOW_ACTION_DELETE = "delete"

WINDOW_ACTION_TODO = "todo"

WINDOW_NOTE_ACTION_SPECS: dict[str, WindowNoteActionSpec] = {
    WINDOW_ACTION_COMPLETE: WindowNoteActionSpec(
        color=VIBE_COMPLETE_OVERLAY_COLOR,
        prompt="Send “{display}” to done?",
        progress="Moving “{display}” to Done…",
        success="✓ Moved “{display}” to Done",
        failure="Could not complete “{display}”.",
        allows_push=True,
    ),
    WINDOW_ACTION_ARCHIVE: WindowNoteActionSpec(
        color=VIBE_ARCHIVE_OVERLAY_COLOR,
        prompt="Move “{display}” to the archive?",
        progress="Archiving “{display}”…",
        success="✓ Archived “{display}”",
        failure="Could not archive “{display}”.",
        allows_push=False,
    ),
    WINDOW_ACTION_DELETE: WindowNoteActionSpec(
        color=VIBE_DELETE_OVERLAY_COLOR,
        prompt=(
            "⚠ Delete “{display}” permanently?\n"
            "It is not archived — only the notes backup can recover it."
        ),
        progress="Deleting “{display}”…",
        success="✓ Deleted “{display}”",
        failure="Could not delete “{display}”.",
        allows_push=False,
    ),
    WINDOW_ACTION_TODO: WindowNoteActionSpec(
        color=VIBE_TODO_OVERLAY_COLOR,
        prompt="Move “{display}” back to the todo list?",
        progress="Moving “{display}” back to todo…",
        success="✓ Moved “{display}” back to the todo list",
        failure="Could not move “{display}” back to todo.",
        allows_push=False,
    ),
}

# Fallback when the screen height is unknown (probe pending or headless).
MAX_VISIBLE_DIFF_ROWS = 24

# Estimated vertical advance of one overlay monospace row in pixels, including
# label padding, at the default overlay font. Deliberately slightly generous so
# a derived budget never overflows the monitor.
DIFF_ROW_PIXELS = 22

# Rows reserved for non-diff chrome: header, task description, worktree scope,
# branch/path, file summary, more-lines counters, footer hints, and margins.
REVIEW_CHROME_ROWS = 15

# Label and viewport borders, padding and a possible horizontal scrollbar.
REVIEW_PADDING_PX = 40

# Lines skipped per Ctrl+↑/↓ press or Ctrl+wheel notch while browsing a diff.
FAST_SCROLL_LINES = 10

# Monospace column budgets for the full-height diff and its right-side map.
# Together they stay within a 1920px monitor at the overlay's default font;
# larger monitors retain generous unused margin instead of stretching code.
REVIEW_DIFF_COLUMN_CHARS = 140

REVIEW_MAP_COLUMN_CHARS = 64

# Leading glyphs that color a review diff row; continuation rows repeat them.
REVIEW_ROW_MARKERS = frozenset(
    {
        REVIEW_ADDED_ROW_MARKER,
        REVIEW_REMOVED_ROW_MARKER,
        REVIEW_CONTEXT_ROW_MARKER,
        REVIEW_HUNK_ROW_MARKER,
    }
)

# Wrapped continuation rows start with this many tabulators; ``expandtabs(4)``
# turns each tab into spaces so the column stays aligned.
REVIEW_WRAP_TABS = 3

REVIEW_WRAP_INDENT_CHARS = REVIEW_WRAP_TABS * 4

REVIEW_WORKTREE_INDICATOR_WIDTH = 112

REVIEW_NAVIGATION = (
    REVIEW_CONTEXT_ROW_MARKER + "Navigate   ↑/↓ or wheel · Ctrl+↑/↓ ×10 · Ctrl+Shift+↑/↓ top/bottom"
    "    PgUp/PgDn pages · Shift+PgUp/PgDn hunks    Alt+←/→ files"
)

RouteDecision = tuple[bool, None, None]

