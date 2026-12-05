"""Tests for parsing ACC tmux window titles into worktree assignments."""

from __future__ import annotations

from src.notes.agent_worktree_sessions import (
    AgentWorktreeSessionCache,
    parse_session_title,
    sessions_by_worktree,
    worktree_name_from_title,
    worktree_sessions,
)


def test_parse_title_splits_description_project_and_worktree() -> None:
    record = parse_session_title(
        "acc-claude-1e44", "Add worktree diff rows - phrase automation - wt-feat"
    )
    assert record is not None
    assert record.harness == "claude"
    assert record.description == "Add worktree diff rows"
    assert record.project == "phrase automation"
    assert record.worktree == "wt-feat"


def test_parse_title_keeps_dashes_inside_the_description() -> None:
    record = parse_session_title(
        "acc-codex-9f01", "Fix A - then B - phrase automation - wt-fix"
    )
    assert record is not None
    assert record.description == "Fix A - then B"
    assert record.worktree == "wt-fix"


def test_parse_projectless_title_keeps_worktree_assignment() -> None:
    """Current ACC titles omit project but still identify the exact worktree."""
    record = parse_session_title(
        "acc-codex-9f01",
        "Fix broken desktop - linux_workspaces_setup-wt-fix-app-monitor-pins",
    )

    assert record is not None
    assert record.description == "Fix broken desktop"
    assert record.project == ""
    assert record.worktree == "linux_workspaces_setup-wt-fix-app-monitor-pins"


def test_no_worktree_sessions_report_none() -> None:
    record = parse_session_title(
        "acc-claude-1e44", "Live checkout work - phrase automation - no worktree"
    )
    assert record is not None
    assert record.worktree is None


def test_run_markers_are_stripped_from_the_worktree_name() -> None:
    record = parse_session_title(
        "acc-grok-77", "Task - phrase automation - wt-feat [run 4]"
    )
    assert record is not None
    assert record.worktree == "wt-feat"


def test_non_acc_titles_are_ignored() -> None:
    assert parse_session_title("acc-claude-1e44", "shell") is None
    assert parse_session_title("acc-claude-1e44", "monitor - pane") is None


def test_worktree_sessions_returns_sorted_records() -> None:
    titles = {
        "acc-codex-2": "B - proj - wt-b",
        "acc-claude-1": "A - proj - wt-a",
        "acc-claude-3": "plain",
    }
    records = worktree_sessions(lambda: titles)
    assert [record.session for record in records] == ["acc-claude-1", "acc-codex-2"]


def test_worktree_sessions_tolerates_missing_tmux() -> None:
    assert worktree_sessions(lambda: None) == ()


def test_grouping_drops_live_checkout_sessions() -> None:
    records = worktree_sessions(
        lambda: {
            "acc-claude-1": "A - proj - wt-a",
            "acc-codex-2": "B - proj - wt-a",
            "acc-grok-3": "C - proj - no worktree",
        }
    )
    grouped = sessions_by_worktree(records)
    assert set(grouped) == {"wt-a"}
    assert [record.harness for record in grouped["wt-a"]] == ["claude", "codex"]


def test_cache_serves_a_cold_read_then_reuses_it() -> None:
    calls: list[int] = []

    def lister() -> dict[str, str]:
        calls.append(1)
        return {"acc-claude-1": "A - proj - wt-a"}

    cache = AgentWorktreeSessionCache(ttl_seconds=60.0, lister=lister)
    first = cache.snapshot()
    second = cache.snapshot()
    assert len(calls) == 1
    assert first == second
    assert cache.by_worktree()["wt-a"][0].description == "A"


def test_worktree_name_from_title_reads_a_stored_launch_title():
    title = "Commit indicator - phrase_automation - phrase_automation-wt-feat-badge"
    assert worktree_name_from_title(title) == "phrase_automation-wt-feat-badge"


def test_worktree_name_from_projectless_title_reads_stored_launch_title():
    title = "Fix broken desktop - linux_workspaces_setup-wt-fix-app-monitor-pins"
    assert worktree_name_from_title(title) == (
        "linux_workspaces_setup-wt-fix-app-monitor-pins"
    )


def test_worktree_name_from_title_drops_run_markers_and_live_checkouts():
    assert worktree_name_from_title("Task - proj - proj-wt-x [run 4]") == "proj-wt-x"
    assert worktree_name_from_title("Task - proj - no worktree") is None


def test_worktree_name_from_title_ignores_titles_that_are_not_acc_titles():
    assert worktree_name_from_title(None) is None
    assert worktree_name_from_title("   ") is None
    assert worktree_name_from_title("just a task description") is None
