"""Navigation within the committed ranges of a single ACC terminal."""

from dataclasses import dataclass

from .editor_changes import Snapshot
from .local_range import LocalRange
from .models import ReviewPosition
from .progress import Totals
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


@dataclass
class SessionReview:
    """Pending patches in the order published for this terminal."""

    patches: list[SessionPatch]
    index: int = 0

    def select(self, offset: int, *, submitted: bool = False) -> tuple[UnpushedPushCandidate | LocalRange, Totals]:
        """Move relative to the selected patch, dropping it only after submission.
        Parameters: self - open review; offset - signed movement; submitted - remove approved patch.
        Returns: selected range and combined workload of the other pending ranges.
        """
        print(f"self={object.__repr__(self)} offset={offset} submitted={submitted}")
        if submitted:
            self.patches.pop(self.index)
        self.index = (self.index + offset) % len(self.patches)
        others = [patch.remaining for i, patch in enumerate(self.patches) if i != self.index]
        result = self.patches[self.index].candidate, Totals(
            sum(item.commits for item in others),
            sum(item.additions for item in others),
            sum(item.deletions for item in others),
            all(item.available for item in others),
        )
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
        patch = self.patches[self.index]
        patch.candidate = candidate
        patch.paths = tuple(file.path for file in workspace.files)
        patch.position = position
        patch.ready = ready
        patch.notified = notified
        reviewed = position.reviewed_files if position else ()
        pending = [file for file in workspace.files if file.path not in reviewed]
        patch.remaining = Totals(
            candidate.count if pending else 0,
            sum(file.additions for file in pending),
            sum(file.deletions for file in pending),
        )
        print(None)
