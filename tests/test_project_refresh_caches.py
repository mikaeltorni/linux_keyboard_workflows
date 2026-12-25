"""Tests for the cached commit ages and uncommitted line counts of projects."""

import subprocess
import time
from pathlib import Path

import pytest

from src.notes.project_commits import ProjectCommitAgeCache, RecentCommit, list_recent_commits
from src.notes.project_diffstat import DiffStat, ProjectDiffStatCache, ProjectDiffSummary, WorktreeDiff
from src.notes.refresh_cache import RefreshCache


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Create a repository with one commit, one linked worktree and an edit in each.

    Parameters: tmp_path - temporary folder.
    Returns: the repository.
    """
    print(f"tmp_path={tmp_path}")
    path = tmp_path / "app"
    path.mkdir()
    (path / "file.txt").write_text("one\ntwo\n", encoding="utf-8")
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
    for command in (
        ["init", "-q", "-b", "master"],
        ["add", "."],
        [*identity, "commit", "-qm", "First commit"],
        ["worktree", "add", "-q", "-b", "feat/a", "../a"],
    ):
        subprocess.run(["git", *command], cwd=path, check=True)
    (path / "file.txt").write_text("one\n", encoding="utf-8")
    (tmp_path / "a" / "file.txt").write_text("one\ntwo\n3\n4\n", encoding="utf-8")
    print(path)
    return path


def test_recent_commits_and_age_come_from_git(project: Path) -> None:
    """Read a real commit, and nothing from a folder without Git.

    Parameters: project - test repository.
    Returns: None.
    """
    print(f"project={project}")
    log = list_recent_commits(project)
    assert (log.branch, log.upstream, len(log.commits)) == ("master", None, 1)
    commit = log.commits[0]
    assert commit == RecentCommit(commit.sha, "First commit", commit.timestamp, False)
    assert list_recent_commits(None) is list_recent_commits(project.parent) is None
    cache = ProjectCommitAgeCache(thread_factory=lambda work: work())
    assert cache.peek(project) is None
    cache.prime([project, None, project.parent])
    assert 0 <= cache.peek(project) < 60
    assert cache.peek(project.parent) is cache.peek(None) is None
    print(None)


def test_age_counts_on_and_is_never_negative(tmp_path: Path) -> None:
    """Keep counting from the commit time, also when that lies in the future.

    Parameters: tmp_path - temporary folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    cache = ProjectCommitAgeCache()
    cache.put(tmp_path, int(time.time()) - 120)
    assert 120 <= cache.peek(tmp_path) < 130
    cache.put(tmp_path, int(time.time()) + 500)
    assert cache.peek(tmp_path) == 0
    print(None)


def test_diff_summary_starts_with_the_main_checkout(project: Path) -> None:
    """Show the main checkout at once and add the worktrees after the refresh.

    Parameters: project - test repository.
    Returns: None.
    """
    print(f"project={project}")
    pending: list = []
    cache = ProjectDiffStatCache(thread_factory=pending.append)
    main = WorktreeDiff(str(project), "app", None, True, DiffStat(0, 1))
    assert cache.get_summary(project) == ProjectDiffSummary(DiffStat(0, 1), (main,), True)
    pending.pop()()
    summary = cache.get_summary(project)
    assert (summary.stat, summary.partial, summary.dirty_count) == (DiffStat(2, 1), False, 2)
    assert [(entry.label, entry.branch, entry.is_main, entry.total) for entry in summary.entries] == [
        ("a", "feat/a", False, 2),
        ("app", "master", True, 1),
    ]
    assert not pending
    for path in (None, "  ", project.parent):
        assert cache.get_summary(path) is None
    print(None)


def test_refresh_runs_once_and_reports_only_changes(tmp_path: Path) -> None:
    """Start one refresh per path, and repaint only for a different value.

    Parameters: tmp_path - temporary folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    pending: list = []
    updates: list = []
    values = iter([1, 1, 2])
    cache = RefreshCache(
        lambda key: next(values),
        ttl_seconds=0,
        on_update=lambda: updates.append(cache.peek(tmp_path)),
        thread_factory=pending.append,
    )
    for expected in ([1], [1], [1, 2]):
        cache.prime([tmp_path, str(tmp_path), None, " "])
        cache.prime([tmp_path])
        assert len(pending) == 1
        pending.pop()()
        assert updates == expected
    print(None)


@pytest.mark.parametrize("error", [OSError("no library"), ValueError("refused")])
def test_failed_refresh_keeps_the_last_value(tmp_path: Path, error: Exception) -> None:
    """Keep the value after an error, and wait for the time limit before retrying.

    Parameters: tmp_path - temporary folder; error - what the read raises.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} error={error!r}")
    calls: list = []

    def fail(key: str) -> None:
        """Record a read and fail.

        Parameters: key - checkout path.
        Returns: never.
        """
        print(f"key={key}")
        calls.append(key)
        raise error

    cache = RefreshCache(fail, ttl_seconds=60, thread_factory=lambda work: work())
    cache.put(tmp_path, 7, fresh=False)
    cache.prime([tmp_path])
    cache.prime([tmp_path])
    assert (cache.peek(tmp_path), len(calls)) == (7, 1)
    print(None)


def test_reload_reads_now_and_replaces_a_fresh_value(tmp_path: Path) -> None:
    """Load at once on the calling thread, also when the value is fresh.

    Parameters: tmp_path - temporary folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    updates: list = []
    cache = RefreshCache(lambda key: 3, ttl_seconds=60, on_update=lambda: updates.append(1))
    cache.put(tmp_path, 1)
    cache.reload(tmp_path)
    cache.reload(None)
    assert (cache.peek(tmp_path), updates) == (3, [1])
    print(None)
