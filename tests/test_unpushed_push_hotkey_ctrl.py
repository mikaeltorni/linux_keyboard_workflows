"""Tests for test_unpushed_push_hotkey: ctrl scenarios (moved from tests/test_unpushed_push_hotkey.py)."""
from __future__ import annotations

from tests.test_unpushed_push_hotkey_support import *  # noqa: F401,F403
from tests.test_unpushed_push_hotkey_support import _ConfirmOverlay, _outgoing_repo, _FakeCoordinator, _GRID_CHARS, _StubCommitDaysCache, _TYPING_KEYS, _busy_day_counts, _controller, _coordinator_controller, _is_grid_row, _mixed_visibility_runner, _press, _project_menu_controller, _tag_project_with_path, _visibility_runner  # noqa: F401



def test_ctrl_shift_p_private_branch_pushes_without_selection_or_review(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    _outgoing_repo(repo)
    push_calls: list = []
    runner = _visibility_runner(
        visibility="PRIVATE", push_calls=push_calls, log_lines="a\tb\n"
    )
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner, confirm_overlay=confirm
    )
    _tag_project_with_path(store, repo, "Priv")
    controller.enter_view(from_top=True, paginated=False)
    # Seed the unpushed cache so the footer row reports ahead > 0.
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller._pending_unpushed_push is None
    assert controller.mode == "view"
    assert controller._unpushed_push_candidates == ()
    assert push_calls[0]["command"] == [
        "git", "push", "origin", "refs/heads/main:refs/heads/main"
    ]
    assert push_calls and push_calls[0]["cwd"] == str(repo.resolve())
    # Green result popup lists what was pushed and is armed for any-key dismiss.
    assert controller._pending_push_result is not None
    assert "Pushed" in controller._pending_push_result
    assert "Priv" in controller._pending_push_result
    assert any(
        call == ("set_color", PUSH_RESULT_OVERLAY_COLOR) for call in confirm.calls
    )




def test_ctrl_shift_p_public_pushes_without_review_menu(tmp_path):
    repo = tmp_path / "pub"
    repo.mkdir()
    _outgoing_repo(repo, subject="feat public")
    push_calls: list = []
    runner = _visibility_runner(
        visibility="PUBLIC",
        push_calls=push_calls,
        log_lines="deadbee\tfeat public\n",
    )
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=runner,
    )
    _tag_project_with_path(store, repo, "Pub")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 2)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert controller._unpushed_push_candidates == ()
    assert push_calls == [{
        "cwd": str(repo.resolve()),
        "command": ["git", "push", "origin", "refs/heads/main:refs/heads/main"],
    }]
    assert "feat public" in controller._pending_push_result




def test_ctrl_shift_p_unknown_visibility_pushes_without_confirmation(tmp_path):
    repo = tmp_path / "mystery"
    repo.mkdir()
    _outgoing_repo(repo)
    push_calls: list = []
    runner = _visibility_runner(gh_ok=False, push_calls=push_calls)
    controller, _overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner, confirm_overlay=_ConfirmOverlay()
    )
    _tag_project_with_path(store, repo, "M")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert len(push_calls) == 1
    assert "unknown" in controller._pending_push_result




def test_ctrl_shift_p_enqueues_repo_scan_job(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    _outgoing_repo(repo)
    coordinator = _FakeCoordinator()
    controller, _overlay, store = _coordinator_controller(
        tmp_path,
        runner=_visibility_runner(visibility="PRIVATE"),
        coordinator=coordinator,
    )
    _tag_project_with_path(store, repo, "Priv")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert [job["kind"] for job in coordinator.jobs] == [KIND_REPO_SCAN]
    assert coordinator.jobs[0]["label"] == "Unpushed commits"




def test_ctrl_alt_p_pushes_verified_private_branches_without_selection(tmp_path):
    """Ctrl+Alt+P directly pushes private projects and omits public ones."""
    push_calls: list = []
    repos = {}
    for name in ("priv", "pub"):
        repo = tmp_path / name
        repo.mkdir()
        _outgoing_repo(repo)
        repos[name] = repo
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _controller(
        tmp_path,
        notes=("task", "task2"),
        unpushed_push_runner=_mixed_visibility_runner(push_calls),
        confirm_overlay=confirm,
    )
    for index, (name, repo) in enumerate(repos.items()):
        project = store.add_project(name.title(), (40, 100, 180))
        store.set_project_path(project.id, str(repo))
        store.set_project_at(index, project.id)
        controller._project_unpushed_cache.put(repo, 1)
    controller.enter_view(from_top=True, paginated=False)
    for repo in repos.values():
        controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, alt=True)

    assert controller._pending_unpushed_push is None
    assert controller.mode == "view"
    assert controller._unpushed_push_candidates == ()

    pushed = {Path(call["cwd"]).name for call in push_calls}
    assert pushed == {"priv"}




def test_ctrl_alt_p_with_only_public_repos_pushes_nothing(tmp_path):
    """With no private candidates Ctrl+Alt+P notifies and never pushes."""
    repo = tmp_path / "pub"
    repo.mkdir()
    _outgoing_repo(repo)
    push_calls: list = []
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=_visibility_runner(
            visibility="PUBLIC", push_calls=push_calls
        ),
        confirm_overlay=confirm,
    )
    _tag_project_with_path(store, repo, "Pub")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 2)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, alt=True)

    assert push_calls == []
    assert controller._pending_unpushed_push is None
