"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_push.py (SRP split): summary.

The facade notes_mode_push.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Lock
from ..code_review.progress import ReviewPlan, patch_inventory, review_plan
from ..code_review.local_range import LocalRange, local_range
from ..notes.stack_review_policy import stack_review_required
from ..code_review.resume import saved_positions
from ..code_review.state import ReviewStateStore
from ..code_review.session_review import SessionPatch, SessionReview
from ..agent_monitor.published_status import edited_worktrees, read_published_snapshot, snapshot_is_fresh
from ..notes.default_branch_review import record_default_review
from ..notes.default_review_queue import (
    advance_review_push_queue,
    advance_saved_submission,
    clear_failed_review_push_requests,
    queued_review_candidates,
    request_review_push,
)
from ..notes.job_queue import KIND_REPO_PUSH, KIND_REPO_SCAN, STATUS_FAILED
from ..notes.project_unpushed import (
    UnpushedPushCandidate,
    build_local_branch_push_plan,
    build_session_review_candidates,
    format_public_push_preview,
    format_push_result_body,
    primary_review_checkout,
    push_session_review_candidate,
    push_unpushed_repos,
    scan_unpushed_repos,
)
from ..notes.vibe_auto_push import read_projects_safe
from ..overlay.notes_display import format_visibility_indicator
from .notes_mode_constants import (
    NOTES_OVERLAY_COLOR,
    PUSH_RESULT_OVERLAY_COLOR,
    RouteDecision,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_push (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_push module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_push')


def review_summary(parts):
    """Keep the most actionable blockers visible in the corner toast.
    Parameters: parts - repository notices in queue order.
    Returns: compact text with the number of further rows in the panel.
    """
    print(f"parts={parts}")
    ordered = sorted(parts, key=lambda text: "conflict" not in text.lower())
    result = " · ".join(ordered[:3])
    if len(ordered) > 3:
        result += f" (+{len(ordered) - 3} more in Jobs)"
    print(result)
    return result

