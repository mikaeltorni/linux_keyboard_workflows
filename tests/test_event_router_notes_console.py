"""Tests for test_event_router_notes: console scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_console_function_key_with_modifier_is_forwarded(tmp_path):
    """Only the bare F-keys act on the console; a modifier chord passes through.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    launched: list[bool] = []
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_transfer_launcher = lambda: launched.append(True)
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    assert router.route(_event(ecodes.KEY_F6, 1)) == (True, None, None)
    assert launched == []
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    assert router.route(_event(ecodes.KEY_F6, 1)) == (False, None, None)
    assert launched == [True]
    print(None)




@pytest.mark.parametrize("probe_error", [False, True])
def test_console_review_with_runtime_logger_releases_function_keys(tmp_path, monkeypatch, probe_error):
    """Open F4 with production diagnostics, close it and use F8 on the same console.

    Parameters: tmp_path - isolated review and notes store; monkeypatch - replaces monitor discovery;
        probe_error - simulate an unexpected monitor failure.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} probe_error={probe_error}")
    from src.code_review import controller
    from src.code_review.review_monitor import ReviewTarget
    from src.debug_logger import DebugLogger
    from tests.test_code_review_controller import _controller

    target = ReviewTarget((0, 0, 1920, 1080), None, "primary", "primary")
    probe = MagicMock(return_value=target, side_effect=RuntimeError("monitor unavailable") if probe_error else None)
    monkeypatch.setattr(controller, "probe_review_target", probe)
    review, overlay, *_ = _controller(tmp_path)
    review.logger = DebugLogger(console_output=False)
    router, _ = _router(tmp_path)
    router._review = review
    router._kitty_title_provider = lambda: "first - Demo - feature/review"
    router._focused_prompt_history_launcher = MagicMock()

    assert router.route(_event(ecodes.KEY_F4, 1)) == (False, None, None)
    probe.assert_any_call(logger=review.logger)
    assert not review.preparing_open
    assert "src/a.py" in overlay.last_text()
    router.route(_event(ecodes.KEY_F4, 0))
    router.route(_event(ecodes.KEY_ESC, 1))
    router.route(_event(ecodes.KEY_ESC, 0))
    assert not review.active
    assert router.route(_event(ecodes.KEY_F8, 1)) == (False, None, None)
    router._focused_prompt_history_launcher.assert_called_once_with()
    print(None)
