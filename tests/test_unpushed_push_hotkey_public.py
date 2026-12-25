"""Tests for test_unpushed_push_hotkey: public scenarios (moved from tests/test_unpushed_push_hotkey.py)."""
from __future__ import annotations

from tests.git_push_stub import RecordedPushes
from tests.test_unpushed_push_hotkey_support import *  # noqa: F401,F403
from tests.test_unpushed_push_hotkey_support import _ConfirmOverlay, _outgoing_repo, _FakeCoordinator, _GRID_CHARS, _StubCommitDaysCache, _TYPING_KEYS, _busy_day_counts, _controller, _coordinator_controller, _is_grid_row, _mixed_visibility_runner, _press, _project_menu_controller, _tag_project_with_path, _visibility_runner  # noqa: F401



def test_public_reviewed_project_enter_schedules_push(tmp_path):
    repo = tmp_path / "pub2"
    repo.mkdir()
    _outgoing_repo(repo)
    push_calls = RecordedPushes()
    runner = _visibility_runner(
        visibility="PUBLIC", log_lines="a\tb\n"
    )
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=runner,
    )
    _tag_project_with_path(store, repo, "Pub2")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    from src.notes.project_unpushed import build_local_branch_push_plan
    plan = build_local_branch_push_plan([("Pub2", str(repo))], runner=runner)
    controller._enter_unpushed_push_menu(plan.candidates)
    controller._unpushed_push_reviewed_paths.add(
        controller._unpushed_push_candidates[0].push_key
    )
    controller._handle_unpushed_push_menu(
        SimpleNamespace(code=ecodes.KEY_ENTER, value=1), False
    )
    assert controller._pending_unpushed_push is None
    assert any(c["command"][:2] == ["git", "push"] for c in push_calls)




def test_public_direct_push_also_off_thread(tmp_path):
    repo = tmp_path / "pub"
    repo.mkdir()
    _outgoing_repo(repo)
    push_calls = RecordedPushes()
    deferred: list = []

    def queue_only(target):
        deferred.append(target)

    runner = _visibility_runner(visibility="PUBLIC")
    controller, _overlay, store = _controller(
        tmp_path,
        unpushed_push_runner=runner,
        unpushed_push_thread_runner=queue_only,
        confirm_overlay=_ConfirmOverlay(),
    )
    _tag_project_with_path(store, repo, "Pub")
    controller.enter_view(from_top=True, paginated=False)
    controller._project_unpushed_cache.put(repo, 1)

    _press(controller, UNPUSHED_PUSH_KEYCODE, ctrl=True, shift=True)
    # Browse recap and push preparation are queued, not run.
    assert len(deferred) == 2
    deferred[0]()
    deferred[1]()
    assert controller.mode == "view"
    assert len(push_calls) == 1
    assert len(deferred) == 2
    assert controller._pending_unpushed_push is None
