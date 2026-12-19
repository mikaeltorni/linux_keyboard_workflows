"""Tests for test_project_unpushed: misc1 scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _git_runner, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



def test_scan_unpushed_repos_reports_details_without_mutating(tmp_path):
    """Positive local-only paths appear; unknown visibility stays explicit."""
    ahead = _init_repo_with_upstream(tmp_path, ahead=2)
    def runner(command, **kwargs):
        if command[0] == "gh":
            return CompletedProcess(command, 1, stdout="", stderr="offline")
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
    repo = tmp_path / "repo"
    repo.mkdir()

    def vis_runner(visibility: str, *, ok: bool = True):
        def fake(
            command,
            *,
            cwd=None,
            text=None,
            capture_output=None,
            check=None,
            timeout=None,
        ):
            assert "gh" in command and "repo" in command and "view" in command
            if not ok:
                return CompletedProcess(command, 1, stdout="", stderr="fail")
            return CompletedProcess(command, 0, stdout=f"{visibility}\n", stderr="")

        return fake

    assert (
        classify_repo_visibility(repo, runner=vis_runner("PRIVATE")) == "private"
    )
    assert (
        classify_repo_visibility(repo, runner=vis_runner("PUBLIC")) == "public"
    )
    assert (
        classify_repo_visibility(repo, runner=vis_runner("INTERNAL")) == "unknown"
    )
    assert (
        classify_repo_visibility(repo, runner=vis_runner("", ok=False)) == "unknown"
    )
    assert classify_repo_visibility(None) == "unknown"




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
    repo = tmp_path / "checkout"
    repo.mkdir()

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if "remote" in command and "get-url" in command:
            return CompletedProcess(
                command, 0, stdout="git@github.com:acme/demo.git\n", stderr=""
            )
        return CompletedProcess(command, 1, stdout="", stderr="")

    assert repo_display_identity(repo, runner=runner) == "acme/demo"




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
