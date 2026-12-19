"""Tests for test_project_unpushed: compute scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _git_runner, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



# --- compute_unpushed_count ---


def test_compute_unpushed_count_none_for_missing_path():
    assert compute_unpushed_count(None) is None
    assert compute_unpushed_count("") is None
    assert compute_unpushed_count("   ") is None




def test_compute_unpushed_count_none_for_non_git_dir(tmp_path):
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    assert compute_unpushed_count(plain) is None




def test_compute_unpushed_count_ahead_from_fake_runner(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    assert (
        compute_unpushed_count(repo, runner=_git_runner(counts="0\t4")) == 4
    )




def test_compute_unpushed_count_zero_when_synced(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    assert compute_unpushed_count(repo, runner=_git_runner(counts="0\t0")) == 0




def test_compute_unpushed_count_none_when_no_upstream(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    assert (
        compute_unpushed_count(repo, runner=_git_runner(rev_list_ok=False)) is None
    )




def test_compute_unpushed_count_none_when_detached(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    assert (
        compute_unpushed_count(repo, runner=_git_runner(branch="HEAD")) is None
    )




def test_compute_unpushed_count_real_repo_ahead(tmp_path):
    local = _init_repo_with_upstream(tmp_path, ahead=3)
    assert compute_unpushed_count(local) == 3




def test_compute_unpushed_count_real_repo_synced(tmp_path):
    local = _init_repo_with_upstream(tmp_path, ahead=0)
    assert compute_unpushed_count(local) == 0
