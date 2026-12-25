"""Tests for test_notes_help: git scenarios (moved from tests/test_notes_help.py)."""
from __future__ import annotations

from tests.test_notes_help_support import *  # noqa: F401,F403
from tests.test_notes_help_support import _COLUMNS  # noqa: F401



def test_git_section_documents_worktree_master_merge():
    """O / Shift+O merge primary/master into in-progress worktrees."""
    git = next(section for section in HELP_SECTIONS if section.title == "GIT")
    by_key = {entry.keys: entry.action.lower() for entry in git.entries}
    assert "O" in by_key
    assert "Shift+O" in by_key
    assert "merge" in by_key["O"]
    assert "primary" in by_key["O"] or "master" in by_key["O"]
    assert "worktree" in by_key["O"]
    assert "merge" in by_key["Shift+O"]
    assert "primary" in by_key["Shift+O"] or "master" in by_key["Shift+O"]
    assert "in-progress" in by_key["Shift+O"] or "every" in by_key["Shift+O"]




def test_git_section_documents_unpushed_overview():
    git = next(section for section in HELP_SECTIONS if section.title == "GIT")
    assert any(entry.keys == "Ctrl+Shift+U" and "unpushed" in entry.action for entry in git.entries)




def test_git_section_documents_direct_push_and_manual_review_controls():
    """The catalog documents direct hotkeys and retained manual review controls."""
    git = next(section for section in HELP_SECTIONS if section.title == "GIT")
    by_key = {entry.keys: entry.action for entry in git.entries}
    action = by_key["Ctrl+Shift+P"]
    private_action = by_key["Ctrl+Alt+P"]
    assert "instantly" in action
    assert "current branch" in action
    assert "Enter" not in action
    assert "instantly" in private_action
    assert "current branch" in private_action
    assert "verified-private" in private_action
    assert "page" in by_key["  PgUp/PgDn"]
    assert "hunk" in by_key["  PgUp/PgDn"]
    assert "file" in by_key["  Alt+←/→"]
    assert "hold" in by_key["  ↑/↓"]
    assert "check" in by_key["  →"]
    assert "pages" in by_key["  →"]
    assert "finish" in by_key["  Enter"]
    assert "push" in by_key["  Enter"]
    assert "without moving" in by_key["  P (side menu)"]
    assert "without Git review" in by_key["  Enter (no Git history)"]
    assert "checked" in by_key["  Enter"]


def test_review_skip_describes_both_entry_points():
    """Document the explicit push confirmation after skipping.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    git = next(section for section in HELP_SECTIONS if section.title == "GIT")
    entry = next(item for item in git.entries if item.keys.strip() == "Left Alt+Enter (review)")
    assert "confirm push" in entry.action
    skip = next(item for item in git.entries if item.keys == "Ctrl+→ (review)")
    assert "worktree" in skip.action and "without checking" in skip.action
    print(None)
