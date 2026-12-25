"""Tests for test_unpushed_push_hotkey: misc1 scenarios (moved from tests/test_unpushed_push_hotkey.py)."""
from __future__ import annotations

import subprocess

from tests.test_unpushed_push_hotkey_support import *  # noqa: F401,F403
from tests.test_unpushed_push_hotkey_support import _ConfirmOverlay, _outgoing_repo, _FakeCoordinator, _GRID_CHARS, _StubCommitDaysCache, _TYPING_KEYS, _busy_day_counts, _controller, _coordinator_controller, _is_grid_row, _mixed_visibility_runner, _press, _project_menu_controller, _tag_project_with_path, _visibility_runner  # noqa: F401



def test_legacy_push_confirmation_rejects_multiple_candidates(tmp_path):
    """A stale confirmation cannot restore the removed push-all behavior."""
    scheduled = []
    push_calls = []

    def fake_push(command, **kwargs):
        if list(command)[:2] == ["git", "push"]:
            push_calls.append(list(command))
        return CompletedProcess(command, 1, stdout="", stderr="unexpected")

    controller, _overlay, _store = _controller(
        tmp_path,
        unpushed_push_runner=fake_push,
        unpushed_push_thread_runner=scheduled.append,
    )
    candidates = tuple(
        UnpushedPushCandidate(
            repo_path=str(tmp_path / name),
            project_name=name,
            identity=f"acme/{name.lower()}",
            count=1,
            visibility="private",
            commits=(UnpushedCommit("abc1234", "change"),),
            branch_name="main",
            push_remote="origin",
            push_ref="refs/heads/main",
        )
        for name in ("Alpha", "Beta")
    )
    controller._pending_unpushed_push = {"candidates": candidates}

    controller._handle_unpushed_push_confirmation(
        SimpleNamespace(code=ecodes.KEY_ENTER, value=1)
    )

    assert scheduled == []
    assert push_calls == []




def test_push_result_popup_dismisses_on_any_key(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    _outgoing_repo(repo)
    runner = _visibility_runner(
        visibility="PRIVATE", push_calls=[], log_lines="deadbee\tfeat one\n"
    )
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner, confirm_overlay=confirm
    )
    _tag_project_with_path(store, repo, "Priv")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, alt=True)
    assert controller.mode == "view"
    assert controller._pending_push_result is not None
    assert "feat one" in controller._pending_push_result

    _press(controller, ecodes.KEY_ESC)
    assert controller._pending_push_result is None
    assert any(call[0] == "hide" for call in confirm.calls)

    # Re-arm and dismiss with a non-Esc key as well.
    controller._project_unpushed_cache.put(repo, 1)
    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, alt=True)
    assert controller._pending_push_result is not None
    _press(controller, ecodes.KEY_A)
    assert controller._pending_push_result is None




def test_hotkey_does_not_run_push_synchronously_on_handler(tmp_path):
    """Regression: git push must not run on the hotkey-thread entry path."""
    repo = tmp_path / "priv"
    repo.mkdir()
    _outgoing_repo(repo)
    push_calls: list = []
    deferred: list = []

    def queue_only(target):
        deferred.append(target)

    runner = _visibility_runner(visibility="PRIVATE", push_calls=push_calls)
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=runner,
        unpushed_push_thread_runner=queue_only,
    )
    _tag_project_with_path(store, repo, "Priv")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    # Browse opening queues a recap scan before the push preparation worker.
    assert len(deferred) == 2
    assert push_calls == []
    # The worker scans and pushes directly; the handler never runs Git.
    deferred[1]()
    assert controller.mode == "view"
    assert len(push_calls) == 1
    assert len(deferred) == 2




def test_nothing_to_push_when_counts_zero(tmp_path):
    repo = tmp_path / "synced"
    repo.mkdir()
    _outgoing_repo(repo)
    subprocess.run(["git", "update-ref", "refs/remotes/origin/main", "HEAD"], cwd=repo, check=True)
    push_calls: list = []
    runner = _visibility_runner(
        visibility="PRIVATE", push_calls=push_calls, upstream_counts="0\t0"
    )
    controller, _overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner
    )
    _tag_project_with_path(store, repo, "S")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 0)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller._pending_unpushed_push is None
    assert push_calls == []




