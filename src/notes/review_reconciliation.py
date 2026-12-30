"""Reconcile local default history with explicit publication requests on workers."""

from dataclasses import replace
from pathlib import Path
import subprocess

from .default_branch_review import (
    approved_default_reviews, is_ancestor, review_targets,
    is_default_diverged, read_default_branch,
)
from .default_review_queue import request_prefix, review_push_job
from .job_queue import BackgroundJob, KIND_REPO_PUSH, STATUS_FAILED
from .project_unpushed import _run_git
from .queued_sessions import unmerged_worktrees
from .recent_fetch import refresh_recently
from .running_review_filter import exclude_running_tips


def worktree_warning(default, requests, runner):
    """Probe outstanding reviewed trees without checking out or staging their contents.
    Parameters: default - pinned branch; requests - current request tips; runner - Git runner.
    Returns: conflict or probe failure description, otherwise empty text.
    """
    print(f"default={default} requests={requests} runner={runner}")
    result = ""
    if requests:
        refs = _run_git(runner, default.path, [
            "for-each-ref", "--format=%(objectname)", request_prefix(default) + "worktree/",
        ])
        for oid in sorted(set(refs.split()).intersection(requests)):
            if is_ancestor(default.path, oid, default.head, runner=runner):
                continue
            try:
                code = runner(
                    ["git", "merge-tree", "--write-tree", default.head, oid],
                    cwd=default.path, capture_output=True, check=False, timeout=10,
                ).returncode
            except (OSError, subprocess.SubprocessError):
                code = -1
            if code == 1:
                result = "Worktree merge conflict"
                break
            if code:
                result = "Cannot check worktree merge"
    print(result)
    return result


def discovery_enabled(primary, runner):
    """Check for an explicit local opt-out of automatic review discovery.
    Parameters: primary - owning checkout; runner - Git runner.
    Returns: whether to discover unpublished history without a request.
    """
    print(f"primary={primary} runner={runner}")
    setting = _run_git(runner, primary, [
        "config", "--local", "--bool", "--get", "phraseautomation.reviewDiscovery",
    ])
    result = setting != "false"
    print(result)
    return result


def dismissed_divergence(default, dismiss, runner):
    """Match or remember a cleared divergence in the primary checkout's local config.
    Parameters: default - current destination and tips; dismiss - failed row being cleared or None;
        runner - Git runner.
    Returns: whether this exact divergence was dismissed.
    """
    print(f"default={default} dismiss={dismiss} runner={runner}")
    destination = request_prefix(default)
    key = "phraseautomation.dismissedDivergence"
    identity = f"{destination} {default.head} {default.published}"
    if (dismiss and dismiss.status == STATUS_FAILED and dismiss.review_destination == destination
            and (not dismiss.review_head or (dismiss.review_head, dismiss.review_published)
                 == (default.head, default.published))):
        _run_git(runner, default.path, ["config", "--local", key, identity])
    result = _run_git(runner, default.path, ["config", "--local", "--get", key]) == identity
    print(result)
    return result


def reconcile_review_job(primary, sessions, *, discover, refresh, runner=subprocess.run, dismiss=None):
    """Overlay recoverable local work on the saved job without granting push permission.
    Parameters: primary - checkout; sessions - owner metadata; discover - include unpublished defaults and terminal worktrees;
        refresh - check remote state for outstanding work; runner - Git runner; dismiss - failed row to clear.
    Returns: current job or None when no action remains.
    """
    print(f"primary={primary} sessions={object.__repr__(sessions)} discover={discover} refresh={refresh} runner={runner} dismiss={dismiss}")
    default = read_default_branch(primary, runner=runner)
    if default is None:
        print(None)
        return None
    discover = discover and discovery_enabled(primary, runner)
    pending = _run_git(runner, primary, ["for-each-ref", "--count=1", request_prefix(default)])
    if not discover and not pending:
        print(None)
        return None
    offline = False
    if refresh and (pending or not is_ancestor(primary, default.head, default.published, runner=runner)):
        fresh = refresh_recently(default, runner=runner)
        offline = fresh is None
        default = fresh or default
    job = review_push_job(primary, sessions, runner=runner)
    requests = job.review_requests if job else ()
    warnings = []
    if offline:
        warnings.append("Remote refresh failed")
    diverged = is_default_diverged(default, runner=runner)
    if diverged and discover and not requests and dismissed_divergence(default, dismiss, runner):
        print(None)
        return None
    if diverged:
        warnings.append(f"Diverged from {default.remote}/{default.branch}")
    warning = worktree_warning(default, requests, runner)
    if warning:
        warnings.append(warning)
    if discover:
        targets = review_targets(default, requests, runner) if not diverged else ()
        if targets:
            targets, _ = exclude_running_tips(default, targets, sessions, runner=runner)
        trees = unmerged_worktrees(default, sessions, requests, runner) if not diverged else ()
        if job is None and (targets or trees or diverged):
            job = BackgroundJob(f"review-push:{primary}", KIND_REPO_PUSH, Path(primary).name,
                                review_destination=request_prefix(default))
        if job:
            if trees or (targets and targets != job.review_blockers):
                detail = "Review unpublished changes"
                if not trees and len(targets) == 1 and targets[0] in approved_default_reviews(default, runner=runner):
                    detail = "Reviewed · confirm push"
                if job.message == "Waiting for worktree merge" and not warning:
                    detail += " · " + job.message
                job = replace(job, message=detail, review_blockers=targets)
            job = replace(job, review_head=default.head, review_published=default.published,
                          review_worktrees=trees)
    if job and warnings:
        has_reviewable = bool(job.review_blockers or job.review_worktrees)
        message = " · ".join(warnings)
        if has_reviewable and not diverged:
            message += " · " + job.message
        failed = diverged or (warning == "Worktree merge conflict" and not has_reviewable)
        job = replace(job, message=message, status=STATUS_FAILED if failed else job.status)
    print(job)
    return job
