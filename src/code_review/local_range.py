"""Read-only task commits for a session with mixed push eligibility."""

from dataclasses import dataclass
from pathlib import Path

from ..notes.project_unpushed import _run_git, primary_review_checkout, session_branch_start


@dataclass(frozen=True)
class LocalRange:
    """A pinned worktree range without any publication capability."""

    repo_path: str
    project_name: str
    branch_name: str
    review_base: str
    review_head: str
    count: int


def local_range(path: str, runner) -> LocalRange | None:
    """Include only linked checkouts with a provable task branch baseline.
    Parameters: path - ACC checkout; runner - Git subprocess runner.
    Returns: task-only range, or None without a verified start and tip.
    """
    print(f"path={path} runner={runner}")
    result = None
    if (Path(path) / ".git").is_file():
        git = lambda *args: _run_git(runner, path, list(args))
        primary = primary_review_checkout(path, runner=runner)
        branch = git("branch", "--show-current")
        head = git("rev-parse", "--verify", "HEAD^{commit}")
        base = session_branch_start(git, branch) if branch else ""
        if primary and primary != path and base and head and base != head:
            count = git("rev-list", "--count", f"{base}..{head}")
            if count.isdecimal() and int(count) and git("merge-base", base, head) == base:
                result = LocalRange(path, Path(primary).name, branch, base, head, int(count))
    print(result)
    return result
