"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): branch.

The facade project_unpushed.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Literal, Sequence
from .. import native
from ..debug_logger import DebugLogger
from ..overlay.notes_display import format_visibility_indicator

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "project_unpushed")

from .project_unpushed_UnpushedCommit import UnpushedCommit
from .project_unpushed_UnpushedPushCandidate import UnpushedPushCandidate
from .project_unpushed_UnpushedPushPlan import UnpushedPushPlan
from .project_unpushed_constants import VisibilityKind, _GIT_TIMEOUT_SECONDS, _PREVIEW_COMMIT_LIMIT


def classify_repo_visibility(
    repo_path: str | Path | None, *, logger: DebugLogger | None = None
) -> VisibilityKind:
    """Ask GitHub whether a checkout is private or public.

    Parameters: repo_path - project folder; logger - receives the reason of a failure.
    Returns: "private", "public", or "unknown" for every failure and any other answer,
        so that callers never take the silent private-push path by mistake.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    resolved = _facade()._resolve_repo_dir(repo_path)
    result: VisibilityKind = "unknown"
    if resolved is not None:
        try:
            result = native.call("github_visibility", path=str(resolved))
        except (OSError, ValueError) as error:
            (logger or _facade().DebugLogger()).log_entry(
                "project_unpushed.py:classify_visibility", path=resolved, error=str(error)
            )
    print(result, file=sys.stderr)
    return result


def build_unpushed_push_plan(
    project_rows: Sequence[tuple[str, str | None, int | None]],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger: DebugLogger | None = None,
    git_timeout: float = _GIT_TIMEOUT_SECONDS,
    commit_limit: int = _PREVIEW_COMMIT_LIMIT,
) -> UnpushedPushPlan:
    """Collect positive-ahead project repos and choose private vs preview gate.

    Args:
        project_rows: Iterable of ``(project_name, repo_path, unpushed_count)``
            from the completion footer set (non-hidden projects).
        runner: Subprocess runner for git and ``gh`` (injectable).
        logger: Optional centralized logger.
        git_timeout: Timeout for local git queries.
        commit_limit: Max commit lines listed per public preview.

    Returns:
        An :class:`UnpushedPushPlan` with gate and candidates. Unknown visibility
        never yields ``private_direct``.
    """
    log = logger or _facade().DebugLogger()
    candidates: list[_facade().UnpushedPushCandidate] = []
    seen_paths: set[str] = set()
    for project_name, repo_path, count in project_rows:
        if not isinstance(count, int) or count <= 0:
            continue
        resolved = _facade()._resolve_repo_dir(repo_path)
        if resolved is None:
            continue
        if resolved in seen_paths:
            continue
        seen_paths.add(resolved)
        visibility = _facade().classify_repo_visibility(resolved, logger=log)
        identity = _facade().repo_display_identity(resolved)
        commits = tuple(
            _facade().list_unpushed_commits(
                resolved,
                runner=runner,
                timeout=git_timeout,
                limit=commit_limit,
            )
        )
        candidates.append(
            _facade().UnpushedPushCandidate(
                repo_path=resolved,
                project_name=str(project_name or _facade().Path(resolved).name),
                identity=identity,
                count=count,
                visibility=visibility,
                commits=commits,
            )
        )
    if not candidates:
        log.log_entry("project_unpushed.py:build_plan", gate="nothing", count=0)
        return _facade().UnpushedPushPlan(gate="nothing", candidates=())
    if all(item.visibility == "private" for item in candidates):
        gate: _facade().PushGate = "private_direct"
    else:
        gate = "public_preview"
    log.log_entry(
        "project_unpushed.py:build_plan",
        gate=gate,
        count=len(candidates),
        visibilities=[item.visibility for item in candidates],
    )
    return _facade().UnpushedPushPlan(gate=gate, candidates=tuple(candidates))

def build_local_branch_push_plan(
    project_rows: Sequence[tuple[str, str | None]],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger: DebugLogger | None = None,
    git_timeout: float = _GIT_TIMEOUT_SECONDS,
    commit_limit: int = _PREVIEW_COMMIT_LIMIT,
    current_branch_only: bool = False,
) -> UnpushedPushPlan:
    """Build candidates for outgoing local branches in primary checkouts.

    Branches with upstreams target that upstream unless the configured push
    remote overrides it. Branches without upstreams use an explicit configured
    push remote or the only remote in the repository, and target a same-named
    remote branch. Ambiguous or missing remotes are omitted. The scan reads
    local refs only and never fetches or pushes. With ``current_branch_only``,
    retain only the checked-out branch and require it to remain current when
    the queued push runs; detached HEAD produces no candidate.
    """
    log = logger or _facade().DebugLogger()
    candidates: list[_facade().UnpushedPushCandidate] = []
    seen_paths: set[str] = set()
    for project_name, repo_path in project_rows:
        resolved = _facade()._resolve_repo_dir(repo_path)
        if resolved is None or resolved in seen_paths:
            continue
        seen_paths.add(resolved)
        if not _facade()._is_primary_worktree(resolved):
            log.log_entry(
                "project_unpushed.py:skip_linked_worktree",
                project=str(project_name),
                path=resolved,
            )
            continue
        targets = _facade().list_local_branch_push_targets(resolved, commit_limit=commit_limit)
        if current_branch_only:
            current_branch = _facade()._run_git(
                runner, resolved, ["branch", "--show-current"],
                timeout=git_timeout,
            )
            targets = tuple(
                target for target in targets
                if current_branch and target.branch_name == current_branch
            )
        if not targets:
            continue
        visibility = _facade().classify_repo_visibility(resolved, logger=log)
        identity = _facade().repo_display_identity(resolved)
        for target in targets:
            candidates.append(
                _facade().UnpushedPushCandidate(
                    repo_path=resolved,
                    project_name=str(project_name or _facade().Path(resolved).name),
                    identity=identity,
                    count=target.ahead,
                    visibility=visibility,
                    commits=target.commits,
                    branch_name=target.branch_name,
                    push_remote=target.remote_name,
                    push_ref=target.remote_ref,
                    review_base=target.review_base,
                    set_upstream=target.set_upstream,
                    behind=target.behind,
                    require_current_branch=current_branch_only,
                )
            )
    if not candidates:
        log.log_entry(
            "project_unpushed.py:build_branch_push_plan",
            gate="nothing",
            branches=0,
        )
        return _facade().UnpushedPushPlan(gate="nothing", candidates=())
    gate: _facade().PushGate = (
        "private_direct"
        if all(item.visibility == "private" for item in candidates)
        else "public_preview"
    )
    log.log_entry(
        "project_unpushed.py:build_branch_push_plan",
        gate=gate,
        branches=len(candidates),
        projects=len(seen_paths),
        no_upstream=sum(item.set_upstream for item in candidates),
    )
    return _facade().UnpushedPushPlan(gate=gate, candidates=tuple(candidates))

def build_session_review_candidates(paths, *, runner=subprocess.run, exact_checkout: bool = False) -> tuple[UnpushedPushCandidate, ...]:
    """Build committed review candidates for the selected terminal.

    Parameters: paths - checkout paths from ACC's session; runner - Git subprocess runner;
        exact_checkout - restrict branch reviews to the supplied checkout and its changes.
    Returns: ordered branch targets whose outgoing range and destination can be pinned.
    """
    print(f"paths={paths} runner={runner} exact_checkout={exact_checkout}")
    from .default_branch_review import build_default_review
    from .stack_review_policy import stack_review_required

    results = {}
    for raw_path in paths:
        path = _facade()._resolve_repo_dir(raw_path)
        if path is None:
            continue
        git = lambda *args: _facade()._run_git(runner, path, list(args), timeout=_facade()._GIT_TIMEOUT_SECONDS)
        head = git("rev-parse", "--verify", "HEAD^{commit}")
        primary = _facade().primary_review_checkout(path, runner=runner)
        if not primary or not head:
            continue
        if stack_review_required(primary):
            candidate = build_default_review(path, primary, runner=runner)
            if candidate is not None:
                results[path, candidate.branch_name] = candidate
            continue
        if not git("rev-list", "--max-count=1", head, "--not", "--remotes"):
            continue
        if path != primary and not exact_checkout:
            # Delivery may already have merged the task without removing its live checkout.
            try:
                merged = runner(
                    ["git", "merge-base", "--is-ancestor", head, "HEAD"],
                    cwd=primary, capture_output=True, check=False, timeout=_facade()._GIT_TIMEOUT_SECONDS,
                ).returncode == 0
            except (OSError, _facade().subprocess.SubprocessError):
                merged = False
            if merged:
                path = primary
        branch = git("branch", "--show-current")
        head = git("rev-parse", "--verify", "HEAD^{commit}")
        if not branch or not head or (path, branch) in results:
            continue
        targets = _facade().list_local_branch_push_targets(path, session_branch=branch)
        if not targets:
            continue
        target = targets[0]
        if target.review_base:
            base = git("rev-parse", "--verify", f"{target.review_base}^{{commit}}")
        else:
            base = ""
        fingerprint = _facade()._review_remote_fingerprint(path, target.remote_name, runner=runner)
        if not base or not fingerprint or head != git("rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}"):
            continue
        if exact_checkout and (path == primary or not _facade()._session_owns_outgoing_range(git, branch, base, head)):
            continue
        results[path, branch] = _facade().UnpushedPushCandidate(
            repo_path=path, project_name=_facade().Path(primary).name,
            identity=_facade().repo_display_identity(path),
            count=target.ahead, visibility="unknown", commits=target.commits,
            branch_name=branch, push_remote=target.remote_name, push_ref=target.remote_ref,
            review_base=base, behind=target.behind, require_current_branch=True,
            review_head=head, review_remote_fingerprint=fingerprint,
        )
    result = tuple(results.values())
    print(result)
    return result

