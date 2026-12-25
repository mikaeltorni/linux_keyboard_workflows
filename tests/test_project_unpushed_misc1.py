"""Tests for test_project_unpushed: misc1 scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests import github_stub
from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _github_checkout, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



def test_scan_unpushed_repos_reports_details_without_mutating(tmp_path):
    """Positive local-only paths appear; unknown visibility stays explicit."""
    ahead = _init_repo_with_upstream(tmp_path, ahead=2)
    def runner(command, **kwargs):
        return subprocess.run(command, **kwargs)

    rows = scan_unpushed_repos([
        ("Example", str(ahead)), ("Duplicate", str(ahead)),
        ("Missing", str(tmp_path / "missing")),
    ], runner=runner)
    assert len(rows) == 1
    assert rows[0].name == "Example"
    assert rows[0].ahead == 2
    assert rows[0].behind == 0
    assert rows[0].visibility == "unknown"
    assert rows[0].branch and rows[0].upstream
    assert "ahead-2" in rows[0].latest
    assert rows[0].dirty is False




# --- visibility + commit list + plan ---


def test_parse_github_slug_ssh_and_https():
    assert (
        parse_github_slug("git@github.com:acme/widget.git") == "acme/widget"
    )
    assert (
        parse_github_slug("https://github.com/acme/widget.git") == "acme/widget"
    )
    assert parse_github_slug("https://gitlab.com/acme/widget.git") is None
    assert parse_github_slug("") is None




def test_classify_repo_visibility_private_public_unknown(tmp_path):
    """Trust only a clear answer from GitHub; a failure is never private.

    Parameters: tmp_path - test folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    for rules, expected in (
        ("*=PRIVATE", "private"),
        ("*=PUBLIC", "public"),
        ("*=INTERNAL", "unknown"),
        ("*=", "unknown"),
        ("", "unknown"),
    ):
        github_stub.set_visibility(rules)
        assert classify_repo_visibility(tmp_path) == expected, rules
    github_stub.set_visibility("*=PRIVATE")
    assert classify_repo_visibility(None) == "unknown"
    assert classify_repo_visibility(tmp_path / "missing") == "unknown"
    print(None)


def test_list_unpushed_commits_real_repo(tmp_path):
    local = _init_repo_with_upstream(tmp_path, ahead=2)
    commits = list_unpushed_commits(local)
    assert len(commits) == 2
    subjects = [c.subject for c in commits]
    assert subjects == ["ahead-1", "ahead-2"]
    assert all(c.sha for c in commits)




def test_list_unpushed_commits_empty_when_synced(tmp_path):
    local = _init_repo_with_upstream(tmp_path, ahead=0)
    assert list_unpushed_commits(local) == []




def test_repo_display_identity_prefers_github_slug(tmp_path):
    """Name a project after GitHub when possible, otherwise after its folder.

    Parameters: tmp_path - test folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    repo = _github_checkout(tmp_path / "checkout", "git@github.com:acme/demo.git")
    assert repo_display_identity(repo) == "acme/demo"
    other = _github_checkout(tmp_path / "other", "https://gitlab.com/acme/demo.git")
    assert repo_display_identity(other) == "other"
    assert repo_display_identity(tmp_path / "missing") == str(tmp_path / "missing")
    print(None)


@pytest.mark.parametrize("primary", ["main", "master"])
def test_primary_local_only_count_excludes_side_branches(tmp_path, primary):
    """Count only local primary commits not present in any remote ref.

    Parameters: tmp_path - isolated directory; primary - conventional branch name.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, primary={primary}")
    from src.notes.project_unpushed import compute_primary_local_only_count

    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (
        ("init", "-b", primary),
        ("config", "user.name", "Test"),
        ("config", "user.email", "test@example.invalid"),
        ("commit", "--allow-empty", "-m", "base"),
        ("update-ref", "refs/remotes/upstream/release", "HEAD"),
        ("commit", "--allow-empty", "-m", "primary"),
        ("switch", "-c", "side"),
        ("commit", "--allow-empty", "-m", "side"),
    ):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    assert compute_primary_local_only_count(repo) == 1
    assert compute_local_only_count(repo) == 2
    subprocess.run(["git", "branch", "-D", primary], cwd=repo, check=True, capture_output=True)
    assert compute_primary_local_only_count(repo) is None
    assert compute_primary_local_only_count(tmp_path) is None
    print(None)
