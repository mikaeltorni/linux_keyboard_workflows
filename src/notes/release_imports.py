"""Prove release import boundaries from Git refs and merge parents."""

from functools import partial

from .project_unpushed import _run_git, session_branch_start


def release_refs(git):
    """Resolve release refs including annotated tags.
    Parameters: git - repository command reader.
    Returns: exact upstream release object IDs.
    """
    print(f"git={git}")
    # Release refs can point at annotated tags or directly at commits.
    refs = git(["for-each-ref", "--format=%(objectname) %(*objectname)",
                "refs/remotes/upstream/releases/"])
    releases = {line.split()[-1] for line in refs.splitlines() if line.strip()}
    print(releases)
    return releases


def release_bases(git, releases, deliveries):
    """Identify release-only deliveries and effective bases of mixed deliveries.
    Parameters: git - repository reader; releases - fetched commits; deliveries - parent and tip pairs.
    Returns: tips mapped to their import boundary.
    """
    print(f"git={git} releases={releases} deliveries={deliveries}")
    result = {}
    if releases and deliveries:
        parents = {tip: base for base, tip in deliveries}
        rows = git(["show", "--no-patch", "--format=%H %T %P", *parents])
        for row in rows.splitlines():
            fields = row.split()
            if len(fields) != 4:
                continue
            tip, tree, base, side = fields
            if parents.get(tip) != base:
                continue
            if side in releases:
                result[tip] = tip
                continue
            # A task may merge the release before its own --no-ff delivery.
            # Require the exact same fork base so earlier local work stays visible.
            inner = git(["log", "-1", "--first-parent", "--merges", "--format=%H %T %P",
                         f"{base}..{side}"]).split()
            if len(inner) == 4 and inner[2] == base and inner[3] in releases:
                result[tip] = tip if inner[0] == side and inner[1] == tree else inner[0]
    print(result)
    return result


def session_range(path, branch, base, head, runner, *, task_start=""):
    """Skip a verified release prefix without hiding earlier local commits.
    Parameters: path - checkout; branch - task branch; base - original diff base;
        head - pinned range tip; runner - Git runner; task_start - verified linked task fork.
    Returns: local baseline, excluded import start and remaining commit count when filtered.
    """
    print(f"path={path} branch={branch} base={base} head={head} runner={runner} task_start={task_start}")
    git = partial(_run_git, runner, str(path))
    releases = release_refs(git)
    result = base
    imported_from = ""
    commits = None
    if releases and base != head:
        # A sibling branch importing the same release can have the release
        # itself as its merge base with main. Verify its fork independently.
        start = base
        if base in releases and branch:
            start = session_branch_start(lambda *args: git(list(args)), branch) or base
        elif task_start and git(["merge-base", base, task_start]) == base:
            start = task_start
        history = git(["rev-list", "--first-parent", "--reverse", "--parents",
                       f"{start}..{head}"])
        for row in history.splitlines():
            fields = row.split()
            if len(fields) != 3 or fields[1] != start:
                break
            tip, parent, side = fields
            if base in releases and start != base and result == base and side != base:
                break
            boundary = release_bases(git, releases, ((parent, tip),)).get(tip)
            if not boundary:
                break
            imported_from = imported_from or parent
            result = boundary
            if boundary != tip:
                break
            start = tip
        if imported_from:
            count = git(["rev-list", "--count", f"{result}..{head}"])
            if count.isdecimal():
                commits = int(count)
    result = result, imported_from, commits
    print(result)
    return result
