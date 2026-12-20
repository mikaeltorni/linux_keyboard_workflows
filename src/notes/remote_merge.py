"""Recognize a default branch that integrated its exact tracked remote tip."""

from .project_unpushed import _run_git


def integration_tip(branch, *, runner):
    """Find a two-parent integration on the local first-parent chain.
    Parameters: branch - pinned default branch; runner - Git subprocess runner.
    Returns: the earliest matching merge hash or an empty string.
    """
    print(f"branch={branch} runner={runner}")
    rows = _run_git(runner, branch.path, [
        "log", "--first-parent", "--merges", "--reverse", "--format=%H %P",
        f"{branch.published}..{branch.head}",
    ])
    result = ""
    for row in rows.splitlines():
        fields = row.split()
        if len(fields) == 3 and fields[2] == branch.published:
            result = fields[0]
            break
    print(result)
    return result
