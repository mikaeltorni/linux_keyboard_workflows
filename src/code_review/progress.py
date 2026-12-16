"""Review workload for pinned Git ranges and the visible file checklist."""

from dataclasses import dataclass
import subprocess

from ..notes.project_diffstat import _parse_numstat
from ..notes.project_unpushed import UnpushedPushCandidate
from ..overlay.notes_display import (
    DIFF_ADD_FG_MARKER, DIFF_ADD_FG_END, DIFF_DEL_FG_MARKER, DIFF_DEL_FG_END,
    row_display_width,
)


@dataclass(frozen=True)
class Totals:
    """Work following the active patch, independent of file navigation."""

    commits: int = 0
    additions: int = 0
    deletions: int = 0
    available: bool = True


ReviewPlan = tuple[tuple[UnpushedPushCandidate, Totals], ...]


def review_plan(candidates, runner) -> ReviewPlan:
    """Measure later patches once on the existing background scan worker.

    Parameters: candidates - ordered pinned patches; runner - Git subprocess runner.
    Returns: each patch paired with the total workload after it.
    """
    print(f"candidates={candidates} runner={runner}")
    following = Totals()
    pairs = []
    for index in reversed(range(len(candidates))):
        item = candidates[index]
        pairs.append((item, following))
        if not index:
            break
        commits = following.commits + getattr(item, "count", 0)
        if not following.available or not getattr(item, "review_head", "") or not item.review_base:
            following = Totals(commits, available=False)
            continue
        try:
            diff = runner(
                ["git", "diff", "--no-ext-diff", "--no-color", "--find-renames",
                 "--numstat", f"{item.review_base}..{item.review_head}", "--"],
                cwd=item.repo_path, capture_output=True, text=True, check=True, timeout=5,
            )
            delta = _parse_numstat(diff.stdout)
            following = Totals(commits, following.additions + delta.added, following.deletions + delta.removed)
        except (OSError, ValueError, subprocess.SubprocessError):
            following = Totals(commits, available=False)
    result = tuple(reversed(pairs))
    print(result)
    return result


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


def progress_row(files, reviewed, width, commits=None, following=Totals()) -> str:
    """Align the active patch and remaining workload with the diff and map.

    Parameters: files - active diff iterator; reviewed - checked paths; width - diff column
        width; commits - active range size or None for worktree review; following - later ranges.
    Returns: one marked summary line with outstanding changes on the right.
    """
    print(f"files={files} reviewed={reviewed} width={width} commits={commits} following={following}")
    files = tuple(files)
    pending = [file for file in files if file.path not in reviewed]
    added = sum(file.additions for file in pending)
    removed = sum(file.deletions for file in pending)
    count = lambda n: f"{n} commit" if n == 1 else f"{n} commits"
    title = "Worktree" if commits is None else f"Current patch · {count(commits)}"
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
