"""Tests for test_event_router_notes: misc2 scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_queued_review_hint_preserves_input_and_expires(tmp_path):
    """Keep normal keyboard input and only redirect F5 while the toast is actionable.

    Parameters: tmp_path - isolated notes and review state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from unittest.mock import Mock

    from src.code_review.queued_review_hint import QueuedReviewHint
    from src.notes.project_unpushed import UnpushedPushCandidate
    from tests.test_code_review_controller import _controller

    router, _ = _router(tmp_path)
    controller, *_ = _controller(tmp_path)
    router._review = controller
    normal_f5 = Mock(return_value=(True, None, None))
    router._maybe_handle_console_function_key = normal_f5
    toast, factory = Mock(), Mock(side_effect=lambda *args: Mock())
    hint = QueuedReviewHint(toast, timer_factory=factory)
    controller.queued_review_hint = hint
    controller._open_queued_review = Mock()
    candidate = UnpushedPushCandidate(str(tmp_path), "Demo", "demo", 1, "unknown", ())

    hint.show("Queued", candidate)
    assert factory.call_args.args[0] == 10.0
    assert router.route(_event(ecodes.KEY_A, 1))[0]
    assert router.route(_event(ecodes.KEY_ESC, 1))[0]
    toast.hide.assert_called_once()
    controller._open_queued_review.assert_not_called()
    assert router.route(_event(ecodes.KEY_F5, 1))[0]
    hint.show("Queued again", candidate)
    stale_expiry = factory.call_args.args[1]
    hint.show("New blocker", candidate)
    stale_expiry()
    assert not router.route(_event(ecodes.KEY_F5, 1))[0]
    controller._open_queued_review.assert_called_once()
    hint.show("Last blocker", candidate)
    factory.call_args.args[1]()
    assert router.route(_event(ecodes.KEY_F5, 1))[0]
    print(None)




def test_system_review_return_only_consumes_suspended_chord(tmp_path):
    """Consume only Ctrl+Super+J with a suspended review and preserve Super release.
    Parameters: tmp_path - isolated router fixture.
    Returns: None.
    """
    print(f"{tmp_path=}")
    tracker = HotkeySequenceTracker.__new__(HotkeySequenceTracker)
    router, _ = _router(tmp_path, notes=["a"])
    tracker._router = router
    review = MagicMock(active=False, preparing_open=False)
    router._review = review
    press = _event(ecodes.KEY_J, 1)
    assert not tracker.handle_review_return(press)
    assert router.route(_event(ecodes.KEY_LEFTMETA, 1))[0]
    assert not tracker.handle_review_return(press)
    review.return_to_review.assert_not_called()
    assert router.route(_event(ecodes.KEY_RIGHTCTRL, 1))[0]
    review.return_to_review.return_value = False
    assert not tracker.handle_review_return(press)
    review.return_to_review.return_value = True
    assert tracker.handle_review_return(press)
    review.active = True
    assert tracker.handle_review_return(_event(ecodes.KEY_J, 2))
    assert router.route(_event(ecodes.KEY_LEFTMETA, 0))[0]
    assert router.route(_event(ecodes.KEY_RIGHTCTRL, 0))[0]
    assert tracker.handle_review_return(_event(ecodes.KEY_J, 0))
    assert not tracker.handle_review_return(press)
    assert review.return_to_review.call_count == 2
    print(None)
