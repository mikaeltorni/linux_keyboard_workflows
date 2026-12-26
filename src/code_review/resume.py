"""Choose review positions within the requested checkout scope."""

from collections import deque
from dataclasses import asdict, replace
import os
from pathlib import Path
from threading import RLock
from typing import Any

from .. import native
from ..service_console import show_message

from .models import PUSH_SNAPSHOT, ReviewPosition, ReviewSession, ReviewWorkspace

_STATE_LOCK = RLock()


def _convert(value: Any, change: Any) -> Any:
    """Change every text inside a record.

    Parameters: value - record, list or simple value; change - text function.
    Returns: the changed copy, with lists as tuples.
    """
    # Called for every saved value, so it does not print.
    if isinstance(value, dict):
        return {name: _convert(item, change) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return tuple(_convert(item, change) for item in value)
    return change(value) if isinstance(value, str) else value


class ReviewStateStore:
    """Keep review positions in a private file that is replaced in one step."""

    def __init__(self, path: str | os.PathLike[str] | None = None):
        """Select the private review state file.

        Parameters: self - review state store; path - optional state file.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} path={path}")
        self._pending: deque[ReviewPosition] = deque()
        state = os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")
        self.path = Path(path) if path is not None else Path(state) / "phrase-automation" / "code-review.json"
        print(None)

    def _call(self, operation: str, **values: Any) -> Any:
        """Run one native operation on the state file.

        Parameters: self - review state store; operation - native name; values - its arguments.
        Returns: the decoded reply; raises OSError when the file cannot be changed.
        """
        print(f"self={object.__repr__(self)} operation={operation} values=private")
        values = _convert({"path": str(self.path), **values}, lambda text: os.fsencode(text).decode("latin-1"))
        try:
            result = native.call(operation, **values)
        except ValueError as error:
            raise OSError(str(error)) from error
        result = _convert(result, lambda text: os.fsdecode(text.encode("latin-1")))
        print("result=private")
        return result

    def load(self) -> ReviewPosition | None:
        """Read the newest position.

        Parameters: self - review state store.
        Returns: the selection or None if unavailable.
        """
        print(f"self={object.__repr__(self)}")
        result = next(iter(self.positions()), None)
        print(result)
        return result

    def stage(self, position: ReviewPosition) -> None:
        """Queue a selection without blocking the keyboard thread.

        Parameters: self - review store; position - outgoing checkout selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} position={position}")
        self._pending.append(position)
        print(None)

    def flush(self) -> None:
        """Write queued selections in order on a worker.

        Parameters: self - review store.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        with _STATE_LOCK:
            while self._pending:
                try:
                    self.save(self._pending[0])
                except OSError as error:
                    show_message(f"Cannot save review progress: {error}")
                    break
                self._pending.popleft()
        print(None)

    def positions(self) -> tuple[ReviewPosition, ...]:
        """Read every valid position.

        Parameters: self - review state store.
        Returns: saved positions, newest first.
        """
        print(f"self={object.__repr__(self)}")
        result = tuple(ReviewPosition(**item) for item in self._call("review_positions"))
        print(f"private positions={len(result)}")
        return result

    def save(self, position: ReviewPosition) -> None:
        """Put one position first and keep the others.

        Parameters: self - review state store; position - captured selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} position={position}")
        with _STATE_LOCK:
            self._call("review_position_save", position=asdict(position))
        print(None)

    def discard(self, position: ReviewPosition) -> None:
        """Remove only the accepted review.

        Parameters: self - review state store; position - accepted worktree selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} position={position}")
        with _STATE_LOCK:
            self._call("review_position_discard", position=asdict(position))
        print(None)

    def clear(self) -> None:
        """Remove all saved review state.

        Parameters: self - review state store.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        with _STATE_LOCK:
            self._pending.clear()
            self.path.unlink(missing_ok=True)
        print(None)



def saved_positions(store: ReviewStateStore, mode: str) -> tuple[ReviewPosition, ...]:
    """Read only positions applicable to this kind of diff.

    Parameters: store - review storage including legacy single-position providers; mode - diff kind.
    Returns: applicable selections in most recent order.
    """
    print(f"store={object.__repr__(store)} mode={mode}")
    if isinstance(store, ReviewStateStore):
        store.flush()
        saved = store.positions()
    else:
        saved = (store.load(),) if store is not None else ()
    result = native.review_module().saved_positions(saved, mode)
    print(f"private positions={len(result)}")
    return result


def initial_target(
    sessions: tuple[ReviewSession, ...], positions: tuple[ReviewPosition, ...], scoped: bool,
) -> tuple[int, Path]:
    """Resume the most recent eligible checkout without expanding task scope.

    Parameters: sessions - live review sessions; positions - newest selections first;
        scoped - whether only the supplied session paths may be opened.
    Returns: session index and requested checkout.
    """
    print(f"sessions={len(sessions)} positions={len(positions)} scoped={scoped}")
    result = native.review_module().initial_target(sessions, positions, scoped, Path)
    print(result)
    return result


def matching_position(
    positions: tuple[ReviewPosition, ...], workspace: ReviewWorkspace,
) -> ReviewPosition | None:
    """Find a cursor for the loaded root and unchanged revision.

    Parameters: positions - selections for this kind of diff; workspace - loaded checkout.
    Returns: matching saved progress, moved to the current baseline, or None.
    """
    print(f"positions={len(positions)} workspace={workspace.root} branch={workspace.branch} snapshot={workspace.snapshot}")
    result = native.review_module().matching_position(positions, workspace, position_after_approvals)
    print("result=<review position>" if result is not None else None)
    return result


def position_after_approvals(position: ReviewPosition, workspace: ReviewWorkspace) -> ReviewPosition | None:
    """Keep checks when only approved commits left the range the reviewer already read.

    Parameters: position - saved checklist for this branch; workspace - checkout with its approved baselines.
    Returns: checklist for the current range, or None when its content or baseline differs.
    """
    print("position=<private> workspace=<private>")
    result = native.review_module().after_approvals(position, workspace, PUSH_SNAPSHOT, replace)
    print("result=<review position>" if result is not None else None)
    return result
