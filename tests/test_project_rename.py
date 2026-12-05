"""Deterministic repository-wide project rename tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

from src.notes.project_rename import ProjectRenameService


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run Git in a temporary test repository and require success."""
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _repo(tmp_path: Path, *, branch: str = "main") -> Path:
    """Create a locally configured repository with one baseline commit."""
    repo = tmp_path / "old-name"
    repo.mkdir()
    _git(repo, "init", "-b", branch)
    _git(repo, "config", "user.name", "Rename Test")
    _git(repo, "config", "user.email", "rename@example.invalid")
    (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (repo / "README.md").write_text("old-name docs\n", encoding="utf-8")
    _git(repo, "add", ".gitignore", "README.md")
    _git(repo, "commit", "-m", "chore: baseline")
    return repo


def test_rename_rewrites_tracked_and_untracked_nonignored_files_in_one_commit(tmp_path):
    """Git's candidate list governs replacement; ignored/.git content is untouched."""
    repo = _repo(tmp_path)
    (repo / "config.toml").write_text(
        'name = "old-name"\ncopy = "old-name"\n', encoding="utf-8"
    )
    (repo / "ignored.txt").write_text("old-name ignored\n", encoding="utf-8")
    git_marker = repo / ".git" / "rename-marker"
    git_marker.write_text("old-name internal\n", encoding="utf-8")
    before = int(_git(repo, "rev-list", "--count", "HEAD").stdout.strip())

    result = ProjectRenameService().rename(repo, "new-name")

    assert result.success is True
    assert result.status == "renamed"
    assert result.files_changed == 2
    assert result.replacements == 3
    renamed = tmp_path / "new-name"
    assert result.new_path == str(renamed)
    assert not repo.exists()
    assert (renamed / "README.md").read_text(encoding="utf-8") == "new-name docs\n"
    assert (renamed / "config.toml").read_text(encoding="utf-8") == (
        'name = "new-name"\ncopy = "new-name"\n'
    )
    assert (renamed / "ignored.txt").read_text(encoding="utf-8") == "old-name ignored\n"
    assert (renamed / ".git" / "rename-marker").read_text(encoding="utf-8") == "old-name internal\n"
    assert int(_git(renamed, "rev-list", "--count", "HEAD").stdout.strip()) == before + 1
    changed = _git(renamed, "show", "--pretty=format:", "--name-only", "HEAD").stdout
    assert set(changed.split()) == {"README.md", "config.toml"}
    assert _git(renamed, "log", "-1", "--pretty=%s").stdout.strip() == (
        "refactor: rename repository old-name to new-name"
    )
    assert _git(renamed, "status", "--porcelain").stdout == ""


def test_rename_rejects_modified_tracked_files_and_non_primary_branch(tmp_path):
    """Existing tracked work and feature branches are never folded into the commit."""
    repo = _repo(tmp_path, branch="master")
    service = ProjectRenameService()
    (repo / "README.md").write_text("old-name dirty\n", encoding="utf-8")

    dirty = service.rename(repo, "new-name")

    assert dirty.success is False
    assert dirty.status == "dirty_repo"
    assert _git(repo, "rev-list", "--count", "HEAD").stdout.strip() == "1"

    _git(repo, "restore", "README.md")
    _git(repo, "switch", "-c", "feature/topic")
    wrong_branch = service.rename(repo, "new-name")

    assert wrong_branch.success is False
    assert wrong_branch.status == "not_primary_branch"
    assert wrong_branch.primary_branch == "master"
    assert _git(repo, "rev-list", "--count", "HEAD").stdout.strip() == "1"


def test_rename_rejects_repo_without_main_or_master(tmp_path):
    """A feature branch cannot stand in as the primary branch by default."""
    repo = _repo(tmp_path, branch="feature/only")

    result = ProjectRenameService().rename(repo, "new-name")

    assert result.status == "not_primary_branch"
    assert not (tmp_path / "new-name").exists()
    assert _git(repo, "rev-list", "--count", "HEAD").stdout.strip() == "1"

def test_rename_without_exact_references_still_moves_repo_with_one_commit(tmp_path):
    """The directory itself can be renamed when no file mentions its name."""
    repo = _repo(tmp_path)
    (repo / "README.md").write_text("unrelated docs\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "docs: unrelated")

    result = ProjectRenameService().rename(repo, "new-name")

    assert result.success is True
    assert result.files_changed == 0
    assert result.replacements == 0
    assert _git(tmp_path / "new-name", "rev-list", "--count", "HEAD").stdout.strip() == "3"
    assert _git(tmp_path / "new-name", "status", "--porcelain").stdout == ""


def test_rename_restores_files_and_index_when_commit_is_rejected(tmp_path):
    """A failed commit leaves both tracked and untracked inputs as they began."""
    repo = _repo(tmp_path)
    untracked = repo / "local.txt"
    untracked.write_text("old-name local\n", encoding="utf-8")

    def reject_commit(command, **kwargs):
        """Delegate every Git call except the commit boundary under test."""
        if "commit" in command:
            return subprocess.CompletedProcess(command, 1, b"", b"commit rejected")
        return subprocess.run(command, **kwargs)

    result = ProjectRenameService(runner=reject_commit).rename(repo, "new-name")

    assert result.success is False
    assert result.status == "commit_error"
    assert (repo / "README.md").read_text(encoding="utf-8") == "old-name docs\n"
    assert untracked.read_text(encoding="utf-8") == "old-name local\n"
    assert _git(repo, "diff", "--cached", "--name-only").stdout == ""
    assert _git(repo, "rev-list", "--count", "HEAD").stdout.strip() == "1"


def test_rename_repairs_existing_linked_worktree(tmp_path):
    """Moving the main checkout must leave every linked worktree usable."""
    repo = _repo(tmp_path)
    linked = tmp_path / "linked-feature"
    _git(repo, "worktree", "add", "-b", "feature/test", str(linked))

    result = ProjectRenameService().rename(repo, "new-name")

    assert result.success is True
    assert _git(linked, "status", "--porcelain").stdout == ""
    assert _git(linked, "rev-parse", "--git-common-dir").stdout.strip().startswith(
        str(tmp_path / "new-name" / ".git")
    )
    assert _git(tmp_path / "new-name", "status", "--porcelain").stdout == ""
    assert str(linked) in _git(tmp_path / "new-name", "worktree", "list", "--porcelain").stdout


def test_rename_rejects_existing_destination_and_invalid_directory_name(tmp_path):
    """Never overwrite a sibling path or let the new name escape the parent."""
    repo = _repo(tmp_path)
    (tmp_path / "new-name").mkdir()
    service = ProjectRenameService()

    assert service.rename(repo, "new-name").status == "target_exists"
    assert service.rename(repo, "../elsewhere").status == "invalid_name"
    assert _git(repo, "rev-list", "--count", "HEAD").stdout.strip() == "1"
    assert (repo / "README.md").read_text(encoding="utf-8") == "old-name docs\n"
