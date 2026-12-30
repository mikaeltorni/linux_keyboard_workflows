"""Review workload for pinned Git ranges and the visible file checklist."""

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
import subprocess
from typing import TYPE_CHECKING

from .. import native
from ..notes.release_imports import session_range
from ..notes.project_unpushed import UnpushedPushCandidate
from .models import LocalRange
from ..overlay.notes_display import (
    DIFF_ADD_FG_MARKER, DIFF_ADD_FG_END, DIFF_DEL_FG_MARKER, DIFF_DEL_FG_END,
    REVIEW_HUNK_ROW_MARKER, row_display_width,
)


if TYPE_CHECKING:
    from .session_review import SessionReview


@dataclass(frozen=True)
class Totals:
    """Work following the active patch, independent of file navigation."""

    commits: int = 0
    additions: int = 0
    deletions: int = 0
    available: bool = True


ReviewPlan = tuple["SessionReview", ...]


def already_reviewed(candidate) -> bool:
    """Identify a verified delivery or local range already covered by Git approval.
    Parameters: candidate - optional committed patch or local review range.
    Returns: whether Git approval covers the range.
    """
    print(f"candidate={getattr(candidate, 'repo_path', None)}")
    result = isinstance(candidate, (UnpushedPushCandidate, LocalRange)) and candidate.delivery_already_reviewed
    print(result)
    return result


def review_plan(candidates, runner, sessions=()) -> ReviewPlan:
    """Inventory the clicked session groups once and count later sessions separately.
    Parameters: candidates - ordered pinned patches; runner - Git worker; sessions - ACC owner rows.
    Returns: ordered session plans, then one confirmation of every patch without files left to review.
    """
    print(f"candidates={len(candidates)} runner={runner} sessions=<{len(sessions)} entries>")
    from ..notes.queued_sessions import session_groups
    from .session_review import SessionPatch, SessionReview

    pending, empty = [], []
    for name, items in session_groups(candidates, sessions, runner):
        patches = [SessionPatch(item, *patch_inventory(item, runner)) for item in items]
        # Unknown inventories (None) stay in the walk; only proven empty diffs leave it.
        empty += [patch for patch in patches if patch.paths == ()]
        patches = [patch for patch in patches if patch.paths != ()]
        if patches:
            pending.append(SessionReview(patches, tmux_name=name))
    if empty:
        pending.append(SessionReview(empty, confirm_only=True))
    following = Totals()
    for plan in reversed(pending):
        plan.following = following
        for patch in plan.patches:
            if not already_reviewed(patch.candidate):
                delta = patch.remaining
                following = Totals(following.commits + delta.commits,
                                   following.additions + delta.additions,
                                   following.deletions + delta.deletions,
                                   following.available and delta.available)
    result = tuple(pending)
    print([(plan.tmux_name, len(plan.patches), plan.following) for plan in result])
    return result


@lru_cache(maxsize=256)
def _measure(path: str, base: str, head: str) -> tuple[int, int, tuple[str, ...]]:
    """Count the changes between two full commit IDs, which never change.
    Parameters: path - checkout; base - older commit; head - newer commit.
    Returns: added lines, removed lines and sorted file names; raises ValueError when Git fails.
    """
    print(f"{path=} {base=} {head=}")
    counts = native.call(
        "review_inventory", path=os.fsencode(path).decode("latin-1"), base=base, head=head, timeout=5,
    )
    paths = tuple(sorted(os.fsdecode(name.encode("latin-1")) for name in counts["paths"]))
    result = counts["added"], counts["removed"], paths
    print(result)
    return result


def walkthrough_range(item):
    """Select the immutable diff used by both the queue counter and visible files.
    Parameters: item - pinned queue candidate or ordinary session range.
    Returns: display base, display tip and number of commits.
    """
    print(f"item={item.repo_path}")
    result = getattr(item, "walkthrough", None) or (
        getattr(item, "review_base", None), getattr(item, "review_head", ""), getattr(item, "count", 0),
    )
    print(result)
    return result


def patch_inventory(item, runner) -> tuple[Totals, tuple[str, ...] | None]:
    """Measure one pinned patch on the scan worker.
    Parameters: item - branch range; runner - Git subprocess runner.
    Returns: patch counts and paths, or unavailable counts and None on failure.
    """
    print(f"item={item.repo_path} runner={runner}")
    base, head, commits = walkthrough_range(item)
    result = Totals(commits, available=False), None
    if head and head == base:
        result = Totals(), ()
    elif head and base:
        try:
            base, _, local = session_range(
                item.repo_path, getattr(item, "branch_name", ""), base, head, runner,
            )
            if local is not None:
                commits = local
            pinned = all(len(name) == 40 and not name.strip("0123456789abcdef") for name in (base, head))
            measure = _measure if pinned else _measure.__wrapped__
            added, removed, paths = measure(str(item.repo_path), base, head)
            result = Totals(commits, added, removed), paths
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    print(result)
    return result


