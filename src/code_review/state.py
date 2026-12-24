"""Private, atomic persistence for the suspended code-review cursor."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

from ..service_console import show_message
from .models import ReviewPosition

_STATE_LOCK = RLock()


def default_review_state_path() -> Path:
    """Return the XDG state path used by the review overlay."""
    root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return root / "phrase-automation" / "code-review.json"


class ReviewStateStore:
    """Load and atomically save worktree review positions with mode ``0600``."""

    def __init__(self, path: str | os.PathLike[str] | None = None):
        """Select the private review state file.

        Parameters: self - review state store; path - optional state file.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} path={path}")
        self._pending: deque[ReviewPosition] = deque()
        self.path = Path(path) if path is not None else default_review_state_path()
        print(None)

    def load(self) -> ReviewPosition | None:
        """Read the saved review position.

        Parameters: self - review state store.
        Returns: the selection or None if unavailable.
        """
        print(f"self={object.__repr__(self)}")
        result = next(iter(self.positions()), None)
        print(result)
        return result

    def stage(self, position: ReviewPosition) -> None:
        """Queue a captured selection without blocking the keyboard thread.

        Parameters: self - review store; position - outgoing checkout selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} position={position}")
        self._pending.append(position)
        print(None)

    def flush(self) -> None:
        """Write staged selections in navigation order on a worker.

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
        """Read newest first, retaining valid siblings and legacy single records.

        Parameters: self - review state store.
        Returns: saved worktree positions in recency order.
        """
        print(f"self={object.__repr__(self)}")
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = []
        records = raw if isinstance(raw, list) else [raw]
        result = tuple(pos for item in records if (pos := _decode_position(item)) is not None)
        print(f"private positions={len(result)}")
        return result

    def save(self, position: ReviewPosition) -> None:
        """Replace one suspended selection while preserving its siblings.

        Parameters: self - review state store; position - captured selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} position={position}")
        with _STATE_LOCK:
            others = [item for item in self.positions() if not _same_review(item, position)]
            self._write([position, *others])
        print(None)

    def discard(self, position: ReviewPosition) -> None:
        """Remove only the accepted review.

        Parameters: self - review state store; position - accepted worktree selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} position={position}")
        with _STATE_LOCK:
            saved = self.positions()
            others = [item for item in saved if not _same_review(item, position)]
            if len(others) != len(saved):
                self._write(others)
        print(None)

    def _write(self, positions: list[ReviewPosition]) -> None:
        """Atomically publish private review state or remove an empty file.

        Parameters: self - review state store; positions - newest selections first.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} positions={len(positions)}")
        if positions:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                try:
                    json.dump([asdict(item) for item in positions], stream)
                    stream.flush()
                    os.replace(temporary, self.path)
                finally:
                    temporary.unlink(missing_ok=True)
        else:
            self.path.unlink(missing_ok=True)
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


def _same_review(saved: ReviewPosition, current: ReviewPosition) -> bool:
    """Match one checkout and review kind, including separate outgoing branches.

    Parameters: saved - persisted entry; current - incoming selection.
    Returns: whether the incoming selection supersedes the saved one.
    """
    print(f"saved={saved.worktree_path} current={current.worktree_path}")
    result = (
        saved.worktree_path == current.worktree_path
        and (saved.mode == current.mode or (not saved.mode and current.mode != "push"))
        and (current.mode != "push" or saved.branch == current.branch)
    )
    print(result)
    return result


def _decode_position(raw: object) -> ReviewPosition | None:
    """Decode one JSON record independently of neighboring worktrees.

    Parameters: raw - untrusted state record.
    Returns: a normalized selection or None for malformed data.
    """
    print(f"raw={type(raw).__name__}")
    result = None
    if (isinstance(raw, dict) and isinstance(raw.get("worktree_path"), str)
            and raw["worktree_path"] and "\0" not in raw["worktree_path"]):
        try:
            result = ReviewPosition(
                session_token=str(raw.get("session_token") or ""),
                worktree_path=str(raw["worktree_path"]),
                file_path=str(raw.get("file_path") or ""),
                line_index=max(int(raw.get("line_index") or 0), 0),
                reviewed_files=tuple(str(item) for item in raw.get("reviewed_files", [])),
                visited_pages=tuple(
                    (str(item[0]), tuple(max(int(page), 0) for page in item[1]))
                    for item in raw.get("visited_pages", [])
                    if isinstance(item, list) and len(item) == 2 and isinstance(item[1], list)
                ),
                mode=str(raw.get("mode") or ""),
                branch=str(raw.get("branch") or ""),
                snapshot=str(raw.get("snapshot") or ""),
                review_base=str(raw.get("review_base") or ""),
                remaining_additions=int(raw.get("remaining_additions") or 0),
                remaining_deletions=int(raw.get("remaining_deletions") or 0),
                page_size=int(raw.get("page_size") or 0),
                session_path=str(raw.get("session_path") or ""),
            )
        except (TypeError, ValueError, OverflowError):
            pass
    print(result)
    return result
