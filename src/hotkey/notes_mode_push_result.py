"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_push.py (SRP split): result.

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


def _impl_NotesPushMixin__show_push_result_popup(self, body: str):
    """Arm the green post-push result popup (dismissed by any key).

    Args:
        body: Multi-line summary from :func:`format_push_result_body`.
    """
    self._pending_push_result = body
    self.log_entry(
        "notes_mode.py__show_push_result",
        lines=body.count("\n") + 1,
    )
    if self.confirm_overlay is not None:
        self._show_confirmation_popup(body, color=_facade().PUSH_RESULT_OVERLAY_COLOR)


def _impl_NotesPushMixin__unpushed_push_confirmation_line(self):
    """Return the inline fallback body for a pending unpushed-push confirm."""
    pending = self._pending_unpushed_push
    if pending is None:
        return "⚠ push unpushed commits? enter-confirm  esc-cancel"
    preview = pending.get("preview")
    if isinstance(preview, str) and preview.strip():
        return preview
    return "⚠ push unpushed commits? enter-confirm  esc-cancel"


def _impl_NotesPushMixin__show_unpushed_push_confirm_popup(self):
    """Render the public unpushed-push preview in the centered popup.

    Lists each repository identity and the commit subjects that would be
    pushed. No-op when no popup overlay is wired (inline footer is used).
    """
    if self.confirm_overlay is None or self._pending_unpushed_push is None:
        return
    body = self._unpushed_push_confirmation_line()
    self._show_confirmation_popup(body)


def _impl_NotesPushMixin__notify_unpushed_push(self, message: str):
    """Best-effort user feedback for unpushed-push outcomes.

    Args:
        message: Short status line (no secrets).
    """
    self.log_entry("notes_mode.py__unpushed_push_notify", message=message)
    notifier = self.workflow_notifier
    if notifier is None or not hasattr(notifier, "present_corner_toast"):
        return
    try:
        notifier.present_corner_toast(
            f"↑ {message}", corner="top-center"
        )
    except Exception as error:  # pragma: no cover - defensive UI boundary
        self.logger.warn(
            "notes_mode.py:unpushed_push_notify", error=str(error)
        )


def _impl_NotesPushMixin__footer_primary_unpushed_cache(self):
    """Prime and return the footer's background primary commit cache.

    Parameters: self - notes controller.
    Returns: primary pending-commit cache.
    """
    cache = getattr(self, "_project_primary_unpushed_cache", None)
    if cache is None:
        from ..notes.project_unpushed import ProjectUnpushedCache, compute_primary_local_only_count
        cache = ProjectUnpushedCache(
            logger=self.logger, on_update=self._on_browse_git_cache_update,
            count_function=compute_primary_local_only_count,
            metric_name="primary_local_only",
        )
        self._project_primary_unpushed_cache = cache
    cache.prime([project.path for project in self._projects if not project.hidden])
    return cache


def _impl_NotesPushMixin__public_unpushed_total(self):
    """Sum primary pending commits in visible public repositories.

    Parameters: self - notes controller.
    Returns: public primary pending commit count.
    """
    cache = self._footer_primary_unpushed_cache()
    total = 0
    seen_paths: set[str] = set()
    for project in self._projects:
        if project.hidden or not project.path:
            continue
        try:
            key = str(
                _facade().Path(project.path).expanduser().resolve(strict=False)
            )
        except OSError:
            continue
        if key in seen_paths:
            continue
        seen_paths.add(key)
        unpushed = cache.peek(project.path)
        if not isinstance(unpushed, int) or unpushed <= 0:
            continue
        if self._project_visibility_cache.get(project.path) != "public":
            continue
        total += unpushed
    return total


def _impl_NotesPushMixin__local_unpushed_commit_total(self):
    """Sum primary pending commits across visible repositories.

    Parameters: self - notes controller.
    Returns: primary pending commit count.
    """
    cache = self._footer_primary_unpushed_cache()
    total = 0
    seen_paths: set[str] = set()
    for project in self._projects:
        if project.hidden or not project.path:
            continue
        try:
            key = str(
                _facade().Path(project.path).expanduser().resolve(strict=False)
            )
        except OSError:
            continue
        if key in seen_paths:
            continue
        seen_paths.add(key)
        count = cache.peek(project.path)
        if isinstance(count, int) and count > 0:
            total += count
    return total


def _impl_NotesPushMixin__off_main_commit_total(self):
    """Return unique local commits outside main/master across visible repos.

    The commit-count cache is primed in the background with the other
    footer Git data. This render-thread read is peek-only, and duplicate
    project tags for one checkout contribute only once.
    """
    cache = getattr(self, "_project_off_main_cache", None)
    if cache is None:
        return 0
    total = 0
    seen_paths: set[str] = set()
    for project in self._projects:
        if project.hidden or not project.path:
            continue
        try:
            key = str(
                _facade().Path(project.path).expanduser().resolve(strict=False)
            )
        except OSError:
            continue
        if key in seen_paths:
            continue
        seen_paths.add(key)
        count = cache.peek(project.path)
        if isinstance(count, int) and count > 0:
            total += count
    return total


