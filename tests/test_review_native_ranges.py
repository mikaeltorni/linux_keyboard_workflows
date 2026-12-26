"""Resolve worktrees and task ranges with unusual names and histories."""

import os
import subprocess

from src.code_review.models import LocalRange
from src.code_review.repository import GitReviewRepository, local_range


def git(root, *arguments):
    """Run Git in a test repository.
    Parameters: root - checkout; arguments - operands.
    Returns: standard output without the final newline.
    """
    print(f"{root=} {arguments=}")
    result = subprocess.run(["git", "-C", str(root), *arguments], check=True, capture_output=True, text=True).stdout.strip()
    print(result)
    return result


def commit(root, name):
    """Add one file in its own commit.
    Parameters: root - checkout; name - file.
    Returns: new commit.
    """
    print(f"{root=} {name=}")
    (root / name).write_text(name)
    git(root, "add", name)
    git(root, "commit", "-m", f"feat: {name}")
    result = git(root, "rev-parse", "HEAD")
    print(result)
    return result


def test_worktrees_and_ranges(tmp_path):
    """Find odd, detached and deleted checkouts, and task starts before and after merges.
    Parameters: tmp_path - private folder.
    Returns: None.
    """
    print(f"{tmp_path=}")
    main, task = tmp_path / "main", tmp_path / os.fsdecode(b"task\xe9\nline")
    main.mkdir()
    git(main, "init", "-b", "master")
    git(main, "config", "user.name", "Test")
    git(main, "config", "user.email", "test@example.com")
    start = commit(main, "start")
    git(main, "worktree", "add", "-b", "feature/task", str(task))
    git(main, "worktree", "add", "--detach", str(tmp_path / "loose"))
    git(main, "worktree", "add", "-b", "gone", str(tmp_path / "gone"))
    (tmp_path / "gone").rename(tmp_path / "elsewhere")
    repository = GitReviewRepository()
    worktrees = tuple(repository.list_worktrees(task))
    # Git promises only that the main checkout is first.
    assert (worktrees[0].path, worktrees[0].branch) == (main, "master")
    assert {(item.path, item.branch) for item in worktrees[1:]} == {
        (task, "feature/task"), (tmp_path / "loose", "detached"), (tmp_path / "gone", "gone"),
    }

    first = commit(task, "one")
    commit(main, "other")
    assert repository._completion_base(task, "feature/task", worktrees) == start
    git(main, "merge", "--no-ff", "-m", "merge one", "feature/task")
    assert repository._completion_base(task, "feature/task", worktrees) == start
    commit(task, "two")
    git(main, "merge", "--no-ff", "-m", "merge two", "feature/task")
    assert repository._completion_base(task, "feature/task", worktrees) == start

    before = git(main, "rev-parse", "HEAD~1")
    head = git(task, "rev-parse", "HEAD")
    git(main, "update-ref", "refs/remotes/origin/master", "master")
    assert repository._published_primary_ref(task, "master", head) == "refs/remotes/origin/master"
    published = repository._published_task_review(task, "feature/task", head, "refs/remotes/origin/master")
    assert published.review_base == before
    assert [file.path for file in published.files] == ["two"]
    assert first != head
    git(main, "update-ref", "refs/remotes/fork/master", "master")
    assert repository._published_primary_ref(task, "master", head) == ""
    print(None)


def test_primary_checkout_starts_at_its_upstream(tmp_path):
    """Use HEAD without an upstream, and the upstream when there is one.
    Parameters: tmp_path - private folder.
    Returns: None.
    """
    print(f"{tmp_path=}")
    git(tmp_path, "init", "-b", "master")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "user.email", "test@example.com")
    start, head = commit(tmp_path, "one"), commit(tmp_path, "two")
    repository = GitReviewRepository()
    worktrees = tuple(repository.list_worktrees(tmp_path))
    assert repository._completion_base(tmp_path, "master", worktrees) == head
    git(tmp_path, "branch", "base", start)
    git(tmp_path, "branch", "--set-upstream-to", "base")
    assert repository._completion_base(tmp_path, "master", worktrees) == start
    print(None)


def test_local_range_needs_a_linked_checkout_with_commits(tmp_path):
    """Pin only the commits made since a linked task branch was created.

    Parameters: tmp_path - private folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    main, task = tmp_path / "app", tmp_path / os.fsdecode(b"task\xe9")
    main.mkdir()
    git(main, "init", "-b", "master")
    git(main, "config", "user.name", "Test")
    git(main, "config", "user.email", "test@example.com")
    start = commit(main, "start")
    git(main, "worktree", "add", "-b", "feature/task", str(task))
    assert local_range(str(task)) is None
    commit(task, "one")
    head = commit(task, "two")
    assert local_range(str(task)) == LocalRange(str(task), "app", "feature/task", start, head, 2)
    assert local_range(str(main)) is None and local_range(str(tmp_path / "gone")) is None
    git(task, "checkout", "--detach")
    assert local_range(str(task)) is None
    git(task, "checkout", "feature/task")
    git(task, "reflog", "expire", "--expire=all", "feature/task")
    assert local_range(str(task)) is None
    print(None)
