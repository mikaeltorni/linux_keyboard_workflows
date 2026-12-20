"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): UnpushedPushCandidate.

The facade project_unpushed.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Literal, Sequence
from ..debug_logger import DebugLogger
from ..overlay.notes_display import format_visibility_indicator

import importlib as _importlib


def _facade():
    """Return the facade module notes.project_unpushed (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.project_unpushed module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'project_unpushed')

from .project_unpushed_UnpushedCommit import UnpushedCommit
from .project_unpushed_constants import VisibilityKind


@dataclass(frozen=True)
class UnpushedPushCandidate:
    """One project branch that has local commits ready to push.

    Attributes:
        repo_path: Absolute checkout path.
        project_name: Notes project display name (footer identity).
        identity: Repo identity for the preview (slug or basename).
        count: Positive unpushed commit count.
        visibility: Classification result (private / public / unknown).
        commits: Commit subjects for the public preview (may be empty when
            listing failed; count still drives the footer).
        branch_name: Local branch to push, or ``None`` for the legacy HEAD flow.
        push_remote: Explicit remote name for a branch-targeted push.
        push_ref: Fully qualified remote ref to update.
        review_base: Local commit/ref used to show the branch's outgoing diff.
        set_upstream: Whether a successful first push should track its target.
        behind: Commits the local branch lacks from its target tracking ref.
        require_current_branch: Reject a queued hotkey push after a branch switch.
    """

    repo_path: str
    project_name: str
    identity: str
    count: int
    visibility: VisibilityKind
    commits: tuple[UnpushedCommit, ...]
    branch_name: str | None = None
    push_remote: str | None = None
    push_ref: str | None = None
    review_base: str | None = None
    set_upstream: bool = False
    behind: int = 0
    require_current_branch: bool = False
    review_head: str = ""
    review_remote_fingerprint: str = ""
    delivery_repo: str = ""
    delivery_head: str = ""
    queued_request_heads: tuple[str, ...] | None = None
    delivery_already_reviewed: bool = False
    # Queue display only (base, head, commit count). Publication always uses review_base/head.
    walkthrough: tuple[str, str, int] | None = None

    @property
    def push_key(self) -> str:
        """Return a stable per-branch key, preserving legacy repo-only rows."""
        if not self.branch_name:
            return self.repo_path
        return _facade().json.dumps([self.repo_path, self.branch_name], separators=(",", ":"))

    @property
    def display_target(self) -> str:
        """Return the remote branch target in compact overlay form."""
        if not self.push_remote or not self.push_ref:
            return self.identity
        ref = self.push_ref.removeprefix("refs/heads/")
        return f"{self.push_remote}:{ref}"

    @property
    def job_label(self) -> str:
        """Return a unique job label for branch-aware candidates."""
        if self.branch_name:
            return f"{self.project_name} · {self.branch_name}"
        return self.identity

