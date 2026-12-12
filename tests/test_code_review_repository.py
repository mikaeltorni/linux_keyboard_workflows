"""Git worktree and unified-diff tests for the code-review feature."""

from __future__ import annotations

import subprocess

import pytest

from src.code_review.models import DiffFile, DiffLine
from src.code_review.repository import GitReviewRepository, WorktreeChangedError


def _git(path, *args: str) -> str:
    """Run one isolated Git command and return stdout."""
    return subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _committed_repository(tmp_path):
    """Create a repository with one committed text file."""
    root = tmp_path / "demo"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Review Test")
    _git(root, "config", "user.email", "review@example.invalid")
    (root / "app.py").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
    _git(root, "add", "app.py")
    _git(root, "commit", "-m", "test: seed repository")
    return root


def test_load_diff_includes_context_line_numbers_and_untracked_files(tmp_path):
    root = _committed_repository(tmp_path)
    (root / "app.py").write_text("one\nTWO\nthree\nfour\nfive\n", encoding="utf-8")
    (root / "new.txt").write_text("alpha\nbeta\n", encoding="utf-8")

    workspace = GitReviewRepository().load_workspace(root)

    assert workspace.root == root.resolve()
    assert workspace.branch == "main"
    assert [file.path for file in workspace.files] == ["app.py", "new.txt"]
    app = workspace.files[0]
    assert app.additions == 2
    assert app.deletions == 1
    assert any(
        line.kind == "removed" and line.old_line == 2 and line.new_line is None and line.text == "two"
        for line in app.lines
    )
    assert any(
        line.kind == "added" and line.old_line is None and line.new_line == 2 and line.text == "TWO"
        for line in app.lines
    )
    assert any(
        line.kind == "context" and line.old_line == 3 and line.new_line == 3 and line.text == "three"
        for line in app.lines
    )
    new_file = workspace.files[1]
    assert new_file.status == "untracked"
    assert [(line.kind, line.new_line, line.text) for line in new_file.lines if line.kind == "added"] == [
        ("added", 1, "alpha"),
        ("added", 2, "beta"),
    ]


@pytest.mark.parametrize("staged", [False, True], ids=["unstaged", "staged"])
@pytest.mark.parametrize(
    "content,deletions,binary",
    [
        pytest.param(b"old report line\n" * 80, 80, False, id="markdown"),
        pytest.param(b"", 0, False, id="empty"),
        pytest.param(b"\x00binary report", 0, True, id="binary"),
    ],
)
def test_deleted_file_is_one_notice_with_original_change_counts(
    tmp_path, staged, content, deletions, binary
):
    """Real Git deletions become one display row, including files without hunks."""
    root = _committed_repository(tmp_path)
    report = root / "reports" / "ignore.md"
    report.parent.mkdir()
    report.write_bytes(content)
    _git(root, "add", "reports/ignore.md")
    _git(root, "commit", "-m", "test: seed report")
    report.unlink()
    if staged:
        _git(root, "add", "-u")

    assert GitReviewRepository().load_workspace(root).files == (
        DiffFile(
            "reports/ignore.md",
            "reports/ignore.md",
            "deleted",
            (DiffLine("deleted", "FILE DELETED — THIS FILE DOES NOT EXIST ANYMORE.", None, None),),
            additions=0,
            deletions=deletions,
            binary=binary,
        ),
    )


def test_empty_existing_file_keeps_its_removed_line_diff(tmp_path):
    """Removing all contents is still a modification when the file exists."""
    root = _committed_repository(tmp_path)
    (root / "app.py").write_text("", encoding="utf-8")

    file = GitReviewRepository().load_workspace(root).files[0]

    assert file.status == "modified"
    assert [line.text for line in file.lines if line.kind == "removed"] == [
        "one", "two", "three", "four"
    ]


