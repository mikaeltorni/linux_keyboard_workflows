"""Tests for test_project_unpushed: branch scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _git_runner, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



def test_branch_plan_offers_all_outgoing_local_branches(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    for subject in ("side one", "side two"):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", subject],
            cwd=repo, check=True, capture_output=True,
        )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "switch", "-c", "parked"], cwd=repo, check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "parked change"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "side"], cwd=repo, check=True, capture_output=True
    )

    branch_plan = build_local_branch_push_plan(
        [("Demo", str(repo)), ("Alias", str(repo))],
        runner=_visibility_only_runner,
    )

    assert branch_plan.gate == "private_direct"
    assert {item.branch_name for item in branch_plan.candidates} == {"parked", "side"}
    candidates = {item.branch_name: item for item in branch_plan.candidates}
    candidate = candidates["side"]
    assert candidate.push_remote == "origin"
    assert candidate.push_ref == "refs/heads/side"
    assert candidate.set_upstream is True
    assert candidate.review_base == "origin/main"
    assert candidate.count == 2
    assert [commit.subject for commit in candidate.commits] == ["side one", "side two"]

    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    plan = build_local_branch_push_plan(
        [("Demo", str(repo)), ("Alias", str(repo))],
        runner=_visibility_only_runner,
    )
    assert {item.branch_name for item in plan.candidates} == {"parked", "side"}




def test_branch_plan_fails_closed_when_worktree_state_is_unavailable(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "side change"],
        cwd=repo, check=True, capture_output=True,
    )

    def runner(command, **kwargs):
        if list(command)[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(command, 1, stdout="", stderr="unavailable")
        return subprocess.run(command, **kwargs)

    assert list_local_branch_push_targets(repo, runner=runner) == ()




def test_branch_push_plan_ignores_linked_worktree_checkouts(tmp_path):
    """Branches checked out in linked worktrees are never push candidates."""
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "worktree-only"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    linked = tmp_path / "linked-checkout"
    subprocess.run(
        ["git", "worktree", "add", str(linked), "side"],
        cwd=repo, check=True, capture_output=True,
    )

    primary_plan = build_local_branch_push_plan(
        [("Primary", str(repo))], runner=_visibility_only_runner
    )
    linked_plan = build_local_branch_push_plan(
        [("Linked", str(linked))], runner=_visibility_only_runner
    )

    assert primary_plan.candidates == ()
    assert linked_plan.candidates == ()




def test_branch_plan_uses_upstream_ref_for_tracked_branch(tmp_path):
    repo = _init_local_branch_repo(tmp_path, branch="review")
    subprocess.run(
        ["git", "config", "branch.review.remote", "origin"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "config", "branch.review.merge", "refs/heads/review"],
        cwd=repo, check=True, capture_output=True,
    )
    base = subprocess.run(
        ["git", "rev-parse", "refs/remotes/origin/main"], cwd=repo,
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "update-ref", "refs/remotes/origin/review", base],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "review change"],
        cwd=repo, check=True, capture_output=True,
    )

    target, = list_local_branch_push_targets(repo)

    assert target.branch_name == "review"
    assert target.remote_name == "origin"
    assert target.remote_ref == "refs/heads/review"
    assert target.set_upstream is False
    assert target.ahead == 1




def test_branch_with_different_upstream_name_targets_same_named_remote_branch(tmp_path):
    repo = _init_local_branch_repo(tmp_path, branch="feature")
    subprocess.run(
        ["git", "config", "branch.feature.remote", "origin"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "config", "branch.feature.merge", "refs/heads/main"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "feature change"],
        cwd=repo, check=True, capture_output=True,
    )

    target, = list_local_branch_push_targets(repo)

    assert target.branch_name == "feature"
    assert target.remote_ref == "refs/heads/feature"
    assert target.review_base == "origin/main"
    assert target.behind == 0




def test_branch_plan_skips_ambiguous_remote_but_honors_push_remote(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "side change"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "remote", "add", "backup", "git@github.com:acme/backup.git"],
        cwd=repo, check=True, capture_output=True,
    )

    ambiguous = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner
    )
    assert ambiguous.candidates == ()

    subprocess.run(
        ["git", "config", "branch.side.pushRemote", "missing"],
        cwd=repo, check=True, capture_output=True,
    )
    misconfigured = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner
    )
    assert misconfigured.candidates == ()

    subprocess.run(
        ["git", "config", "branch.side.pushRemote", "backup"],
        cwd=repo, check=True, capture_output=True,
    )
    configured = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner
    )

    candidate, = configured.candidates
    assert candidate.push_remote == "backup"
    assert candidate.push_ref == "refs/heads/side"
    assert candidate.review_base == "origin/main"
    assert candidate.set_upstream is True




def test_branch_behind_existing_target_is_blocked_before_runner(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "remote side"],
        cwd=repo, check=True, capture_output=True,
    )
    remote_side = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "update-ref", "refs/remotes/origin/side", remote_side],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "side"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "local side"],
        cwd=repo, check=True, capture_output=True,
    )
    plan = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner
    )
    candidate = next(item for item in plan.candidates if item.branch_name == "side")
    assert candidate.behind == 1

    calls = []
    results = push_unpushed_repos(
        [candidate], runner=lambda command, **kwargs: calls.append(command)
    )

    assert calls == []
    assert results[0][0] == candidate.push_key
    assert results[0][1] is False
    assert "behind" in results[0][2]




def test_branch_push_uses_explicit_remote_and_remote_ref_without_real_push(tmp_path):
    (tmp_path / ".git").mkdir()
    calls = []

    def runner(command, **kwargs):
        if command[:2] == ["git", "push"]:
            calls.append(command)
            return CompletedProcess(command, 0, stdout="", stderr="")
        if command[:3] == ["git", "rev-parse", "--absolute-git-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--git-common-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 0, stdout="abc1234\n", stderr="")
        if command[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(
                command,
                0,
                stdout=(
                    f"worktree {tmp_path}\nHEAD abc1234\n"
                    "branch refs/heads/main\n\n"
                ),
                stderr="",
            )
        return CompletedProcess(command, 0, stdout="", stderr="")

    candidate = UnpushedPushCandidate(
        repo_path=str(tmp_path),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "change"),),
        branch_name="feature/change",
        push_remote="origin",
        push_ref="refs/heads/feature/change",
        set_upstream=True,
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert calls == [[
        "git", "push", "--set-upstream", "origin",
        "refs/heads/feature/change:refs/heads/feature/change",
    ]]
    assert result == (candidate.push_key, True, "ok")




def test_branch_push_allows_selected_inactive_local_branch(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "side change"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    push_calls = []

    def runner(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(list(command))
            return CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.run(command, **kwargs)

    candidate = UnpushedPushCandidate(
        repo_path=str(repo),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "side change"),),
        branch_name="side",
        push_remote="origin",
        push_ref="refs/heads/side",
        set_upstream=True,
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == [[
        "git", "push", "--set-upstream", "origin",
        "refs/heads/side:refs/heads/side",
    ]]
    assert result == (candidate.push_key, True, "ok")




def test_branch_push_blocks_selected_branch_checked_out_in_linked_worktree(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "side change"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    linked = tmp_path / "linked-side"
    subprocess.run(
        ["git", "worktree", "add", str(linked), "side"],
        cwd=repo, check=True, capture_output=True,
    )
    push_calls = []

    def runner(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(list(command))
            return CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.run(command, **kwargs)

    candidate = UnpushedPushCandidate(
        repo_path=str(repo),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "side change"),),
        branch_name="side",
        push_remote="origin",
        push_ref="refs/heads/side",
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "checked out in a linked worktree" in result[2]




def test_branch_push_rejects_candidate_when_local_branch_disappears(tmp_path):
    (tmp_path / ".git").mkdir()
    push_calls = []

    def runner(command, **kwargs):
        if command[:3] == ["git", "rev-parse", "--absolute-git-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--git-common-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 1, stdout="", stderr="missing ref")
        if command[:2] == ["git", "push"]:
            push_calls.append(command)
        return CompletedProcess(command, 0, stdout="", stderr="")

    candidate = UnpushedPushCandidate(
        repo_path=str(tmp_path),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "change"),),
        branch_name="feature/change",
        push_remote="origin",
        push_ref="refs/heads/feature/change",
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "local branch no longer exists" in result[2]




def test_branch_push_fails_closed_when_worktree_state_is_unavailable(tmp_path):
    (tmp_path / ".git").mkdir()
    push_calls = []

    def runner(command, **kwargs):
        if command[:3] == ["git", "rev-parse", "--absolute-git-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--git-common-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 0, stdout="abc1234\n", stderr="")
        if command[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(command, 1, stdout="", stderr="unavailable")
        if command[:2] == ["git", "push"]:
            push_calls.append(command)
            return CompletedProcess(command, 0, stdout="", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="unexpected")

    candidate = UnpushedPushCandidate(
        repo_path=str(tmp_path),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "change"),),
        branch_name="feature/change",
        push_remote="origin",
        push_ref="refs/heads/feature/change",
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "Cannot verify linked worktree ownership" in result[2]




def test_branch_push_requires_an_explicit_remote_target(tmp_path):
    (tmp_path / ".git").mkdir()
    push_calls = []

    def runner(command, **kwargs):
        if command[:3] == ["git", "rev-parse", "--absolute-git-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--git-common-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 0, stdout="abc1234\n", stderr="")
        if command[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(
                command, 0,
                stdout=f"worktree {tmp_path}\nHEAD abc1234\nbranch refs/heads/main\n\n",
                stderr="",
            )
        if command[:2] == ["git", "push"]:
            push_calls.append(command)
            return CompletedProcess(command, 0, stdout="", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="unexpected")

    candidate = UnpushedPushCandidate(
        repo_path=str(tmp_path),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "change"),),
        branch_name="feature/change",
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "no explicit remote target" in result[2]
