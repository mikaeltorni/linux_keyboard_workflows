"""Match a clicked queue snapshot to exact ACC checkout owners on the scan worker."""

from collections import Counter, defaultdict
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from .. import native
from ..agent_monitor.published_status import edited_worktrees
from .default_branch_review import group_worktree_deliveries
from .project_unpushed import _run_git, build_session_review_candidates, session_branch_start
from .running_review_filter import _list_linked_worktrees, _running_owner_scope, is_running_session


def checkout_owners(sessions, *, include_closed=True):
    """Use unique ACC identities and fall back to exact saved roots for closed terminals.
    Parameters: sessions - fresh published ACC entries; include_closed - allow saved owner records.
    Returns: unambiguous checkout paths mapped to terminal names.
    """
    print(f"sessions=<{len(sessions)} entries> include_closed={include_closed}")
    from .default_review_queue import model_status_worktree_owners, workflow_checkout_owners

    names = Counter(row["tmux_name"] for row in sessions if isinstance(row.get("tmux_name"), str))
    claims = defaultdict(set)
    for row in sessions:
        name = row.get("tmux_name")
        eligible = isinstance(name, str) and name and names[name] == 1 and not is_running_session(row)
        for path in edited_worktrees(row):
            claims[path].add(name if eligible else "")
    live_paths = set(claims)
    sources = (model_status_worktree_owners(), workflow_checkout_owners()) if include_closed else ()
    for source in sources:
        for path, pairs in source.items():
            for name, _ in pairs:
                if name and path not in live_paths and name not in names:
                    claims[path].add(name)
    result = {path: name for path, owners in claims.items() if len(owners) == 1 for name in owners if name}
    print(result)
    return result


def unmerged_worktrees(default, sessions, requests, runner):
    """Pin idle terminals to their unmerged branch tips, checking reachability in bulk.
    Parameters: default - destination snapshot; sessions - fresh terminal rows; requests - queued tips;
        runner - Git worker.
    Returns: terminal, path, branch and revision for each eligible checkout in session order.
    """
    print(f"default={default} sessions={len(sessions)} requests={requests} runner={runner}")
    owners = checkout_owners(sessions, include_closed=False)
    if not owners or not native.call("stack_required", text=default.path):
        print(())
        return ()
    linked = {path: (branch, head) for path, branch, head in _list_linked_worktrees(default.path, runner=runner)
              if path in owners and branch and head and head not in requests}
    if not linked:
        print(())
        return ()
    pending = set(_run_git(runner, default.path, [
        "for-each-ref", "--format=%(objectname)", f"--no-merged={default.head}",
        f"--no-merged={default.published}", *(f"refs/heads/{branch}" for branch, _ in linked.values()),
    ]).split())
    if not pending:
        print(())
        return ()
    running = [row for row in sessions if is_running_session(row)]
    paths, names, _, prefixes = _running_owner_scope(default.path, running)
    result = tuple((owner, path, *linked[path]) for path, owner in owners.items()
                   if path in linked and linked[path][1] in pending
                   and path not in paths and Path(path).name not in names
                   and not linked[path][1].startswith(tuple(prefixes)))
    print(result)
    return result


def matches_pending_worktree(item, default, pinned):
    """Reject approvals, integrations and revisions outside the captured worktrees.
    Parameters: item - rebuilt session patch; default - destination; pinned - validated branches and tips by path.
    Returns: whether the queued review may still offer this patch.
    """
    print(f"item={item.review_head} default={default} pinned={pinned}")
    result = (not item.delivery_head and not item.delivery_already_reviewed
              and item.delivery_repo == default.path and item.review_remote_fingerprint == default.fingerprint
              and (item.push_remote, item.push_ref) == (default.remote, default.ref)
              and pinned.get(item.repo_path) == (item.branch_name, item.review_head))
    print(result)
    return result


