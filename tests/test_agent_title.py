"""Tests for the shared AI agent-title sanitizer and its notes-mode re-export."""

import pytest

from src.notes.agent_title import (
    ACC_MAIN_CHECKOUT_WORKTREE_LABEL,
    is_agent_title,
    sanitize_agent_title,
    split_acc_title,
)


@pytest.mark.parametrize("worktree", [
    "claude_feat-commit-graph",
    "codex-account-2_fix-completion-without-history",
    "phrase_automation_fix-codex-account-2-claude-recovery",
    "agent_command_center_docs-session-recovery",
])
def test_skill_worktree_titles_keep_the_session_link(worktree):
    """ACC publishes skill-layout basenames without the legacy wt marker."""
    from src.notes.agent_worktree_sessions import parse_session_title

    title = f"GitHub commit graph - {worktree} [↑1 ↓2]"
    assert is_agent_title(title)
    assert split_acc_title(title) == ("GitHub commit graph", None, worktree)
    record = parse_session_title("acc-claude-8bbec361e8a1", title)
    assert record is not None
    assert record.worktree == worktree


@pytest.mark.parametrize("suffix", ["random-slug", "claude_feat-", "claude_feat-two words", "../claude_feat-graph"])
def test_worktree_layout_validation_rejects_prose_and_paths(suffix):
    assert not is_agent_title(f"Some prose - {suffix}")


def test_acc_shape_drops_project_and_keeps_linked_worktree():
    assert (
        sanitize_agent_title("Align done toast - phrase_automation - pa-wt-feat-toast")
        == "Align done toast - pa-wt-feat-toast"
    )


def test_main_checkout_titles_collapse_to_ai_summary():
    assert ACC_MAIN_CHECKOUT_WORKTREE_LABEL == "no worktree"
    assert (
        sanitize_agent_title("🪟Align done toast - phrase_automation - no worktree")
        == "Align done toast"
    )
    assert (
        sanitize_agent_title("Align done toast - phrase_automation - phrase_automation")
        == "Align done toast"
    )


def test_legacy_dot_shape_and_plain_prose():
    assert (
        sanitize_agent_title("Align task · phrase_automation · feat/align")
        == "Align task"
    )
    assert sanitize_agent_title("  refactor  the   notifier  ") == "refactor the notifier"


def test_notes_mode_reexports_the_shared_sanitizer():
    """The notes UI must keep importing the very same helper (no fork)."""
    from src.hotkey import notes_mode

    assert notes_mode.sanitize_agent_title is sanitize_agent_title
    assert (
        notes_mode.ACC_MAIN_CHECKOUT_WORKTREE_LABEL
        == ACC_MAIN_CHECKOUT_WORKTREE_LABEL
    )


def test_is_agent_title_accepts_the_published_acc_shapes():
    """Both ACC title forms are storable as a note's AI task summary."""
    assert is_agent_title(
        "Ignore apostrophe input - linux_configuration_setup - "
        "linux_configuration_setup-wt-feat-kitty-apostrophe-filter"
    )
    assert is_agent_title("User greeting - mk - no worktree")
    assert is_agent_title("🪟Align task · phrase_automation · feature/align-task")


def test_projectless_acc_titles_are_storable_and_sanitized():
    """Current ACC titles retain their worktree link without a project field."""
    title = "Fix broken desktop - linux_workspaces_setup-wt-fix-app-monitor-pins"

    assert is_agent_title(title)
    assert sanitize_agent_title(title) == title
    assert is_agent_title("User greeting - no worktree")
    assert sanitize_agent_title("User greeting - no worktree") == "User greeting"


def test_is_agent_title_rejects_plain_shell_window_titles():
    """An untitled pane must never overwrite a note's AI summary.

    Regression: panes reporting ``bash`` were persisted verbatim on notes,
    replacing the real summary and its worktree link.
    """
    assert not is_agent_title("bash")
    assert not is_agent_title("shell")
    assert not is_agent_title("")
    assert not is_agent_title("   ")
    # Hyphenated prose is not ACC's three-field shape either.
    assert not is_agent_title("some - random prose - with spaces")
    assert not is_agent_title("some prose - random-slug")
