"""Tests for test_project_unpushed: off scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _git_runner, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



def test_off_main_count_uses_unique_commits_against_main_and_master(tmp_path):
    """Feature commits are counted once, even when several refs reach them."""
    repo = _init_local_branch_repo(tmp_path)
    for subject in ("side-one", "side-two"):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", subject],
            cwd=repo, check=True, capture_output=True,
        )
    subprocess.run(
        ["git", "branch", "side-alias"], cwd=repo, check=True,
        capture_output=True,
    )
    assert compute_off_main_count(repo) == 2

    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    assert compute_off_main_count(repo) == 2
    subprocess.run(
        ["git", "merge", "--ff-only", "side"], cwd=repo, check=True,
        capture_output=True,
    )
    assert compute_off_main_count(repo) == 0




def test_off_main_count_supports_master_and_omits_unknown_default(tmp_path):
    repo = tmp_path / "master-only"
    repo.mkdir()
    subprocess.run(
        ["git", "init", "-b", "master", str(repo)], check=True,
        capture_output=True,
    )
    for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid")):
        subprocess.run(
            ["git", "config", key, value], cwd=repo, check=True,
            capture_output=True,
        )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "base"], cwd=repo,
        check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "-c", "feature"], cwd=repo, check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "feature"], cwd=repo,
        check=True, capture_output=True,
    )

    assert compute_off_main_count(repo) == 1
    assert compute_off_main_count(tmp_path) is None
