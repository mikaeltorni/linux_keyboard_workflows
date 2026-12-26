"""Navigation within the committed ranges of a single ACC terminal."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .editor_changes import Snapshot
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
        paths = tuple(Path(patch.candidate.repo_path) for patch in self.patches)
        counts = Counter(paths)
        result = tuple(
            path.with_name(f"{path.name} · {patch.candidate.review_head[:8]}") if counts[path] > 1 else path
            for path, patch in zip(paths, self.patches)
        )
        print(result)
        return result

    def select(self, offset: int, *, submitted: bool = False) -> tuple[UnpushedPushCandidate | LocalRange, Totals]:
        """Move relative to the selected patch, dropping it only after submission.
        Parameters: self - open review; offset - signed movement; submitted - remove approved patch.
        Returns: selected range and combined workload of the other pending ranges.
        """
        print(f"self={object.__repr__(self)} offset={offset} submitted={submitted}")
        if submitted:
            self.patches.pop(self.index)
        self.index = (self.index + offset) % len(self.patches)
        others = [
            patch.remaining for i, patch in enumerate(self.patches)
            if i != self.index and not already_reviewed(patch.candidate)
        ]
        others.append(self.following)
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
        if position:
            patch.remaining = remaining_work(patch, position)
        elif not workspace.files:
            patch.remaining = Totals()
        print(None)

    def resume(self, positions: tuple[ReviewPosition, ...]) -> None:
        """Restore matching pinned ranges and select the most recent checkout.

        Parameters: self - newly scanned plan; positions - newest committed reviews first.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} positions={len(positions)}")
        selected = False
        for position in positions:
            for index, patch in enumerate(self.patches):
                candidate = patch.candidate
                if (candidate.repo_path != position.worktree_path
                        or candidate.branch_name != position.branch):
                    continue
                if not selected:
                    self.index = index
                    selected = True
                if (candidate.review_head and candidate.review_base
                        and candidate.review_base == position.review_base
                        and position.snapshot == f"{candidate.review_base}:{candidate.review_head}"):
                    patch.position = position
                    patch.remaining = remaining_work(patch, position)
                break
        print(None)


def remaining_work(patch: SessionPatch, position: ReviewPosition) -> Totals:
    """Count work still pending for a matching committed range.

    Parameters: patch - pinned range and inventory; position - saved checklist.
    Returns: outstanding commits and line totals.
    """
    print(f"patch={patch.candidate.repo_path} position={position}")
    complete = patch.paths is not None and set(patch.paths) <= set(position.reviewed_files)
    result = Totals(
        0 if complete else patch.candidate.count,
        position.remaining_additions, position.remaining_deletions,
    )
    print(result)
    return result


def session_worktree_features(review) -> dict[str, str]:
    """Find the feature names published for the terminal under review.

    Parameters: review - active review controller.
    Returns: feature name by checkout path, empty when the terminal published none.
    """
    print(f"review={object.__repr__(review)}")
    if review._push_review:
        # A push review replaces the session with one entry per patch, so match the live terminal.
        name = review._session_plan.tmux_name if review._session_plan else ""
        sessions = [session for session in review.session_provider() if name and session.tmux_name == name]
    else:
        sessions = review.sessions[review.session_index:review.session_index + 1]
    result = dict(sessions[0].worktree_features) if sessions else {}
    print(result)
    return result
