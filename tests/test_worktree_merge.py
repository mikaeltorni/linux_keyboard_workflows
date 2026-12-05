"""Real-git tests for merging a repository's primary branch into a worktree.

Uses the same tmp_path repository style as ``test_worktree_behind``: the merge
math is verified against Git's own answer rather than hardcoded SHAs, and the
function under test is the shipped helper (not a reimplementation).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from src.notes.worktree_behind import compute_behind_count
from src.notes.worktree_merge import (
    STATUS_ALREADY_UP_TO_DATE,
    STATUS_CONFLICT,
    STATUS_FAILED,
    STATUS_MERGED,
    conflict_fix_prompt,
    merge_primary_into_worktree,
)


def _git(cwd: Path, *args: str) -> str:
    """Run a real git command in ``cwd`` and return stripped stdout."""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    """Create a real git repo with one base commit on its default branch."""
    repo = tmp_path / "main"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "README.md").write_text("base\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "base")
    return repo


def _add_worktree(repo: Path, name: str) -> Path:
    """Add a linked worktree on a new branch cut from the current primary tip."""
    wt = repo.parent / name
    _git(repo, "worktree", "add", "-b", f"feat/{name}", str(wt))
    return wt


def _commit(checkout: Path, name: str, *, filename: str | None = None, text: str = "x\n") -> None:
    """Add one commit to ``checkout``."""
    path = checkout / (filename or f"{name}.txt")
    path.write_text(text)
    _git(checkout, "add", "-A")
    _git(checkout, "commit", "-m", name)


def _unmerged_files(checkout: Path) -> list[str]:
    """Return Git's unmerged path list for ``checkout``."""
    raw = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=U"],
        cwd=checkout,
        check=False,
        capture_output=True,
        text=True,
    ).stdout
    return [line.strip() for line in raw.splitlines() if line.strip()]


def _has_merge_head(checkout: Path) -> bool:
    """Return whether Git reports an in-progress merge in ``checkout``."""
    result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
        cwd=checkout,
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and bool(result.stdout.strip())


def test_merge_none_for_missing_or_blank_path():
    result = merge_primary_into_worktree(None)
    assert result.status == STATUS_FAILED
    result = merge_primary_into_worktree("")
    assert result.status == STATUS_FAILED
    result = merge_primary_into_worktree("   ")
    assert result.status == STATUS_FAILED


def test_merge_fails_for_non_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    result = merge_primary_into_worktree(plain)
    assert result.status == STATUS_FAILED
    assert result.worktree_path


def test_already_up_to_date_is_success_not_conflict(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "fresh")
    assert compute_behind_count(wt) == 0
    result = merge_primary_into_worktree(wt)
    assert result.status == STATUS_ALREADY_UP_TO_DATE
    assert result.primary_branch
    assert compute_behind_count(wt) == 0
    assert not _has_merge_head(wt)
    assert _unmerged_files(wt) == []


def test_clean_merge_brings_worktree_level_with_primary(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "lagging")
    for index in range(3):
        _commit(repo, f"primary-{index}")
    assert compute_behind_count(wt) == 3
    result = merge_primary_into_worktree(wt)
    assert result.status == STATUS_MERGED
    assert result.primary_branch
    assert compute_behind_count(wt) == 0
    assert not _has_merge_head(wt)
    listed = _git(wt, "rev-list", "--count", f"HEAD..{result.primary_branch}")
    assert listed == "0"


def test_conflicting_edits_leave_the_worktree_conflicted(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "clash")
    (wt / "README.md").write_text("worktree side\n")
    _git(wt, "add", "README.md")
    _git(wt, "commit", "-m", "worktree edit")
    (repo / "README.md").write_text("primary side\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "primary edit")
    result = merge_primary_into_worktree(wt)
    assert result.status == STATUS_CONFLICT
    assert result.status != STATUS_MERGED
    assert "README.md" in result.conflicted_files
    assert _has_merge_head(wt)
    assert "README.md" in _unmerged_files(wt)
    prompt = conflict_fix_prompt(result)
    assert "conflict" in prompt.lower()
    assert str(wt.resolve()) in prompt
    assert "README.md" in prompt


def test_dirty_tree_is_failure_not_success_or_conflict(tmp_path):
    repo = _init_repo(tmp_path)
    wt = _add_worktree(repo, "dirty")
    _commit(repo, "primary-0", filename="README.md", text="primary rewrite\n")
    (wt / "README.md").write_text("uncommitted local\n")
    result = merge_primary_into_worktree(wt)
    assert result.status == STATUS_FAILED
    assert result.conflicted_files == ()
    assert not _has_merge_head(wt)
    assert compute_behind_count(wt) == 1


def test_primary_checkout_is_already_up_to_date(tmp_path):
    repo = _init_repo(tmp_path)
    _add_worktree(repo, "other")
    _commit(repo, "primary-0")
    result = merge_primary_into_worktree(repo)
    assert result.status == STATUS_ALREADY_UP_TO_DATE
    assert compute_behind_count(repo) == 0
