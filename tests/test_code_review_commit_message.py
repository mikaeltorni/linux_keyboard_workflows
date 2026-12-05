"""Tests for invoking the shared Kitty/OpenRouter Qwen commit generator."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from src.code_review.commit_message import CommitMessageError, OpenRouterCommitMessageGenerator


@dataclass
class _Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""


def test_generator_sends_diff_to_shared_cli_and_returns_subject(tmp_path):
    calls = []

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return _Result(0, "feat(review): add worktree code review\n")

    generator = OpenRouterCommitMessageGenerator(
        executable_resolver=lambda _name: "/usr/local/bin/kitty-terminal-description",
        runner=run,
    )

    subject = generator.generate(tmp_path, "diff --git a/a b/a\n+added")

    assert subject == "feat(review): add worktree code review"
    argv, kwargs = calls[0]
    assert argv == [
        "/usr/local/bin/kitty-terminal-description",
        "commit-message",
        "--project-path",
        str(tmp_path),
    ]
    assert kwargs["input"].startswith("diff --git")
    assert kwargs["timeout"] > 0


def test_generator_fails_closed_when_shared_cli_or_qwen_request_fails(tmp_path):
    missing = OpenRouterCommitMessageGenerator(executable_resolver=lambda _name: None)
    with pytest.raises(CommitMessageError, match="kitty-terminal-description"):
        missing.generate(tmp_path, "diff")

    failed = OpenRouterCommitMessageGenerator(
        executable_resolver=lambda _name: "/bin/tool",
        runner=lambda *_args, **_kwargs: _Result(2, stderr="no OPENROUTER_API_KEY"),
    )
    with pytest.raises(CommitMessageError, match="OPENROUTER_API_KEY"):
        failed.generate(tmp_path, "diff")
