"""Reproduce review loading the launch repository instead of the named task."""

from copy import deepcopy
from pathlib import Path

import pytest

from src.code_review.repository import GitReviewRepository
from src.code_review.sessions import build_review_sessions
from src.code_review.worktree_resolver import ReviewWorktreeResolver
from tests.test_code_review_worktree_resolver import (
    SESSION_ID, _git, _repository_with_worktrees, _tool_call,
)


@pytest.fixture
def named_review(tmp_path):
    """Create an exact rollout whose named task differs from its launch checkout.

    Parameters: tmp_path - isolated test directory supplied by pytest.
    Returns: tracker row, registry row and named task worktree.
    """
    print(f"tmp_path={tmp_path}")
    launch, _ = _repository_with_worktrees(tmp_path / "launch")
    task_root, initial = _repository_with_worktrees(tmp_path / "task")
    target = initial.parent / "agent_command_center_feat-verified-programming-skills"
    _git(task_root, "worktree", "move", str(initial), str(target))
    unrelated = task_root.parent / "demo_fix-unrelated"
    _git(task_root, "worktree", "add", "-b", "fix/unrelated", str(unrelated))
    (launch / "unrelated-launch-file.txt").write_text("must not be reviewed\n")
    (target / "task-only.txt").write_text("requested task\n")
    _git(target, "add", "task-only.txt")
    _git(target, "commit", "-m", "feat: task-only change")
    account = tmp_path / "account"
    (account / "sessions").mkdir(parents=True)
    (account / "sessions" / f"rollout-{SESSION_ID}.jsonl").write_text(
        _tool_call(target) + _tool_call(unrelated) + _tool_call(launch), encoding="utf-8",
    )
    agent = dict(token="target", kind="codex", project_path=str(launch),
                 feature_key="exact", active_turn=True, phrase_automation_note_id="note")
    registry = dict(id="registry-id", kind="codex", project_path=str(launch),
                    tmux_name="live", runtime_session_id=SESSION_ID,
                    summary="Enable skills documentation", launch_env={
                        "CODEX_AGENT_FEATURE_KEY": "exact", "CODEX_HOME": str(account)})
    result = agent, registry, target
    print(result)
    return result


@pytest.mark.parametrize("suffix", ["", " ·2", " ·2 [↑3 ↓1]"])
def test_review_uses_named_foreign_worktree_and_its_diff(named_review, suffix):
    """Review the named task's file despite an unrelated launch and later checkout.

    Parameters: named_review - fresh task/session fixture; suffix - display metadata.
    Returns: None.
    """
    print(f"named_review={named_review}, suffix={suffix}")
    agent, registry, target = named_review
    sessions = build_review_sessions(
        [agent], registry=[registry], tmux_sessions=["live"],
        tmux_titles={"live": f"Enable skills documentation - {target.name}{suffix}"},
        resolve_project_path=ReviewWorktreeResolver().resolve,
    )
    assert len(sessions) == 1
    assert sessions[0].project_path == str(target.resolve())
    assert sessions[0].source_project_path == agent["project_path"]
    workspace = GitReviewRepository().load_completion_workspace(sessions[0].project_path)
    assert workspace.root == target.resolve()
    assert [file.path for file in workspace.files] == ["task-only.txt"]
    print(None)


def test_registry_home_and_runtime_id_are_forwarded_without_mutation(named_review):
    """Forward owned rollout metadata without modifying cached registry or tracker rows.

    Parameters: named_review - fresh task/session fixture.
    Returns: None.
    """
    print(f"named_review={named_review}")
    agent, registry, target = named_review
    before_agent, before_registry = deepcopy(agent), deepcopy(registry)
    forwarded = []
    build_review_sessions(
        [agent], registry=[registry], tmux_sessions=["live"],
        resolve_project_path=lambda row: forwarded.append(row) or target,
    )
    assert forwarded[0]["runtime_session_id"] == SESSION_ID
    assert forwarded[0]["codex_home"] == registry["launch_env"]["CODEX_HOME"]
    assert agent == before_agent
    assert registry == before_registry
    print(None)


def test_exact_launch_runtime_wins_over_other_registry_rows(named_review):
    """Use only the native runtime UUID belonging to the exact matched launch.

    Parameters: named_review - fresh task/session fixture.
    Returns: None.
    """
    print(f"named_review={named_review}")
    agent, registry, target = named_review
    agent = {**agent, "codex_home": str(target.parent / "old-account"),
             "command": "codex resume 019f4bc5-0bef-7e33-8749-000000000000"}
    other = {**registry, "tmux_name": "other", "runtime_session_id": "019f4bc5-0bef-7e33-8749-000000000000",
             "launch_env": {**registry["launch_env"], "CODEX_AGENT_FEATURE_KEY": "other"}}
    sessions = build_review_sessions(
        [agent], registry=[other, registry], tmux_sessions=["live", "other"],
        tmux_titles={"live": f"Enable skills documentation - {target.name} ·2"},
        resolve_project_path=ReviewWorktreeResolver().resolve,
    )
    assert [s.project_path for s in sessions] == [str(target.resolve())]
    print(None)


def test_registered_title_counter_resolves_for_claude(named_review):
    """Treat the appended worktree count as display metadata for every harness.

    Parameters: named_review - fresh task/session fixture.
    Returns: None.
    """
    print(f"named_review={named_review}")
    _, _, target = named_review
    resolver = ReviewWorktreeResolver()
    resolved = resolver.resolve(dict(kind="claude", project_path=str(target.parent / "demo"),
                                     review_window_title=f"Enable skills documentation - {target.name} ·2"))
    assert resolved == target.resolve()
    print(None)


def test_registry_runtime_change_refreshes_cached_session(named_review):
    """Reopen the correct rollout when the same launch switches native sessions.

    Parameters: named_review - fresh task/session fixture.
    Returns: None.
    """
    print(f"named_review={named_review}")
    agent, registry, target = named_review
    resolver = ReviewWorktreeResolver()
    first = build_review_sessions(
        [agent], registry=[registry], tmux_sessions=["live"],
        tmux_titles={"live": f"Enable skills documentation - {target.name} ·2"},
        resolve_project_path=resolver.resolve,
    )
    assert first[0].project_path == str(target.resolve())
    second = target.parent / "agent_command_center_fix-second-task"
    _git(target.parent / "demo", "worktree", "add", "-b", "fix/second-task", str(second))
    next_id = "019f4bc5-0bef-7e33-8749-000000000001"
    account = registry["launch_env"]["CODEX_HOME"]
    (Path(account) / "sessions" / f"rollout-{next_id}.jsonl").write_text(_tool_call(second))
    next_registry = {**registry, "runtime_session_id": next_id}
    sessions = build_review_sessions(
        [agent], registry=[next_registry], tmux_sessions=["live"],
        tmux_titles={"live": f"Second task - {second.name} ·2"},
        resolve_project_path=resolver.resolve,
    )
    assert sessions[0].project_path == str(second.resolve())
    print(None)
