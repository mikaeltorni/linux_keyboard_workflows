"""Tests for test_project_unpushed: current scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests import github_stub
from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



@pytest.mark.parametrize("detached", [False, True])
def test_current_branch_plan_omits_inactive_branches_and_detached_head(tmp_path, detached):
    """Hotkey plans keep only the selected branch and deduplicate aliases."""
    github_stub.set_visibility("*=PRIVATE")
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(["git", "commit", "--allow-empty", "-m", "side change"],
                   cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "branch", "parked"], cwd=repo, check=True, capture_output=True)
    if detached:
        subprocess.run(["git", "switch", "--detach"], cwd=repo, check=True, capture_output=True)
    plan = build_local_branch_push_plan(
        [("Demo", str(repo)), ("Alias", str(repo))],
        runner=_visibility_only_runner, current_branch_only=True,
    )
    assert [item.branch_name for item in plan.candidates] == ([] if detached else ["side"])
    assert all(item.require_current_branch for item in plan.candidates)




def test_current_branch_push_rejects_branch_switch_after_scan(tmp_path):
    """A queued hotkey job cannot push a branch the user has switched away from."""
    github_stub.set_visibility("*=PRIVATE")
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(["git", "commit", "--allow-empty", "-m", "side change"],
                   cwd=repo, check=True, capture_output=True)
    plan = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner, current_branch_only=True
    )
    candidate, = plan.candidates
    subprocess.run(["git", "switch", "main"], cwd=repo, check=True, capture_output=True)
    before = subprocess.run(["git", "show-ref"], cwd=repo, check=True,
                            capture_output=True, text=True).stdout
    push_calls = []

    def runner(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(command)
            return CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.run(command, **kwargs)

    result, = push_unpushed_repos([candidate], runner=runner)
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "current branch" in result[2].lower()
    assert subprocess.run(["git", "show-ref"], cwd=repo, check=True,
                          capture_output=True, text=True).stdout == before
    assert push_calls == []
