"""Immutable data exchanged by the worktree code-review components."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple, TYPE_CHECKING

if TYPE_CHECKING:
    from ..notes.project_unpushed import UnpushedPushCandidate


# Separates the task digest from the delivery range in a combined snapshot.
PUSH_SNAPSHOT = ":push:"


class DiffLine(NamedTuple):
    """One displayable unified-diff line and its old/new line numbers.

    A named tuple, because a large review builds a hundred thousand of them.
    """

    kind: str
    text: str
    old_line: int | None
    new_line: int | None

    def __repr__(self) -> str:
        """Describe the line without its source text.

        Parameters: self - display line.
        Returns: safe description.
        """
        print(f"kind={self.kind} old_line={self.old_line} new_line={self.new_line}")
        result = f"DiffLine(kind={self.kind!r}, old_line={self.old_line!r}, new_line={self.new_line!r})"
        print(result)
        return result


@dataclass(frozen=True)
class DiffFile:
    """One changed file with display rows; deleted files have a single notice."""

    path: str
    old_path: str
    status: str
    lines: tuple[DiffLine, ...] = field(repr=False)
    additions: int = 0
    deletions: int = 0
    binary: bool = False


@dataclass(frozen=True)
class WorktreeInfo:
    """An exact linked-worktree path and its checked-out branch label."""

    path: Path
    branch: str


@dataclass(frozen=True)
class ReviewWorkspace:
    """A loaded worktree diff plus the repository's linked worktrees."""

    root: Path
    branch: str
    files: tuple[DiffFile, ...] = field(repr=False)
    worktrees: tuple[WorktreeInfo, ...]
    snapshot: str = ""
    published_ref: str = ""
    published_files: tuple[DiffFile, ...] = field(default=(), repr=False)
    viewing_published: bool = False
    review_base: str = ""
    approved_bases: tuple[str, ...] = ()
    reviewed_head: str = ""
    reviewed_paths: tuple[str, ...] = ()
    approved_files: tuple[DiffFile, ...] = field(default=(), repr=False)
    external_delta: tuple[int, int] | None = None
    local_commits: int | None = None
    dismissed_merge: bool = False
    push_files: tuple[DiffFile, ...] = field(default=(), repr=False)
    task_snapshot: str = ""
    close_delivery: UnpushedPushCandidate | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ReviewSession:
    """One live tracked coding session that can be selected for review.

    ``source_project_path`` retains the tracker repository identity for project
    settings when ``project_path`` resolves to a different task worktree.
    """

    token: str
    note_id: str
    project_path: str
    project_name: str
    kind: str
    instance_number: int
    task_description: str
    source_project_path: str = ""
    tmux_name: str = ""
    review_worktrees: tuple[str, ...] | None = None
    worktree_features: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class LocalRange:
    """A pinned worktree range without any publication capability."""

    repo_path: str
    project_name: str
    branch_name: str
    review_base: str
    review_head: str
    count: int
    delivery_already_reviewed: bool = False


@dataclass(frozen=True)
class ReviewPosition:
    """Persisted Cursor handoff selection plus reviewed files and seen pages."""

    session_token: str
    worktree_path: str
    file_path: str
    line_index: int
    reviewed_files: tuple[str, ...] = ()
    visited_pages: tuple[tuple[str, tuple[int, ...]], ...] = ()
    mode: str = ""
    branch: str = ""
    snapshot: str = ""
    review_base: str = ""
    page_size: int = 0
    session_path: str = ""
    remaining_additions: int = 0
    remaining_deletions: int = 0
