"""Track the difference between published history and pending task files."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from ..native import review_module
from .editor_changes import Snapshot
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
    result = review_module().settled(workspace)
    print(result)
    return result


def completion_label(workspace: ReviewWorkspace) -> str:
    """Describe the final checkout without attributing approval to a dismissal.

    Parameters: workspace - settled completion checkout.
    Returns: short result for the close action.
    """
    print(f"workspace={workspace.root}")
    result = review_module().completion_label(workspace)
    print(result)
    return result


SummaryAction = Literal["auto", "browse", "continue"]


def advance_summary(workspace: ReviewWorkspace, action: SummaryAction) -> bool:
    """Skip published history on automatic traversal and retain external release summaries.

    Parameters: workspace - freshly loaded checkout; action - automatic traversal, selection or confirmation.
    Returns: whether to advance past a settled summary without displaying it.
    """
    print(f"workspace={workspace.root} action={action}")
    result = review_module().advance_summary(workspace, action)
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
    repositories: dict[str, str] = field(default_factory=dict)

    preloaded: dict[Path, tuple[ReviewWorkspace, Snapshot | None]] = field(default_factory=dict, repr=False)

    def index(self, path: Path, workspace: ReviewWorkspace | None, changes: tuple[FileDelta, ...]) -> None:
        """Replace one checkout's status on each scan, including failed reads.

        Parameters: self - open scope; path - requested checkout; workspace - loaded diff or None on failure;
            changes - measured file details.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} path={path} workspace={workspace.root if workspace else None} changes={changes}")
        self.preloaded.pop(path, None)
        if workspace and workspace.worktrees:
            self.repositories[str(path)] = workspace.worktrees[0].path.name
        else:
            self.repositories.pop(str(path), None)
        review_module().index_checkout(self, path, workspace, changes)
        print(None)

    def offer_history(self, path: Path, paths: tuple[str, ...], accepted: set[str]) -> bool:
        """Pause for published history in mixed reviews while another checkout awaits traversal.

        Parameters: self - open scope; path - selected root; paths - exact session roots;
            accepted - roots already traversed in this review.
        Returns: whether to show the publication before advancing.
        """
        print(f"self={object.__repr__(self)} path={path} paths={paths} accepted={accepted}")
        result = review_module().offer_history(self, path, paths, accepted)
        print(result)
        return result

    def file_numbers(self, paths):
        """Count each task file once in ACC order, excluding published history.
        Parameters: self - open scope; paths - session checkout roots in display order.
        Returns: first number per checkout and total file count.
        """
        print(f"self={object.__repr__(self)} paths={paths}")
        result = review_module().file_numbers(self, paths)
        print(result)
        return result


def file_number(self, index):
    """Use one sequence across the F4 sidebar, retaining local indices in other views.
    Parameters: self - active reviewer; index - zero-based file index in the current checkout.
    Returns: display number and displayed file count.
    """
    print(f"self={object.__repr__(self)} index={index}")
    result = review_module().file_number(self, index)
    print(result)
    return result
