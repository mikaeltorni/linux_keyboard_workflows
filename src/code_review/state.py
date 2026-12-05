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
        self.path = Path(path) if path is not None else default_review_state_path()

    def load(self) -> ReviewPosition | None:
        """Return the stored selection, or ``None`` for missing/invalid state."""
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
            return ReviewPosition(
                session_token=str(raw.get("session_token") or ""),
                worktree_path=str(raw.get("worktree_path") or ""),
                file_path=str(raw.get("file_path") or ""),
                line_index=max(int(raw.get("line_index") or 0), 0),
                reviewed_files=tuple(str(item) for item in raw.get("reviewed_files", [])),
                visited_pages=visited_pages,
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None

    def save(self, position: ReviewPosition) -> None:
        """Atomically persist ``position`` without exposing it to other users."""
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

    def clear(self) -> None:
        """Remove stale review state after a successful acceptance."""
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
