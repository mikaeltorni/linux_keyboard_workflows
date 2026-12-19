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
from .project_unpushed_UnpushedPushCandidate import UnpushedPushCandidate
from .project_unpushed_UnpushedPushPlan import UnpushedPushPlan
from .project_unpushed_constants import VisibilityKind, _GH_TIMEOUT_SECONDS, _GIT_TIMEOUT_SECONDS, _PREVIEW_COMMIT_LIMIT


def compute_unpushed_count(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> int | None:
    """Return local commits ahead of the current branch's upstream, if known.

    Compares ``HEAD`` to ``@{upstream}`` with ``rev-list --left-right --count``
    (local tracking refs only; no network). Pathless, non-git, detached HEAD,
    missing upstream, or unreadable repos yield ``None`` so the footer omits
    brackets rather than showing a fake zero.

    Args:
        repo_path: Absolute path of the project's tagged git checkout, or
            ``None`` / empty when the project has no path tag.
        runner: Subprocess runner (injectable for tests).
        timeout: Per-command timeout in seconds.

    Returns:
        Non-negative ahead count when the comparison succeeds, or ``None``
        when the count is unavailable.
    """
    if repo_path is None:
        return None
    path_text = str(repo_path).strip()
    if not path_text:
        return None
    repo = _facade().Path(path_text).expanduser()
    try:
        resolved = str(repo.resolve(strict=False))
    except OSError:
        return None
    # Fast reject: no .git means not a checkout we can query.
    if not (repo / ".git").exists():
        return None
    branch = _facade()._run_git(
        runner, resolved, ["rev-parse", "--abbrev-ref", "HEAD"], timeout=timeout
    )
    if not branch or branch == "HEAD":
        # Detached HEAD or unreadable repo: no branch/upstream comparison.
        return None
    counts = _facade()._run_git(
        runner,
        resolved,
        ["rev-list", "--left-right", "--count", "@{upstream}...HEAD"],
        timeout=timeout,
    )
    if not counts:
        # No upstream configured, or remote-tracking ref missing.
        return None
    parts = counts.split()
    if len(parts) != 2:
        return None
    try:
        _behind, ahead = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if ahead < 0:
        return None
    return ahead

def compute_local_only_count(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> int | None:
    """Return commits reachable from local branches but not remote refs.

    Compares all refs under ``refs/heads`` against commits reachable from refs
    under ``refs/remotes`` using local Git data only. Pathless, non-git,
    unreadable repos and invalid command output yield ``None``.

    Args:
        repo_path: Absolute path of the project's tagged git checkout, or
            ``None`` / empty when the project has no path tag.
        runner: Subprocess runner (injectable for tests).
        timeout: Per-command timeout in seconds.

    Returns:
        Non-negative count on success, or ``None`` when unavailable.
    """
    if repo_path is None:
        return None
    path_text = str(repo_path).strip()
    if not path_text:
        return None
    repo = _facade().Path(path_text).expanduser()
    try:
        resolved = str(repo.resolve(strict=False))
    except OSError:
        return None
    if not (repo / ".git").exists():
        return None
    count_text = _facade()._run_git(
        runner,
        resolved,
        ["rev-list", "--count", "--branches", "--not", "--remotes"],
        timeout=timeout,
    )
    if not count_text:
        return None
    try:
        count = int(count_text)
    except ValueError:
        return None
    return count if count >= 0 else None

def classify_repo_visibility(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GH_TIMEOUT_SECONDS,
    logger: DebugLogger | None = None,
) -> VisibilityKind:
    """Classify a checkout as private, public, or unknown (fail-closed).

    Uses ``gh repo view`` in the repository directory (same family of check as
    notes git private verification). Non-GitHub remotes, auth failures, timeouts,
    and unrecognized visibility values all return ``"unknown"`` so callers never
    take the silent private-push path for uncertain repos.

    Args:
        repo_path: Local git checkout path.
        runner: Subprocess runner (injectable for tests).
        timeout: Seconds before abandoning ``gh``.
        logger: Optional centralized logger for boundary failures.

    Returns:
        ``"private"``, ``"public"``, or ``"unknown"``.
    """
    log = logger or _facade().DebugLogger()
    resolved = _facade()._resolve_repo_dir(repo_path)
    if resolved is None:
        log.log_entry(
            "project_unpushed.py:classify_visibility",
            path=str(repo_path),
            visibility="unknown",
            reason="missing_path",
        )
        return "unknown"
    try:
        result = runner(
            [
                "gh",
                "repo",
                "view",
                "--json",
                "visibility",
                "--jq",
                ".visibility",
            ],
            cwd=resolved,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception as error:
        log.log_entry(
            "project_unpushed.py:classify_visibility",
            path=resolved,
            visibility="unknown",
            reason="exception",
            error=str(error),
        )
        return "unknown"
    if result.returncode != 0:
        log.log_entry(
            "project_unpushed.py:classify_visibility",
            path=resolved,
            visibility="unknown",
            reason="gh_failed",
            returncode=result.returncode,
        )
        return "unknown"
    raw = (result.stdout or "").strip().upper()
    if raw == "PRIVATE":
        visibility: _facade().VisibilityKind = "private"
    elif raw == "PUBLIC":
        visibility = "public"
    else:
        # INTERNAL or empty: fail closed.
        visibility = "unknown"
    log.log_entry(
        "project_unpushed.py:classify_visibility",
        path=resolved,
        visibility=visibility,
        raw=raw,
    )
    return visibility

def _branch_commits(
    repo: str,
    branch_ref: str,
    base_ref: str | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
    limit: int,
) -> tuple[UnpushedCommit, ...]:
    """List the selected branch's outgoing commits oldest-first."""
    args = ["log", f"--max-count={max(int(limit), 1)}", "--format=%h%x09%s"]
    if base_ref:
        args.append(f"{base_ref}..{branch_ref}")
    else:
        args.extend((branch_ref, "--not", "--remotes"))
    output = _facade()._run_git(runner, repo, args, timeout=timeout)
    commits: list[_facade().UnpushedCommit] = []
    for line in output.splitlines():
        if not line:
            continue
        sha, separator, subject = line.partition("\t")
        commits.append(_facade().UnpushedCommit(sha.strip(), subject.strip() if separator else ""))
    commits.reverse()
    return tuple(commits)

def build_unpushed_push_plan(
    project_rows: Sequence[tuple[str, str | None, int | None]],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger: DebugLogger | None = None,
    git_timeout: float = _GIT_TIMEOUT_SECONDS,
    gh_timeout: float = _GH_TIMEOUT_SECONDS,
    commit_limit: int = _PREVIEW_COMMIT_LIMIT,
) -> UnpushedPushPlan:
    """Collect positive-ahead project repos and choose private vs preview gate.

    Args:
        project_rows: Iterable of ``(project_name, repo_path, unpushed_count)``
            from the completion footer set (non-hidden projects).
        runner: Subprocess runner for git and ``gh`` (injectable).
        logger: Optional centralized logger.
        git_timeout: Timeout for local git queries.
        gh_timeout: Timeout for visibility checks.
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
        visibility = _facade().classify_repo_visibility(
            resolved, runner=runner, timeout=gh_timeout, logger=log
        )
        identity = _facade().repo_display_identity(
            resolved, runner=runner, timeout=git_timeout
        )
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
    gh_timeout: float = _GH_TIMEOUT_SECONDS,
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
        if not _facade()._is_primary_worktree(
            resolved, runner=runner, timeout=git_timeout
        ):
            log.log_entry(
                "project_unpushed.py:skip_linked_worktree",
                project=str(project_name),
                path=resolved,
            )
            continue
        targets = _facade().list_local_branch_push_targets(
            resolved,
            runner=runner,
            timeout=git_timeout,
            commit_limit=commit_limit,
        )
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
        visibility = _facade().classify_repo_visibility(
            resolved, runner=runner, timeout=gh_timeout, logger=log
        )
        identity = _facade().repo_display_identity(
            resolved, runner=runner, timeout=git_timeout
        )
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
        targets = _facade().list_local_branch_push_targets(path, runner=runner, session_branch=branch)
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
            identity=_facade().repo_display_identity(path, runner=runner),
            count=target.ahead, visibility="unknown", commits=target.commits,
            branch_name=branch, push_remote=target.remote_name, push_ref=target.remote_ref,
            review_base=base, behind=target.behind, require_current_branch=True,
            review_head=head, review_remote_fingerprint=fingerprint,
        )
    result = tuple(results.values())
    print(result)
    return result

