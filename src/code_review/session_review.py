"""Navigation within the committed ranges of a single ACC terminal."""

from dataclasses import dataclass
from pathlib import Path

from .editor_changes import Snapshot
from ..native import review_module
from .models import LocalRange
from .models import ReviewPosition
from .progress import FileDelta, Totals, already_reviewed
from ..notes.project_unpushed import UnpushedPushCandidate


@dataclass
class SessionPatch:
    """One checkout's pinned range and independent in-memory review state."""

    candidate: UnpushedPushCandidate | LocalRange
    remaining: Totals
    paths: tuple[str, ...] | None
    position: ReviewPosition | None = None
    baseline: Snapshot | None = None
    ready: bool = False
    notified: bool = False
    changes: tuple[FileDelta, ...] | None = None


@dataclass
class SessionReview:
    """Pending patches in the order published for this terminal.

    A confirm_only plan holds patches of any terminal that have no files left to review.
    """

    patches: list[SessionPatch]
    index: int = 0
    tmux_name: str = ""
    following: Totals = Totals()
    confirm_only: bool = False

    def sidebar_paths(self) -> tuple[Path, ...]:
        """Distinguish pinned ranges from one checkout without changing Git paths.
        Parameters: self - open terminal review.
        Returns: display keys in patch order with revisions for repeated checkout names.
        """
        print(f"self={object.__repr__(self)}")
        result = review_module().sidebar_paths(self.patches, Path)
        print(result)
        return result

    def select(self, offset: int, *, submitted: bool = False) -> tuple[UnpushedPushCandidate | LocalRange, Totals]:
        """Move relative to the selected patch, dropping it only after submission.
        Parameters: self - open review; offset - signed movement; submitted - remove approved patch.
        Returns: selected range and combined workload of the other pending ranges.
        """
        print(f"self={object.__repr__(self)} offset={offset} submitted={submitted}")
        result = review_module().select_patch(self, offset, submitted, Totals, already_reviewed)
        print(result[0].repo_path, result[1])
        return result

    def remember(self, candidate, workspace, position, ready, notified) -> None:
        """Save progress for a loaded range before switching away.
        Parameters: self - open review; candidate - current range including editor revisions;
            workspace - loaded diff; position - file and page coverage; ready - push gate; notified - approval sent.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate.repo_path} workspace={workspace.root} "
              f"position={position} ready={ready} notified={notified}")
        review_module().remember_patch(self, candidate, workspace, position, ready, notified, Totals)
        print(None)

    def resume(self, positions: tuple[ReviewPosition, ...]) -> None:
        """Restore matching pinned ranges and select the best pending starting checkout.

        Parameters: self - newly scanned plan; positions - newest committed reviews first.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} positions={len(positions)}")
        review_module().resume_patches(self, positions, Totals, LocalRange, already_reviewed)
        print(None)


def remaining_work(patch: SessionPatch, position: ReviewPosition) -> Totals:
    """Count work still pending for a matching committed range.

    Parameters: patch - pinned range and inventory; position - saved checklist.
    Returns: outstanding commits and line totals.
    """
    print(f"patch={patch.candidate.repo_path} position={position}")
    result = review_module().remaining_work(patch, position, Totals)
    print(result)
    return result


def session_worktree_features(review) -> dict[str, str]:
    """Find the feature names published for the terminal under review.

    Parameters: review - active review controller.
    Returns: feature name by checkout path, empty when the terminal published none.
    """
    print(f"review={object.__repr__(review)}")
    result = review_module().session_worktree_features(review)
    print(result)
    return result
