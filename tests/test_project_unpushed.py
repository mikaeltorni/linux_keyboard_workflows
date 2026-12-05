"""Tests for per-project unpushed counts and push planning helpers."""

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


def test_local_only_count_includes_inactive_local_branch(tmp_path):
    """The display count includes local-only commits outside checked-out HEAD."""
    local = _init_repo_with_upstream(tmp_path)
    current_branch = subprocess.run(
        ["git", "branch", "--show-current"], cwd=local, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "switch", "-c", "local-only"], cwd=local, check=True,
        capture_output=True,
    )
    for subject in ("side-1", "side-2"):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", subject],
            cwd=local, check=True, capture_output=True,
        )
    subprocess.run(
        ["git", "switch", current_branch], cwd=local, check=True,
        capture_output=True,
    )

    assert compute_unpushed_count(local) == 0
    assert compute_local_only_count(local) == 2
    assert ProjectUnpushedCache().get(local) == 2

    def runner(command, **kwargs):
        if command[0] == "gh":
            return CompletedProcess(command, 1, stdout="", stderr="offline")
        return subprocess.run(command, **kwargs)

    rows = scan_unpushed_repos([("Example", str(local))], runner=runner)
    assert len(rows) == 1
    assert rows[0].ahead == 2
    assert rows[0].branch == current_branch
    assert rows[0].upstream.endswith(current_branch)
    assert "side-2" in rows[0].latest


def test_local_only_count_and_scan_include_repo_without_remote(tmp_path):
    """A repository without an upstream still exposes local branch commits."""
    repo = tmp_path / "standalone"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=repo,
        check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"], cwd=repo,
        check=True, capture_output=True,
    )
    for subject in ("standalone-1", "standalone-2"):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", subject], cwd=repo,
            check=True, capture_output=True,
        )

    assert compute_unpushed_count(repo) is None
    assert compute_local_only_count(repo) == 2
    rows = scan_unpushed_repos([("Standalone", str(repo))])
    assert len(rows) == 1
    assert rows[0].ahead == 2
    assert rows[0].upstream == "(none)"
    assert "standalone-2" in rows[0].latest


def test_off_main_count_uses_unique_commits_against_main_and_master(tmp_path):
    """Feature commits are counted once, even when several refs reach them."""
    repo = _init_local_branch_repo(tmp_path)
    for subject in ("side-one", "side-two"):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", subject],
            cwd=repo, check=True, capture_output=True,
        )
    subprocess.run(
        ["git", "branch", "side-alias"], cwd=repo, check=True,
        capture_output=True,
    )
    assert compute_off_main_count(repo) == 2

    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    assert compute_off_main_count(repo) == 2
    subprocess.run(
        ["git", "merge", "--ff-only", "side"], cwd=repo, check=True,
        capture_output=True,
    )
    assert compute_off_main_count(repo) == 0


def test_off_main_count_supports_master_and_omits_unknown_default(tmp_path):
    repo = tmp_path / "master-only"
    repo.mkdir()
    subprocess.run(
        ["git", "init", "-b", "master", str(repo)], check=True,
        capture_output=True,
    )
    for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid")):
        subprocess.run(
            ["git", "config", key, value], cwd=repo, check=True,
            capture_output=True,
        )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "base"], cwd=repo,
        check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "-c", "feature"], cwd=repo, check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "feature"], cwd=repo,
        check=True, capture_output=True,
    )

    assert compute_off_main_count(repo) == 1
    assert compute_off_main_count(tmp_path) is None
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


# --- compute_unpushed_count ---


def test_compute_unpushed_count_none_for_missing_path():
    assert compute_unpushed_count(None) is None
    assert compute_unpushed_count("") is None
    assert compute_unpushed_count("   ") is None


def test_compute_unpushed_count_none_for_non_git_dir(tmp_path):
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    assert compute_unpushed_count(plain) is None


