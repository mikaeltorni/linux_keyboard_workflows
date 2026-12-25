"""Stars and forks come from the GitHub API without blocking the menu."""

import json
from pathlib import Path

import pytest

from src.notes.project_github_stats import (
    ProjectGithubStats,
    ProjectGithubStatsCache,
    fetch_github_stats,
)
from tests import github_stub
from tests.test_project_unpushed_support import _github_checkout


@pytest.fixture
def answer(monkeypatch):
    """Choose the answer of the repository API.

    Parameters: monkeypatch - sets the answer.
    Returns: a function that takes the stars and forks.
    """
    print("monkeypatch=fixture")

    def choose(stars, forks) -> None:
        """Set the answer.

        Parameters: stars, forks - values to report.
        Returns: None.
        """
        print(f"stars={stars} forks={forks}")
        monkeypatch.setenv(github_stub.API, json.dumps({"stargazers_count": stars, "forks_count": forks}))
        print(None)

    print(choose)
    return choose


def test_counts_come_from_the_repository_api(tmp_path: Path, monkeypatch, answer) -> None:
    """Ask for the repository behind origin, and refuse unusable answers.

    Parameters: tmp_path - test folder; monkeypatch - records calls; answer - API answer.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch=fixture answer={answer}")
    log = tmp_path / "calls"
    monkeypatch.setenv(github_stub.LOG, str(log))
    repo = _github_checkout(tmp_path / "checkout", "https://github.com/acme/widget.git")
    answer(12, 3)
    assert fetch_github_stats(repo) == ProjectGithubStats(12, 3, "acme/widget")
    assert log.read_text() == "checkout api repos/acme/widget\n"
    for stars, forks in ((True, 3), (1, -1), (None, 1), (1.5, 1)):
        answer(stars, forks)
        with pytest.raises(ValueError, match="invalid"):
            fetch_github_stats(repo)
    monkeypatch.setenv(github_stub.API, "")
    with pytest.raises(ValueError, match="offline"):
        fetch_github_stats(repo)
    log.unlink()
    for path in (_github_checkout(tmp_path / "other", "https://gitlab.com/acme/widget.git"), tmp_path):
        with pytest.raises(ValueError):
            fetch_github_stats(path)
    assert not log.exists()
    print(None)


def test_cache_keeps_the_last_counts_when_a_refresh_fails(tmp_path: Path, monkeypatch, answer) -> None:
    """Refresh in the background, and repaint only for new counts.

    Parameters: tmp_path - test folder; monkeypatch - makes GitHub fail; answer - API answer.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch=fixture answer={answer}")
    repo = _github_checkout(tmp_path / "checkout", "git@github.com:acme/widget.git")
    jobs, updates = [], []
    cache = ProjectGithubStatsCache(ttl_seconds=0, thread_factory=jobs.append, on_update=lambda: updates.append(1))
    answer(7, 0)
    assert cache.get(repo) is cache.get(repo) is None
    assert len(jobs) == 1
    jobs.pop()()
    answer(9, 1)
    assert cache.get(repo) == ProjectGithubStats(7, 0, "acme/widget")
    jobs.pop()()
    monkeypatch.setenv(github_stub.API, "")
    assert cache.get(repo) == ProjectGithubStats(9, 1, "acme/widget")
    jobs.pop()()
    assert cache.peek(repo) == ProjectGithubStats(9, 1, "acme/widget")
    assert updates == [1, 1]
    print(None)
