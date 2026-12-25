"""Reviews of file names and contents that Git reports in unusual ways."""

import os
import subprocess

import pytest

from src.code_review.repository import GitReviewError, GitReviewRepository


def _git(root, *args: str) -> None:
    """Run Git in a test checkout.

    Parameters: root - checkout; args - Git operands.
    Returns: None.
    """
    print(f"root={root} args={args}")
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=t@example.com", *args],
        check=True, capture_output=True,
    )
    print(None)


@pytest.fixture
def checkout(tmp_path):
    """Create a checkout with one commit.

    Parameters: tmp_path - test directory.
    Returns: checkout path.
    """
    print(f"tmp_path={tmp_path}")
    _git(tmp_path, "init", "-b", "main")
    (tmp_path / "käyttö.txt").write_text("before\n")
    (tmp_path / "query.sql").write_text("-- old note\nselect 1;\n")
    (tmp_path / "latin.txt").write_bytes(b"caf\xe9\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "base")
    print(tmp_path)
    return tmp_path


def test_review_reads_unusual_names_and_text(checkout):
    """Show accented names, SQL comments and text that is not UTF-8.

    Parameters: checkout - test checkout.
    Returns: None.
    """
    print(f"checkout={checkout}")
    (checkout / "käyttö.txt").write_text("after\n")
    (checkout / "query.sql").write_text("select 1;\n")
    (checkout / "latin.txt").write_bytes(b"caf\xe9s\n")
    undecodable = os.fsdecode(b"raw\xff.txt")
    (checkout / undecodable).write_text("new\n")
    files = {file.path: file for file in GitReviewRepository().load_workspace(checkout).files}
    assert set(files) == {"käyttö.txt", "query.sql", "latin.txt", undecodable}
    assert files["query.sql"].old_path == "query.sql"
    assert files["query.sql"].deletions == 1
    assert files["query.sql"].lines[1].text == "-- old note"
    assert files["latin.txt"].lines[2].text == "caf\ufffds"
    print(None)


def test_review_shows_a_nested_repository(checkout):
    """List an untracked repository instead of failing to read it as a file.

    Parameters: checkout - test checkout.
    Returns: None.
    """
    print(f"checkout={checkout}")
    nested = checkout / "nested"
    nested.mkdir()
    _git(nested, "init")
    (nested / "file").write_text("x")
    _git(nested, "add", "-A")
    _git(nested, "commit", "-m", "inner")
    workspace = GitReviewRepository().load_workspace(checkout)
    assert [(file.path, file.binary) for file in workspace.files] == [("nested/", True)]
    print(None)


def test_review_explains_a_missing_repository(tmp_path):
    """Report Git's own message.

    Parameters: tmp_path - directory without a repository.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    with pytest.raises(GitReviewError, match="not a git repository"):
        GitReviewRepository().snapshot(tmp_path)
    print(None)
