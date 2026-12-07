"""Pin stack worktree reviews to exact revisions and default-branch deliveries."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from .project_unpushed import (
    UnpushedCommit,
    UnpushedPushCandidate,
    _configured_push_remote,
    _review_remote_fingerprint,
    _run_git,
    _GIT_TIMEOUT_SECONDS,
    _PUSH_TIMEOUT_SECONDS,
    repo_display_identity,
)


@dataclass(frozen=True)
class DefaultBranch:
    """Immutable snapshot of the local default branch and its tracking ref."""

    path: str
    remote: str
    ref: str
    tracking_ref: str
    fingerprint: str
    published: str
    head: str

    @property
    def branch(self) -> str:
        """Return the default branch's local short name.

        Parameters: self - default branch snapshot.
        Returns: the local branch name.
        """
        print(f"self={self}")
        result = self.ref.removeprefix("refs/heads/")
        print(result)
        return result


def read_default_branch(primary: str, *, runner) -> DefaultBranch | None:
    """Resolve the primary checkout's configured default push destination.

    Parameters: primary - primary Git checkout; runner - Git subprocess runner.
    Returns: a pinned default branch or None if the destination is ambiguous.
    """
    print(f"primary={primary} runner={runner}")
    git = partial(_run_git, runner, primary)
    branch = git(["branch", "--show-current"])
    remotes = set(git(["remote"]).splitlines())
    remote = _configured_push_remote(primary, branch, remotes, runner=runner, timeout=_GIT_TIMEOUT_SECONDS)
    result = None
    if branch and remote:
        tracking_ref = f"refs/remotes/{remote}/{branch}"
        symbolic_default = git(["symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD"])
        upstream = git(["rev-parse", "--symbolic-full-name", "@{upstream}"])
        if (symbolic_default or upstream) == tracking_ref or (
            not symbolic_default and branch in {"master", "main"} and not upstream
        ):
            published = git(["rev-parse", "--verify", f"{tracking_ref}^{{commit}}"])
            head = git(["rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}"])
            fingerprint = _review_remote_fingerprint(primary, remote, runner=runner)
            if published and head and fingerprint:
                result = DefaultBranch(
                    primary, remote, f"refs/heads/{branch}", tracking_ref, fingerprint, published, head,
                )
    print(result)
    return result


def is_ancestor(path: str, older: str, newer: str, *, runner) -> bool:
    """Check Git reachability without treating Git errors as success.

    Parameters: path - checkout; older - expected ancestor; newer - descendant;
        runner - Git subprocess runner.
    Returns: whether the first revision is reachable from the second.
    """
    print(f"path={path} older={older} newer={newer} runner={runner}")
    try:
        result = runner(
            ["git", "merge-base", "--is-ancestor", older, newer],
            cwd=path, check=False, capture_output=True, timeout=_GIT_TIMEOUT_SECONDS,
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        result = False
    print(result)
    return result


def default_deliveries(branch: DefaultBranch, *, runner) -> tuple[tuple[str, str], ...]:
    """List unpublished default-branch updates in oldest-first integration order.

    Parameters: branch - pinned default branch; runner - Git subprocess runner.
    Returns: first-parent and resulting commit pairs, or an empty tuple when divergent.
    """
    print(f"branch={branch} runner={runner}")
    history = _run_git(runner, branch.path, [
        "rev-list", "--first-parent", "--reverse", f"{branch.published}..{branch.head}",
    ]).splitlines()
    result = tuple(zip((branch.published, *history), history))
    if result and _run_git(runner, branch.path, ["rev-parse", f"{result[0][1]}^1"]) != branch.published:
        result = ()
    print(result)
    return result


def build_default_review(path: str, primary: str, *, runner) -> UnpushedPushCandidate | None:
    """Build the selected worktree diff and pin the commit it delivered.

    Parameters: path - exact selected checkout; primary - primary Git checkout;
        runner - Git subprocess runner.
    Returns: current worktree review and default-branch target, or None without a range.
    """
    print(f"path={path} primary={primary} runner={runner}")
    default = read_default_branch(primary, runner=runner)
    git = partial(_run_git, runner, path)
    task_head = git(["rev-parse", "--verify", "HEAD^{commit}"])
    task_branch = git(["branch", "--show-current"])
    if default is None or not task_head or not task_branch:
        print(None)
        return None

    deliveries = default_deliveries(default, runner=runner)
    delivery = None
    if path == primary:
        delivery = deliveries[-1] if deliveries else None
        if not delivery:
            print(None)
            return None
    elif is_ancestor(path, task_head, default.head, runner=runner):
        for parent, commit in deliveries:
            if is_ancestor(path, task_head, commit, runner=runner):
                delivery = (parent, commit)
                break
        if not delivery or is_ancestor(path, task_head, default.published, runner=runner):
            print(None)
            return None

    if delivery:
        base, head = delivery
        if path != primary:
            task_base = git(["merge-base", base, task_head])
            task_paths = git(["diff", "--name-only", "-z", "--no-renames", task_base, task_head]).split("\0")
            integrated_paths = git(["diff", "--name-only", "-z", "--no-renames", base, head]).split("\0")
            if not task_base or not set(integrated_paths).issubset(task_paths):
                base, head, delivery = task_base, task_head, None
    else:
        base, head = git(["merge-base", default.head, task_head]), task_head
    if not base or base == head:
        print(None)
        return None

    raw = git(["log", "-40", "--format=%h%x09%s", f"{base}..{head}"])
    commits = tuple(UnpushedCommit(*line.split("\t", 1)) for line in raw.splitlines() if "\t" in line)
    count = git(["rev-list", "--count", f"{base}..{head}"])
    if not count.isdecimal():
        print(None)
        return None
    result = UnpushedPushCandidate(
        repo_path=path, project_name=Path(primary).name,
        identity=repo_display_identity(primary, runner=runner), count=int(count),
        visibility="unknown", commits=commits, branch_name=task_branch,
        push_remote=default.remote, push_ref=default.ref, review_base=base, review_head=head,
        review_remote_fingerprint=default.fingerprint, delivery_repo=primary,
        delivery_head=head if delivery else "", delivery_worktree_head=task_head,
    )
    print(result)
    return result


def push_default_review(candidate: UnpushedPushCandidate, *, runner) -> list[tuple[str, bool, str]]:
    """Publish a reviewed integration commit immediately after its reviewed parent.

    Parameters: candidate - reviewed worktree and pinned delivery; runner - Git subprocess runner.
    Returns: one push result with target identity, success and detail.
    """
    print(f"candidate={candidate} runner={runner}")
    default = read_default_branch(candidate.delivery_repo, runner=runner)
    succeeded = False
    detail = "The default branch or its destination changed. Open REVIEW again."
    if default and (default.remote, default.ref, default.fingerprint) == (
        candidate.push_remote, candidate.push_ref, candidate.review_remote_fingerprint,
    ):
        detail = "Merge this worktree into the default branch before pushing."
        if candidate.delivery_head:
            detail = "Review earlier default-branch deliveries before pushing this one."
            if (candidate.review_base, candidate.delivery_head) in default_deliveries(default, runner=runner):
                if candidate.review_base == default.published:
                    try:
                        completed = runner([
                            "git", "-c", "push.followTags=false", "push",
                            f"--force-with-lease={default.ref}:{default.published}",
                            "--", default.remote, f"{candidate.delivery_head}:{default.ref}",
                        ], cwd=default.path, capture_output=True, check=False,
                           text=True, timeout=_PUSH_TIMEOUT_SECONDS)
                        succeeded = completed.returncode == 0
                        detail = "ok" if succeeded else "Git push failed. Refresh the default branch and retry."
                    except (OSError, subprocess.SubprocessError) as error:
                        detail = f"Git push failed ({type(error).__name__})"
    result = [(candidate.push_key, succeeded, detail)]
    print(result)
    return result
