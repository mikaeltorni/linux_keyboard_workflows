"""Pin stack worktree reviews to exact revisions and default-branch deliveries."""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from .remote_merge import integration_tip
from .project_unpushed import (
    UnpushedCommit,
    UnpushedPushCandidate,
    _configured_push_remote,
    _review_remote_fingerprint,
    _run_git,
    _GIT_TIMEOUT_SECONDS,
    _PUSH_TIMEOUT_SECONDS,
    repo_display_identity,
    session_branch_start,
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
    from .stack_review_policy import stack_review_projects

    git = partial(_run_git, runner, primary)
    remotes = set(git(["remote"]).splitlines())
    declared = stack_review_projects().get(Path(primary).resolve(), "")
    branches = (declared,) if declared else ("master", "main")
    viable = []
    for branch in branches:
        remote = _configured_push_remote(primary, branch, remotes, runner=runner, timeout=_GIT_TIMEOUT_SECONDS)
        if not remote:
            continue
        ref = f"refs/heads/{branch}"
        tracking_ref = f"refs/remotes/{remote}/{branch}"
        published = git(["rev-parse", "--verify", f"{tracking_ref}^{{commit}}"])
        head = git(["rev-parse", "--verify", f"{ref}^{{commit}}"])
        if not published or not head:
            continue
        fingerprint = _review_remote_fingerprint(primary, remote, runner=runner)
        if fingerprint:
            default = DefaultBranch(primary, remote, ref, tracking_ref, fingerprint, published, head)
            if declared or git(["symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD"]) == tracking_ref:
                print(default)
                return default
            viable.append(default)
    result = viable[0] if viable else None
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
    Returns: review base and resulting commit pairs, or an empty tuple when divergent.
    """
    print(f"branch={branch} runner={runner}")
    history = _run_git(runner, branch.path, [
        "rev-list", "--first-parent", "--reverse", f"{branch.published}..{branch.head}",
    ]).splitlines()
    result = tuple(zip((branch.published, *history), history))
    if result and _run_git(runner, branch.path, ["rev-parse", f"{result[0][1]}^1"]) != branch.published:
        # No earlier local tip can be pushed on its own. Review the full
        # integration relative to the exact remote parent, then each later tip.
        merged = integration_tip(branch, runner=runner)
        suffix = history[history.index(merged):] if merged in history else []
        result = tuple(zip((branch.published, *suffix), suffix))
    print(result)
    return result


def is_default_diverged(branch: DefaultBranch, *, runner) -> bool:
    """Return whether local default history diverged from its remote-tracking ref.

    Parameters: branch - pinned default branch; runner - Git subprocess runner.
    Returns: True when local default commits lack a verified delivery path from the published tip.
    """
    print(f"branch={branch} runner={runner}")
    result = (
        branch.head != branch.published
        and not is_ancestor(branch.path, branch.head, branch.published, runner=runner)
        and not default_deliveries(branch, runner=runner)
    )
    print(result)
    return result


def _is_remote_rejected_error(stderr: str) -> bool:
    """Check whether Git rejected a push because the remote ref moved or diverged.

    Parameters: stderr - captured standard error from ``git push``.
    Returns: True when stderr indicates stale lease info or non-fast-forward rejection.
    """
    print(f"stderr={stderr!r}")
    lowered = (stderr or "").lower()
    result = any(
        marker in lowered
        for marker in ("stale info", "fetch first", "non-fast-forward", "[rejected]")
    )
    print(result)
    return result


def refresh_default_tracking(default: DefaultBranch, *, runner) -> DefaultBranch | None:
    """Update only the remote-tracking ref for the pinned default branch.

    Parameters: default - pinned default branch; runner - Git subprocess runner.
    Returns: refreshed DefaultBranch snapshot, or None when fetch fails.
    """
    print(f"default={default} runner={runner}")
    result = None
    try:
        completed = runner(
            [
                "git", "fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules", "--",
                default.remote, f"+{default.ref}:{default.tracking_ref}",
            ],
            cwd=default.path, capture_output=True, check=False,
            text=True, timeout=12, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        if completed.returncode == 0:
            result = read_default_branch(default.path, runner=runner)
    except (OSError, subprocess.SubprocessError):
        result = None
    print(result)
    return result


def build_default_review(path: str, primary: str, *, runner) -> UnpushedPushCandidate | None:
    """Build the selected worktree diff and pin the commit it delivered.

    Parameters: path - exact selected checkout; primary - primary Git checkout;
        runner - Git subprocess runner.
    Returns: pending suffix or approved confirmation with its target, or None without a range.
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
    on_default = path == primary and task_branch == default.branch
    if on_default:
        delivery = deliveries[-1] if deliveries else None
        if not delivery:
            print(None)
            return None
    elif session_branch_start(lambda *args: git(list(args)), task_branch) == task_head:
        print(None)
        return None
    elif is_ancestor(path, task_head, default.head, runner=runner):
        for index, (_, commit) in enumerate(deliveries):
            if is_ancestor(path, task_head, commit, runner=runner):
                delivery = group_worktree_deliveries(path, task_head, deliveries, index, runner=runner)
                break
        if not delivery or is_ancestor(path, task_head, default.published, runner=runner):
            print(None)
            return None

    if delivery:
        base, head = delivery
        if not on_default:
            task_base = git(["merge-base", base, task_head])
            task_paths = git(["diff", "--name-only", "-z", "--no-renames", task_base, task_head]).split("\0")
            integrated_paths = git(["diff", "--name-only", "-z", "--no-renames", base, head]).split("\0")
            parents = git(["show", "-s", "--format=%P", head]).split()
            own_delivery = head == task_head or parents[1:] == [task_head]
            if not own_delivery or not task_base or not set(integrated_paths).issubset(task_paths):
                base, head, delivery = task_base, task_head, None
    else:
        base, head = git(["merge-base", default.head, task_head]), task_head
    if not base or base == head:
        print(None)
        return None

    result = build_delivery_candidate(default, path, task_branch, base, head, bool(delivery), runner=runner)
    if result and result.delivery_head:
        covered = delivery_review_commits(default, result, runner=runner)
        approved = approved_default_reviews(default, runner=runner)
        # Only a contiguous approved prefix can move the displayed baseline.
        pending = next((i for i, tip in enumerate(covered) if tip not in approved), None)
        if covered and pending is None:
            result = replace(result, delivery_already_reviewed=True)
        elif pending:
            result = build_delivery_candidate(
                default, path, task_branch, covered[pending - 1], head, True, runner=runner,
            )
    print(result)
    return result


def group_worktree_deliveries(
    path: str, task_head: str, deliveries: tuple[tuple[str, str], ...], index: int, *, runner,
) -> tuple[str, str]:
    """Group adjacent task merges, allowing repeated paths for exact task snapshots.

    Parameters: path - selected checkout; task_head - selected revision;
        deliveries - oldest-first default branch history; index - selected delivery; runner - Git runner.
    Returns: the exact parent and tip included in the worktree review.
    """
    print(f"path={path} task_head={task_head} deliveries={deliveries} index={index} runner={runner}")
    git = partial(_run_git, runner, path)
    task_history = set(git(["rev-list", "--first-parent", task_head]).splitlines())
    base, tip = deliveries[index]
    current_parents = git(["show", "-s", "--format=%P", tip]).split()
    if current_parents[1:] != [task_head]:
        result = (base, tip)
        print(result)
        return result

    seen = set(git(["diff", "--name-only", "-z", "--no-renames", base, tip]).split("\0")) - {""}
    exact_chain = _matches_task_tree(git, tip, task_head)
    for previous_parent, previous_tip in reversed(deliveries[:index]):
        parents = git(["show", "-s", "--format=%P", previous_tip]).split()
        if len(parents) != 2 or parents[1] not in task_history or previous_tip in task_history:
            break
        paths = set(git(["diff", "--name-only", "-z", "--no-renames", previous_parent, previous_tip]).split("\0")) - {""}
        if not paths:
            break
        exact_chain = exact_chain and _matches_task_tree(git, previous_tip, parents[1])
        if seen.intersection(paths):
            if not exact_chain:
                break
            # A path entirely reverted by a later merge is absent from the task review.
            combined = git(["diff", "--name-only", "-z", "--no-renames", previous_parent, tip])
            if not (seen | paths).issubset(combined.split("\0")):
                break
        base = previous_parent
        seen.update(paths)
    result = (base, tip)
    print(result)
    return result


def _matches_task_tree(git, merge: str, task: str) -> bool:
    """Check that integration reproduced the task snapshot without extra edits.
    Parameters: git - checkout command runner; merge - integration commit; task - task parent.
    Returns: whether both tree IDs exist and match.
    """
    print(f"git={git} merge={merge} task={task}")
    trees = git(["rev-parse", f"{merge}^{{tree}}", f"{task}^{{tree}}"]).splitlines()
    result = len(trees) == 2 and trees[0] == trees[1]
    print(result)
    return result


def _release_bases(default: DefaultBranch, deliveries, *, runner) -> dict[str, str]:
    """Identify release-only tips and the import baseline of mixed deliveries.
    Parameters: default - pinned destination; deliveries - parent and tip pairs; runner - Git runner.
    Returns: tips mapped to themselves for imports or to the merge preceding local edits.
    """
    print(f"default={default} deliveries={deliveries} runner={runner}")
    git = partial(_run_git, runner, default.path)
    from .release_imports import release_bases, release_refs

    result = release_bases(git, release_refs(git), deliveries)
    print(result)
    return result


def build_delivery_candidate(
    default: DefaultBranch, path: str, branch: str, base: str, head: str,
    merged: bool, *, runner,
) -> UnpushedPushCandidate | None:
    """Describe a pinned range after excluding any verified release baseline.

    Parameters: default - push destination; path - checkout for showing the diff;
        branch - checkout label; base - diff parent; head - diff tip;
        merged - whether the range represents an integrated update; runner - Git runner.
    Returns: the local patch, or None for release-only or unreadable history.
    """
    print(f"default={default} path={path} branch={branch} base={base} head={head} merged={merged} runner={runner}")
    git = partial(_run_git, runner, path)
    if merged:
        imported = _release_bases(default, ((base, head),), runner=runner).get(head)
        if imported == head:
            print(None)
            return None
        base = imported or base
    raw = git(["log", "-40", "--format=%h%x09%s", f"{base}..{head}"])
    commits = tuple(UnpushedCommit(*line.split("\t", 1)) for line in raw.splitlines() if "\t" in line)
    count = git(["rev-list", "--count", f"{base}..{head}"])
    result = None
    if count.isdecimal() and int(count) > 0:
        result = UnpushedPushCandidate(
            repo_path=path, project_name=Path(default.path).name,
            identity=repo_display_identity(default.path, runner=runner), count=int(count),
            visibility="unknown", commits=commits, branch_name=branch,
            push_remote=default.remote, push_ref=default.ref, review_base=base, review_head=head,
            review_remote_fingerprint=default.fingerprint, delivery_repo=default.path,
            delivery_head=head if merged else "",
        )
    print(result)
    return result


def approval_prefix(default: DefaultBranch) -> str:
    """Namespace approvals by the exact remote and branch destination.

    Parameters: default - pinned default branch.
    Returns: Git ref prefix for reviewed integration commits.
    """
    print(f"default={default}")
    key = hashlib.sha256(f"{default.fingerprint}:{default.ref}".encode()).hexdigest()
    result = f"refs/acc/review/{key}/"
    print(result)
    return result


def reviewed_default_branch(candidate: UnpushedPushCandidate, *, runner) -> DefaultBranch | None:
    """Verify the reviewed range still identifies an exact default-branch update.

    Parameters: candidate - immutable review candidate; runner - Git subprocess runner.
    Returns: matching default branch or None if identity, range, or ancestry changed.
    """
    print(f"candidate={candidate} runner={runner}")
    default = read_default_branch(candidate.delivery_repo, runner=runner) if candidate.delivery_repo else None
    result = None
    if default and (default.remote, default.ref, default.fingerprint) == (
        candidate.push_remote, candidate.push_ref, candidate.review_remote_fingerprint,
    ) and candidate.delivery_head == candidate.review_head and any(
        tip == candidate.delivery_head for _, tip in default_deliveries(default, runner=runner)
    ) and delivery_review_commits(default, candidate, runner=runner):
        result = default
    print(result)
    return result


def delivery_review_commits(
    default: DefaultBranch, candidate: UnpushedPushCandidate, *, runner,
) -> tuple[str, ...]:
    """Verify a pinned delivery range including an explicit remote integration.

    Parameters: default - pinned default branch; candidate - reviewed immutable range; runner - Git runner.
    Returns: covered tips for a verified delivery range, otherwise empty.
    """
    print(f"default={default} candidate={candidate} runner={runner}")
    git = partial(_run_git, runner, default.path)
    result = ()
    if candidate.review_base and candidate.delivery_head:
        history = tuple(git([
            "rev-list", "--first-parent", "--reverse", f"{candidate.review_base}..{candidate.delivery_head}",
        ]).splitlines())
        if history and history[-1] == candidate.delivery_head and (
            git(["rev-parse", f"{history[0]}^1"]) == candidate.review_base
        ):
            result = history
        elif candidate.review_base == default.published:
            if integration_tip(default, runner=runner) == candidate.delivery_head:
                result = (candidate.delivery_head,)
        elif candidate.review_base != candidate.delivery_head:
            # A mixed delivery is shown relative to its verified release merge.
            tip = candidate.delivery_head
            parent = git(["rev-parse", f"{tip}^1"])
            if parent and _release_bases(default, ((parent, tip),), runner=runner).get(tip) == candidate.review_base:
                result = (tip,)
    print(result)
    return result


def record_default_review(candidate: UnpushedPushCandidate, *, runner=subprocess.run) -> bool:
    """Persist explicit approval of one immutable default-branch delivery.

    Parameters: candidate - fully reviewed worktree diff; runner - Git subprocess runner.
    Returns: whether the exact delivery is approved in local Git state.
    """
    print(f"candidate={candidate} runner={runner}")
    default = reviewed_default_branch(candidate, runner=runner)
    succeeded = False
    if default:
        commits = delivery_review_commits(default, candidate, runner=runner)
        succeeded = bool(commits)
        prefix = approval_prefix(default)
        if candidate.review_base == default.published and candidate.delivery_head == integration_tip(default, runner=runner):
            prefix += f"merged/{default.published}/"
        for commit in commits:
            ref = f"{prefix}{commit}"
            _run_git(runner, default.path, ["update-ref", ref, commit])
            if _run_git(runner, default.path, ["rev-parse", "--verify", ref]) != commit:
                succeeded = False
    print(succeeded)
    return succeeded


def approved_default_reviews(default: DefaultBranch, *, runner) -> set[str]:
    """Read verified approval refs for this exact push destination.

    Parameters: default - pinned default branch; runner - Git subprocess runner.
    Returns: integration IDs whose approval ref still points to that ID.
    """
    print(f"default={default} runner={runner}")
    prefix = approval_prefix(default)
    refs = _run_git(runner, default.path, [
        "for-each-ref", "--format=%(refname) %(objectname)", prefix,
    ])
    approved = {
        oid for line in refs.splitlines() for ref, _, oid in (line.partition(" "),)
        if ref == f"{prefix}{oid}"
    }
    if refs:
        merged = integration_tip(default, runner=runner)
        if merged:
            # A prior approval against the local parent cannot cover this range.
            approved.discard(merged)
            if f"{prefix}merged/{default.published}/{merged} {merged}" in refs.splitlines():
                approved.add(merged)
    print(approved)
    return approved


def approved_session_delivery(path: Path, head: str, *, runner=subprocess.run) -> UnpushedPushCandidate | None:
    """Recover push controls only for a fully approved, unchanged integration.

    Parameters: path - reviewed checkout; head - reviewed task tip; runner - Git subprocess runner.
    Returns: the pinned delivery when all its commits have approval, otherwise None.
    """
    print(f"path={path} head={head} runner={runner}")
    from .project_unpushed import build_session_review_candidates

    result = None
    for candidate in build_session_review_candidates((path,), runner=runner, exact_checkout=True):
        if (candidate.delivery_already_reviewed
                and _run_git(runner, str(path), ["rev-parse", "HEAD"]) == head):
            result = candidate
    print(result)
    return result


def reviewable_tips(default, deliveries, *, runner):
    """Exclude verified upstream release imports from the ordered review set.
    Parameters: default - destination; deliveries - parent and tip pairs; runner - Git runner.
    Returns: ordered integration tips needing local approval.
    """
    print(f"default={default} deliveries={deliveries} runner={runner}")
    imports = _release_bases(default, deliveries, runner=runner)
    result = tuple(tip for _, tip in deliveries if imports.get(tip) != tip)
    print(result)
    return result


def review_targets(default, requests, runner):
    """Select missing reviews and the last approved delivery without a push request.
    Parameters: default - pinned branch; requests - saved request heads; runner - Git runner.
    Returns: ordered integration tips needing review or explicit publication.
    """
    print(f"default={default} requests={requests} runner={runner}")
    deliveries = default_deliveries(default, runner=runner)
    local = reviewable_tips(default, deliveries, runner=runner)
    approved = approved_default_reviews(default, runner=runner)
    targets = [tip for tip in local if tip not in approved]
    if local and local[-1] in approved and local[-1] not in requests:
        # A saved worktree request may already authorize this integration.
        parent = next(base for base, tip in deliveries if tip == local[-1])
        covered = any(is_ancestor(default.path, oid, local[-1], runner=runner)
                      and not is_ancestor(default.path, oid, parent, runner=runner)
                      for oid in requests)
        if not covered:
            targets.append(local[-1])
    result = tuple(targets)
    print(result)
    return result


def missing_default_reviews(default: DefaultBranch, through: str, *, runner) -> tuple[str, ...] | None:
    """Find unreviewed local updates in the prefix ending at the requested delivery.

    Parameters: default - pinned default branch; through - requested delivery commit;
        runner - Git subprocess runner.
    Returns: unreviewed commit ids in oldest-first order, or None if the range cannot be verified.
    """
    print(f"default={default} through={through} runner={runner}")
    approved = approved_default_reviews(default, runner=runner)
    missing = []
    deliveries = default_deliveries(default, runner=runner)
    local = set(reviewable_tips(default, deliveries, runner=runner))
    for _, commit in deliveries:
        if commit not in approved and commit in local:
            missing.append(commit)
        if commit == through:
            result = tuple(missing)
            print(result)
            return result
    print(None)
    return None


def push_default_review(candidate: UnpushedPushCandidate, *, runner) -> list[tuple[str, bool, str]]:
    """Publish an explicitly approved delivery when every predecessor was reviewed.

    Parameters: candidate - reviewed worktree and pinned delivery; runner - Git subprocess runner.
    Returns: one push result with target identity, success and detail.
    """
    print(f"candidate={candidate} runner={runner}")
    succeeded = False
    detail = "The default branch or its destination changed. Open REVIEW again."
    default = reviewed_default_branch(candidate, runner=runner)
    if not candidate.delivery_head:
        detail = "Merge this worktree into the default branch before pushing."
    elif default is not None and record_default_review(candidate, runner=runner):
        succeeded, detail = publish_reviewed_prefix(default, candidate.delivery_head, runner=runner)
    result = [(candidate.push_key, succeeded, detail)]
    print(result)
    return result


def publish_reviewed_prefix(default: DefaultBranch, tip: str, *, runner) -> tuple[bool, str]:
    """Publish exactly the reviewed fast-forward from the expected remote tip.

    Parameters: default - pinned default branch; tip - requested integration tip;
        runner - Git subprocess runner.
    Returns: success and a user-facing status description.
    """
    print(f"default={default} tip={tip} runner={runner}")
    result = (False, "Review earlier default-branch deliveries before pushing this one.")
    if missing_default_reviews(default, tip, runner=runner) == ():
        # The first-parent proof and the exact lease keep a remote reset,
        # concurrent push, or later local delivery outside this authorization.
        try:
            completed = runner([
                "git", "-c", "push.followTags=false", "push",
                f"--force-with-lease={default.ref}:{default.published}",
                "--", default.remote, f"{tip}:{default.ref}",
            ], cwd=default.path, capture_output=True, check=False,
               text=True, timeout=_PUSH_TIMEOUT_SECONDS)
            if completed.returncode == 0:
                result = (True, "ok")
            elif _is_remote_rejected_error(getattr(completed, "stderr", "")):
                refreshed = refresh_default_tracking(default, runner=runner)
                if refreshed is not None and is_ancestor(refreshed.path, tip, refreshed.published, runner=runner):
                    result = (True, "Already published")
                elif refreshed is not None and is_default_diverged(refreshed, runner=runner):
                    result = (False, f"Diverged from {default.remote}/{default.branch} — rebase before pushing")
                else:
                    result = (False, f"Remote {default.remote}/{default.branch} changed. Refresh the default branch and retry.")
            else:
                result = (False, "Git push failed. Refresh the default branch and retry.")
        except (OSError, subprocess.SubprocessError) as error:
            result = (False, f"Git push failed ({type(error).__name__})")
    print(result)
    return result
