"""Match a session checkout to a cleared taskbar failure without approving a push."""

from dataclasses import replace
from pathlib import Path
import subprocess

from ..notes.default_branch_review import is_ancestor, is_default_diverged, read_default_branch
from ..notes.default_review_queue import request_prefix
from ..notes.review_reconciliation import dismissed_divergence
from .models import ReviewWorkspace


def clean_merged_checkout(root: Path, default, runner) -> bool:
    """Verify the checked-out revision and all staged, working and untracked paths.

    Parameters: root - linked checkout; default - dismissed branch snapshot; runner - Git runner.
    Returns: whether the checkout is clean, integrated and has no explicit push request.
    """
    print(f"root={root} default={default} runner={runner}")
    try:
        requests = runner(
            ["git", "for-each-ref", "--count=1", request_prefix(default)],
            cwd=root, capture_output=True, check=True, timeout=10,
        )
        status = runner(
            ["git", "status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all"],
            cwd=root, capture_output=True, check=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        print(False)
        return False
    rows = status.stdout.split(b"\0")
    oid = next((row.removeprefix(b"# branch.oid ") for row in rows if row.startswith(b"# branch.oid ")), b"")
    result = (
        not requests.stdout and bool(oid)
        and all(not row or row.startswith((b"# ", b"? tmp/")) for row in rows)
        and is_ancestor(default.path, oid.decode("ascii"), default.head, runner=runner)
    )
    print(result)
    return result


def apply_close_dismissal(workspace: ReviewWorkspace, *, runner=subprocess.run) -> ReviewWorkspace:
    """Skip a merged task only for the exact divergence cleared in Background jobs.

    Parameters: workspace - current completion diff before checklist filtering; runner - Git runner.
    Returns: the original workspace or a close-only dismissal with no review or push approval.
    """
    print(f"workspace={workspace.root} runner={runner}")
    result = workspace
    if (workspace.worktrees and workspace.root != workspace.worktrees[0].path
            and not (workspace.published_ref or workspace.reviewed_head or workspace.external_delta)):
        primary = str(workspace.worktrees[0].path)
        default = read_default_branch(primary, runner=runner)
        if (default and dismissed_divergence(default, None, runner)
                and is_default_diverged(default, runner=runner)
                and clean_merged_checkout(workspace.root, default, runner)):
            result = replace(workspace, files=(), dismissed_merge=True)
    print(f"root={result.root} dismissed_merge={result.dismissed_merge} files={len(result.files)}")
    return result