def test_load_unpushed_workspace_reviews_upstream_to_head(tmp_path):
    root = _committed_repository(tmp_path)
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", str(remote))
    _git(root, "remote", "add", "origin", str(remote))
    base = _git(root, "rev-parse", "HEAD").strip()
    _git(root, "update-ref", "refs/remotes/origin/main", base)
    _git(root, "config", "branch.main.remote", "origin")
    _git(root, "config", "branch.main.merge", "refs/heads/main")
    (root / "app.py").write_text("one\ntwo\nHEAD change\n", encoding="utf-8")
    _git(root, "add", "app.py")
    _git(root, "commit", "-m", "feat: unpushed change")

    workspace = GitReviewRepository().load_unpushed_workspace(root)

    assert workspace.root == root.resolve()
    assert workspace.branch == "main"
    assert [item.path for item in workspace.files] == ["app.py"]
    assert any(line.text == "HEAD change" for line in workspace.files[0].lines)
    assert workspace.snapshot


def test_load_unpushed_workspace_reviews_selected_inactive_branch(tmp_path):
    """The branch picker reviews that branch's committed diff, not checked-out HEAD."""
    root = _committed_repository(tmp_path)
    base = _git(root, "rev-parse", "HEAD").strip()
    _git(root, "switch", "-c", "feature/other")
    (root / "app.py").write_text("one\nbranch-specific change\n", encoding="utf-8")
    _git(root, "add", "app.py")
    _git(root, "commit", "-m", "feat: branch-specific change")
    _git(root, "switch", "main")

    workspace = GitReviewRepository().load_unpushed_workspace(
        root, branch="feature/other", base_ref=base
    )

    assert workspace.branch == "feature/other"
    assert [item.path for item in workspace.files] == ["app.py"]
    assert any(
        line.text == "branch-specific change"
        for line in workspace.files[0].lines
    )


def test_load_completion_workspace_combines_branch_commits_and_dirty_changes(tmp_path):
    root = _committed_repository(tmp_path)
    feature = tmp_path / "demo-feature"
    _git(root, "worktree", "add", "-b", "feature/review-finish", str(feature))
    (feature / "app.py").write_text("one\ncommitted task line\n", encoding="utf-8")
    _git(feature, "add", "app.py")
    _git(feature, "commit", "-m", "feat: committed task line")
    (feature / "app.py").write_text(
        "one\ncommitted task line\ndirty task line\n", encoding="utf-8"
    )

    workspace = GitReviewRepository().load_completion_workspace(feature)

    assert workspace.branch == "feature/review-finish"
    assert [item.path for item in workspace.files] == ["app.py"]
    shown = [line.text for line in workspace.files[0].lines]
    assert "committed task line" in shown
    assert "dirty task line" in shown
    assert workspace.snapshot


def test_load_completion_workspace_keeps_features_across_repeated_merges(tmp_path):
    root = _committed_repository(tmp_path)
    feature = tmp_path / "demo-feature"
    branch = "feature/review-finish"
    _git(root, "worktree", "add", "-b", branch, str(feature))
    (feature / "app.py").write_text("one\nfirst feature\n", encoding="utf-8")
    _git(feature, "add", "app.py")
    _git(feature, "commit", "-m", "feat: first feature")
    _git(root, "merge", "--no-ff", branch, "-m", f"Merge {branch}: first feature")
    (feature / "app.py").write_text(
        "one\nfirst feature\nsecond feature\n", encoding="utf-8"
    )
    _git(feature, "add", "app.py")
    _git(feature, "commit", "-m", "feat: second feature")
    repository = GitReviewRepository()

    before_second_merge = repository.load_completion_workspace(feature)
    _git(root, "merge", "--no-ff", branch, "-m", f"Merge {branch}: second feature")
    after_second_merge = repository.load_completion_workspace(feature)

    for workspace in (before_second_merge, after_second_merge):
        shown = [line.text for line in workspace.files[0].lines]
        assert "first feature" in shown
        assert "second feature" in shown


def test_list_worktrees_keeps_exact_paths_and_branches(tmp_path):
    root = _committed_repository(tmp_path)
    sibling = tmp_path / "demo-feature"
    _git(root, "worktree", "add", "-b", "feature/demo", str(sibling))

    worktrees = GitReviewRepository().list_worktrees(sibling)

    assert [(item.path, item.branch) for item in worktrees] == [
        (root.resolve(), "main"),
        (sibling.resolve(), "feature/demo"),
    ]


