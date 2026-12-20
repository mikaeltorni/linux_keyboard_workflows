"""Local-only commit counts and branch push helpers for Notes.

Each project tag may carry a repository path (``ProjectEntry.path``). When the
main notes browse list paints its bottom completion strip, that path is used
to report how many local commits are not yet on the branch's remote-tracking
ref — shown as a trailing ``(N)`` after the project gauge.

The display count uses local Git plumbing to compare commits reachable from
any local branch with commits reachable from local remote-tracking refs. It
does not fetch or wait on the network. A separate display count measures
unique commits outside local ``main``/``master`` refs. Push planning considers
outgoing branches in primary checkouts and skips branches held by secondary
linked worktrees.

Push of those unpushed commits is a separate, user-triggered path (notes-mode
hotkey). Visibility classification uses ``gh repo view`` (fail-closed: unknown
is never treated as private). The push shortcuts immediately queue each
primary checkout's current branch; the private shortcut excludes unknown and
public repositories. Explicit manual review flows remain separate. All
push / ``gh`` work must run off the hotkey/evdev thread.

Components:
    - compute_local_only_count: Best-effort local-only count across branches.
    - compute_off_main_count: Unique local commits outside main/master refs.
    - compute_unpushed_count: Best-effort ahead count for the current branch.
    - ProjectUnpushedCache: TTL cache with background refresh so the hotkey
      (evdev) thread never re-runs multi-repo Git on every keystroke.
    - ProjectVisibilityCache: TTL cache of private/public classification for
      the projects menu (never runs ``gh`` on the hotkey thread).
    - classify_repo_visibility: private / public / unknown via ``gh``.
    - list_unpushed_commits: Subject lines for the public-push preview.
    - build_local_branch_push_plan: Collect outgoing local branches.
    - build_unpushed_push_plan: Legacy checked-out-branch planning helper.
    - push_unpushed_repos: ``git push`` each candidate (worker-thread only).
    - format_public_push_preview / format_push_result_body: Result
      user-facing bodies with colored private/public visibility indicators.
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

from .project_unpushed_LocalBranchPushTarget import LocalBranchPushTarget
from .project_unpushed_ProjectUnpushedCache import ProjectUnpushedCache
from .project_unpushed_ProjectVisibilityCache import ProjectVisibilityCache
from .project_unpushed_UnpushedCommit import UnpushedCommit
from .project_unpushed_UnpushedPushCandidate import UnpushedPushCandidate
from .project_unpushed_UnpushedPushPlan import UnpushedPushPlan
from .project_unpushed_UnpushedRepoSummary import UnpushedRepoSummary
from .project_unpushed_branch import _branch_commits, build_local_branch_push_plan, build_session_review_candidates, build_unpushed_push_plan, classify_repo_visibility, compute_local_only_count, compute_unpushed_count
from .project_unpushed_compute import _configured_push_remote, _is_primary_worktree, _linked_worktree_branches, compute_off_main_count, compute_primary_local_only_count, format_public_push_preview, format_push_result_body, list_local_branch_push_targets, list_unpushed_commits
from .project_unpushed_constants import PushGate, VisibilityKind, _GH_TIMEOUT_SECONDS, _GIT_TIMEOUT_SECONDS, _PREVIEW_COMMIT_LIMIT, _PUSH_TIMEOUT_SECONDS, _UNPUSHED_TTL_SECONDS, _VISIBILITY_TTL_SECONDS, __all__
from .project_unpushed_parse import _remote_default_ref, _resolve_repo_dir, _review_remote_fingerprint, _run_git, parse_github_slug, primary_review_checkout, push_session_review_candidate, push_unpushed_repos, repo_display_identity, scan_unpushed_repos, session_branch_start
from .project_unpushed_session import _session_owns_outgoing_range, _session_push_rejection

