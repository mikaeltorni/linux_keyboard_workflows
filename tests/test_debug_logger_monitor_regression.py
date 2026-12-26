"""Regressions for resolver metadata passed through the public monitor logger."""

from datetime import datetime, timezone
from pathlib import Path

from src.code_review.sessions import ReviewWorktreeResolver
from src.debug_logger import DebugLogger
from tests.agent_monitor_harness import make_runner
from tests.test_code_review_worktree_resolver import _repository_with_worktrees


def test_monitor_poll_logs_resolver_source_metadata(tmp_path):
    """Complete a real monitor poll when resolver metadata is named source.

    Parameters: tmp_path - isolated repositories, monitor state and log sink.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root, worktree = _repository_with_worktrees(tmp_path)
    agent = {
        "token": "claude",
        "kind": "claude",
        "project_path": str(root),
        "review_window_title": f"Improve code generation - demo - {worktree.name}",
    }
    registry = [{
        "id": "row-1", "kind": "claude", "project_path": str(root), "tmux_name": "acc-demo",
    }]
    log_path = tmp_path / "logs" / "monitor.log"
    logger = DebugLogger(log_path=log_path, console_output=False)
    resolver = ReviewWorktreeResolver(logger=logger)
    runner = make_runner(
        list_tmux_sessions=lambda: ["acc-demo"],
        list_tmux_window_titles=lambda: {"acc-demo": agent["review_window_title"]},
        read_state=lambda: {"agents": {agent["token"]: agent}},
        read_registry=lambda: registry,
        state_dir=tmp_path / "state",
        logger=logger,
        review_worktree_resolver=resolver,
    )

    result = runner.poll_once(now=datetime(2026, 12, 26, 18, 50, tzinfo=timezone.utc))

    assert result == {}
    sessions = runner.get_review_sessions()
    assert len(sessions) == 1
    assert Path(sessions[0].project_path) == worktree.resolve()
    log_text = log_path.read_text(encoding="utf-8")
    assert "[code_review/sessions.py:worktree_resolved]" in log_text
    assert "token=claude" in log_text
    assert "source=title" in log_text
    assert f"worktree_path={worktree.resolve()}" in log_text
    print(None)


def test_info_preserves_keyword_label_and_accepts_source_metadata(tmp_path, capsys):
    """Keep the keyword label form and allow metadata named source.

    Parameters: tmp_path - isolated log sink; capsys - captured console streams.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} capsys={type(capsys).__name__}")
    log_path = tmp_path / "logs" / "forms.log"
    logger = DebugLogger(log_path=log_path)

    logger.info(source="keyword_label", value=1)
    logger.info("positional_label", source="metadata", value=2)

    captured = capsys.readouterr()
    assert "[keyword_label] value: 1" in captured.out
    assert "[positional_label] source: metadata | value: 2" in captured.out
    log_text = log_path.read_text(encoding="utf-8")
    assert "[keyword_label] | value=1" in log_text
    assert "[positional_label] | source=metadata | value=2" in log_text
    print(None)


def test_info_without_console_keeps_stdout_clear(tmp_path, capsys):
    """Keep machine-readable stdout clear when console messages are disabled.

    Parameters: tmp_path - isolated log sink; capsys - captured console streams.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} capsys={type(capsys).__name__}")
    log_path = tmp_path / "logs" / "quiet.log"
    logger = DebugLogger(log_path=log_path, console_output=False)
    capsys.readouterr()

    logger.info("file_only", source="metadata")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "[file_only] | source=metadata" in log_path.read_text(encoding="utf-8")
    print(None)
