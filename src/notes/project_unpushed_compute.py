"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/project_unpushed.py (SRP split): compute.

The facade project_unpushed.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence
from .. import native
from ..overlay.notes_display import format_visibility_indicator

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "project_unpushed")

from .project_unpushed_LocalBranchPushTarget import LocalBranchPushTarget
from .project_unpushed_UnpushedCommit import UnpushedCommit
from .project_unpushed_UnpushedPushCandidate import UnpushedPushCandidate
from .project_unpushed_constants import _GIT_TIMEOUT_SECONDS, _PREVIEW_COMMIT_LIMIT


def _is_primary_worktree(repo_path: str | Path) -> bool:
    """Tell whether a folder is a project's primary checkout.

    Parameters: repo_path - project folder.
    Returns: whether it is primary; a linked worktree is not.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    result = native.call("primary_worktree", path=str(repo_path))
    print(result, file=sys.stderr)
    return result


def _linked_worktree_branches(repo_path: str | Path) -> set[str] | None:
    """List branches checked out in a project's other worktrees.

    Parameters: repo_path - project folder.
    Returns: branch names, or None when Git cannot report them.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    names = native.call("linked_branches", path=str(repo_path))
    result = None if names is None else set(names)
    print(result, file=sys.stderr)
    return result


def _configured_push_remote(repo: str, branch: str, remotes: set[str]) -> str | None:
    """Choose the configured push remote, or the only remote.

    Parameters: repo - project folder; branch - branch name; remotes - known remotes.
    Returns: the remote, or None when the choice is unclear.
    """
    print(f"repo={repo} branch={branch} remotes={remotes}", file=sys.stderr)
    result = native.call("push_remote", path=repo, branch=branch, remotes=sorted(remotes))
    print(result, file=sys.stderr)
    return result


def list_local_branch_push_targets(
    repo_path: str | Path | None,
    *,
    commit_limit: int = _PREVIEW_COMMIT_LIMIT,
    session_branch: str | None = None,
) -> tuple[LocalBranchPushTarget, ...]:
    """List local branches that have commits to push.

    Only local tracking refs are read. Branches checked out in other worktrees
    are left out, unless ``session_branch`` names one.

    Parameters: repo_path - project folder; commit_limit - most commits listed
        per branch; session_branch - the only branch to examine, if any.
    Returns: targets by branch name; empty when Git cannot report the state.
    """
    print(f"repo_path={repo_path} commit_limit={commit_limit} session_branch={session_branch}",
          file=sys.stderr)
    repo = _facade()._resolve_repo_dir(repo_path)
    rows = [] if repo is None else native.call(
        "push_targets", path=repo, limit=max(int(commit_limit), 1), session_branch=session_branch or None,
    )
    result = tuple(
        LocalBranchPushTarget(**{**row, "commits": tuple(UnpushedCommit(**item) for item in row["commits"])})
        for row in rows
    )
    print(result, file=sys.stderr)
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

