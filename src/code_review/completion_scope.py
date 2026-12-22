"""Track the difference between published history and pending task files."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .models import ReviewWorkspace
from .progress import FileDelta
from ..notes.project_unpushed import UnpushedPushCandidate

DISMISSED_MERGE = "Merged locally · dismissed from queue"


def settled(workspace: ReviewWorkspace) -> bool:
    """Recognize a verified approval, publication, import or dismissed merge with no edits.

    Parameters: workspace - Git's current task diff and delivery evidence.
    Returns: whether the checkout needs no new approval.
    """
    print(f"workspace={workspace.root}")
    result = not workspace.files and bool(
        workspace.reviewed_head or workspace.published_ref or workspace.external_delta or workspace.dismissed_merge
    )
    print(result)
    return result


def completion_label(workspace: ReviewWorkspace) -> str:
    """Describe the final checkout without attributing approval to a dismissal.

    Parameters: workspace - settled completion checkout.
    Returns: short result for the close action.
    """
    print(f"workspace={workspace.root}")
    if workspace.dismissed_merge:
        result = DISMISSED_MERGE
    elif workspace.published_ref:
        result = "Already published"
    elif workspace.reviewed_head:
        result = "Already reviewed"
    else:
        result = "External release accepted"
    print(result)
    return result


SummaryAction = Literal["auto", "browse", "continue"]


def advance_summary(workspace: ReviewWorkspace, action: SummaryAction) -> bool:
    """Skip published history on automatic traversal and retain external release summaries.

    Parameters: workspace - freshly loaded checkout; action - automatic traversal, selection or confirmation.
    Returns: whether to advance past a settled summary without displaying it.
    """
    print(f"workspace={workspace.root} action={action}")
    result = action == "continue" or (
        action == "auto" and bool(workspace.published_ref) and not workspace.external_delta
    )
    print(result)
    return result


@dataclass
class CompletionScope:
    """File lists and verified states for one open completion review."""

    files: dict[Path, tuple[str, ...] | None] = field(default_factory=dict)
    deliveries: dict[Path, UnpushedPushCandidate] = field(default_factory=dict)
    changes: dict[Path, tuple[FileDelta, ...]] = field(default_factory=dict)
    reviewed: set[Path] = field(default_factory=set)
    published: set[Path] = field(default_factory=set)
    dismissed: set[Path] = field(default_factory=set)

    def index(self, path: Path, workspace: ReviewWorkspace | None) -> None:
        """Replace one checkout's status on each scan, including failed reads.

        Parameters: self - open scope; path - requested checkout; workspace - loaded diff or None on failure.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} path={path} workspace={workspace.root if workspace else None}")
        self.deliveries.pop(path, None)
        self.changes.pop(path, None)
        if workspace:
            if workspace.close_delivery:
                self.deliveries[path] = workspace.close_delivery
            self.changes[path] = tuple(
                FileDelta((path, f.path), f.additions, f.deletions) for f in workspace.files
            )
        self.reviewed.discard(path)
        self.published.discard(path)
        self.dismissed.discard(path)
        if workspace is None:
            self.files[path] = None
        elif not settled(workspace):
            self.files[path] = tuple(file.path for file in workspace.files)
        elif workspace.dismissed_merge:
            self.dismissed.add(path)
            self.files[path] = ()
        elif workspace.published_ref:
            self.published.add(path)
            self.files[path] = tuple(file.path for file in workspace.published_files)
        else:
            self.reviewed.add(path)
            self.files[path] = workspace.reviewed_paths
            self.changes[path] = tuple(FileDelta((path, name), 0, 0) for name in workspace.reviewed_paths)
        print(None)

    def offer_history(self, path: Path, paths: tuple[str, ...], accepted: set[str]) -> bool:
        """Pause for published history in mixed reviews while another checkout awaits traversal.

        Parameters: self - open scope; path - selected root; paths - exact session roots;
            accepted - roots already traversed in this review.
        Returns: whether to show the publication before advancing.
        """
        print(f"self={object.__repr__(self)} path={path} paths={paths} accepted={accepted}")
        result = (
            path in self.published
            and any(other != str(path) and other not in accepted for other in paths)
            and not self.published.union(self.reviewed, self.dismissed).issuperset(map(Path, paths))
        )
        print(result)
        return result

    def file_number(self, paths, workspace, index):
        """Count each file once per checkout in ACC order, including restored approvals.
        Parameters: self - open scope; paths - session roots; workspace - active checkout;
            index - selected zero-based file in that checkout.
        Returns: one-based file number and total across the reviewed session.
        """
        print(f"self={object.__repr__(self)} paths={paths} workspace={workspace.root} index={index}")
        number = index + 1
        total = 0
        for path in map(Path, paths):
            if path == workspace.root:
                number += total
                total += len(workspace.files)
            elif path not in self.published:
                total += len(self.files.get(path) or ())
        print(number, total)
        return number, total


def file_number(self, index):
    """Use one sequence across the F4 sidebar, retaining local indices in other views.
    Parameters: self - active reviewer; index - zero-based file index in the current checkout.
    Returns: display number and displayed file count.
    """
    print(f"self={object.__repr__(self)} index={index}")
    result = index + 1, len(self.workspace.files)
    if self._scope and self._multiple_cli_worktrees() and not (self._push_review or self.workspace.viewing_published):
        result = self._scope.file_number(self.sessions[self.session_index].review_worktrees, self.workspace, index)
    print(result)
    return result
