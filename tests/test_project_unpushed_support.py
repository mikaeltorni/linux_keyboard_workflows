"""Shared helpers for tests/test_project_unpushed_*.py (split from tests/test_project_unpushed.py)."""
from __future__ import annotations



import subprocess


import time


from pathlib import Path


from subprocess import CompletedProcess



import pytest



from src.notes.project_unpushed import (
    ProjectUnpushedCache,
    ProjectVisibilityCache,
    UnpushedCommit,
    UnpushedPushCandidate,
    build_local_branch_push_plan,
    build_unpushed_push_plan,
    classify_repo_visibility,
    compute_local_only_count,
    compute_off_main_count,
    compute_unpushed_count,
    format_public_push_preview,
    format_push_result_body,
    list_unpushed_commits,
    list_local_branch_push_targets,
    parse_github_slug,
    push_unpushed_repos,
    repo_display_identity,
    scan_unpushed_repos,
)


from src.overlay.notes_display import (
    PRIVATE_VIS_FG_MARKER,
    PRIVATE_VIS_TEXT_COLOR,
    PUBLIC_VIS_FG_MARKER,
    PUBLIC_VIS_TEXT_COLOR,
    UNKNOWN_VIS_FG_MARKER,
    format_visibility_indicator,
    notes_overlay_markup,
)




def _git_runner(
    *, branch="main", counts="0\t0", local_count="0", rev_list_ok=True
):
    """Fake subprocess runner returning canned git rev-parse/rev-list output."""

    def fake_run(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if "rev-parse" in command and "--abbrev-ref" in command:
            return CompletedProcess(command, 0, stdout=f"{branch}\n", stderr="")
        if "rev-list" in command and "--left-right" in command:
            if not rev_list_ok:
                return CompletedProcess(command, 1, stdout="", stderr="no upstream")
            return CompletedProcess(command, 0, stdout=f"{counts}\n", stderr="")
        if "rev-list" in command and "--count" in command:
            return CompletedProcess(command, 0, stdout=f"{local_count}\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="unknown")

    return fake_run




def _init_repo_with_upstream(tmp_path: Path, *, ahead: int = 0) -> Path:
    """Create a real git repo with a bare remote and optional unpushed commits.

    Args:
        tmp_path: Pytest temporary directory.
        ahead: Number of local commits not present on the remote.

    Returns:
        Path of the local clone.
    """
    bare = tmp_path / "remote.git"
    local = tmp_path / "local"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(local)], check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=local,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=local,
        check=True,
        capture_output=True,
    )
    # Empty initial commit so main exists on both sides.
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "base"],
        cwd=local,
        check=True,
        capture_output=True,
    )
    # Detect default branch name (main or master depending on git config).
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=local,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=local, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "update-ref", f"refs/remotes/origin/{branch}", base],
        cwd=local,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", f"branch.{branch}.remote", "origin"],
        cwd=local,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", f"branch.{branch}.merge", f"refs/heads/{branch}"],
        cwd=local,
        check=True,
        capture_output=True,
    )
    for index in range(ahead):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", f"ahead-{index + 1}"],
            cwd=local,
            check=True,
            capture_output=True,
        )
    return local




def _init_local_branch_repo(tmp_path: Path, *, branch: str = "side") -> Path:
    """Create local commits beside a stale-free remote-tracking default ref.

    All refs are written inside the fixture; the helper never runs ``git push``
    or contacts its placeholder GitHub remote.
    """
    repo = tmp_path / "branch-repo"
    repo.mkdir()
    subprocess.run(
        ["git", "init", "-b", "main", str(repo)], check=True, capture_output=True
    )
    for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid")):
        subprocess.run(
            ["git", "config", key, value], cwd=repo, check=True, capture_output=True
        )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "base"],
        cwd=repo, check=True, capture_output=True,
    )
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "remote", "add", "origin", "git@github.com:acme/branch-repo.git"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "update-ref", "refs/remotes/origin/main", base],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "-c", branch], cwd=repo, check=True, capture_output=True
    )
    return repo




def _visibility_only_runner(command, **kwargs):
    """Mark fixture remotes private while keeping Git local to the fixture."""
    if command[0] == "gh":
        return CompletedProcess(command, 0, stdout="PRIVATE\n", stderr="")
    return subprocess.run(command, **kwargs)




def _candidate(
    *,
    name="Demo",
    identity="acme/demo",
    path="/repos/demo",
    count=1,
    visibility="private",
    subjects=("feat one",),
):
    commits = tuple(
        UnpushedCommit(sha=f"sha{i}", subject=subject)
        for i, subject in enumerate(subjects)
    )
    return UnpushedPushCandidate(
        repo_path=path,
        project_name=name,
        identity=identity,
        count=count,
        visibility=visibility,
        commits=commits,
    )