def external_summary(delta: tuple[int, int] | None) -> list[str]:
    """Describe excluded release changes separately from pending work.
    Parameters: delta - imported additions and deletions or no verified import.
    Returns: zero or one review rows.
    """
    print(f"delta={delta}")
    rows = []
    if delta is not None:
        added, removed = delta
        total = added + removed
        unit = "line" if total == 1 else "lines"
        rows.append(f"Accepted {total:,} {unit} (+{added:,} -{removed:,}) from contributions external to this machine")
    print(rows)
    return rows


def _delta(added: int, removed: int) -> str:
    """Color each signed count while retaining explicit zeroes.
    Parameters: added - added lines; removed - deleted lines.
    Returns: signed counts with inline overlay markers.
    """
    print(f"added={added} removed={removed}")
    result = (f"{DIFF_ADD_FG_MARKER}+{added}{DIFF_ADD_FG_END} "
              f"{DIFF_DEL_FG_MARKER}-{removed}{DIFF_DEL_FG_END}")
    print(result)
    return result


def task_progress(workspace, reviewed, width, paths, scope, progress):
    """Combine pending changes across the exact worktrees shown on the F4 sidebar.
    Parameters: workspace - active checkout; reviewed - its checks; width - diff column cells;
        paths - session roots; scope - indexed worktree files; progress - inactive selections.
    Returns: the worktree or whole-session progress row.
    """
    print(f"workspace={workspace.root} reviewed={reviewed} width={width} paths={paths} "
          f"scope={object.__repr__(scope)} progress={len(progress or {})}")
    files = list(workspace.files)
    checked = set(reviewed)
    grouped = bool(scope and len(paths or ()) > 1)
    if grouped:
        for path in map(Path, paths):
            if path == workspace.root or path in scope.published:
                continue
            files.extend(scope.changes.get(path, ()))
            saved = (progress or {}).get(path)
            names = scope.files[path] if path in scope.reviewed else saved.reviewed_files if saved else ()
            checked.update((path, name) for name in names)
    result = progress_row(iter(files), checked, width, grouped=grouped)
    print(result)
    return result


@dataclass(frozen=True)
class FileDelta:
    """A sibling file with a checkout-qualified identity and no retained diff text."""

    path: tuple[Path, str]
    additions: int
    deletions: int
    binary: bool
    rows: int


def progress_row(files, reviewed, width, commits=None, following=Totals(), *, grouped=False) -> str:
    """Align the active patch and remaining workload with the diff and map.

    Parameters: files - active diff iterator; reviewed - checked paths; width - diff column
        width; commits - active range size or None for worktree review; following - later ranges; grouped - session totals.
    Returns: one marked summary line with outstanding changes on the right.
    """
    print(f"files={files} reviewed={reviewed} width={width} commits={commits} following={following} grouped={grouped}")
    files = tuple(files)
    pending = [file for file in files if file.path not in reviewed]
    added = sum(file.additions for file in pending)
    removed = sum(file.deletions for file in pending)
    count = lambda n: f"{n} commit" if n == 1 else f"{n} commits"
    title = "Session" if grouped else "Worktree"
    if commits is not None:
        title = f"Current patch · {count(commits)}"
    full = _delta(sum(f.additions for f in files), sum(f.deletions for f in files))
    left = f"{title} · {full}"
    remaining = f"{len(pending)}/{len(files)} files left · {_delta(added, removed)}"
    right = remaining
    if commits is not None:
        left += f"      {remaining}"
        total = following.commits + (commits if pending else 0)
        delta = (_delta(following.additions + added, following.deletions + removed)
                 if following.available else "Δ unavailable")
        right = f"Total left · {count(total)} · {delta}"
    padding = " " * (width - row_display_width(left))
    result = f"{left}{padding} │ {right}"
    print(result)
    return result


def committed_progress(candidate, workspace, reviewed, following, width):
    """Distinguish the full push target from the remaining walkthrough.
    Parameters: candidate - pinned publication or local range; workspace - displayed diff;
        reviewed - checked paths; following - later workload; width - diff column width.
    Returns: summary and progress rows for the overlay.
    """
    print(f"candidate={candidate.repo_path} workspace={workspace.root} reviewed={reviewed} "
          f"following={following} width={width}")
    lines = external_summary(workspace.external_delta)
    if getattr(candidate, "walkthrough", None):
        lines.append(f"Walkthrough skipped for prior changes · push includes {candidate.count} "
                     f"commits through {candidate.review_head[:10]}")
    if not lines:
        lines.append("")
    count = workspace.local_commits if workspace.local_commits is not None else candidate.count
    lines.append(REVIEW_HUNK_ROW_MARKER + progress_row(iter(workspace.files), reviewed, width, count, following))
    print(lines)
    return lines


def file_deltas(workspace):
    """Keep row counts and changes without retaining sibling diff content.
    Parameters: workspace - loaded checkout.
    Returns: display and progress metadata in file order.
    """
    print(f"workspace={workspace.root if workspace else None}")
    files = (workspace.files or workspace.published_files or workspace.approved_files) if workspace else ()
    result = tuple(FileDelta((workspace.root, f.path), f.additions, f.deletions, f.binary, len(native.review_module().visual_rows(f)[0]))
                   for f in files)
    print(result)
    return result
