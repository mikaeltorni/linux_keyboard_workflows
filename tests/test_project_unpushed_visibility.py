"""Tests for test_project_unpushed: visibility scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _git_runner, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



# --- ProjectVisibilityCache ---


def test_visibility_cache_put_and_peek(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    cache = ProjectVisibilityCache(
        runner=lambda *a, **k: CompletedProcess([], 1, "", ""),
        ttl_seconds=60.0,
    )
    assert cache.peek(repo) is None
    cache.put(repo, "private")
    assert cache.peek(repo) == "private"
    assert cache.get(repo) == "private"




def test_visibility_cache_get_never_runs_gh_inline(tmp_path):
    """Cold get returns None immediately and does not call the runner inline."""
    repo = tmp_path / "r"
    repo.mkdir()
    calls: list[list[str]] = []

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        calls.append(list(command))
        # Hang-ish classification must stay off the get() call stack.
        return CompletedProcess(command, 0, stdout="PRIVATE\n", stderr="")

    cache = ProjectVisibilityCache(runner=runner, ttl_seconds=60.0)
    assert cache.get(repo) is None
    # Runner may be scheduled on a background thread; give it a moment and
    # then prove put/get eventually surface private without treating unknown
    # as private on the cold path.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and cache.peek(repo) is None:
        time.sleep(0.02)
    assert cache.peek(repo) == "private"
    assert cache.get(repo) == "private"
    assert any(cmd and cmd[0] == "gh" for cmd in calls)




def test_visibility_cache_put_overrides_without_network(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    cache = ProjectVisibilityCache(
        runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no net")),
        ttl_seconds=60.0,
    )
    cache.put(repo, "public")
    assert cache.get(repo) == "public"
    cache.put(repo, "unknown")
    assert cache.get(repo) == "unknown"
