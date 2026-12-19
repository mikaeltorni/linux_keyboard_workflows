"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): compute.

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

from .project_unpushed_LocalBranchPushTarget import LocalBranchPushTarget
from .project_unpushed_UnpushedCommit import UnpushedCommit
from .project_unpushed_UnpushedPushCandidate import UnpushedPushCandidate
from .project_unpushed_constants import _GIT_TIMEOUT_SECONDS, _PREVIEW_COMMIT_LIMIT


def compute_primary_local_only_count(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> int | None:
    """Count primary branch commits absent from all local remote refs.

    Parameters: repo_path - checkout path; runner - Git runner; timeout - command timeout.
    Returns: unique primary commits, or None when unavailable.
    """
    print(f"repo_path={repo_path}, runner={runner}, timeout={timeout}")
    result = None
    if repo_path is not None and str(repo_path).strip():
        repo = _facade().Path(str(repo_path).strip()).expanduser()
        try:
            resolved = str(repo.resolve(strict=False))
        except OSError:
            resolved = None
        if resolved is not None and (repo / ".git").exists():
            refs_text = _facade()._run_git(
                runner, resolved,
                ["for-each-ref", "--format=%(refname)", "refs/heads/main", "refs/heads/master"],
                timeout=timeout,
            )
            refs = [ref for ref in refs_text.splitlines()
                    if ref in {"refs/heads/main", "refs/heads/master"}]
            if refs:
                count_text = _facade()._run_git(
                    runner, resolved, ["rev-list", "--count", *refs, "--not", "--remotes"],
                    timeout=timeout,
                )
                try:
                    count = int(count_text)
                    if count >= 0:
                        result = count
                except ValueError:
                    pass
    print(result)
    return result

def compute_off_main_count(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> int | None:
    """Count unique local commits not reachable from local ``main``/``master``.

    All local branch refs are considered, but commits shared by multiple
    branches are counted once by ``rev-list``. Repositories without either
    conventional base branch return ``None`` because this comparison is
    unavailable.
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
    base_refs_text = _facade()._run_git(
        runner,
        resolved,
        [
            "for-each-ref",
            "--format=%(refname)",
            "refs/heads/main",
            "refs/heads/master",
        ],
        timeout=timeout,
    )
    base_refs = [
        ref for ref in base_refs_text.splitlines()
        if ref in {"refs/heads/main", "refs/heads/master"}
    ]
    if not base_refs:
        return None
    count_text = _facade()._run_git(
        runner,
        resolved,
        ["rev-list", "--count", "--branches", "--not", *base_refs],
        timeout=timeout,
    )
    try:
        count = int(count_text)
    except ValueError:
        return None
    return count if count >= 0 else None

def _is_primary_worktree(
    repo_path: str | Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> bool:
    """Return whether ``repo_path`` is the repository's primary checkout.

    Linked Git worktrees share their common repository directory but have a
    separate per-checkout Git directory. Push-plan scans ignore those linked
    checkouts so they cannot offer a task worktree branch as a project push.
    When Git cannot report the directories, a normal ``.git`` directory is
    treated as primary; a linked worktree's ``.git`` file fails closed.
    """
    repo = _facade().Path(repo_path)
    git_dir = _facade()._run_git(
        runner, str(repo), ["rev-parse", "--absolute-git-dir"], timeout=timeout
    )
    common_dir = _facade()._run_git(
        runner, str(repo), ["rev-parse", "--git-common-dir"], timeout=timeout
    )
    if not git_dir or not common_dir:
        return (repo / ".git").is_dir()
    git_path = _facade().Path(git_dir)
    common_path = _facade().Path(common_dir)
    if not git_path.is_absolute():
        git_path = repo / git_path
    if not common_path.is_absolute():
        common_path = repo / common_path
    try:
        return git_path.resolve(strict=False) == common_path.resolve(strict=False)
    except OSError:
        return False

def _linked_worktree_branches(
    repo_path: str | Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> set[str] | None:
    """Return secondary worktree branches, or ``None`` if Git cannot report them."""
    repo = _facade().Path(repo_path).resolve(strict=False)
    output = _facade()._run_git(
        runner, str(repo), ["worktree", "list", "--porcelain"], timeout=timeout
    )
    if not output:
        return None
    linked: set[str] = set()
    worktree_path = ""
    branch_ref = ""

    def record() -> None:
        if not worktree_path or not branch_ref.startswith("refs/heads/"):
            return
        try:
            path = _facade().Path(worktree_path).resolve(strict=False)
        except OSError:
            return
        if path != repo:
            linked.add(branch_ref.removeprefix("refs/heads/"))

    for line in (*output.splitlines(), ""):
        if not line:
            record()
            worktree_path = ""
            branch_ref = ""
        elif line.startswith("worktree "):
            worktree_path = line.removeprefix("worktree ")
        elif line.startswith("branch "):
            branch_ref = line.removeprefix("branch ")
    return linked

def _configured_push_remote(
    repo: str,
    branch: str,
    remotes: set[str],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> str | None:
    """Choose the configured push remote, or a sole unambiguous remote."""
    configured = (
        _facade()._run_git(runner, repo, ["config", "--get", f"branch.{branch}.pushRemote"], timeout=timeout),
        _facade()._run_git(runner, repo, ["config", "--get", "remote.pushDefault"], timeout=timeout),
        _facade()._run_git(runner, repo, ["config", "--get", f"branch.{branch}.remote"], timeout=timeout),
    )
    for remote in configured:
        if remote:
            # A stale or local-only higher-priority setting is ambiguous. Do
            # not silently fall through to another configured remote.
            return remote if remote != "." and remote in remotes else None
    if len(remotes) == 1:
        return next(iter(remotes))
    return None

def list_local_branch_push_targets(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
    commit_limit: int = _PREVIEW_COMMIT_LIMIT,
    session_branch: str | None = None,
) -> tuple[LocalBranchPushTarget, ...]:
    """List outgoing local branches with resolvable push remotes.

    The scan reads local tracking refs only. It never fetches, changes branch
    configuration, or pushes. Branches without upstreams use Git's explicit
    push-remote settings, or the sole configured remote when there is one.
    Push targets always use a fully qualified remote branch ref; callers must
    use an ordinary non-forced push. Branches checked out in linked worktrees
    are excluded, while inactive branches in the primary checkout remain
    selectable. A session review may explicitly select its current linked branch.

    Parameters: repo_path - checkout; runner - Git runner; timeout - per-command limit;
        commit_limit - preview limit; session_branch - branch scoped to an ACC checkout, if any.
    Returns: outgoing branch targets.
    """
    print(f"repo_path={repo_path} runner={runner} timeout={timeout} "
          f"commit_limit={commit_limit} session_branch={session_branch}")
    repo = _facade()._resolve_repo_dir(repo_path)
    if repo is None or not _facade()._run_git(runner, repo, ["rev-parse", "--git-dir"], timeout=timeout):
        print(())
        return ()
    remotes = set(_facade()._run_git(runner, repo, ["remote"], timeout=timeout).splitlines())
    if not remotes:
        print(())
        return ()
    linked_branches = _facade()._linked_worktree_branches(
        repo, runner=runner, timeout=timeout
    )
    if linked_branches is None:
        print(())
        return ()
    branch_output = _facade()._run_git(
        runner,
        repo,
        [
            "for-each-ref",
            "--format=%(refname:short)%09%(upstream:short)%09%(upstream:remotename)%09%(upstream:remoteref)",
            "refs/heads",
        ],
        timeout=timeout,
    )
    targets: list[_facade().LocalBranchPushTarget] = []
    seen_targets: set[tuple[str, str]] = set()
    for line in branch_output.splitlines():
        fields = line.split("\t")
        branch = fields[0].strip() if fields else ""
        if not branch:
            continue
        if session_branch:
            if branch != session_branch:
                continue
        elif branch in linked_branches:
            continue
        upstream = fields[1].strip() if len(fields) > 1 else ""
        upstream_remote = fields[2].strip() if len(fields) > 2 else ""
        upstream_ref = fields[3].strip() if len(fields) > 3 else ""
        remote = _facade()._configured_push_remote(
            repo, branch, remotes, runner=runner, timeout=timeout
        )
        if remote is None:
            continue

        if (
            upstream
            and upstream_remote == remote
            and upstream_ref == f"refs/heads/{branch}"
        ):
            remote_ref = upstream_ref
            target_tracking_ref = upstream
        else:
            remote_ref = f"refs/heads/{branch}"
            target_tracking_ref = f"refs/remotes/{remote}/{branch}"
        target_exists = bool(_facade()._run_git(
            runner, repo, ["rev-parse", "--verify", f"{target_tracking_ref}^{{commit}}"], timeout=timeout
        ))
        if target_exists:
            base_ref = target_tracking_ref
        elif upstream:
            base_ref = upstream
        else:
            base_ref = _facade()._remote_default_ref(
                repo, remote, runner=runner, timeout=timeout
            )
            if base_ref is None:
                fallback_remotes = remotes - {remote}
                if len(fallback_remotes) == 1:
                    fallback_remote = next(iter(fallback_remotes))
                    base_ref = _facade()._remote_default_ref(
                        repo, fallback_remote, runner=runner, timeout=timeout
                    )

        branch_ref = f"refs/heads/{branch}"
        if target_exists:
            counts = _facade()._run_git(
                runner, repo,
                ["rev-list", "--left-right", "--count", f"{base_ref}...{branch_ref}"],
                timeout=timeout,
            ).split()
            if len(counts) != 2:
                continue
            try:
                behind, ahead = (int(counts[0]), int(counts[1]))
            except ValueError:
                continue
        elif base_ref:
            count_text = _facade()._run_git(
                runner, repo,
                ["rev-list", "--count", f"{base_ref}..{branch_ref}"],
                timeout=timeout,
            )
            try:
                ahead, behind = int(count_text), 0
            except ValueError:
                continue
        else:
            count_text = _facade()._run_git(
                runner, repo,
                ["rev-list", "--count", branch_ref, "--not", "--remotes"],
                timeout=timeout,
            )
            try:
                ahead, behind = int(count_text), 0
            except ValueError:
                continue
        if ahead <= 0 or (remote, remote_ref) in seen_targets:
            continue
        seen_targets.add((remote, remote_ref))
        targets.append(
            _facade().LocalBranchPushTarget(
                branch_name=branch,
                remote_name=remote,
                remote_ref=remote_ref,
                review_base=base_ref,
                ahead=ahead,
                behind=behind,
                set_upstream=not bool(upstream),
                commits=_facade()._branch_commits(
                    repo, branch_ref, base_ref, runner=runner,
                    timeout=timeout, limit=commit_limit,
                ),
            )
        )
    result = tuple(sorted(targets, key=lambda item: item.branch_name.casefold()))
    print(result)
    return result

def list_unpushed_commits(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
    limit: int = _PREVIEW_COMMIT_LIMIT,
) -> list[UnpushedCommit]:
    """List local commits ahead of ``@{upstream}`` for a public-push preview.

    Args:
        repo_path: Local git checkout path.
        runner: Subprocess runner (injectable for tests).
        timeout: Git timeout in seconds.
        limit: Maximum number of commits to return (newest first).

    Returns:
        Commit rows oldest-first for readable preview text, or an empty list
        when the range is unavailable.
    """
    resolved = _facade()._resolve_repo_dir(repo_path)
    if resolved is None:
        return []
    # Newest first from git log; reverse for chronological preview.
    output = _facade()._run_git(
        runner,
        resolved,
        [
            "log",
            f"--max-count={max(int(limit), 1)}",
            "--format=%h\t%s",
            "@{upstream}..HEAD",
        ],
        timeout=timeout,
    )
    if not output:
        return []
    commits: list[_facade().UnpushedCommit] = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        if "\t" in line:
            sha, subject = line.split("\t", 1)
        else:
            parts = line.split(None, 1)
            sha = parts[0]
            subject = parts[1] if len(parts) > 1 else ""
        commits.append(_facade().UnpushedCommit(sha=sha.strip(), subject=subject.strip()))
    commits.reverse()
    return commits

def format_public_push_preview(candidates: Sequence[UnpushedPushCandidate]) -> str:
    """Format the centered public-push confirmation body.

    Each listed repo carries a colored private/public/unknown visibility
    indicator (via :func:`format_visibility_indicator`) so the user can see
    which remotes are public before confirming.

    Args:
        candidates: Repos that would be pushed (public and/or private mixed).

    Returns:
        Multi-line text listing each repo identity, colored visibility tag,
        and commit subjects, ending with enter-confirm / esc-cancel hints.
    """
    lines: list[str] = ["⚠ push unpushed commits to remote?"]
    for item in candidates:
        vis = _facade().format_visibility_indicator(item.visibility)
        lines.append(
            f"• {item.project_name} — {item.identity}{vis} ({item.count})"
        )
        if item.commits:
            for commit in item.commits:
                lines.append(f"    {commit.sha} {commit.subject}")
        else:
            lines.append(f"    ({item.count} commit(s); subjects unavailable)")
    lines.append("enter-confirm  esc-cancel")
    return "\n".join(lines)

def format_push_result_body(
    candidates: Sequence[UnpushedPushCandidate],
    results: Sequence[tuple[str, bool, str]],
) -> str:
    """Format the post-push popup listing what was pushed (and any failures).

    Args:
        candidates: Branch targets that were attempted (same order as planning).
        results: ``(candidate_key, ok, detail)`` rows from
            :func:`push_unpushed_repos`.

    Returns:
        Multi-line body for a dismissible green result popup. Includes project
        name, remote identity, colored private/public visibility indicator,
        commit subjects for successful pushes, and a short failure detail when
        a push did not complete.
    """
    by_path = {path: (ok, detail) for path, ok, detail in results}
    ok_count = sum(1 for _path, ok, _detail in results if ok)
    fail_count = len(results) - ok_count
    if fail_count == 0:
        header = f"✓ Pushed {ok_count} target(s)"
    elif ok_count == 0:
        header = f"✗ Push failed ({fail_count} target(s))"
    else:
        header = f"✓ Pushed {ok_count} ok, {fail_count} target(s) failed"
    lines: list[str] = [header]
    for item in candidates:
        ok, detail = by_path.get(item.push_key, (False, "not attempted"))
        vis = _facade().format_visibility_indicator(item.visibility)
        branch = f" · {item.branch_name}" if item.branch_name else ""
        target = f" → {item.display_target}" if item.branch_name else ""
        if ok:
            lines.append(
                f"• {item.project_name}{branch} — {item.identity}{target}{vis} "
                f"({item.count} commit(s))"
            )
            if item.commits:
                for commit in item.commits:
                    lines.append(f"    {commit.sha} {commit.subject}")
            else:
                lines.append(f"    ({item.count} commit(s))")
        else:
            short = (detail or "failed").replace("\n", " ").strip()
            if len(short) > 80:
                short = short[:77] + "…"
            lines.append(
                f"• {item.project_name}{branch} — {item.identity}{target}{vis} [failed]"
            )
            lines.append(f"    {short}")
    lines.append("any key-dismiss")
    return "\n".join(lines)

