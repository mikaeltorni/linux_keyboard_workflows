"""Select the diff still needing a walkthrough separately from the publication range."""

from dataclasses import replace

from .project_unpushed import _run_git


def unchanged_delivery(
    path: str, task_base: str, task_tip: str, parent: str, tip: str, *, runner,
) -> bool:
    """Compare the reviewed patch to what actually landed on the default branch.

    Parameters: path - primary checkout; task_base - review base; task_tip - reviewed tip;
        parent - integration parent; tip - integration tip; runner - Git subprocess runner.
    Returns: whether both ranges produce the same nonempty binary-aware patch.
    """
    print(f"path={path} task_base={task_base} task_tip={task_tip} parent={parent} tip={tip} runner={runner}")
    command = ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", "--binary", "--full-index"]
    task_patch = _run_git(runner, path, [*command, task_base, task_tip])
    result = bool(task_patch) and task_patch == _run_git(runner, path, [*command, parent, tip])
    print(result)
    return result


def _local_history(candidate, runner):
    """Recover the local sequence only for a verified unchanged remote integration.
    Parameters: candidate - exact queued publication; runner - Git worker.
    Returns: ordered local commits with their parents, empty on any ambiguity.
    """
    print(f"candidate={candidate.review_head} runner={runner}")
    path = candidate.delivery_repo
    git = lambda *args: _run_git(runner, path, list(args))
    base, head = candidate.review_base, candidate.review_head
    parents = git("show", "-s", "--format=%P", head).split()
    result = []
    if len(parents) == 2 and parents[1] == base:
        local = parents[0]
        fork = git("merge-base", local, base)
        if fork and unchanged_delivery(path, fork, local, base, head, runner=runner):
            rows = git("log", "--first-parent", "--reverse", "--format=%H %P", f"{fork}..{local}")
            previous = fork
            for row in rows.splitlines():
                fields = row.split()
                if len(fields) < 2 or fields[1] != previous:
                    break
                result.append(tuple(fields))
                previous = fields[0]
            if previous != local:
                result = []
    print(result)
    return result


def _submitted_tasks(path, history, snapshot, runner):
    """Match saved worktree requests only to identical local integration patches.
    Parameters: path - primary checkout; history - local commit and parent rows;
        snapshot - clicked job; runner - Git worker.
    Returns: matching integration IDs for display only.
    """
    print(f"path={path} history={history} snapshot={snapshot.id} runner={runner}")
    result = set()
    prefix = snapshot.review_destination + "worktree/"
    refs = _run_git(runner, path, ["for-each-ref", "--format=%(refname) %(objectname)", prefix])
    for row in refs.splitlines():
        ref, _, oid = row.partition(" ")
        parts = ref.removeprefix(prefix).split("/")
        if len(parts) != 2 or parts[1] != oid or oid not in snapshot.review_requests:
            continue
        for tip, parent, *side in history:
            if side == [oid] and unchanged_delivery(path, parts[0], oid, parent, tip, runner=runner):
                result.add(tip)
    print(result)
    return result


def with_walkthrough(candidate, skipped, approved, snapshot, runner):
    """Omit exact skips from navigation while retaining the complete publication candidate.
    Parameters: candidate - queued delivery; skipped - confirmed skip IDs; approved - verified approvals;
        snapshot - clicked job; runner - Git worker.
    Returns: original target with an optional narrower display range and commit count.
    """
    print(f"candidate={candidate.review_head} skipped={skipped} approved={approved} "
          f"snapshot={getattr(snapshot, 'id', None)} runner={runner}")
    result = candidate
    base, head = candidate.review_base, candidate.review_head
    if snapshot and not candidate.delivery_already_reviewed:
        if head in skipped and _run_git(runner, candidate.delivery_repo, ["rev-parse", f"{head}^1"]) == base:
            result = replace(candidate, walkthrough=(base, base, 0))
        elif base == snapshot.review_published and (skipped or approved or snapshot.review_requests):
            history = _local_history(candidate, runner)
            covered = skipped | approved
            if history and snapshot.review_requests:
                covered |= _submitted_tasks(candidate.delivery_repo, history, snapshot, runner)
            pending = [(parent, tip) for tip, parent, *_ in history if tip not in covered]
            if history and not pending:
                result = replace(candidate, walkthrough=(base, base, 0))
            elif len(pending) < len(history):
                # Never jump across unreviewed work. Keep the whole intervening range.
                start, end = pending[0][0], pending[-1][1]
                count = _run_git(runner, candidate.delivery_repo, ["rev-list", "--count", f"{start}..{end}"])
                if count.isdecimal() and int(count):
                    result = replace(candidate, walkthrough=(start, end, int(count)))
    print(result.walkthrough)
    return result