def test_load_diff_keeps_binary_and_mode_only_files(tmp_path):
    root = _committed_repository(tmp_path)
    binary = root / "image.bin"
    binary.write_bytes(b"before\x00data")
    executable = root / "run.sh"
    executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    _git(root, "add", "image.bin", "run.sh")
    _git(root, "commit", "-m", "test: add binary and script")
    binary.write_bytes(b"after\x00data")
    executable.chmod(0o755)

    files = GitReviewRepository().load_workspace(root).files

    assert [(item.path, item.binary) for item in files] == [
        ("image.bin", True),
        ("run.sh", False),
    ]


def test_commit_all_stages_every_change_and_uses_generated_subject(tmp_path):
    root = _committed_repository(tmp_path)
    (root / "app.py").write_text("changed\n", encoding="utf-8")
    (root / "extra.txt").write_text("new\n", encoding="utf-8")

    commit = GitReviewRepository().commit_all(root, "feat(review): accept worktree changes")

    assert commit == _git(root, "rev-parse", "HEAD").strip()
    assert _git(root, "log", "-1", "--pretty=%s").strip() == "feat(review): accept worktree changes"
    assert _git(root, "status", "--porcelain") == ""


def test_commit_all_refuses_changes_made_after_review_snapshot(tmp_path):
    root = _committed_repository(tmp_path)
    (root / "app.py").write_text("reviewed\n", encoding="utf-8")
    repository = GitReviewRepository()
    reviewed = repository.load_workspace(root)
    (root / "app.py").write_text("changed after review\n", encoding="utf-8")

    with pytest.raises(WorktreeChangedError, match="changed during review"):
        repository.commit_all(
            root,
            "feat(review): reject stale review",
            expected_snapshot=reviewed.snapshot,
        )

    assert _git(root, "log", "-1", "--pretty=%s").strip() == "test: seed repository"


def test_review_snapshot_is_stable_when_existing_changes_are_staged(tmp_path):
    root = _committed_repository(tmp_path)
    (root / "app.py").write_text("reviewed\n", encoding="utf-8")
    (root / "new.txt").write_text("new\n", encoding="utf-8")
    repository = GitReviewRepository()
    before = repository.snapshot(root)

    _git(root, "add", "--all")

    assert repository.snapshot(root) == before


def test_untracked_symlink_reviews_link_target_without_reading_external_contents(tmp_path):
    root = _committed_repository(tmp_path)
    outside = tmp_path / "external-secret.txt"
    outside.write_text("do-not-send-this-secret\n", encoding="utf-8")
    link = root / "external-link"
    link.symlink_to(outside)
    repository = GitReviewRepository()

    workspace = repository.load_workspace(root)
    prompt_diff = repository.diff_for_commit_message(root)

    assert workspace.files[0].path == "external-link"
    assert [line.text for line in workspace.files[0].lines if line.kind == "added"] == [
        str(outside)
    ]
    assert "new file mode 120000" in prompt_diff
    assert "do-not-send-this-secret" not in prompt_diff


