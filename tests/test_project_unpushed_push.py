"""Tests for test_project_unpushed: push scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.git_push_stub import RecordedPushes
from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



def test_push_rejects_candidate_from_linked_worktree(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "worktree commit"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    linked = tmp_path / "push-worktree"
    subprocess.run(
        ["git", "worktree", "add", str(linked), "side"],
        cwd=repo, check=True, capture_output=True,
    )
    push_calls = RecordedPushes()

    candidate = UnpushedPushCandidate(
        repo_path=str(linked),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "worktree commit"),),
    )

    result, = push_unpushed_repos([candidate])

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "linked worktrees is disabled" in result[2]




def test_push_unpushed_repos_invokes_git_push(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    (repo / ".git").mkdir()
    calls = RecordedPushes()


    candidate = UnpushedPushCandidate(
        repo_path=str(repo),
        project_name="R",
        identity="acme/r",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc", "msg"),),
    )
    results = push_unpushed_repos([candidate])
    assert results == [(str(repo), True, "ok")]
    assert [call["command"] for call in calls] == [["git", "push"]]
