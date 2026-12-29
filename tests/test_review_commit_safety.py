"""Commit and decline reviewed files in temporary repositories without losing work."""

import os
from pathlib import Path
import subprocess

import pytest

from src.code_review.editor_changes import Snapshot
from src.code_review.models import DiffFile, ReviewWorkspace
from src.code_review.repository import GitReviewError, GitReviewRepository, WorktreeChangedError

ODD = os.fsdecode(b"caf\xe9 *.txt")


def git(root, *arguments, check=True):
    """Run Git in a test repository.
    Parameters: root - checkout; arguments - operands; check - fail on an error.
    Returns: standard output as bytes.
    """
    print(f"{root=} {arguments=} {check=}")
    result = subprocess.run(["git", "-C", str(root), *arguments], check=check, capture_output=True).stdout
    print(f"{result=}")
    return result


@pytest.fixture
def repo(tmp_path):
    """Create a repository with text, binary and oddly named files.
    Parameters: tmp_path - private folder.
    Returns: checkout path.
    """
    print(f"{tmp_path=}")
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "master")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.com")
    (root / "text.txt").write_text("one\ntwo\nthree\n")
    (root / "image.bin").write_bytes(bytes(range(256)))
    (root / ODD).write_text("odd\n")
    (root / "caf other.txt").write_text("other\n")
    git(root, "add", "-A")
    git(root, "commit", "-m", "chore: start")
    print(root)
    return root


def review(root, base):
    """Describe the committed range from a base to the current commit.
    Parameters: root - checkout; base - first commit.
    Returns: workspace and loaded snapshot.
    """
    print(f"{root=} {base=}")
    head = git(root, "rev-parse", "HEAD").decode().strip()
    workspace = ReviewWorkspace(root=root, branch="master", files=(), worktrees=(), snapshot=f"{base}:{head}", review_base=base)
    result = workspace, Snapshot(root=root, branch="master", head=head, tree="")
    print(f"{result=}")
    return result


def head_of(root):
    """Read the current commit.
    Parameters: root - checkout.
    Returns: full object ID.
    """
    print(f"{root=}")
    result = git(root, "rev-parse", "HEAD").decode().strip()
    print(result)
    return result


def test_commit_keeps_rename_binary_and_odd_names(repo):
    """Commit every kind of change, exactly as on disk.
    Parameters: repo - checkout.
    Returns: None.
    """
    print(f"{repo=}")
    (repo / "text.txt").rename(repo / "moved.txt")
    (repo / "image.bin").write_bytes(b"\0\xff\0")
    (repo / ODD).write_text("changed\n")
    (repo / os.fsdecode(b"new\xff")).write_bytes(b"\0new")
    review_repo = GitReviewRepository()
    commit = review_repo.commit_all(repo, "feat: all kinds", expected_snapshot=review_repo.snapshot(repo))
    assert commit == head_of(repo)
    assert git(repo, "status", "--porcelain") == b""
    names = set(git(repo, "ls-tree", "-z", "--name-only", "HEAD").split(b"\0")) - {b""}
    assert names == {b"moved.txt", b"image.bin", b"caf\xe9 *.txt", b"caf other.txt", b"new\xff"}
    assert git(repo, "show", "HEAD:image.bin") == b"\0\xff\0"
    print(None)


def test_commit_refuses_later_edits_and_bad_subjects(repo):
    """Leave files, index and history alone when the review is stale or the subject is wrong.
    Parameters: repo - checkout.
    Returns: None.
    """
    print(f"{repo=}")
    review_repo, before = GitReviewRepository(), head_of(repo)
    (repo / "text.txt").write_text("reviewed\n")
    seen = review_repo.snapshot(repo)
    (repo / "text.txt").write_text("later\n")
    with pytest.raises(WorktreeChangedError):
        review_repo.commit_all(repo, "fix: stale", expected_snapshot=seen)
    for subject in ("", "no type", "fix: two\nlines", "fix: " + "x" * 101, "fix: two  spaces"):
        with pytest.raises(GitReviewError, match="conventional"):
            review_repo.commit_all(repo, subject)
    assert head_of(repo) == before
    assert git(repo, "diff", "--cached") == b""
    assert (repo / "text.txt").read_text() == "later\n"
    print(None)


def test_commit_refuses_conflict_marks_until_resolved(repo):
    """Keep an unresolved merge open, then finish it.
    Parameters: repo - checkout.
    Returns: None.
    """
    print(f"{repo=}")
    git(repo, "checkout", "-b", "side")
    (repo / "text.txt").write_text("side\n")
    git(repo, "commit", "-am", "feat: side")
    git(repo, "checkout", "master")
    (repo / "text.txt").write_text("master\n")
    git(repo, "commit", "-am", "feat: master")
    git(repo, "merge", "side", check=False)
    before = head_of(repo)
    with pytest.raises(GitReviewError, match="text.txt still has a merge conflict"):
        GitReviewRepository().commit_all(repo, "fix: merge")
    assert head_of(repo) == before
    assert git(repo, "ls-files", "--unmerged")
    (repo / "text.txt").write_text("both\n")
    GitReviewRepository().commit_all(repo, "fix: merge")
    assert len(git(repo, "rev-list", "--parents", "-1", "HEAD").split()) == 3
    print(None)