def test_help_catalog_documents_ctrl_shift_p(tmp_path):
    """The push hotkey is documented on the F1 screen, not the compact hint."""
    from src.hotkey.notes_help import HELP_SECTIONS

    controller, _overlay, _store = _controller(tmp_path)
    controller.enter_view(from_top=True, paginated=False)
    assert "Ctrl+Shift+p-push unpushed" not in controller._hint(False)

    documented = {
        (hotkey.keys, hotkey.action)
        for section in HELP_SECTIONS
        for hotkey in section.entries
    }
    action = next(
        hotkey.action
        for section in HELP_SECTIONS
        for hotkey in section.entries
        if hotkey.keys == "Ctrl+Shift+P"
    )
    assert "instantly" in action
    assert "current branch" in action
    assert "Enter" not in action
    assert "Alt+Enter" not in action




def test_format_preview_lists_repo_and_commits():
    from src.notes.project_unpushed import format_public_push_preview
    from src.overlay.notes_display import format_visibility_indicator

    candidates = (
        UnpushedPushCandidate(
            repo_path="/tmp/x",
            project_name="Widget",
            identity="acme/widget",
            count=2,
            visibility="public",
            commits=(
                UnpushedCommit("aaa", "first"),
                UnpushedCommit("bbb", "second"),
            ),
        ),
    )
    text = format_public_push_preview(candidates)
    assert "Widget" in text
    assert "acme/widget" in text
    assert "aaa first" in text
    assert "bbb second" in text
    assert "[public]" in text
    assert format_visibility_indicator("public") in text




def test_repo_scan_job_queues_each_current_project_branch_without_selection(tmp_path):
    repos = []
    for name in ("alpha", "beta"):
        repo = tmp_path / name
        repo.mkdir()
        _outgoing_repo(repo)
        repos.append(repo)
    push_calls: list = []
    coordinator = _FakeCoordinator()
    confirm = _ConfirmOverlay()
    controller, _overlay, store = _coordinator_controller(
        tmp_path,
        runner=_visibility_runner(visibility="PRIVATE", push_calls=push_calls),
        coordinator=coordinator,
        confirm=confirm,
    )
    project_a = _tag_project_with_path(store, repos[0], "Alpha")
    assert project_a is not None
    store.set_project_vibe(project_a.id, True)
    project_b = store.add_project("Beta", (10, 20, 30))
    store.set_project_path(project_b.id, str(repos[1]))
    assert project_b is not None
    store.set_project_vibe(project_b.id, True)
    controller.enter_view(from_top=True, paginated=False)
    for repo in repos:
        controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)
    coordinator.run(0)  # the repo scan job

    push_jobs = [job for job in coordinator.jobs if job["kind"] == KIND_REPO_PUSH]
    assert len(push_jobs) == 2
    assert [job["label"] for job in push_jobs] == ["Alpha · main", "Beta · main"]
    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    # Scan only planned; nothing pushed until the push jobs run.
    assert push_calls == []

    coordinator.run(1)
    coordinator.run(2)

    pushed_cwds = [call["cwd"] for call in push_calls]
    assert pushed_cwds == [str(repo.resolve()) for repo in repos]
    assert controller._pending_push_result is not None
    assert "Pushed" in controller._pending_push_result




def test_failed_push_job_raises_so_the_queue_marks_it_failed(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    _outgoing_repo(repo)
    push_calls: list = []
    coordinator = _FakeCoordinator()
    controller, _overlay, store = _coordinator_controller(
        tmp_path,
        runner=_visibility_runner(
            visibility="PRIVATE", push_calls=push_calls, push_ok=False
        ),
        coordinator=coordinator,
    )
    project = _tag_project_with_path(store, repo, "Priv")
    store.set_project_vibe(project.id, True)
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)
    coordinator.run(0)
    push_job = next(job for job in coordinator.jobs if job["kind"] == KIND_REPO_PUSH)

    with pytest.raises(RuntimeError):
        coordinator.run(coordinator.jobs.index(push_job))

    assert push_calls
    # Result popup still reported before the failure surfaced.
    assert controller._pending_push_result is not None




def test_without_coordinator_pushes_stay_inline(tmp_path):
    repo = tmp_path / "priv"
    repo.mkdir()
    _outgoing_repo(repo)
    push_calls: list = []
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=_visibility_runner(
            visibility="PRIVATE", push_calls=push_calls
        ),
        confirm_overlay=_ConfirmOverlay(),
    )
    project = _tag_project_with_path(store, repo, "Priv")
    store.set_project_vibe(project.id, True)
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)

    assert controller.mode == "view"
    assert controller._pending_unpushed_push is None
    assert push_calls
