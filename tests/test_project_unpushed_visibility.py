"""Tests for test_project_unpushed: visibility scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests import github_stub
from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401


def test_visibility_cache_asks_github_only_in_the_background(tmp_path, monkeypatch):
    """A read schedules one question; a stored answer needs none.

    Parameters: tmp_path - test folder; monkeypatch - records the gh calls.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch=fixture")
    log = tmp_path / "calls"
    monkeypatch.setenv(github_stub.LOG, str(log))
    github_stub.set_visibility("*=PRIVATE")
    jobs, updates = [], []
    cache = ProjectVisibilityCache(thread_factory=jobs.append, on_update=lambda: updates.append(1))
    assert cache.get(tmp_path) is cache.get(tmp_path) is cache.get(None) is None
    assert len(jobs) == 1 and not log.exists()
    jobs.pop()()
    assert (cache.get(tmp_path), updates, jobs) == ("private", [1], [])
    assert log.read_text().split()[1:] == ["repo", "view", "--json", "visibility", "--jq", ".visibility"]
    for value in ("public", "unknown"):
        cache.put(tmp_path, value)
        assert cache.get(tmp_path) == cache.peek(tmp_path) == value
    assert jobs == []
    print(None)


def test_visibility_cache_forgets_private_when_github_stops_answering(tmp_path):
    """An old private answer does not outlive a failed refresh.

    Parameters: tmp_path - test folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    cache = ProjectVisibilityCache(ttl_seconds=0, thread_factory=lambda work: work())
    cache.put(tmp_path, "private", fresh=False)
    cache.prime([tmp_path])
    assert cache.peek(tmp_path) == "unknown"
    print(None)
