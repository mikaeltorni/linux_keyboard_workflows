"""Check edits saved during a review: separating, approving and committing them."""

import os
import subprocess

import pytest

from src.code_review import editor_changes as edits
from src.code_review.repository import GitReviewError, WorktreeChangedError

ODD = os.fsdecode(b"caf\xe9 *.txt")


def git(root, *arguments):
    """Run Git in a test repository.
    Parameters: root - checkout; arguments - operands.
    Returns: standard output as bytes.
    """
    print(f"{root=} {arguments=}")
    result = subprocess.run(["git", *arguments], cwd=root, check=True, capture_output=True).stdout
    print(f"{result=}")
    return result


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Create a repository with two files and an automatic commit message.
    Parameters: tmp_path - private folder; monkeypatch - replacement helper.
    Returns: checkout.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "master")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.com")
    (root / "text.txt").write_text("".join(f"line {number}\n" for number in range(30)))
    (root / ODD).write_text("odd\n")
    git(root, "add", "-A")
    git(root, "commit", "-m", "chore: start")
    monkeypatch.setattr(edits, "prompt_subject", lambda root, paths: "fix: edited")
    print(f"{root=}")
    return root


def change(root, old, new):
    """Replace one line of the text file.
    Parameters: root - checkout; old - present text; new - replacement.
    Returns: None.
    """
    print(f"{root=} {old=} {new=}")
    path = root / "text.txt"
    path.write_text(path.read_text().replace(old + "\n", new + "\n"))
    print(None)


def test_commits_only_the_edits(repo):
    """Leave earlier work, scratch files and other staged files out of the commit.
    Parameters: repo - checkout.
    Returns: None.
    """
    print(f"{repo=}")
    change(repo, "line 2", "earlier work")
    (repo / "staged.txt").write_text("staged\n")
    git(repo, "add", "staged.txt")
    before = edits.capture(repo)
    change(repo, "line 25", "edited")
    (repo / ODD).write_text("odd edited\n")
    (repo / os.fsdecode(b"new\xff.bin")).write_bytes(b"\0\xff")
    (repo / "tmp").mkdir()
    (repo / "tmp/scratch").write_text("scratch")
    found = edits.prepare(before, edits.capture(repo))
    assert len(found.files) == 3 and found.combined == ()
    edits.commit(found)
    names = set(git(repo, "show", "--format=", "--name-only", "-z", "HEAD").split(b"\0")) - {b""}
    assert names == {b"text.txt", b"caf\xe9 *.txt", b"new\xff.bin"}
    text = git(repo, "show", "HEAD:text.txt").decode()
    assert "edited\n" in text and "line 2\n" in text and "earlier work" not in text
    assert "earlier work" in (repo / "text.txt").read_text()
    assert git(repo, "diff", "--cached", "--name-only") == b"staged.txt\n"
    print(None)


def test_same_line_needs_a_combined_review(repo):
    """Show earlier work with the edit when both change one line.
    Parameters: repo - checkout.
    Returns: None.
    """
    print(f"{repo=}")
    change(repo, "line 2", "earlier work")
    before = edits.capture(repo)
    change(repo, "earlier work", "edited")
    found = edits.prepare(before, edits.capture(repo))
    assert [file.path for file in found.combined] == ["text.txt"]
    edits.commit(found)
    assert git(repo, "status", "--porcelain") == b""
    print(None)


def test_nothing_left_to_commit(repo):
    """Keep a review without a proposal when the user committed the edits already.
    Parameters: repo - checkout.
    Returns: None.
    """
    print(f"{repo=}")
    before = edits.capture(repo)
    change(repo, "line 2", "edited")
    git(repo, "commit", "-am", "fix: own commit")
    found = edits.prepare(before, edits.capture(repo))
    assert len(found.files) == 1 and found.proposal == "" and found.subject == ""
    print(None)


@pytest.mark.parametrize("problem", ["later edit", "staged version", "failing hook", "other branch"])
def test_refusals_change_nothing(repo, problem):
    """Commit nothing when the approved edits are no longer safe to commit.
    Parameters: repo - checkout; problem - cause of the refusal.
    Returns: None.
    """
    print(f"{repo=} {problem=}")
    before = edits.capture(repo)
    if problem == "staged version":
        change(repo, "line 2", "staged")
        git(repo, "add", "text.txt")
        change(repo, "staged", "line 2")
    change(repo, "line 25", "edited")
    if problem == "other branch":
        git(repo, "checkout", "-b", "other")
        with pytest.raises(GitReviewError, match="Switch back"):
            edits.prepare(before, edits.capture(repo))
        print(None)
        return
    found = edits.prepare(before, edits.capture(repo))
    if problem == "later edit":
        change(repo, "line 9", "later")
    if problem == "failing hook":
        hook = repo / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho refused >&2\nexit 1\n")
        hook.chmod(0o755)
    head, status = git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain")
    kind, text = {"later edit": (WorktreeChangedError, "changed again"), "staged version": (GitReviewError, "Unstage"),
                  "failing hook": (GitReviewError, "refused")}[problem]
    with pytest.raises(kind, match=text):
        edits.commit(found)
    assert (git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain")) == (head, status)
    print(None)


def test_cancelled_message_stops(repo, monkeypatch):
    """Return nothing when no commit message was given.
    Parameters: repo - checkout; monkeypatch - replacement helper.
    Returns: None.
    """
    print(f"{repo=} {monkeypatch=}")
    monkeypatch.setattr(edits, "prompt_subject", lambda root, paths: None)
    before = edits.capture(repo)
    change(repo, "line 2", "edited")
    assert edits.prepare(before, edits.capture(repo)) is None
    print(None)
