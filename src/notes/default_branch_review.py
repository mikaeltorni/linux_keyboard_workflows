"""Pin stack worktree reviews to exact revisions and default-branch deliveries."""

from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass, replace
from functools import partial
from pathlib import Path

from .. import native
from .project_unpushed import (
    UnpushedCommit,
    UnpushedPushCandidate,
    _run_git,
    _GIT_TIMEOUT_SECONDS,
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
    declared: str = ""
    releases: tuple[str, ...] = ()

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

    def dump(self) -> dict:
        """Give this snapshot to the native library.

        Parameters: self - default branch snapshot.
        Returns: its fields by name.
        """
        print(f"self={self}")
        result = asdict(self)
        print(result)
        return result

    @classmethod
    def load(cls, row: dict | None) -> DefaultBranch | None:
        """Read a snapshot from the native library.

        Parameters: cls - snapshot type; row - fields by name, or None.
        Returns: the snapshot, or None without one.
        """
        print(f"cls={cls} row={row}")
        result = cls(**{**row, "releases": tuple(row["releases"])}) if row else None
        print(result)
        return result


def reviewed_range(candidate: UnpushedPushCandidate) -> dict[str, str]:
    """Give a reviewed range and its destination to the native library.

    Parameters: candidate - reviewed range.
    Returns: the fields that identify it.
    """
    print(f"candidate={candidate}")
    names = ("delivery_repo", "push_remote", "push_ref", "review_remote_fingerprint",
             "review_base", "review_head", "delivery_head")
    result = {name: getattr(candidate, name) or "" for name in names}
    print(result)
    return result


def read_default_branch(primary: str, *, runner) -> DefaultBranch | None:
    """Resolve the primary checkout's configured default push destination.

    Parameters: primary - primary Git checkout; runner - Git subprocess runner.
    Returns: a pinned default branch or None if the destination is ambiguous.
    """
    print(f"primary={primary} runner={runner}")
    row = native.call("delivery_default", primary=str(primary))
    result = DefaultBranch.load(row)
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
    result = tuple((base, tip) for base, tip in native.call("delivery_steps", place=branch.dump()))
    print(result)
    return result


def is_default_diverged(branch: DefaultBranch, *, runner) -> bool:
    """Return whether local default history diverged from its remote-tracking ref.

    Parameters: branch - pinned default branch; runner - Git subprocess runner.
    Returns: True when local default commits lack a verified delivery path from the published tip.
    """
    print(f"branch={branch} runner={runner}")
    result = native.call("delivery_diverged", place=branch.dump())
    print(result)
    return result


def refresh_default_tracking(default: DefaultBranch, *, runner) -> DefaultBranch | None:
    """Update only the remote-tracking ref for the pinned default branch.

    Parameters: default - pinned default branch; runner - Git subprocess runner.
    Returns: refreshed DefaultBranch snapshot, or None when fetch fails.
    """
    print(f"default={default} runner={runner}")
    result = DefaultBranch.load(native.call("delivery_refresh", place=default.dump()))
    print(result)
    return result


def reviewed_task_base(primary: str, base: str, head: str, *, runner) -> str:
    """Advance past previously published commits and verified reviews on a reused branch.

    Parameters: primary - owning checkout; base - original task baseline;
        head - current linked checkout tip; runner - Git subprocess runner.
    Returns: last covered task revision, or the original baseline without proof.
    """
    print(f"primary={primary} base={base} head={head} runner={runner}")
    default = read_default_branch(primary, runner=runner)
    if default:
        published = _run_git(runner, primary, ["merge-base", default.published, head])
        if published and published not in (base, head) and is_ancestor(primary, base, published, runner=runner):
            base = published
    result = native.call("delivery_base", primary=str(primary), base=base, tip=head)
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
    if result and not result.delivery_head:
        if reviewed_task_base(primary, base, head, runner=runner) == head:
            result = replace(result, delivery_already_reviewed=True)
    elif result:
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
    result = native.call("delivery_releases", place=default.dump(), steps=[list(step) for step in deliveries])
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
            identity=repo_display_identity(default.path), count=int(count),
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
    result = native.call("delivery_prefix", place=default.dump())
    print(result)
    return result


def reviewed_default_branch(candidate: UnpushedPushCandidate, *, runner) -> DefaultBranch | None:
    """Verify the reviewed range still identifies an exact default-branch update.

    Parameters: candidate - immutable review candidate; runner - Git subprocess runner.
    Returns: matching default branch or None if identity, range, or ancestry changed.
    """
    print(f"candidate={candidate} runner={runner}")
    row = native.call("delivery_verify", reviewed=reviewed_range(candidate))
    result = DefaultBranch.load(row)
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
    result = tuple(native.call("delivery_covered", place=default.dump(), reviewed=reviewed_range(candidate)))
    print(result)
    return result


def record_default_review(candidate: UnpushedPushCandidate, *, runner=subprocess.run) -> bool:
    """Persist explicit approval of one immutable default-branch delivery.

    Parameters: candidate - fully reviewed worktree diff; runner - Git subprocess runner.
    Returns: whether the exact delivery is approved in local Git state.
    """
    print(f"candidate={candidate} runner={runner}")
    result = native.call("delivery_record", reviewed=reviewed_range(candidate))
    print(result)
    return result


def approved_default_reviews(default: DefaultBranch, *, runner) -> set[str]:
    """Read verified approval refs for this exact push destination.

    Parameters: default - pinned default branch; runner - Git subprocess runner.
    Returns: integration IDs whose approval ref still points to that ID.
    """
    print(f"default={default} runner={runner}")
    result = set(native.call("delivery_approved", place=default.dump()))
    print(result)
    return result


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
    outcome = native.call("delivery_publish", place=default.dump(), tip=tip)
    result = (outcome["ok"], outcome["detail"])
    print(result)
    return result