def test_compute_unpushed_count_ahead_from_fake_runner(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    assert (
        compute_unpushed_count(repo, runner=_git_runner(counts="0\t4")) == 4
    )


def test_compute_unpushed_count_zero_when_synced(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    assert compute_unpushed_count(repo, runner=_git_runner(counts="0\t0")) == 0


def test_compute_unpushed_count_none_when_no_upstream(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    assert (
        compute_unpushed_count(repo, runner=_git_runner(rev_list_ok=False)) is None
    )


def test_compute_unpushed_count_none_when_detached(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    assert (
        compute_unpushed_count(repo, runner=_git_runner(branch="HEAD")) is None
    )


def test_compute_unpushed_count_real_repo_ahead(tmp_path):
    local = _init_repo_with_upstream(tmp_path, ahead=3)
    assert compute_unpushed_count(local) == 3


def test_compute_unpushed_count_real_repo_synced(tmp_path):
    local = _init_repo_with_upstream(tmp_path, ahead=0)
    assert compute_unpushed_count(local) == 0


# --- ProjectUnpushedCache ---


def test_cache_cold_fill_returns_count(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    cache = ProjectUnpushedCache(
        runner=_git_runner(local_count="5"), ttl_seconds=60.0
    )
    assert cache.get(repo) == 5
    # Second get is a pure cache hit (same runner would still work).
    assert cache.get(repo) == 5


def test_cache_returns_none_for_pathless():
    cache = ProjectUnpushedCache(runner=_git_runner(counts="0\t2"))
    assert cache.get(None) is None
    assert cache.get("") is None


def test_cache_stale_returns_last_known_while_refreshing(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    calls = {"n": 0}

    def counting_runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        calls["n"] += 1
        if "rev-list" in command:
            # First cold fill → 2 local-only commits; refresh → 7.
            ahead = "2" if calls["n"] == 1 else "7"
            return CompletedProcess(command, 0, stdout=f"{ahead}\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="")

    cache = ProjectUnpushedCache(runner=counting_runner, ttl_seconds=0.05)
    assert cache.get(repo) == 2
    # Force stale by waiting past TTL.
    time.sleep(0.08)
    # Stale get returns last known (2) immediately and schedules refresh.
    stale_value = cache.get(repo)
    assert stale_value == 2
    # Wait for background refresh.
    deadline = time.time() + 2.0
    while time.time() < deadline:
        if cache.peek(repo) == 7:
            break
        time.sleep(0.02)
    assert cache.peek(repo) == 7


def test_cache_prime_does_not_run_git_until_worker_starts(tmp_path):
    """prime() schedules a refresh but never cold-fills on the caller thread."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    calls = {"n": 0}

    def runner(*args, **kwargs):
        calls["n"] += 1
        return _git_runner(local_count="5")(*args, **kwargs)

    queued = []
    cache = ProjectUnpushedCache(
        runner=runner,
        thread_factory=queued.append,
        ttl_seconds=60.0,
    )
    cache.prime([repo, None, "", repo])
    assert cache.peek(repo) is None
    assert calls["n"] == 0
    assert len(queued) == 1
    queued[0]()
    assert cache.peek(repo) == 5
    assert calls["n"] > 0


def test_cache_put_and_peek(tmp_path):
    cache = ProjectUnpushedCache(runner=_git_runner(local_count="1"))
    cache.put(tmp_path, 9)
    assert cache.peek(tmp_path) == 9
    assert cache.peek(None) is None


def test_cache_invalidate_recomputes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    calls = {"n": 0}

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        calls["n"] += 1
        if "rev-list" in command:
            ahead = "3" if calls["n"] == 1 else "0"
            return CompletedProcess(command, 0, stdout=f"{ahead}\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="")

    cache = ProjectUnpushedCache(runner=runner, ttl_seconds=60.0)
    assert cache.get(repo) == 3
    cache.invalidate(repo, recompute=True)
    assert cache.peek(repo) == 0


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


def _visibility_only_runner(command, **kwargs):
    """Mark fixture remotes private while keeping Git local to the fixture."""
    if command[0] == "gh":
        return CompletedProcess(command, 0, stdout="PRIVATE\n", stderr="")
    return subprocess.run(command, **kwargs)


def test_branch_plan_offers_all_outgoing_local_branches(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    for subject in ("side one", "side two"):
        subprocess.run(
            ["git", "commit", "--allow-empty", "-m", subject],
            cwd=repo, check=True, capture_output=True,
        )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "switch", "-c", "parked"], cwd=repo, check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "parked change"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "side"], cwd=repo, check=True, capture_output=True
    )

    branch_plan = build_local_branch_push_plan(
        [("Demo", str(repo)), ("Alias", str(repo))],
        runner=_visibility_only_runner,
    )

    assert branch_plan.gate == "private_direct"
    assert {item.branch_name for item in branch_plan.candidates} == {"parked", "side"}
    candidates = {item.branch_name: item for item in branch_plan.candidates}
    candidate = candidates["side"]
    assert candidate.push_remote == "origin"
    assert candidate.push_ref == "refs/heads/side"
    assert candidate.set_upstream is True
    assert candidate.review_base == "origin/main"
    assert candidate.count == 2
    assert [commit.subject for commit in candidate.commits] == ["side one", "side two"]

    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    plan = build_local_branch_push_plan(
        [("Demo", str(repo)), ("Alias", str(repo))],
        runner=_visibility_only_runner,
    )
    assert {item.branch_name for item in plan.candidates} == {"parked", "side"}


def test_branch_plan_fails_closed_when_worktree_state_is_unavailable(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "side change"],
        cwd=repo, check=True, capture_output=True,
    )

    def runner(command, **kwargs):
        if list(command)[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(command, 1, stdout="", stderr="unavailable")
        return subprocess.run(command, **kwargs)

    assert list_local_branch_push_targets(repo, runner=runner) == ()


def test_branch_push_plan_ignores_linked_worktree_checkouts(tmp_path):
    """Branches checked out in linked worktrees are never push candidates."""
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "worktree-only"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    linked = tmp_path / "linked-checkout"
    subprocess.run(
        ["git", "worktree", "add", str(linked), "side"],
        cwd=repo, check=True, capture_output=True,
    )

    primary_plan = build_local_branch_push_plan(
        [("Primary", str(repo))], runner=_visibility_only_runner
    )
    linked_plan = build_local_branch_push_plan(
        [("Linked", str(linked))], runner=_visibility_only_runner
    )

    assert primary_plan.candidates == ()
    assert linked_plan.candidates == ()


def test_branch_plan_uses_upstream_ref_for_tracked_branch(tmp_path):
    repo = _init_local_branch_repo(tmp_path, branch="review")
    subprocess.run(
        ["git", "config", "branch.review.remote", "origin"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "config", "branch.review.merge", "refs/heads/review"],
        cwd=repo, check=True, capture_output=True,
    )
    base = subprocess.run(
        ["git", "rev-parse", "refs/remotes/origin/main"], cwd=repo,
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "update-ref", "refs/remotes/origin/review", base],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "review change"],
        cwd=repo, check=True, capture_output=True,
    )

    target, = list_local_branch_push_targets(repo)

    assert target.branch_name == "review"
    assert target.remote_name == "origin"
    assert target.remote_ref == "refs/heads/review"
    assert target.set_upstream is False
    assert target.ahead == 1


def test_branch_with_different_upstream_name_targets_same_named_remote_branch(tmp_path):
    repo = _init_local_branch_repo(tmp_path, branch="feature")
    subprocess.run(
        ["git", "config", "branch.feature.remote", "origin"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "config", "branch.feature.merge", "refs/heads/main"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "feature change"],
        cwd=repo, check=True, capture_output=True,
    )

    target, = list_local_branch_push_targets(repo)

    assert target.branch_name == "feature"
    assert target.remote_ref == "refs/heads/feature"
    assert target.review_base == "origin/main"
    assert target.behind == 0


def test_branch_plan_skips_ambiguous_remote_but_honors_push_remote(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "side change"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "remote", "add", "backup", "git@github.com:acme/backup.git"],
        cwd=repo, check=True, capture_output=True,
    )

    ambiguous = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner
    )
    assert ambiguous.candidates == ()

    subprocess.run(
        ["git", "config", "branch.side.pushRemote", "missing"],
        cwd=repo, check=True, capture_output=True,
    )
    misconfigured = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner
    )
    assert misconfigured.candidates == ()

    subprocess.run(
        ["git", "config", "branch.side.pushRemote", "backup"],
        cwd=repo, check=True, capture_output=True,
    )
    configured = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner
    )

    candidate, = configured.candidates
    assert candidate.push_remote == "backup"
    assert candidate.push_ref == "refs/heads/side"
    assert candidate.review_base == "origin/main"
    assert candidate.set_upstream is True


def test_branch_behind_existing_target_is_blocked_before_runner(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "remote side"],
        cwd=repo, check=True, capture_output=True,
    )
    remote_side = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(
        ["git", "update-ref", "refs/remotes/origin/side", remote_side],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "side"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "local side"],
        cwd=repo, check=True, capture_output=True,
    )
    plan = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner
    )
    candidate = next(item for item in plan.candidates if item.branch_name == "side")
    assert candidate.behind == 1

    calls = []
    results = push_unpushed_repos(
        [candidate], runner=lambda command, **kwargs: calls.append(command)
    )

    assert calls == []
    assert results[0][0] == candidate.push_key
    assert results[0][1] is False
    assert "behind" in results[0][2]


def test_branch_push_uses_explicit_remote_and_remote_ref_without_real_push(tmp_path):
    (tmp_path / ".git").mkdir()
    calls = []

    def runner(command, **kwargs):
        if command[:2] == ["git", "push"]:
            calls.append(command)
            return CompletedProcess(command, 0, stdout="", stderr="")
        if command[:3] == ["git", "rev-parse", "--absolute-git-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--git-common-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 0, stdout="abc1234\n", stderr="")
        if command[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(
                command,
                0,
                stdout=(
                    f"worktree {tmp_path}\nHEAD abc1234\n"
                    "branch refs/heads/main\n\n"
                ),
                stderr="",
            )
        return CompletedProcess(command, 0, stdout="", stderr="")

    candidate = UnpushedPushCandidate(
        repo_path=str(tmp_path),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "change"),),
        branch_name="feature/change",
        push_remote="origin",
        push_ref="refs/heads/feature/change",
        set_upstream=True,
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert calls == [[
        "git", "push", "--set-upstream", "origin",
        "refs/heads/feature/change:refs/heads/feature/change",
    ]]
    assert result == (candidate.push_key, True, "ok")


def test_branch_push_allows_selected_inactive_local_branch(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "side change"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    push_calls = []

    def runner(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(list(command))
            return CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.run(command, **kwargs)

    candidate = UnpushedPushCandidate(
        repo_path=str(repo),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "side change"),),
        branch_name="side",
        push_remote="origin",
        push_ref="refs/heads/side",
        set_upstream=True,
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == [[
        "git", "push", "--set-upstream", "origin",
        "refs/heads/side:refs/heads/side",
    ]]
    assert result == (candidate.push_key, True, "ok")


def test_branch_push_blocks_selected_branch_checked_out_in_linked_worktree(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "side change"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    linked = tmp_path / "linked-side"
    subprocess.run(
        ["git", "worktree", "add", str(linked), "side"],
        cwd=repo, check=True, capture_output=True,
    )
    push_calls = []

    def runner(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(list(command))
            return CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.run(command, **kwargs)

    candidate = UnpushedPushCandidate(
        repo_path=str(repo),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "side change"),),
        branch_name="side",
        push_remote="origin",
        push_ref="refs/heads/side",
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "checked out in a linked worktree" in result[2]


def test_branch_push_rejects_candidate_when_local_branch_disappears(tmp_path):
    (tmp_path / ".git").mkdir()
    push_calls = []

    def runner(command, **kwargs):
        if command[:3] == ["git", "rev-parse", "--absolute-git-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--git-common-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 1, stdout="", stderr="missing ref")
        if command[:2] == ["git", "push"]:
            push_calls.append(command)
        return CompletedProcess(command, 0, stdout="", stderr="")

    candidate = UnpushedPushCandidate(
        repo_path=str(tmp_path),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "change"),),
        branch_name="feature/change",
        push_remote="origin",
        push_ref="refs/heads/feature/change",
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "local branch no longer exists" in result[2]


def test_branch_push_fails_closed_when_worktree_state_is_unavailable(tmp_path):
    (tmp_path / ".git").mkdir()
    push_calls = []

    def runner(command, **kwargs):
        if command[:3] == ["git", "rev-parse", "--absolute-git-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--git-common-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 0, stdout="abc1234\n", stderr="")
        if command[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(command, 1, stdout="", stderr="unavailable")
        if command[:2] == ["git", "push"]:
            push_calls.append(command)
            return CompletedProcess(command, 0, stdout="", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="unexpected")

    candidate = UnpushedPushCandidate(
        repo_path=str(tmp_path),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "change"),),
        branch_name="feature/change",
        push_remote="origin",
        push_ref="refs/heads/feature/change",
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "Cannot verify linked worktree ownership" in result[2]


def test_branch_push_requires_an_explicit_remote_target(tmp_path):
    (tmp_path / ".git").mkdir()
    push_calls = []

    def runner(command, **kwargs):
        if command[:3] == ["git", "rev-parse", "--absolute-git-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--git-common-dir"]:
            return CompletedProcess(
                command, 0, stdout=f"{tmp_path}/.git\n", stderr=""
            )
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 0, stdout="abc1234\n", stderr="")
        if command[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(
                command, 0,
                stdout=f"worktree {tmp_path}\nHEAD abc1234\nbranch refs/heads/main\n\n",
                stderr="",
            )
        if command[:2] == ["git", "push"]:
            push_calls.append(command)
            return CompletedProcess(command, 0, stdout="", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="unexpected")

    candidate = UnpushedPushCandidate(
        repo_path=str(tmp_path),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "change"),),
        branch_name="feature/change",
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "no explicit remote target" in result[2]


def test_push_rejects_candidate_from_linked_worktree(tmp_path):
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "worktree commit"],
        cwd=repo, check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "switch", "main"], cwd=repo, check=True, capture_output=True
    )
    linked = tmp_path / "push-worktree"
    subprocess.run(
        ["git", "worktree", "add", str(linked), "side"],
        cwd=repo, check=True, capture_output=True,
    )
    push_calls = []

    def runner(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(list(command))
            return CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.run(command, **kwargs)

    candidate = UnpushedPushCandidate(
        repo_path=str(linked),
        project_name="Demo",
        identity="acme/demo",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc1234", "worktree commit"),),
    )

    result, = push_unpushed_repos([candidate], runner=runner)

    assert push_calls == []
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "linked worktrees is disabled" in result[2]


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


def test_build_plan_private_only_is_direct(tmp_path):
    private = tmp_path / "priv"
    private.mkdir()

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if command and command[0] == "gh":
            return CompletedProcess(command, 0, stdout="PRIVATE\n", stderr="")
        if "remote" in command:
            return CompletedProcess(
                command, 0, stdout="git@github.com:acme/priv.git\n", stderr=""
            )
        if "log" in command:
            return CompletedProcess(
                command, 0, stdout="abc1234\tfix private\n", stderr=""
            )
        return CompletedProcess(command, 1, stdout="", stderr="")

    plan = build_unpushed_push_plan(
        [("PrivProj", str(private), 1)],
        runner=runner,
    )
    assert plan.gate == "private_direct"
    assert len(plan.candidates) == 1
    assert plan.candidates[0].visibility == "private"
    assert plan.candidates[0].identity == "acme/priv"


def test_build_plan_public_requires_preview_with_commits(tmp_path):
    public = tmp_path / "pub"
    public.mkdir()

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if command and command[0] == "gh":
            return CompletedProcess(command, 0, stdout="PUBLIC\n", stderr="")
        if "remote" in command:
            return CompletedProcess(
                command, 0, stdout="https://github.com/acme/pub.git\n", stderr=""
            )
        if "log" in command:
            return CompletedProcess(
                command,
                0,
                stdout="deadbee\tfeat public\na11cafe\tchore docs\n",
                stderr="",
            )
        return CompletedProcess(command, 1, stdout="", stderr="")

    plan = build_unpushed_push_plan(
        [("PubProj", str(public), 2)],
        runner=runner,
    )
    assert plan.gate == "public_preview"
    assert plan.candidates[0].visibility == "public"
    assert plan.candidates[0].identity == "acme/pub"
    # list_unpushed_commits reverses log (newest-first) to oldest-first.
    subjects = [c.subject for c in plan.candidates[0].commits]
    assert subjects == ["chore docs", "feat public"] or subjects == [
        "feat public",
        "chore docs",
    ]
    preview = format_public_push_preview(plan.candidates)
    assert "acme/pub" in preview
    assert "PubProj" in preview
    assert "enter-confirm" in preview
    assert "esc-cancel" in preview


def test_format_push_result_body_lists_pushed_commits():
    """Success body names the project, identity, subjects, and dismiss hint."""
    candidate = UnpushedPushCandidate(
        project_name="Rocket",
        identity="acme/rocket",
        repo_path="/repos/rocket",
        count=2,
        visibility="private",
        commits=(
            UnpushedCommit(sha="aaa1111", subject="feat lander"),
            UnpushedCommit(sha="bbb2222", subject="fix thrusters"),
        ),
    )
    body = format_push_result_body(
        [candidate],
        [("/repos/rocket", True, "ok")],
    )
    assert "Pushed" in body
    assert "Rocket" in body
    assert "acme/rocket" in body
    assert "feat lander" in body
    assert "fix thrusters" in body
    assert "any key-dismiss" in body


def test_format_push_result_body_reports_failures():
    candidate = UnpushedPushCandidate(
        project_name="Broken",
        identity="acme/broken",
        repo_path="/repos/broken",
        count=1,
        visibility="private",
        commits=(UnpushedCommit(sha="ccc3333", subject="wip"),),
    )
    body = format_push_result_body(
        [candidate],
        [("/repos/broken", False, "rejected non-fast-forward")],
    )
    assert "failed" in body.lower()
    assert "Broken" in body
    assert "non-fast-forward" in body
    assert "any key-dismiss" in body


def test_build_plan_unknown_visibility_not_silent_private(tmp_path):
    mystery = tmp_path / "mystery"
    mystery.mkdir()

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if command and command[0] == "gh":
            return CompletedProcess(command, 1, stdout="", stderr="not github")
        if "remote" in command:
            return CompletedProcess(
                command, 0, stdout="git@gitlab.com:acme/x.git\n", stderr=""
            )
        if "log" in command:
            return CompletedProcess(command, 0, stdout="a\tb\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="")

    plan = build_unpushed_push_plan(
        [("X", str(mystery), 1)],
        runner=runner,
    )
    assert plan.gate == "public_preview"
    assert plan.candidates[0].visibility == "unknown"


def test_build_plan_mixed_public_and_private_uses_preview(tmp_path):
    priv = tmp_path / "p"
    pub = tmp_path / "u"
    priv.mkdir()
    pub.mkdir()

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if command and command[0] == "gh":
            vis = "PRIVATE" if Path(cwd).name == "p" else "PUBLIC"
            return CompletedProcess(command, 0, stdout=f"{vis}\n", stderr="")
        if "remote" in command:
            name = Path(cwd).name
            return CompletedProcess(
                command,
                0,
                stdout=f"git@github.com:acme/{name}.git\n",
                stderr="",
            )
        if "log" in command:
            return CompletedProcess(command, 0, stdout="a\tb\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="")

    plan = build_unpushed_push_plan(
        [("P", str(priv), 1), ("U", str(pub), 2)],
        runner=runner,
    )
    assert plan.gate == "public_preview"
    assert {c.visibility for c in plan.candidates} == {"private", "public"}


def test_build_plan_skips_zero_and_missing_counts(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    plan = build_unpushed_push_plan(
        [
            ("A", str(repo), 0),
            ("B", str(repo), None),
            ("C", None, 3),
            ("D", "", 2),
        ],
        runner=lambda *a, **k: CompletedProcess(a[0] if a else [], 1, "", ""),
    )
    assert plan.gate == "nothing"
    assert plan.candidates == ()


def test_push_unpushed_repos_invokes_git_push(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    (repo / ".git").mkdir()
    calls: list[list[str]] = []

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        calls.append(list(command))
        return CompletedProcess(command, 0, stdout="", stderr="")

    candidate = UnpushedPushCandidate(
        repo_path=str(repo),
        project_name="R",
        identity="acme/r",
        count=1,
        visibility="private",
        commits=(UnpushedCommit("abc", "msg"),),
    )
    results = push_unpushed_repos([candidate], runner=runner)
    assert results == [(str(repo), True, "ok")]
    assert ["git", "push"] in calls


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


def test_format_public_push_preview_embeds_colored_visibility():
    """Preview lists private/public/unknown labels with distinct FG markers."""
    candidates = (
        _candidate(name="Priv", identity="acme/priv", path="/p", visibility="private"),
        _candidate(
            name="Pub",
            identity="acme/pub",
            path="/u",
            visibility="public",
            count=2,
            subjects=("a", "b"),
        ),
        _candidate(
            name="Mystery",
            identity="acme/x",
            path="/x",
            visibility="unknown",
        ),
    )
    preview = format_public_push_preview(candidates)
    assert "[private]" in preview
    assert "[public]" in preview
    assert "[unknown]" in preview
    assert PRIVATE_VIS_FG_MARKER in preview
    assert PUBLIC_VIS_FG_MARKER in preview
    assert UNKNOWN_VIS_FG_MARKER in preview
    # Shared helper is the single source of the colored fragment.
    assert format_visibility_indicator("private") in preview
    assert format_visibility_indicator("public") in preview
    assert format_visibility_indicator("unknown") in preview
    assert "Priv" in preview and "Pub" in preview and "Mystery" in preview
    assert "enter-confirm" in preview

    plain, markup = notes_overlay_markup(preview)
    assert "[private]" in plain and "[public]" in plain and "[unknown]" in plain
    assert PRIVATE_VIS_FG_MARKER not in plain
    assert (
        f'<span foreground="{PRIVATE_VIS_TEXT_COLOR}">[private]</span>' in markup
    )
    assert (
        f'<span foreground="{PUBLIC_VIS_TEXT_COLOR}">[public]</span>' in markup
    )
    assert PRIVATE_VIS_TEXT_COLOR != PUBLIC_VIS_TEXT_COLOR


def test_format_push_result_body_embeds_colored_visibility():
    """Success and failure result rows carry the same visibility indicators."""
    private = _candidate(
        name="Priv",
        identity="acme/priv",
        path="/repos/priv",
        visibility="private",
        subjects=("land",),
    )
    public = _candidate(
        name="Pub",
        identity="acme/pub",
        path="/repos/pub",
        visibility="public",
        subjects=("oops",),
    )
    body = format_push_result_body(
        [private, public],
        [("/repos/priv", True, "ok"), ("/repos/pub", False, "rejected")],
    )
    assert "[private]" in body
    assert "[public]" in body
    assert format_visibility_indicator("private") in body
    assert format_visibility_indicator("public") in body
    assert "Priv" in body and "Pub" in body
    assert "failed" in body.lower()
    assert "any key-dismiss" in body

    plain, markup = notes_overlay_markup(body)
    assert "[private]" in plain and "[public]" in plain
    assert (
        f'<span foreground="{PRIVATE_VIS_TEXT_COLOR}">[private]</span>' in markup
    )
    assert (
        f'<span foreground="{PUBLIC_VIS_TEXT_COLOR}">[public]</span>' in markup
    )


# --- ProjectVisibilityCache ---


def test_visibility_cache_put_and_peek(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    cache = ProjectVisibilityCache(
        runner=lambda *a, **k: CompletedProcess([], 1, "", ""),
        ttl_seconds=60.0,
    )
    assert cache.peek(repo) is None
    cache.put(repo, "private")
    assert cache.peek(repo) == "private"
    assert cache.get(repo) == "private"


def test_visibility_cache_get_never_runs_gh_inline(tmp_path):
    """Cold get returns None immediately and does not call the runner inline."""
    repo = tmp_path / "r"
    repo.mkdir()
    calls: list[list[str]] = []

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        calls.append(list(command))
        # Hang-ish classification must stay off the get() call stack.
        return CompletedProcess(command, 0, stdout="PRIVATE\n", stderr="")

    cache = ProjectVisibilityCache(runner=runner, ttl_seconds=60.0)
    assert cache.get(repo) is None
    # Runner may be scheduled on a background thread; give it a moment and
    # then prove put/get eventually surface private without treating unknown
    # as private on the cold path.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and cache.peek(repo) is None:
        time.sleep(0.02)
    assert cache.peek(repo) == "private"
    assert cache.get(repo) == "private"
    assert any(cmd and cmd[0] == "gh" for cmd in calls)


def test_visibility_cache_put_overrides_without_network(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    cache = ProjectVisibilityCache(
        runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no net")),
        ttl_seconds=60.0,
    )
    cache.put(repo, "public")
    assert cache.get(repo) == "public"
    cache.put(repo, "unknown")
    assert cache.get(repo) == "unknown"


@pytest.mark.parametrize("detached", [False, True])
def test_current_branch_plan_omits_inactive_branches_and_detached_head(tmp_path, detached):
    """Hotkey plans keep only the selected branch and deduplicate aliases."""
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(["git", "commit", "--allow-empty", "-m", "side change"],
                   cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "branch", "parked"], cwd=repo, check=True, capture_output=True)
    if detached:
        subprocess.run(["git", "switch", "--detach"], cwd=repo, check=True, capture_output=True)
    plan = build_local_branch_push_plan(
        [("Demo", str(repo)), ("Alias", str(repo))],
        runner=_visibility_only_runner, current_branch_only=True,
    )
    assert [item.branch_name for item in plan.candidates] == ([] if detached else ["side"])
    assert all(item.require_current_branch for item in plan.candidates)


def test_current_branch_push_rejects_branch_switch_after_scan(tmp_path):
    """A queued hotkey job cannot push a branch the user has switched away from."""
    repo = _init_local_branch_repo(tmp_path)
    subprocess.run(["git", "commit", "--allow-empty", "-m", "side change"],
                   cwd=repo, check=True, capture_output=True)
    plan = build_local_branch_push_plan(
        [("Demo", str(repo))], runner=_visibility_only_runner, current_branch_only=True
    )
    candidate, = plan.candidates
    subprocess.run(["git", "switch", "main"], cwd=repo, check=True, capture_output=True)
    before = subprocess.run(["git", "show-ref"], cwd=repo, check=True,
                            capture_output=True, text=True).stdout
    push_calls = []

    def runner(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(command)
            return CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.run(command, **kwargs)

    result, = push_unpushed_repos([candidate], runner=runner)
    assert result[0] == candidate.push_key
    assert result[1] is False
    assert "current branch" in result[2].lower()
    assert subprocess.run(["git", "show-ref"], cwd=repo, check=True,
                          capture_output=True, text=True).stdout == before
    assert push_calls == []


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
