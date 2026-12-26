"""Reverse one committed file from a pinned review on a Git worker."""

from .editor_changes import Snapshot
from .models import DiffFile, ReviewWorkspace
from .repository import GitReviewError, GitReviewRepository


def decline_file(workspace: ReviewWorkspace, before: Snapshot, file: DiffFile) -> None:
    """Apply the inverse file patch and commit only its paths, undoing a failed commit.
    Parameters: workspace - displayed range; before - loaded checkout; file - confirmed file.
    Returns: None.
    """
    print(f"workspace={workspace.root} {before=} file={file.path}")
    if not workspace.review_base or workspace.viewing_published or not before.branch or before.branch != workspace.branch:
        raise GitReviewError("Open the committed change on its checked-out branch.")
    if before.root != workspace.root:
        raise GitReviewError("The checkout changed. Reopen review.")
    GitReviewRepository(timeout=60).decline(
        workspace, before.head, (file.old_path, file.path) if file.status == "renamed" else (file.path,),
    )
    print(None)
