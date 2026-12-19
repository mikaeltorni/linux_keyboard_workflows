"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): parse.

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
from .project_unpushed_UnpushedRepoSummary import UnpushedRepoSummary
from .project_unpushed_constants import _GIT_TIMEOUT_SECONDS, _PUSH_TIMEOUT_SECONDS


def _run_git(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    repo_dir: str,
    args: list[str],
    *,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> str:
    """Run a Git command in ``repo_dir`` and return stripped stdout, or ``""``.

    Any failure (non-zero exit, timeout, missing repo, exception) resolves to
    an empty string so unpushed status is strictly best-effort.

    Args:
        runner: Subprocess runner (injectable for tests).
        repo_dir: Working directory for the Git command.
        args: Arguments after ``git``.
        timeout: Seconds before the command is abandoned.

    Returns:
        Stripped stdout on success, otherwise ``""``.
    """
    try:
        result = runner(
            ["git", *args],
            cwd=repo_dir,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception:
        return ""
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()

def scan_unpushed_repos(
    projects: Sequence[tuple[str, str | None]],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger: DebugLogger | None = None,
) -> tuple[UnpushedRepoSummary, ...]:
    """Scan configured paths for local-only commits and classify via GitHub.

    Does not fetch, write, or push. Invoke only on a background worker because
    both Git and the optional ``gh`` visibility probe may block briefly.
    Repositories without an upstream are included when local-only commits are
    reachable from local branches. Non-repositories are omitted.
    """
    log = logger or _facade().DebugLogger()
    summaries: list[_facade().UnpushedRepoSummary] = []
    seen: set[str] = set()
    for name, path in projects:
        resolved = _facade()._resolve_repo_dir(path)
        if resolved is None or resolved in seen:
            continue
        seen.add(resolved)
        ahead = _facade().compute_local_only_count(resolved, runner=runner)
        if ahead is None or ahead <= 0:
            continue
        branch = _facade()._run_git(runner, resolved, ["branch", "--show-current"])
        upstream = _facade()._run_git(
            runner, resolved, ["rev-parse", "--abbrev-ref", "@{upstream}"]
        )
        counts = (
            _facade()._run_git(
                runner, resolved,
                ["rev-list", "--left-right", "--count", "@{upstream}...HEAD"],
            )
            if upstream else ""
        )
        try:
            behind = int(counts.split()[0])
        except (ValueError, IndexError):
            behind = 0
        latest = _facade()._run_git(
            runner, resolved,
            ["log", "--branches", "--not", "--remotes", "-1", "--format=%h %ci %s"],
        )
        dirty = bool(_facade()._run_git(runner, resolved, ["status", "--porcelain"]))
        summaries.append(
            _facade().UnpushedRepoSummary(
                name=str(name),
                path=resolved,
                identity=_facade().repo_display_identity(resolved, runner=runner),
                visibility=_facade().classify_repo_visibility(
                    resolved, runner=runner, logger=log
                ),
                branch=branch or "HEAD",
                upstream=upstream or "(none)",
                ahead=ahead,
                behind=behind,
                latest=latest or "unavailable",
                dirty=dirty,
            )
        )
    log.log_entry(
        "project_unpushed.py:scan_unpushed_repos",
        scanned=len(seen), ahead=len(summaries),
    )
    return tuple(sorted(summaries, key=lambda item: item.name.casefold()))

def _resolve_repo_dir(repo_path: str | Path | None) -> str | None:
    """Return a resolved directory path for a tagged checkout, or ``None``."""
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
    if not _facade().Path(resolved).is_dir():
        return None
    return resolved

def parse_github_slug(remote_url: str) -> str | None:
    """Extract ``owner/repo`` from a GitHub remote URL when possible.

    Args:
        remote_url: ``origin`` URL (SSH or HTTPS).

    Returns:
        ``owner/repo`` without a trailing ``.git``, or ``None`` when the URL
        is not a recognizable GitHub remote.
    """
    text = (remote_url or "").strip()
    if not text:
        return None
    patterns = (
        r"(?:https?://|git://|ssh://git@)github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$",
        r"git@github\.com:([^/\s]+)/([^/\s]+?)(?:\.git)?/?$",
    )
    for pattern in patterns:
        match = _facade().re.match(pattern, text, flags=_facade().re.IGNORECASE)
        if match:
            owner, name = match.group(1), match.group(2)
            if name.endswith(".git"):
                name = name[: -len(".git")]
            if owner and name:
                return f"{owner}/{name}"
    return None

def repo_display_identity(
    repo_path: str | Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> str:
    """Return a short identity for previews (GitHub slug or directory name).

    Args:
        repo_path: Local checkout path.
        runner: Subprocess runner (injectable for tests).
        timeout: Git timeout in seconds.

    Returns:
        ``owner/repo`` when origin is GitHub, otherwise the path basename.
    """
    resolved = _facade()._resolve_repo_dir(repo_path)
    if resolved is None:
        return str(repo_path)
    remote = _facade()._run_git(
        runner, resolved, ["remote", "get-url", "origin"], timeout=timeout
    )
    slug = _facade().parse_github_slug(remote) if remote else None
    if slug:
        return slug
    return _facade().Path(resolved).name

def _remote_default_ref(
    repo: str,
    remote: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> str | None:
    """Find a locally available default-branch ref without fetching."""
    symbolic = _facade()._run_git(
        runner, repo,
        ["symbolic-ref", "--quiet", "--short", f"refs/remotes/{remote}/HEAD"],
        timeout=timeout,
    )
    candidates = [symbolic] if symbolic else []
    candidates.extend((f"refs/remotes/{remote}/main", f"refs/remotes/{remote}/master"))
    for ref in candidates:
        if _facade()._run_git(runner, repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"], timeout=timeout):
            return ref
    return None

def primary_review_checkout(path: str, *, runner=subprocess.run) -> str:
    """Resolve the primary checkout of a tracked session path.

    Parameters: path - current Git checkout; runner - Git subprocess runner.
    Returns: absolute primary worktree path or the empty string.
    """
    print(f"path={path} runner={runner}")
    output = _facade()._run_git(
        runner, path, ["worktree", "list", "--porcelain", "-z"], timeout=_facade()._GIT_TIMEOUT_SECONDS,
    )
    result = output.split("\0", 1)[0].removeprefix("worktree ") if output.startswith("worktree ") else ""
    print(result)
    return result

def _review_remote_fingerprint(path: str, remote: str, *, runner) -> str:
    """Pin one resolved push destination without exposing its URL.

    Parameters: path - checkout; remote - configured remote; runner - Git subprocess runner.
    Returns: hash of the single push URL or empty text if unavailable or ambiguous.
    """
    print(f"path={path} remote={remote} runner={runner}")
    urls = _facade()._run_git(
        runner, path, ["remote", "get-url", "--push", "--all", remote],
        timeout=_facade()._GIT_TIMEOUT_SECONDS,
    ).splitlines()
    result = _facade().hashlib.sha256(urls[0].encode()).hexdigest() if len(urls) == 1 else ""
    print(result)
    return result

def session_branch_start(git, branch: str) -> str:
    """Read the recorded commit from which the task branch was created.

    Parameters: git - local Git probe receiving arguments; branch - checked-out branch name.
    Returns: the creation commit or an empty string when the reflog cannot establish it.
    """
    print(f"git={git} branch={branch}")
    history = git("reflog", "show", "--format=%H%x09%gs", f"refs/heads/{branch}").splitlines()
    result = ""
    if history:
        start, _, action = history[-1].partition("\t")
        if action.startswith("branch: Created from "):
            result = start
    print(result)
    return result

def push_session_review_candidate(
    candidate: UnpushedPushCandidate,
    *,
    runner=subprocess.run,
) -> list[tuple[str, bool, str]]:
    """Publish exactly the commit approved in a session's purple reviewer.

    Parameters: candidate - reviewed checkout and pinned target; runner - Git subprocess runner.
    Returns: one push result containing target identity, success and detail.
    """
    print(f"candidate={candidate} runner={runner}")
    if candidate.delivery_repo:
        from .default_branch_review import push_default_review

        result = push_default_review(candidate, runner=runner)
        print(result)
        return result
    detail = _facade()._session_push_rejection(candidate, runner=runner)
    ok = False
    if not detail:
        try:
            completed = runner(
                ["git", "-c", "push.followTags=false", "push", "--no-force",
                 "--", candidate.push_remote, f"{candidate.review_head}:{candidate.push_ref}"],
                cwd=candidate.repo_path, capture_output=True, check=False,
                text=True, timeout=_facade()._PUSH_TIMEOUT_SECONDS,
            )
            ok = completed.returncode == 0
            detail = "ok" if ok else (completed.stderr or completed.stdout or "Git push failed").strip()[:300]
        except (OSError, _facade().subprocess.SubprocessError) as error:
            detail = f"Git push failed ({type(error).__name__})"
    result = [(candidate.push_key, ok, detail)]
    print(result if ok else [(candidate.push_key, False)])
    return result

def push_unpushed_repos(
    candidates: Iterable[UnpushedPushCandidate],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _PUSH_TIMEOUT_SECONDS,
    logger: DebugLogger | None = None,
) -> list[tuple[str, bool, str]]:
    """Run ``git push`` for approved candidates from primary checkouts only.

    Parameters: candidates - approved candidates from primary checkouts;
        runner - injectable subprocess runner; timeout - per-repository timeout;
        logger - optional centralized logger.
    Returns: push result rows with key, success and detail.
    """
    print(f"candidates={candidates} runner={runner} timeout={timeout} logger={logger}")
    from .stack_review_policy import stack_review_required

    log = logger or _facade().DebugLogger()
    results: list[tuple[str, bool, str]] = []
    for item in candidates:
        path = item.repo_path
        if stack_review_required(path):
            results.append((item.push_key, False, "Use the session REVIEW to push this Mt_stack repository."))
            continue
        if item.behind > 0:
            detail = (
                f"{item.branch_name} is {item.behind} commit(s) behind its push target; "
                "update it before pushing."
            )
            log.log_entry(
                "project_unpushed.py:push_blocked_behind",
                path=path,
                branch=item.branch_name or "",
                behind=item.behind,
            )
            results.append((item.push_key, False, detail))
            continue
        primary = _facade()._is_primary_worktree(path, runner=runner, timeout=timeout)
        if not primary:
            detail = (
                "Pushing from linked worktrees is disabled. Use the primary "
                "project checkout."
            )
            log.log_entry(
                "project_unpushed.py:push_blocked_linked_worktree",
                path=path,
                branch=item.branch_name or "",
            )
            results.append((item.push_key, False, detail))
            continue
        if item.require_current_branch:
            current_branch = _facade()._run_git(
                runner, path, ["branch", "--show-current"], timeout=timeout
            )
            if not current_branch or current_branch != item.branch_name:
                detail = "The current branch changed after scanning. Use the push hotkey again."
                log.log_entry(
                    "project_unpushed.py:push_blocked_current_branch_changed",
                    path=path, branch=item.branch_name or "",
                    current_branch=current_branch,
                )
                results.append((item.push_key, False, detail))
                continue
        if item.branch_name:
            branch_ref = f"refs/heads/{item.branch_name}"
            branch_commit = _facade()._run_git(
                runner,
                path,
                ["rev-parse", "--verify", f"{branch_ref}^{{commit}}"],
                timeout=timeout,
            )
            if not branch_commit:
                detail = (
                    "The selected local branch no longer exists. Rescan before "
                    "pushing."
                )
                log.log_entry(
                    "project_unpushed.py:push_blocked_stale_branch",
                    path=path,
                    branch=item.branch_name,
                    primary=primary,
                )
                results.append((item.push_key, False, detail))
                continue
            linked_branches = _facade()._linked_worktree_branches(
                path, runner=runner, timeout=timeout
            )
            if linked_branches is None:
                detail = (
                    "Cannot verify linked worktree ownership for this branch. "
                    "Rescan before pushing."
                )
                log.log_entry(
                    "project_unpushed.py:push_blocked_unknown_worktree_state",
                    path=path,
                    branch=item.branch_name,
                )
                results.append((item.push_key, False, detail))
                continue
            if item.branch_name in linked_branches:
                detail = (
                    "This branch is checked out in a linked worktree, where "
                    "pushing is disabled."
                )
                log.log_entry(
                    "project_unpushed.py:push_blocked_linked_worktree_branch",
                    path=path,
                    branch=item.branch_name,
                )
                results.append((item.push_key, False, detail))
                continue
            if not item.push_remote or not item.push_ref:
                detail = (
                    "The selected branch has no explicit remote target. "
                    "Rescan before pushing."
                )
                log.log_entry(
                    "project_unpushed.py:push_blocked_missing_target",
                    path=path,
                    branch=item.branch_name,
                )
                results.append((item.push_key, False, detail))
                continue
        log.log_entry(
            "project_unpushed.py:push_start",
            path=path,
            identity=item.identity,
            count=item.count,
            branch=item.branch_name or "",
            remote=item.push_remote or "",
            target=item.push_ref or "",
        )
        try:
            command = ["git", "push"]
            if item.branch_name and item.push_remote and item.push_ref:
                if item.set_upstream:
                    command.append("--set-upstream")
                command.extend((
                    item.push_remote,
                    f"refs/heads/{item.branch_name}:{item.push_ref}",
                ))
            result = runner(
                command,
                cwd=path,
                text=True,
                capture_output=True,
                check=False,
                timeout=timeout,
            )
        except Exception as error:
            detail = str(error)
            log.log_entry(
                "project_unpushed.py:push_failed",
                path=path,
                branch=item.branch_name or "",
                error=detail,
            )
            results.append((item.push_key, False, detail))
            continue
        ok = result.returncode == 0
        detail = (
            (result.stderr or result.stdout or "").strip()[:300]
            if not ok
            else "ok"
        )
        log.log_entry(
            "project_unpushed.py:push_done",
            path=path,
            branch=item.branch_name or "",
            ok=ok,
            returncode=result.returncode,
        )
        results.append((item.push_key, ok, detail))
    print([(key, ok) for key, ok, _ in results])
    return results

