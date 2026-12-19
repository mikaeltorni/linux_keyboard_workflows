"""Tests for test_project_unpushed: cache scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _git_runner, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



# --- ProjectUnpushedCache ---


def test_cache_cold_fill_returns_count(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    cache = ProjectUnpushedCache(
        runner=_git_runner(local_count="5"), ttl_seconds=60.0
    )
    assert cache.get(repo) == 5
    # Second get is a pure cache hit (same runner would still work).
    assert cache.get(repo) == 5




def test_cache_returns_none_for_pathless():
    cache = ProjectUnpushedCache(runner=_git_runner(counts="0\t2"))
    assert cache.get(None) is None
    assert cache.get("") is None




def test_cache_stale_returns_last_known_while_refreshing(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    calls = {"n": 0}

    def counting_runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        calls["n"] += 1
        if "rev-list" in command:
            # First cold fill → 2 local-only commits; refresh → 7.
            ahead = "2" if calls["n"] == 1 else "7"
            return CompletedProcess(command, 0, stdout=f"{ahead}\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="")

    cache = ProjectUnpushedCache(runner=counting_runner, ttl_seconds=0.05)
    assert cache.get(repo) == 2
    # Force stale by waiting past TTL.
    time.sleep(0.08)
    # Stale get returns last known (2) immediately and schedules refresh.
    stale_value = cache.get(repo)
    assert stale_value == 2
    # Wait for background refresh.
    deadline = time.time() + 2.0
    while time.time() < deadline:
        if cache.peek(repo) == 7:
            break
        time.sleep(0.02)
    assert cache.peek(repo) == 7




def test_cache_prime_does_not_run_git_until_worker_starts(tmp_path):
    """prime() schedules a refresh but never cold-fills on the caller thread."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    calls = {"n": 0}

    def runner(*args, **kwargs):
        calls["n"] += 1
        return _git_runner(local_count="5")(*args, **kwargs)

    queued = []
    cache = ProjectUnpushedCache(
        runner=runner,
        thread_factory=queued.append,
        ttl_seconds=60.0,
    )
    cache.prime([repo, None, "", repo])
    assert cache.peek(repo) is None
    assert calls["n"] == 0
    assert len(queued) == 1
    queued[0]()
    assert cache.peek(repo) == 5
    assert calls["n"] > 0




def test_cache_put_and_peek(tmp_path):
    cache = ProjectUnpushedCache(runner=_git_runner(local_count="1"))
    cache.put(tmp_path, 9)
    assert cache.peek(tmp_path) == 9
    assert cache.peek(None) is None




def test_cache_invalidate_recomputes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    calls = {"n": 0}

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        calls["n"] += 1
        if "rev-list" in command:
            ahead = "3" if calls["n"] == 1 else "0"
            return CompletedProcess(command, 0, stdout=f"{ahead}\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="")

    cache = ProjectUnpushedCache(runner=runner, ttl_seconds=60.0)
    assert cache.get(repo) == 3
    cache.invalidate(repo, recompute=True)
    assert cache.peek(repo) == 0