def test_completion_review_includes_task_changes_with_generic_merge_subjects(tmp_path):
    """Review all task commits delivered by ordinary merge subjects.

    Parameters: tmp_path - isolated repository directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root = _committed_repository(tmp_path)
    feature = tmp_path / "demo-feature"
    branch = "fix/example"
    _git(root, "worktree", "add", "-b", branch, str(feature))
    (feature / "app.py").write_text("task code\n", encoding="utf-8")
    _git(feature, "add", "app.py")
    _git(feature, "commit", "-m", "fix: task code")
    (root / "unrelated.md").write_text("other work\n", encoding="utf-8")
    _git(root, "add", "unrelated.md")
    _git(root, "commit", "-m", "docs: unrelated work")
    _git(root, "merge", "--no-ff", branch, "-m", "merge: task code")
    (feature / "README.md").write_text("task documentation\n", encoding="utf-8")
    _git(feature, "add", "README.md")
    _git(feature, "commit", "-m", "docs: task documentation")
    _git(root, "merge", "--no-ff", branch, "-m", "merge: task documentation")

    workspace = GitReviewRepository().load_completion_workspace(feature)

    assert {item.path for item in workspace.files} == {"app.py", "README.md"}
    print(None)


def test_task_completion_skips_published_history_and_untracked_scratch(tmp_path):
    """Review remaining task changes and leave scratch files out of acceptance.

    Parameters: tmp_path - isolated Git checkout and linked task worktree.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root = _committed_repository(tmp_path)
    feature = tmp_path / "linked-task"
    _git(root, "worktree", "add", "-b", "task", str(feature))
    (feature / "prior.txt").write_text("already published\n")
    _git(feature, "add", "prior.txt")
    _git(feature, "commit", "-m", "feat: prior task")
    _git(root, "merge", "--no-ff", "task")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    (feature / "current.txt").write_text("current task\n")
    scratch = feature / "tmp" / "render.png"
    scratch.parent.mkdir()
    scratch.write_bytes(b"test artifact")
    repository = GitReviewRepository()
    workspace = repository.load_completion_workspace(feature)
    assert [file.path for file in workspace.files] == ["current.txt"]
    assert "tmp/render.png" not in repository.diff_for_commit_message(feature)
    repository.commit_all(feature, "fix: accept current task", expected_snapshot=workspace.snapshot)
    assert _git(feature, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines() == ["current.txt"]
    assert scratch.is_file()
    print(None)


def test_published_task_keeps_its_integration_diff_available(tmp_path):
    """Recover only the task patch when its branch incorporated unrelated primary work.

    Parameters: tmp_path - isolated primary repository and published task checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root = _committed_repository(tmp_path)
    feature = tmp_path / "linked-task"
    _git(root, "worktree", "add", "-b", "task", str(feature))
    (feature / "task.txt").write_text("task content\n")
    _git(feature, "add", "task.txt")
    _git(feature, "commit", "-m", "feat: task change")
    (root / "unrelated.txt").write_text("other content\n")
    _git(root, "add", "unrelated.txt")
    _git(root, "commit", "-m", "feat: unrelated change")
    _git(feature, "merge", "--no-edit", "main")
    _git(root, "merge", "--no-ff", "task")
    repository = GitReviewRepository()

    _git(root, "update-ref", "refs/remotes/origin/task", "task")
    outgoing = repository.load_completion_workspace(feature)
    assert [file.path for file in outgoing.files] == ["task.txt"]

    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    published = repository.load_completion_workspace(feature)
    assert published.files == ()
    assert published.published_ref == "origin/main"
    assert [file.path for file in published.published_files] == ["task.txt"]
    assert any(line.text == "task content" for line in published.published_files[0].lines)
    fresh = tmp_path / "fresh"
    _git(root, "worktree", "add", "-b", "fresh", str(fresh), "task")
    checkout_from_published_task = repository.load_completion_workspace(fresh)
    assert checkout_from_published_task.files == checkout_from_published_task.published_files == ()
    assert not checkout_from_published_task.published_ref
    print(None)


@pytest.mark.parametrize("with_reflog", [True, False])
def test_fast_forward_published_diff_requires_task_history(tmp_path, with_reflog):
    """Use a provable task boundary and report publication even without one.

    Parameters: tmp_path - isolated Git checkout; with_reflog - whether the task commits are recorded.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} with_reflog={with_reflog}")
    root = _committed_repository(tmp_path)
    feature = tmp_path / "linked-task"
    _git(root, "worktree", "add", "-b", "task", str(feature))
    (feature / "task.txt").write_text("one\n")
    _git(feature, "add", "task.txt")
    _git(feature, "commit", "-m", "feat: task change")
    (feature / "docs.txt").write_text("two\n")
    _git(feature, "add", "docs.txt")
    _git(feature, "commit", "-m", "docs: task")
    _git(root, "merge", "--ff-only", "task")
    if not with_reflog:
        _git(root, "reflog", "expire", "--expire=all", "task")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")

    workspace = GitReviewRepository().load_completion_workspace(feature)

    assert workspace.files == ()
    assert workspace.published_ref == "origin/main"
    assert [file.path for file in workspace.published_files] == (
        ["docs.txt", "task.txt"] if with_reflog else []
    )
    print(None)
