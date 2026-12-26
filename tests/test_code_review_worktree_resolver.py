"""Tests for resolving the linked worktree actually used by a Codex session."""

from __future__ import annotations

import json
import os
import subprocess

from src.code_review.sessions import ReviewWorktreeResolver, build_review_sessions


SESSION_ID = "019f4bc5-0bef-7e33-8749-dcadcaad549e"


def test_claude_review_resolves_published_registered_worktree(tmp_path):
    root, worktree = _repository_with_worktrees(tmp_path)
    resolver = ReviewWorktreeResolver()
    agent = dict(token="claude", kind="claude", project_path=str(root),
                 review_window_title=f"Improve code generation - demo - {worktree.name}")
    assert resolver.resolve(agent) == worktree.resolve()
    agent["review_window_title"] = "Unrelated task - demo - missing-wt-task"
    assert resolver.resolve(agent) == root.resolve()


def _git(path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _repository_with_worktrees(tmp_path):
    root = tmp_path / "demo"
    root.mkdir(parents=True)
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Resolver Test")
    _git(root, "config", "user.email", "resolver@example.invalid")
    (root / "tracked.txt").write_text("seed\n", encoding="utf-8")
    _git(root, "add", "tracked.txt")
    _git(root, "commit", "-m", "test: seed repository")
    worktree = tmp_path / "demo-review"
    _git(root, "worktree", "add", "-b", "feature/review", str(worktree))
    return root, worktree


def _tool_call(workdir) -> str:
    payload = {
        "payload": {
            "type": "custom_tool_call",
            "name": "exec",
            "input": (
                "const result = await tools.exec_command("
                + json.dumps({"cmd": "git status --short", "workdir": str(workdir)})
                + ");"
            ),
        }
    }
    return json.dumps(payload) + "\n"


def _agent(root, codex_home):
    return {
        "token": "codex-token",
        "kind": "codex",
        "project_path": str(root),
        "codex_home": str(codex_home),
        "task_description": f"codex resume {SESSION_ID}",
    }


def test_resolver_prefers_latest_linked_worktree_from_structured_tool_calls(tmp_path):
    root, worktree = _repository_with_worktrees(tmp_path)
    foreign_root, foreign_worktree = _repository_with_worktrees(tmp_path / "foreign")
    del foreign_root
    codex_home = tmp_path / ".codex"
    session_dir = codex_home / "sessions" / "2026" / "07" / "10"
    session_dir.mkdir(parents=True)
    session_file = session_dir / f"rollout-{SESSION_ID}.jsonl"
    session_file.write_text(
        _tool_call(foreign_worktree) + _tool_call(worktree) + _tool_call(root),
        encoding="utf-8",
    )

    resolved = ReviewWorktreeResolver().resolve(_agent(root, codex_home))

    assert resolved == worktree.resolve()


def test_resolver_tracks_newer_task_worktree_as_session_log_grows(tmp_path):
    root, first = _repository_with_worktrees(tmp_path)
    second = tmp_path / "demo-second"
    _git(root, "worktree", "add", "-b", "feature/second", str(second))
    codex_home = tmp_path / ".codex"
    session_dir = codex_home / "sessions"
    session_dir.mkdir(parents=True)
    session_file = session_dir / f"rollout-{SESSION_ID}.jsonl"
    session_file.write_text(_tool_call(first), encoding="utf-8")
    resolver = ReviewWorktreeResolver()

    assert resolver.resolve(_agent(root, codex_home)) == first.resolve()
    with session_file.open("a", encoding="utf-8") as handle:
        handle.write(_tool_call(second))

    assert resolver.resolve(_agent(root, codex_home)) == second.resolve()


def test_resolver_tracks_task_worktree_from_a_different_launch_repository(tmp_path):
    """A resumed ACC session may continue a task in another repository."""
    launch_root, _launch_worktree = _repository_with_worktrees(tmp_path / "launch")
    _task_root, task_worktree = _repository_with_worktrees(tmp_path / "task")
    codex_home = tmp_path / ".codex"
    session_dir = codex_home / "sessions"
    session_dir.mkdir(parents=True)
    session_file = session_dir / f"rollout-{SESSION_ID}.jsonl"
    session_file.write_text(_tool_call(task_worktree), encoding="utf-8")

    resolved = ReviewWorktreeResolver().resolve(_agent(launch_root, codex_home))

    assert resolved == task_worktree.resolve()


def test_resolver_keeps_exact_launch_path_when_session_already_started_in_worktree(tmp_path):
    _root, worktree = _repository_with_worktrees(tmp_path)

    resolved = ReviewWorktreeResolver().resolve(
        {
            "token": "codex-token",
            "kind": "codex",
            "project_path": str(worktree),
            "task_description": "no session id",
        }
    )

    assert resolved == worktree.resolve()


def test_resolver_ignores_worktree_paths_from_prompts_and_tool_outputs(tmp_path):
    root, worktree = _repository_with_worktrees(tmp_path)
    codex_home = tmp_path / ".codex"
    session_dir = codex_home / "sessions"
    session_dir.mkdir(parents=True)
    session_file = session_dir / f"rollout-{SESSION_ID}.jsonl"
    session_file.write_text(
        json.dumps(
            {
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": f'use {{"workdir": "{worktree}"}}',
                }
            }
        )
        + "\n"
        + json.dumps(
            {
                "payload": {
                    "type": "custom_tool_call_output",
                    "output": f'{{"workdir": "{worktree}"}}',
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )

    resolved = ReviewWorktreeResolver().resolve(_agent(root, codex_home))

    assert resolved == root.resolve()


def test_unusual_folder_names_and_unfinished_lines(tmp_path):
    """Find worktrees beside one that is not UTF-8, and wait for whole log lines.

    Parameters: tmp_path - private folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root, named = _repository_with_worktrees(tmp_path)
    odd = tmp_path / os.fsdecode(b"caf\xe9")
    _git(root, "worktree", "add", "-b", "odd", str(odd))
    skill = tmp_path / "demo_feat-tabs"
    _git(root, "worktree", "add", "-b", "tabs", str(skill))
    resolver = ReviewWorktreeResolver()
    titled = dict(token="c", kind="claude", project_path=str(root), review_window_title=f"Add tabs - {skill.name} [2]")
    assert resolver.resolve(titled) == skill
    log = tmp_path / "codex" / "sessions" / f"rollout-{SESSION_ID}.jsonl"
    log.parent.mkdir(parents=True)
    agent = dict(token="x", kind="codex", project_path=str(root), codex_home=str(tmp_path / "codex"),
                 runtime_session_id=SESSION_ID)
    line = _tool_call(odd)
    log.write_text(_tool_call(named) + line[:-1])
    assert resolver.resolve(agent) == named
    with log.open("a") as stream:
        stream.write("\n")
    assert resolver.resolve(agent) == odd
    log.write_text(_tool_call(named))
    assert resolver.resolve(agent) == named
    sessions = build_review_sessions(
        [dict(agent, project_path=str(odd))], tmux_sessions=["m"], resolve_project_path=resolver.resolve,
        registry=[dict(id="r", kind="codex", project_path=str(odd), tmux_name="m")])
    assert sessions[0].source_project_path == str(odd) and sessions[0].project_name == odd.name
    print(None)
