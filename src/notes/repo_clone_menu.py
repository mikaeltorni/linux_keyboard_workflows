"""GitHub repositories of the clone menu.

The native library asks GitHub, matches local folders and clones. The functions that wait
for GitHub or Git belong on a worker thread.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .. import native
from ..command_usage_store import format_relative_age
from ..overlay.notes_display import format_commit_age_suffix, format_progress_bar

# Owner shown when none was chosen.
DEFAULT_OWNER = "mikaeltorni"


@dataclass(frozen=True)
class RemoteRepoInfo:
    """One repository on GitHub; times are seconds since 1970."""

    name: str
    full_name: str
    owner: str
    is_private: bool
    default_branch: str
    pushed_at: float | None
    primary_committed_at: float | None = None


@dataclass(frozen=True)
class CloneMenuRow:
    """A repository with its local folder, linked projects and ages."""

    repo: RemoteRepoInfo
    local_path: str | None
    local_relative: str | None
    linked_project_ids: tuple[str, ...]
    linked_project_names: tuple[str, ...]
    activity_age_seconds: float | None
    primary_age_seconds: float | None

    @property
    def is_local(self) -> bool:
        """Tell whether the repository has a local folder.

        Parameters: self - row.
        Returns: whether it is on this computer.
        """
        # No trace: the overlay asks this for every row on every key press.
        return self.local_path is not None

    @property
    def is_linked(self) -> bool:
        """Tell whether a project uses the folder.

        Parameters: self - row.
        Returns: whether at least one project is linked.
        """
        # No trace: the overlay asks this for every row on every key press.
        return bool(self.linked_project_ids)


@dataclass(frozen=True)
class ClonePlanItem:
    """What happens to a chosen repository: action is ``clone`` or ``skip``."""

    full_name: str
    name: str
    default_branch: str
    target_path: str
    action: str
    reason: str = ""


@dataclass(frozen=True)
class CloneFetchProgress:
    """Progress of a repository listing."""

    phase: str
    message: str
    found: int = 0
    total: int = 0
    page: int = 0
    owner: str = ""
    percent: int = 0
    from_cache: bool = False
    cache_age_seconds: float | None = None


@dataclass(frozen=True)
class GitCloneProgress:
    """Progress of one clone, from a line that Git printed."""

    percent: int
    stage: str
    detail: str
    raw_line: str = ""


def _finish(job: int, on_event: Callable[[dict[str, Any]], None] | None) -> Any:
    """Wait for a native job and pass on its progress.

    Parameters: job - number of the job; on_event - receives each progress object, if given.
    Returns: the result; raises ValueError when the job fails.
    """
    print(f"job={job} on_event={on_event}", file=sys.stderr)
    while "result" not in (step := native.call("job_next", job=job)):
        if on_event is not None:
            on_event(step["event"])
    print("result=<job result>", file=sys.stderr)
    return step["result"]


def normalize_owner(owner: str | None) -> str:
    """Read an owner from typed or pasted text.

    Parameters: owner - name, ``@name``, ``owner/repo`` or a GitHub address.
    Returns: the owner, or the default one for empty text.
    """
    print(f"owner={owner}", file=sys.stderr)
    result = native.call("clone_owner", text=owner or "")
    print(result, file=sys.stderr)
    return result


def list_owners_repos(
    owners: Sequence[str],
    *,
    force_refresh: bool = False,
    on_progress: Callable[[CloneFetchProgress], None] | None = None,
) -> list[RemoteRepoInfo]:
    """List the repositories of several owners without repeats.

    Parameters: owners - names as typed; force_refresh - ignore stored lists;
        on_progress - receives each stage.
    Returns: the repositories, newest first; empty when GitHub does not answer.
    """
    print(f"owners={owners} force_refresh={force_refresh}", file=sys.stderr)
    job = native.call("clone_list", owners=list(owners), refresh=force_refresh, now=time.time())
    report = None if on_progress is None else lambda event: on_progress(CloneFetchProgress(**event))
    result = [RemoteRepoInfo(**repo) for repo in _finish(job, report)]
    print(f"repos={len(result)}", file=sys.stderr)
    return result


def list_owner_repos(owner: str, **options: Any) -> list[RemoteRepoInfo]:
    """List the repositories of one owner.

    Parameters: owner - name as typed; options - options of `list_owners_repos`.
    Returns: the repositories, newest first.
    """
    print(f"owner={owner} options={sorted(options)}", file=sys.stderr)
    result = list_owners_repos([owner], **options)
    print(f"repos={len(result)}", file=sys.stderr)
    return result


def read_stored_repos(owners: Sequence[str]) -> tuple[list[RemoteRepoInfo], float] | None:
    """Read the stored lists of several owners, however old they are.

    Parameters: owners - names as typed.
    Returns: the repositories, newest first, and the time of the oldest list; None without a list.
    """
    print(f"owners={owners}", file=sys.stderr)
    stored = native.call("clone_stored", owners=list(owners))
    result = stored and ([RemoteRepoInfo(**repo) for repo in stored[0]], stored[1])
    print(f"stored={stored is not None}", file=sys.stderr)
    return result


def build_clone_menu_rows(
    remotes: Sequence[RemoteRepoInfo],
    *,
    projects_root: str | Path,
    projects: Iterable[Any] = (),
    now: float | None = None,
) -> list[CloneMenuRow]:
    """Match repositories with local folders and projects.

    Parameters: remotes - repositories; projects_root - folder with the checkouts;
        projects - projects of the notes; now - current time.
    Returns: one row per repository, newest first.
    """
    print(f"remotes={len(remotes)} projects_root={projects_root} now={now}", file=sys.stderr)
    rows = native.call(
        "clone_rows",
        repos=[asdict(repo) for repo in remotes],
        root=str(projects_root),
        projects=[{"id": item.id, "name": item.name, "path": item.path} for item in projects],
        now=time.time() if now is None else now,
    )
    result = []
    for row in rows:
        for key in ("linked_project_ids", "linked_project_names"):
            row[key] = tuple(row[key])
        result.append(CloneMenuRow(**{**row, "repo": RemoteRepoInfo(**row["repo"])}))
    print(f"rows={len(result)}", file=sys.stderr)
    return result


def plan_clones(rows: Sequence[CloneMenuRow], projects_root: str | Path) -> list[ClonePlanItem]:
    """Decide what to clone, and where.

    Parameters: rows - chosen rows; projects_root - folder for the checkouts.
    Returns: one item per row; an existing folder is skipped.
    """
    print(f"rows={len(rows)} projects_root={projects_root}", file=sys.stderr)
    choices = [
        {
            "name": row.repo.name,
            "full_name": row.repo.full_name,
            "default_branch": row.repo.default_branch,
            "local_path": row.local_path,
        }
        for row in rows
    ]
    items = native.call("clone_plan", choices=choices, root=str(projects_root))
    result = [ClonePlanItem(**item) for item in items]
    print(f"items={len(result)}", file=sys.stderr)
    return result


def clone_repo_primary_branch(
    item: ClonePlanItem, *, on_progress: Callable[[GitCloneProgress], None] | None = None
) -> tuple[bool, str]:
    """Clone the main branch of one repository.

    Parameters: item - planned clone; on_progress - receives each progress line of Git.
    Returns: whether the repository is present now, and a short message.
    """
    print(f"item={item}", file=sys.stderr)
    report = None if on_progress is None else lambda event: on_progress(GitCloneProgress(**event))
    outcome = _finish(native.call("clone_run", **asdict(item)), report)
    print(outcome, file=sys.stderr)
    return outcome["ok"], outcome["message"]


def _owners(change: str, owner: str = "") -> dict[str, Any]:
    """Read or change the saved owners.

    Parameters: change - ``read``, ``add``, ``remove`` or ``last``; owner - its subject.
    Returns: the favourites and the last owner afterwards.
    """
    print(f"change={change} owner={owner}", file=sys.stderr)
    result = native.call("clone_owners", change=change, owner=owner)
    print(result, file=sys.stderr)
    return result


def read_favourite_owners() -> list[str]:
    """Read the favourite owners.

    Parameters: none.
    Returns: their names in the order they were added.
    """
    print("parameters=none", file=sys.stderr)
    result = _owners("read")["favourites"]
    print(result, file=sys.stderr)
    return result


def read_last_owner() -> str:
    """Read the owner used last.

    Parameters: none.
    Returns: its name, or the default one.
    """
    print("parameters=none", file=sys.stderr)
    result = _owners("read")["last"]
    print(result, file=sys.stderr)
    return result


def write_last_owner(owner: str) -> str:
    """Remember the owner used last.

    Parameters: owner - name as typed.
    Returns: the name that was saved.
    """
    print(f"owner={owner}", file=sys.stderr)
    result = _owners("last", owner)["last"]
    print(result, file=sys.stderr)
    return result


def add_favourite_owner(owner: str) -> list[str]:
    """Add a favourite owner.

    Parameters: owner - name as typed.
    Returns: all favourites.
    """
    print(f"owner={owner}", file=sys.stderr)
    result = _owners("add", owner)["favourites"]
    print(result, file=sys.stderr)
    return result


def remove_favourite_owner(owner: str) -> list[str]:
    """Remove a favourite owner.

    Parameters: owner - name in any case.
    Returns: the remaining favourites.
    """
    print(f"owner={owner}", file=sys.stderr)
    result = _owners("remove", owner)["favourites"]
    print(result, file=sys.stderr)
    return result


def suggest_project_name(repo_name: str) -> str:
    """Suggest a project name.

    Parameters: repo_name - name of the repository.
    Returns: its words with capitals.
    """
    print(f"repo_name={repo_name}", file=sys.stderr)
    result = native.call("clone_names", text=repo_name or "")["name"]
    print(result, file=sys.stderr)
    return result


def suggest_project_label(repo_name: str) -> str:
    """Suggest a short project label.

    Parameters: repo_name - name of the repository.
    Returns: the initials, or the first letters of a single word.
    """
    print(f"repo_name={repo_name}", file=sys.stderr)
    result = native.call("clone_names", text=repo_name or "")["label"]
    print(result, file=sys.stderr)
    return result


def overall_clone_percent(*, repo_index: int, repo_count: int, stage_percent: int) -> int:
    """Combine the progress of one clone with the clones before it.

    Parameters: repo_index - clones finished before; repo_count - all clones;
        stage_percent - progress of the current one.
    Returns: the progress of the whole batch from 0 to 100.
    """
    print(f"repo_index={repo_index} repo_count={repo_count} stage={stage_percent}", file=sys.stderr)
    count = max(repo_count, 1)
    index = max(0, min(repo_index, count - 1))
    result = int((index * 100 + max(0, min(stage_percent, 100))) / count)
    print(result, file=sys.stderr)
    return result


def format_clone_fetch_progress_line(progress: CloneFetchProgress) -> str:
    """Show the progress of a listing.

    Parameters: progress - latest report.
    Returns: a bar, the count and the message.
    """
    print(f"progress={progress}", file=sys.stderr)
    found = str(progress.found) if progress.found else "…"
    counts = f"{progress.found}/{progress.total}" if progress.total > 0 else found
    result = f"   {format_progress_bar(progress.percent, width=12)}  {counts}  {progress.message}"
    print(result, file=sys.stderr)
    return result


def format_git_progress_bar(percent: int, *, width: int = 24) -> str:
    """Show the progress of a clone.

    Parameters: percent - 0 to 100; width - cells.
    Returns: a bar.
    """
    print(f"percent={percent} width={width}", file=sys.stderr)
    result = format_progress_bar(percent, width=width)
    print(result, file=sys.stderr)
    return result


def format_status_markers(row: CloneMenuRow) -> str:
    """Show whether a repository is cloned and linked.

    Parameters: row - menu row.
    Returns: text in brackets with a leading space.
    """
    # No trace: this runs for every visible row on every key press.
    if not row.is_local:
        return " [need clone]"
    names = ", ".join(row.linked_project_names[:2])
    if len(row.linked_project_names) > 2:
        names += f" +{len(row.linked_project_names) - 2}"
    linked = (f"linked:{names}" if names else "linked") if row.is_linked else "not linked"
    return f" [✓disk · {linked}]"


def format_row_age_suffixes(row: CloneMenuRow) -> str:
    """Show the ages of the last push and of the main branch.

    Parameters: row - menu row.
    Returns: both ages, or one when they read the same; empty when unknown.
    """
    # No trace: this runs for every visible row on every key press.
    activity, primary = row.activity_age_seconds, row.primary_age_seconds
    branch = row.repo.default_branch or "main"
    base = format_commit_age_suffix(primary if activity is None else activity)
    if primary is None:
        return base
    label = format_relative_age(primary)
    if activity is None or format_relative_age(activity) == label:
        return f"{base} · {branch}" if base else ""
    return f"{base} · {branch} {label}" if base else f" {branch} {label}"


def format_clone_row_label(row: CloneMenuRow, *, selected: bool = False, marked: bool = False) -> str:
    """Show one row of the clone menu.

    Parameters: row - menu row; selected - under the cursor; marked - chosen for cloning.
    Returns: the text of the row.
    """
    # No trace: this runs for every visible row on every key press.
    cursor = "▶ " if selected else "  "
    check = "☑ " if marked else "  "
    privacy = "🔒 " if row.repo.is_private else ""
    status = format_status_markers(row)
    return f"{cursor}{check}{privacy}{row.repo.full_name}{status}{format_row_age_suffixes(row)}"
