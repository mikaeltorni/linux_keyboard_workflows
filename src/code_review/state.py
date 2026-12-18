"""Private, atomic persistence for the suspended code-review cursor."""

from __future__ import annotations

from dataclasses import asdict
import json
import os
from pathlib import Path

from .models import ReviewPosition


def default_review_state_path() -> Path:
    """Return the XDG state path used by the review overlay."""
    root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return root / "phrase-automation" / "code-review.json"


class ReviewStateStore:
    """Load and atomically save the last review selection with mode ``0600``."""

    def __init__(self, path: str | os.PathLike[str] | None = None):
        """Select the private review state file.

        Parameters: self - review state store; path - optional state file.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} path={path}")
        self.path = Path(path) if path is not None else default_review_state_path()
        print(None)

    def load(self) -> ReviewPosition | None:
        """Read the saved review position.

        Parameters: self - review state store.
        Returns: the selection or None if unavailable.
        """
        print(f"self={object.__repr__(self)}")
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            visited_pages = tuple(
                (
                    str(item[0]),
                    tuple(max(int(page), 0) for page in item[1]),
                )
                for item in raw.get("visited_pages", [])
                if isinstance(item, (list, tuple))
                and len(item) == 2
                and isinstance(item[1], (list, tuple))
            )
            result = ReviewPosition(
                session_token=str(raw.get("session_token") or ""),
                worktree_path=str(raw.get("worktree_path") or ""),
                file_path=str(raw.get("file_path") or ""),
                line_index=max(int(raw.get("line_index") or 0), 0),
                reviewed_files=tuple(str(item) for item in raw.get("reviewed_files", [])),
                visited_pages=visited_pages,
            )
            print(result)
            return result
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            print(None)
            return None

    def save(self, position: ReviewPosition) -> None:
        """Atomically persist the suspended review.

        Parameters: self - review state store; position - captured selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} position={position}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        temporary.write_text(
            json.dumps(asdict(position), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)
        os.chmod(self.path, 0o600)
        print(None)

    def clear(self) -> None:
        """Remove saved review state.

        Parameters: self - review state store.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        print(None)
