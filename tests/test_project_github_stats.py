"""GitHub project metrics use the repository API without blocking the UI."""

import subprocess

from src.notes.project_github_stats import (
    ProjectGithubStats,
    ProjectGithubStatsCache,
    fetch_github_stats,
)


def test_fetch_github_stats_uses_origin_and_repository_api(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()
    calls = []

    def runner(argv, **kwargs):
        calls.append((argv, kwargs))
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, "git@github.com:acme/widget.git\n", "")
        return subprocess.CompletedProcess(argv, 0, '{"stargazers_count":12,"forks_count":3}', "")

    assert fetch_github_stats(repo, runner=runner) == ProjectGithubStats(12, 3, "acme/widget")
    assert calls[1][0] == ["gh", "api", "repos/acme/widget"]
    assert all(call[1]["timeout"] > 0 for call in calls)


def test_cache_cold_lookup_schedules_worker_without_network_on_caller(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()
    jobs = []
    updates = []

    def runner(argv, **kwargs):
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, "https://github.com/acme/widget.git", "")
        return subprocess.CompletedProcess(argv, 0, '{"stargazers_count":7,"forks_count":0}', "")

    cache = ProjectGithubStatsCache(
        runner=runner, thread_factory=jobs.append, on_update=lambda: updates.append(True)
    )
    assert cache.get(repo) is None
    assert len(jobs) == 1
    jobs.pop()()
    assert cache.get(repo) == ProjectGithubStats(7, 0, "acme/widget")
    assert updates == [True]
    assert jobs == []


def test_fetch_github_stats_rejects_invalid_counts(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()

    def runner(argv, **kwargs):
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, "git@github.com:acme/widget.git", "")
        return subprocess.CompletedProcess(argv, 0, '{"stargazers_count":true,"forks_count":-1}', "")

    assert fetch_github_stats(repo, runner=runner) is None


def test_fetch_github_stats_rejects_non_object_response(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()

    def runner(argv, **kwargs):
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, "git@github.com:acme/widget.git", "")
        return subprocess.CompletedProcess(argv, 0, "[]", "")

    assert fetch_github_stats(repo, runner=runner) is None


def test_cache_refreshes_stale_counts_without_blocking_or_losing_old_value(
    tmp_path, monkeypatch
):
    """A redraw after TTL expiry schedules one worker and keeps prior counts."""
    from src.notes import project_github_stats as stats_module

    repo = tmp_path / "checkout"
    repo.mkdir()
    now = [1.0]
    monkeypatch.setattr(stats_module.time, "monotonic", lambda: now[0])
    jobs = []
    updates = []
    api_counts = iter([(7, 0), (9, 1), None])

    def runner(argv, **kwargs):
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, "git@github.com:acme/widget.git", "")
        counts = next(api_counts)
        if counts is None:
            return subprocess.CompletedProcess(argv, 1, "", "offline")
        stars, forks = counts
        return subprocess.CompletedProcess(
            argv, 0, f'{{"stargazers_count":{stars},"forks_count":{forks}}}', ""
        )

    cache = ProjectGithubStatsCache(
        ttl_seconds=5, runner=runner, thread_factory=jobs.append,
        on_update=lambda: updates.append(True),
    )
    assert cache.get(repo) is None
    jobs.pop()()
    assert cache.get(repo) == ProjectGithubStats(7, 0, "acme/widget")
    now[0] = 7.0
    assert cache.get(repo) == ProjectGithubStats(7, 0, "acme/widget")
    assert cache.get(repo) == ProjectGithubStats(7, 0, "acme/widget")
    assert len(jobs) == 1
    jobs.pop()()
    assert cache.get(repo) == ProjectGithubStats(9, 1, "acme/widget")
    assert updates == [True, True]
    now[0] = 13.0
    assert cache.get(repo) == ProjectGithubStats(9, 1, "acme/widget")
    jobs.pop()()
    assert cache.get(repo) == ProjectGithubStats(9, 1, "acme/widget")
    assert updates == [True, True]
