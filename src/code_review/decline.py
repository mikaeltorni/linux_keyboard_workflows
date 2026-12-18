"""Reverse one committed file from a pinned review on a Git worker."""

from .editor_changes import Snapshot, git
from .models import DiffFile, ReviewWorkspace
from .repository import GitReviewError, GitReviewRepository


def require_target(workspace: ReviewWorkspace, before: Snapshot, file: DiffFile) -> tuple[str, ...]:
    """Verify the checkout and exact Git paths before applying a reverse patch.
    Parameters: workspace - reviewed range; before - loaded checkout; file - selected change.
    Returns: literal affected paths including both sides of a rename.
    """
    print(f"workspace={workspace.root} {before=} file={file.path}")
    root = workspace.root
    base = workspace.review_base
    branch = git(root, "branch", "--show-current").decode().strip()
    head = git(root, "rev-parse", "HEAD").decode().strip()
    if not base or workspace.viewing_published or not branch or branch != workspace.branch:
        raise GitReviewError("Open the committed change on its checked-out branch.")
    if before.root != root or before.branch != branch or head != before.head:
        raise GitReviewError("The checkout changed. Reopen review.")
    if workspace.snapshot != f"{base}:{head}" and workspace.snapshot != GitReviewRepository().snapshot(root):
        raise GitReviewError("The reviewed revision changed. Reopen review.")
    paths = (file.old_path, file.path) if file.status == "renamed" else (file.path,)
    changed = git(root, "diff", "--no-renames", "--name-only", "-z", base, head, "--", *paths)
    if set(changed.split(b"\0")[:-1]) != {path.encode() for path in paths}:
        raise GitReviewError("The selection is not a single committed file change.")
    if git(root, "status", "--porcelain", "--ignored", "--", *paths):
        raise GitReviewError("The selected file has local changes.")
    print(paths)
    return paths


def decline_file(workspace: ReviewWorkspace, before: Snapshot, file: DiffFile) -> None:
    """Apply the inverse file patch and commit only its paths, undoing a failed commit.
    Parameters: workspace - displayed range; before - loaded checkout; file - confirmed file.
    Returns: None.
    """
    print(f"workspace={workspace.root} {before=} file={file.path}")
    paths = require_target(workspace, before, file)
    root = workspace.root
    patch = git(root, "diff", "--binary", "--no-ext-diff", "--no-textconv", "--no-renames",
                before.head, workspace.review_base, "--", *paths)
    git(root, "apply", "--index", "--whitespace=nowarn", data=patch)
    try:
        git(root, "commit", "--only", "-m", f"revert: decline {file.path} from review", "--", *paths)
    except Exception:
        git(root, "apply", "--index", "--reverse", "--whitespace=nowarn", data=patch)
        raise
    print(None)
