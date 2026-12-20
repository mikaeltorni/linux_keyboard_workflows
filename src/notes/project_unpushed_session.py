"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): session.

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

from .project_unpushed_UnpushedPushCandidate import UnpushedPushCandidate


def _session_owns_outgoing_range(git, branch: str, base: str, head: str) -> bool:
    """Check that the proposed branch review excludes unrelated commits.

    Parameters: git - local Git probe; branch - checked-out branch name;
        base - pinned review base commit; head - pinned task tip commit.
    Returns: whether all outgoing commits are on the task's first-parent history.
    """
    print(f"git={git} branch={branch} base={base} head={head}")
    start = _facade().session_branch_start(git, branch)
    result = False
    if start:
        task_commits = set(git(
            "rev-list", "--first-parent", "--ancestry-path", f"{start}..{head}",
        ).splitlines())
        outgoing = set(git("rev-list", f"{base}..{head}").splitlines())
        result = bool(outgoing) and outgoing <= task_commits
    print(result)
    return result

def _session_push_rejection(candidate: UnpushedPushCandidate, *, runner) -> str:
    """Check that the branch and destination still match the approved review.

    Parameters: candidate - reviewed branch and destination; runner - Git subprocess runner.
    Returns: user-facing rejection, or an empty string when the approved push may proceed.
    """
    print(f"candidate={candidate} runner={runner}")
    result = ""
    if candidate.behind:
        result = "Update this branch from its push target before pushing."
    elif not all((candidate.review_head, candidate.branch_name, candidate.push_remote,
                  candidate.push_ref, candidate.review_remote_fingerprint)):
        result = "This branch has no pinned review and push target."
    else:
        branch, head = (_facade()._run_git(runner, candidate.repo_path, args, timeout=_facade()._GIT_TIMEOUT_SECONDS)
                        for args in (["branch", "--show-current"], ["rev-parse", "--verify", "HEAD^{commit}"]))
        if (branch, head) != (candidate.branch_name, candidate.review_head):
            result = "The branch changed. Open REVIEW again before pushing."
        elif _facade()._review_remote_fingerprint(candidate.repo_path, candidate.push_remote, runner=runner) != candidate.review_remote_fingerprint:
            result = "The push destination changed. Open REVIEW again before pushing."
    print(result)
    return result

