"""Reconcile local default history with explicit publication requests on workers."""

from dataclasses import replace
from pathlib import Path
import subprocess

from .default_branch_review import (
    approved_default_reviews, is_ancestor, review_targets,
    is_default_diverged, read_default_branch, refresh_default_tracking,
)
from .default_review_queue import request_prefix, review_push_job
from .job_queue import BackgroundJob, KIND_REPO_PUSH, STATUS_FAILED
from .project_unpushed import _run_git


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


def reconcile_review_job(primary, sessions, *, discover, refresh, runner=subprocess.run):
    """Overlay recoverable local work on the saved job without granting push permission.
    Parameters: primary - checkout; sessions - owner metadata; discover - include unpublished defaults;
        refresh - check remote state for outstanding work; runner - Git runner.
    Returns: current job or None when no action remains.
    """
    print(f"primary={primary} sessions={object.__repr__(sessions)} discover={discover} refresh={refresh} runner={runner}")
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
        fresh = refresh_default_tracking(default, runner=runner)
        offline = fresh is None
        default = fresh or default
    job = review_push_job(primary, sessions, runner=runner)
    requests = job.review_requests if job else ()
    warnings = []
    if offline:
        warnings.append("Remote refresh failed")
    diverged = is_default_diverged(default, runner=runner)
    if diverged:
        warnings.append(f"Diverged from {default.remote}/{default.branch}")
    warning = worktree_warning(default, requests, runner)
    if warning:
        warnings.append(warning)
    if discover:
        targets = review_targets(default, requests, runner) if not diverged else ()
        if job is None and (targets or diverged):
            job = BackgroundJob(f"review-push:{primary}", KIND_REPO_PUSH, Path(primary).name,
                                review_destination=request_prefix(default))
        if job:
            if targets and targets != job.review_blockers:
                detail = "Review unpublished changes"
                if len(targets) == 1 and targets[0] in approved_default_reviews(default, runner=runner):
                    detail = "Reviewed · confirm push"
                if job.message == "Waiting for worktree merge" and not warning:
                    detail += " · " + job.message
                job = replace(job, message=detail, review_blockers=targets)
            job = replace(job, review_head=default.head, review_published=default.published)
    if job and warnings:
        message = " · ".join(warnings)
        if job.review_blockers and not diverged:
            message += " · " + job.message
        job = replace(job, message=message, status=STATUS_FAILED if diverged else job.status)
    print(job)
    return job
