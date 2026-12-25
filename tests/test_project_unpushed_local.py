"""Tests for test_project_unpushed: local scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



def test_local_only_count_includes_inactive_local_branch(tmp_path):
    """The display count includes local-only commits outside checked-out HEAD."""
    local = _init_repo_with_upstream(tmp_path)
    current_branch = subprocess.run(
        ["git", "branch", "--show-current"], cwd=local, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "switch", "-c", "local-only"], cwd=local, check=True,
        capture_output=True,
    )
    for subject in ("side-1", "side-2"):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", subject],
            cwd=local, check=True, capture_output=True,
        )
    subprocess.run(
        ["git", "switch", current_branch], cwd=local, check=True,
        capture_output=True,
    )

    assert compute_unpushed_count(local) == 0
    assert compute_local_only_count(local) == 2
    cache = ProjectUnpushedCache()
    cache.reload(local)
    assert cache.peek(local) == 2

    def runner(command, **kwargs):
        if command[0] == "gh":
            return CompletedProcess(command, 1, stdout="", stderr="offline")
        return subprocess.run(command, **kwargs)

    rows = scan_unpushed_repos([("Example", str(local))], runner=runner)
    assert len(rows) == 1
    assert rows[0].ahead == 2
    assert rows[0].branch == current_branch
    assert rows[0].upstream.endswith(current_branch)
    assert "side-2" in rows[0].latest




def test_local_only_count_and_scan_include_repo_without_remote(tmp_path):
    """A repository without an upstream still exposes local branch commits."""
    repo = tmp_path / "standalone"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=repo,
        check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"], cwd=repo,
        check=True, capture_output=True,
    )
    for subject in ("standalone-1", "standalone-2"):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", subject], cwd=repo,
            check=True, capture_output=True,
        )

    assert compute_unpushed_count(repo) is None
    assert compute_local_only_count(repo) == 2
    rows = scan_unpushed_repos([("Standalone", str(repo))])
    assert len(rows) == 1
    assert rows[0].ahead == 2
    assert rows[0].upstream == "(none)"
    assert "standalone-2" in rows[0].latest
