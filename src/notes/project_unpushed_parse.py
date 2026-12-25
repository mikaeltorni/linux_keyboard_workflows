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
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal, Sequence
from .. import native
from ..debug_logger import DebugLogger
from ..overlay.notes_display import format_visibility_indicator
from .git_query import run_git as _run_git

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "project_unpushed")

from .project_unpushed_UnpushedPushCandidate import UnpushedPushCandidate
from .project_unpushed_UnpushedRepoSummary import UnpushedRepoSummary
from .project_unpushed_constants import _GIT_TIMEOUT_SECONDS


def scan_unpushed_repos(
    projects: Sequence[tuple[str, str | None]],
) -> tuple[UnpushedRepoSummary, ...]:
    """List the projects with commits that no remote has.

    Nothing is fetched or pushed. Git and GitHub may block, so call it from a worker.

    Parameters: projects - project names and folders.
    Returns: one summary per project with such commits, by name.
    """
    print(f"projects={len(projects)}", file=sys.stderr)
    rows = native.call("push_overview", projects=[
        {"name": str(name), "path": str(path) if path else None} for name, path in projects
    ])
    result = tuple(UnpushedRepoSummary(**row) for row in rows)
    print(f"summaries={len(result)}", file=sys.stderr)
    return result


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
    """Read ``owner/repo`` from the address of a GitHub remote.

    Parameters: remote_url - web or SSH address.
    Returns: owner/repo without ``.git``, or None when it is not on GitHub.
    """
    # The address can hold credentials.
    print("remote_url=<private>", file=sys.stderr)
    result = native.call("github_slug", text=str(remote_url or ""))
    print(result, file=sys.stderr)
    return result


def repo_display_identity(repo_path: str | Path) -> str:
    """Name a project in previews.

    Parameters: repo_path - project folder.
    Returns: owner/repo when origin is on GitHub, otherwise the folder name.
    """
    print(f"repo_path={repo_path}", file=sys.stderr)
    resolved = _facade()._resolve_repo_dir(repo_path)
    if resolved is None:
        result = str(repo_path)
    else:
        result = native.call("github_origin", path=str(resolved)) or Path(resolved).name
    print(result, file=sys.stderr)
    return result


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
    logger: DebugLogger | None = None,
) -> list[tuple[str, bool, str]]:
    """Push approved candidates from primary checkouts only.

    Parameters: candidates - approved candidates; logger - receives each outcome.
    Returns: key, success and detail of each candidate.
    """
    print(f"candidates={candidates} logger={logger}", file=sys.stderr)
    from .stack_review_policy import stack_review_required

    log = logger or _facade().DebugLogger()
    results: list[tuple[str, bool, str]] = []
    for item in candidates:
        if stack_review_required(item.repo_path):
            results.append((item.push_key, False, "Use the session REVIEW to push this Mt_stack repository."))
            continue
        details = {"path": item.repo_path, "branch": item.branch_name or ""}
        log.log_entry(
            "project_unpushed.py:push_start", **details, identity=item.identity, count=item.count,
            remote=item.push_remote or "", target=item.push_ref or "",
        )
        try:
            outcome = native.call(
                "push_run", path=item.repo_path, branch=item.branch_name, remote=item.push_remote,
                target=item.push_ref, set_upstream=item.set_upstream, behind=item.behind,
                require_current=item.require_current_branch,
            )
        except (OSError, ValueError) as error:
            outcome = {"code": "failed", "ok": False, "detail": str(error)}
        log.log_entry(f"project_unpushed.py:push_{outcome['code']}", **details, detail=outcome["detail"])
        results.append((item.push_key, outcome["ok"], outcome["detail"]))
    print([(key, ok) for key, ok, _ in results], file=sys.stderr)
    return results