@pytest.mark.parametrize("ignore_rule", [None, "tmp/\n", "/tmp/\n", "tmp\n"])
def test_linked_worktree_leaves_scratch_files_out(repo, tmp_path, ignore_rule):
    """Keep new files in tmp/ out of the commit and on disk, whether tmp is gitignored or not.
    Parameters: repo - checkout; tmp_path - private folder; ignore_rule - optional .gitignore entry for tmp.
    Returns: None.
    """
    print(f"{repo=} {tmp_path=} {ignore_rule=}")
    if ignore_rule is not None:
        (repo / ".gitignore").write_text(ignore_rule)
        git(repo, "add", ".gitignore")
        git(repo, "commit", "-m", "chore: ignore tmp")
    linked = tmp_path / "linked"
    git(repo, "worktree", "add", "-b", "task", str(linked))
    (linked / "tmp").mkdir()
    (linked / "tmp/notes").write_text("scratch")
    (linked / "new.txt").write_text("new")
    (linked / "odd *.txt").write_text("glob")
    review_repo = GitReviewRepository()
    review_repo.commit_all(linked, "feat: new file", expected_snapshot=review_repo.snapshot(linked))
    committed = set(git(linked, "show", "--name-only", "--format=", "-z", "HEAD").split(b"\0")) - {b""}
    assert committed == {b"new.txt", b"odd *.txt"}
    assert (linked / "tmp/notes").read_text() == "scratch"
    if ignore_rule is not None:
        assert git(linked, "status", "--porcelain") == b""
    print(None)


def test_linked_worktree_commits_staged_symlink_and_tracked_tmp_with_ignored_tmp(repo, tmp_path):
    """Commit staged symlinks and tracked tmp/ updates when tmp/ is gitignored, and reject ignored-only worktrees.
    Parameters: repo - checkout; tmp_path - private folder.
    Returns: None.
    """
    print(f"{repo=} {tmp_path=}")
    (repo / ".gitignore").write_text("tmp/\ntarget/\n")
    (repo / "tmp").mkdir()
    (repo / "tmp/tracked.txt").write_text("before\n")
    git(repo, "add", ".gitignore")
    git(repo, "add", "-f", "tmp/tracked.txt")
    git(repo, "commit", "-m", "chore: seed gitignore and tracked tmp")
    linked = tmp_path / "linked"
    git(repo, "worktree", "add", "-b", "task-staged", str(linked))
    (linked / "tmp/scratch.txt").write_text("scratch")
    review_repo = GitReviewRepository()
    before = head_of(linked)
    with pytest.raises(GitReviewError, match="no changes to commit"):
        review_repo.commit_all(linked, "fix: nothing to commit", expected_snapshot=review_repo.snapshot(linked))
    assert head_of(linked) == before
    assert (linked / "tmp/scratch.txt").read_text() == "scratch"
    (linked / "target").symlink_to(tmp_path / "shared-target")
    git(linked, "add", "target")
    (linked / "tmp/tracked.txt").write_text("after\n")
    review_repo.commit_all(linked, "fix: accept staged link", expected_snapshot=review_repo.snapshot(linked))
    committed = set(git(linked, "show", "--name-only", "--format=", "-z", "HEAD").split(b"\0")) - {b""}
    assert committed == {b"target", b"tmp/tracked.txt"}
    assert (linked / "tmp/scratch.txt").read_text() == "scratch"
    assert git(linked, "status", "--porcelain") == b""
    print(None)


@pytest.mark.parametrize("kind", ["text", "binary", "rename", "odd"])
def test_decline_reverses_only_the_file(repo, kind):
    """Reverse one file and keep staged and unstaged work in others.
    Parameters: repo - checkout; kind - sort of change.
    Returns: None.
    """
    print(f"{repo=} {kind=}")
    base = head_of(repo)
    old = {"text": "text.txt", "binary": "image.bin", "rename": "text.txt", "odd": ODD}[kind]
    new = "moved.txt" if kind == "rename" else old
    original = (repo / old).read_bytes()
    if kind == "rename":
        git(repo, "mv", old, new)
    else:
        (repo / old).write_bytes(b"\0changed" if kind == "binary" else b"changed\n")
    git(repo, "commit", "-am", "feat: change")
    workspace, before = review(repo, base)
    (repo / "caf other.txt").write_text("staged\n")
    git(repo, "add", "caf other.txt")
    (repo / "untracked").write_text("mine")
    GitReviewRepository().decline(workspace, before, DiffFile(path=new, old_path=old, status="renamed" if kind == "rename" else "modified", lines=()))
    assert (repo / old).read_bytes() == original
    assert kind != "rename" or not (repo / new).exists()
    assert git(repo, "diff", base, "HEAD") == b""
    assert git(repo, "status", "--porcelain") == b'M  "caf other.txt"\n?? untracked\n'
    print(None)


@pytest.mark.parametrize("problem", ["local edit", "new commit", "hook"])
def test_decline_failure_changes_nothing(repo, problem):
    """Keep the file and history when declining is refused.
    Parameters: repo - checkout; problem - cause of the refusal.
    Returns: None.
    """
    print(f"{repo=} {problem=}")
    base = head_of(repo)
    (repo / "text.txt").write_text("changed\n")
    git(repo, "commit", "-am", "feat: change")
    workspace, before = review(repo, base)
    if problem == "local edit":
        (repo / "text.txt").write_text("mine\n")
    elif problem == "new commit":
        git(repo, "commit", "--allow-empty", "-m", "chore: more")
    else:
        hook = Path(repo, ".git/hooks/pre-commit")
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
    head, status, text = head_of(repo), git(repo, "status", "--porcelain"), (repo / "text.txt").read_text()
    with pytest.raises(GitReviewError):
        GitReviewRepository().decline(workspace, before, DiffFile(path="text.txt", old_path="text.txt", status="modified", lines=()))
    assert (head_of(repo), git(repo, "status", "--porcelain"), (repo / "text.txt").read_text()) == (head, status, text)
    print(None)