def unmerged_candidates(default, snapshot, sessions, runner):
    """Revalidate the clicked session and commit before building a worktree review.
    Parameters: default - current destination; snapshot - clicked job; sessions - fresh ACC rows;
        runner - Git worker.
    Returns: still pending worktree patches limited to the captured requests.
    """
    print(f"default={default} snapshot={snapshot} sessions={len(sessions)} runner={runner}")
    if (default.head, default.published) != (snapshot.review_head, snapshot.review_published):
        print(())
        return ()
    current = set(unmerged_worktrees(default, sessions, snapshot.review_requests, runner))
    pinned = {path: (branch, head) for owner, path, branch, head in snapshot.review_worktrees
              if (owner, path, branch, head) in current}
    items = build_session_review_candidates(tuple(pinned), exact_checkout=True, runner=runner)
    result = tuple(replace(item, queued_request_heads=snapshot.review_requests) for item in items
                   if matches_pending_worktree(item, default, pinned))
    print([(item.repo_path, item.review_head) for item in result])
    return result


def _merge_owners(primary, items, owners, runner):
    """Find older merge parents on the recorded task branches after their heads advance.
    Parameters: primary - owning repository; items - clicked deliveries; owners - exact ACC paths;
        runner - Git worker.
    Returns: merge tips mapped to a unique checkout, branch and task revision.
    """
    print(f"primary={primary} items={len(items)} owners={len(owners)} runner={runner}")
    git = lambda *args: _run_git(runner, primary, list(args))
    history = git("show", "-s", "--format=%H %P", *(item.delivery_head for item in items))
    merges = {}
    for line in history.splitlines():
        fields = line.split()
        if len(fields) == 3:
            merges[fields[0]] = (fields[1], fields[2])
    by_revision = defaultdict(list)
    for path, branch, head in _list_linked_worktrees(primary, runner=runner):
        if path not in owners or not branch:
            continue
        start = session_branch_start(git, branch)
        revisions = git("rev-list", "--first-parent", f"{start}..{head}").splitlines() if start else [head]
        for revision in revisions:
            by_revision[revision].append((path, branch, revision))
    result = {}
    for item in items:
        parent, task = merges.get(item.delivery_head, ("", ""))
        if parent == item.review_base and len(by_revision[task]) == 1:
            result[item.delivery_head] = by_revision[task][0]
    print(result)
    return result


def _task_ranges(items, owners, runner):
    """Combine only adjacent, fully visible deliveries verified by the terminal review rules.
    Parameters: items - clicked ranges in one repository; owners - exact checkout identities;
        runner - Git worker.
    Returns: pinned ranges with their original request limits.
    """
    print(f"items={len(items)} owners={len(owners)} runner={runner}")
    primary = items[0].delivery_repo
    delivered = [item for item in items if item.delivery_head]
    merges = _merge_owners(primary, delivered, owners, runner) if delivered and owners and primary else {}
    result = []
    chain = []
    for item in items:
        match = merges.get(item.delivery_head)
        if match:
            path, branch, revision = match
            item = replace(item, repo_path=path, branch_name=branch)
        if not match or item.walkthrough or item.delivery_already_reviewed:
            chain.clear()
            result.append(item)
            continue
        if chain and (chain[-1].review_head != item.review_base or chain[-1].repo_path != path):
            chain.clear()
        chain.append(item)
        if len(chain) > 1:
            deliveries = tuple((part.review_base, part.review_head) for part in chain)
            base, _ = group_worktree_deliveries(path, revision, deliveries, len(chain) - 1, runner=runner)
            if base == chain[0].review_base:
                previous = result.pop()
                item = replace(item, review_base=base, count=previous.count + item.count,
                               commits=(item.commits + previous.commits)[:40])
            else:
                chain = [item]
        result.append(item)
    print([(item.repo_path, item.review_base, item.review_head) for item in result])
    return result


def session_groups(candidates, sessions, runner):
    """Collect all pinned work for each CLI in first-encounter order.
    Parameters: candidates - clicked queue in panel order; sessions - published terminal rows;
        runner - Git worker.
    Returns: ordered terminal names and ranges, with unowned patches isolated.
    """
    print(f"candidates={len(candidates)} sessions=<{len(sessions)} entries> runner={runner}")
    owners = checkout_owners(sessions)
    groups = {}
    for primary, items in groupby(candidates, key=lambda item: item.delivery_repo):
        for item in _task_ranges(list(items), owners, runner):
            name = owners.get(item.repo_path, "") if item.repo_path != primary else ""
            groups.setdefault(name or len(groups), (name, []))[1].append(item)
    result = list(groups.values())
    print([(name, len(items)) for name, items in result])
    return result
