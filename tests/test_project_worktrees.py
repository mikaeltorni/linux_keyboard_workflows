"""Tests for the shared Git worktree record reader."""

from __future__ import annotations

from pathlib import Path
from subprocess import CompletedProcess

from src.notes.project_worktrees import (
    WorktreeRecord,
    list_worktree_records,
    parse_worktree_records,
)


def test_parse_worktree_records_extracts_paths_and_branches() -> None:
    porcelain = (
        "worktree /repo/main\n"
        "HEAD 1111111111111111111111111111111111111111\n"
        "branch refs/heads/master\n"
        "\n"
        "worktree /repo/wt-a\n"
        "HEAD 2222222222222222222222222222222222222222\n"
        "branch refs/heads/feat/a\n"
        "\n"
        "worktree /repo/wt-detached\n"
        "HEAD 3333333333333333333333333333333333333333\n"
        "detached\n"
    )

    assert parse_worktree_records(porcelain) == [
        WorktreeRecord(path="/repo/main", branch="master"),
        WorktreeRecord(path="/repo/wt-a", branch="feat/a"),
        WorktreeRecord(path="/repo/wt-detached", branch=None),
    ]


def test_parse_worktree_records_ignores_lines_before_first_worktree() -> None:
    assert parse_worktree_records(
        "HEAD ignored\n"
        "branch refs/heads/nope\n"
        "worktree /repo/main\n"
        "branch refs/heads/master\n"
        "bare\n"
    ) == [WorktreeRecord(path="/repo/main", branch="master")]


def test_list_worktree_records_returns_git_records(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    porcelain = (
        f"worktree {repo}\nbranch refs/heads/master\n\n"
        f"worktree {tmp_path / 'wt'}\nbranch refs/heads/feature\n"
    )
    calls: list[list[str]] = []

    def runner(command, **kwargs):
        calls.append(command)
        return CompletedProcess(command, 0, stdout=porcelain, stderr="")

    assert list_worktree_records(repo, runner=runner) == [
        WorktreeRecord(path=str(repo), branch="master"),
        WorktreeRecord(path=str(tmp_path / "wt"), branch="feature"),
    ]
    assert calls == [["git", "worktree", "list", "--porcelain"]]


def test_list_worktree_records_ignores_pathless_and_non_git_inputs(tmp_path: Path) -> None:
    assert list_worktree_records(None) == []
    assert list_worktree_records("  ") == []
    assert list_worktree_records(tmp_path / "plain") == []
