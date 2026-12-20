"""Tests for test_event_router_notes: review scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_review_routes_arrows_with_modifiers_and_forwards_seen_releases(tmp_path):
    review = MagicMock(active=True)
    review.handle_key.return_value = (False, None, None)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    # Alt was pressed into the desktop before review opened, so its release
    # must still reach the OS after Alt+Down switches review sessions.
    router._modifiers.forwarded_down.add(ecodes.KEY_LEFTALT)
    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    release = router.route(_event(ecodes.KEY_LEFTALT, 0))

    review.handle_key.assert_called_with(
        ecodes.KEY_DOWN,
        shift_down=False,
        ctrl_down=False,
        alt_down=True,
    )
    assert release == (True, None, None)




def test_review_right_autorepeat_cannot_advance_or_accept(tmp_path):
    review = MagicMock(active=True)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    decision = router.route(_event(ecodes.KEY_RIGHT, 2))

    assert decision == (False, None, None)
    review.handle_key.assert_not_called()




def test_review_arrow_and_page_autorepeat_reaches_navigation(tmp_path):
    review = MagicMock(active=True)
    review.handle_key.return_value = (False, None, None)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    router.route(_event(ecodes.KEY_DOWN, 2))
    router.route(_event(ecodes.KEY_PAGEDOWN, 2))

    assert review.handle_key.call_count == 2
    review.handle_key.assert_any_call(
        ecodes.KEY_DOWN,
        shift_down=False,
        ctrl_down=False,
        alt_down=False,
    )
    review.handle_key.assert_any_call(
        ecodes.KEY_PAGEDOWN,
        shift_down=False,
        ctrl_down=False,
        alt_down=False,
    )


@pytest.mark.parametrize("enter", [ecodes.KEY_ENTER, ecodes.KEY_KPENTER])
@pytest.mark.parametrize("mode", ["close", "push", "blocked", "queued", "empty"])
@pytest.mark.parametrize("confirm", [False, True])
def test_left_alt_enter_requests_push_after_confirmation(tmp_path, enter, mode, confirm, monkeypatch):
    """Route the physical chord through review while retaining explicit confirmation.

    Parameters: tmp_path - isolated notes and checkout; enter - physical Enter key; mode - review origin;
        confirm - submit or cancel; monkeypatch - isolate Git requests.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} enter={enter} mode={mode} confirm={confirm} monkeypatch={monkeypatch}")
    from dataclasses import replace
    from tests.test_code_review_controller import _controller, _workspace as task_workspace
    from tests.test_public_push_review import _candidate, _ReviewRepository, _workspace

    router, _ = _router(tmp_path)
    controller, overlay, _, repository, _, completed = _controller(tmp_path)
    router._review = controller
    from src.code_review import controller as review
    from src.code_review.session_review import SessionPatch, SessionReview, Totals

    pushed, reviewed, closed = [], [], []
    targets = tuple(replace(_candidate(tmp_path, name), delivery_repo=str(tmp_path / name),
                            review_head=name, push_remote="origin", push_ref="refs/heads/master")
                    for name in ("alpha", "beta"))
    discover = MagicMock(return_value=() if mode == "empty" else targets)
    status = {"blocked": "Push blocked for origin/master", "queued": "Queued for origin/master"}.get(mode, "Pushed")
    monkeypatch.setattr(review, "build_session_review_candidates", discover)
    monkeypatch.setattr(review, "request_review_push", lambda item: pushed.append(item) or status)
    plan = SessionReview([SessionPatch(item, Totals(), ()) for item in targets])
    if mode != "push":
        controller.vibe_project_names = set()
        paths = (tmp_path / "first", tmp_path / "second")
        repository.completion_workspaces = {path: task_workspace(path) for path in paths}
        session = replace(controller.session_provider()[0], tmux_name="acc-selected",
                          review_worktrees=tuple(map(str, paths)))
        controller.session_provider = lambda: [session]
        controller.open_for_title("Demo", tmux_name="acc-selected")
    else:
        controller.repository = _ReviewRepository(_workspace(tmp_path))
        controller.open_for_unpushed_project(
            targets[0], session_plan=plan, on_push=pushed.append, on_reviewed=reviewed.append,
            on_close=lambda: closed.append(True),
        )
    router.route(_event(ecodes.KEY_RIGHTALT, 1))
    router.route(_event(enter, 1))
    router.route(_event(enter, 0))
    router.route(_event(ecodes.KEY_RIGHTALT, 0))
    assert controller.active and controller.pending_completion is None
    router.route(_event(ecodes.KEY_LEFTALT, 1))
    assert router.route(_event(enter, 1)) == (False, None, None)
    if mode == "empty":
        assert "nothing committed or pushed" in overlay.last_text()
    else:
        assert "Enter = request push" in overlay.last_text()
        assert "alpha" in overlay.last_text() and "beta" in overlay.last_text()
    router.route(_event(enter, 2))
    router.route(_event(enter, 0))
    router.route(_event(enter, 1))
    router.route(_event(enter, 0))
    router.route(_event(ecodes.KEY_LEFTALT, 0))
    assert not completed and not pushed and not reviewed and not closed
    router.route(_event(enter if confirm else ecodes.KEY_ESC, 1))
    if mode != "push":
        discover.assert_called_once_with(tuple(map(str, paths)), exact_checkout=True)
        assert repository.completion_loads == list(paths)
        if confirm and mode == "blocked":
            assert controller.active and "2 push request(s) failed" in overlay.last_text()
            router.route(_event(ecodes.KEY_ESC, 1))
        assert completed == (["note-1"] if confirm and mode != "blocked" else [])
        if confirm and mode == "empty":
            router.route(_event(ecodes.KEY_ESC, 1))
    else:
        discover.assert_not_called()
        assert closed == [True]
    assert not controller.active
    assert pushed == (list(targets) if confirm and mode != "empty" else [])
    assert not repository.commits
    print(None)
