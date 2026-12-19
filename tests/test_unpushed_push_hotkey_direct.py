"""Tests for test_unpushed_push_hotkey: direct scenarios (moved from tests/test_unpushed_push_hotkey.py)."""
from __future__ import annotations

from tests.test_unpushed_push_hotkey_support import *  # noqa: F401,F403
from tests.test_unpushed_push_hotkey_support import _ConfirmOverlay, _FakeCoordinator, _GRID_CHARS, _StubCommitDaysCache, _TYPING_KEYS, _busy_day_counts, _controller, _coordinator_controller, _is_grid_row, _mixed_visibility_runner, _press, _project_menu_controller, _tag_project_with_path, _visibility_runner  # noqa: F401



@pytest.mark.parametrize("private_only", [False, True])
def test_direct_hotkey_pushes_unique_current_branches_and_excludes_worktrees(
    tmp_path, private_only
):
    """One gesture pushes eligible current branches, without touching notes."""
    push_calls = []
    repos = {}
    for name in ("priv", "pub", "mystery", "hidden", "linked"):
        repo = tmp_path / name
        repo.mkdir()
        if name == "linked":
            (repo / ".git").write_text("gitdir: ../priv/.git/worktrees/linked")
        else:
            (repo / ".git").mkdir()
        repos[name] = repo
    alias = tmp_path / "alias"
    alias.symlink_to(repos["priv"], target_is_directory=True)
    base_runner = _mixed_visibility_runner(push_calls)

    def runner(command, *, cwd=None, **kwargs):
        cmd = list(command)
        name = Path(cwd).name if cwd else ""
        if cmd[:3] == ["git", "branch", "--show-current"]:
            return CompletedProcess(cmd, 0, stdout="topic\n", stderr="")
        if "for-each-ref" in cmd:
            return CompletedProcess(cmd, 0, stdout=(
                "main\torigin/main\torigin\trefs/heads/main\n"
                "topic\torigin/topic\torigin\trefs/heads/topic\n"
                "parked\torigin/parked\torigin\trefs/heads/parked\n"
            ), stderr="")
        if cmd[:3] == ["git", "worktree", "list"]:
            primary = repos["priv"] if name == "linked" else Path(cwd)
            return CompletedProcess(cmd, 0, stdout=(
                f"worktree {primary}\nHEAD abc1234\nbranch refs/heads/topic\n\n"
                f"worktree {repos['linked']}\nHEAD abc1234\nbranch refs/heads/worktree\n\n"
            ), stderr="")
        if cmd[0] == "gh" and name == "mystery":
            return CompletedProcess(cmd, 1, stdout="", stderr="offline")
        return base_runner(cmd, cwd=cwd, **kwargs)

    coordinator = _FakeCoordinator()
    controller, overlay, store = _coordinator_controller(
        tmp_path, runner=runner, coordinator=coordinator, confirm=_ConfirmOverlay()
    )
    for name, repo in {**repos, "alias": alias}.items():
        project = store.add_project(name.title(), (40, 100, 180))
        store.set_project_path(project.id, str(repo))
        if name == "hidden":
            store.set_project_hidden(project.id, True)
    controller.enter_view(from_top=True, paginated=False)
    notes_before = store.path.read_bytes()

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True,
           shift=not private_only, alt=private_only)
    assert push_calls == []
    assert controller.mode == "view"
    coordinator.run(0)
    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert controller._unpushed_push_candidates == ()
    expected = {"priv"} if private_only else {"priv", "pub", "mystery"}
    push_jobs = [job for job in coordinator.jobs if job["kind"] == KIND_REPO_PUSH]
    assert len(push_jobs) == len(expected)
    assert all(job["label"].endswith(" · topic") for job in push_jobs)
    for index in range(1, len(coordinator.jobs)):
        coordinator.run(index)
    assert {Path(call["cwd"]).name for call in push_calls} == expected
    assert len(push_calls) == len(expected)
    assert all(call["command"] == [
        "git", "push", "origin", "refs/heads/topic:refs/heads/topic"
    ] for call in push_calls)
    assert store.path.read_bytes() == notes_before
