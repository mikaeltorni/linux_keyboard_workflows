"""Tests for test_event_router_notes: cancel scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



@pytest.mark.parametrize("cancel", ["escape", "new_section", "unplug"])
def test_cancel_pending_review_does_not_open_stale_confirmation(tmp_path, cancel):
    """Keep a cancelled review out of newer keyboard interactions.

    Parameters: tmp_path - isolated notes directory; cancel - cancellation path.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} cancel={cancel}")
    router, _ = _router(tmp_path)
    overlay = MagicMock()
    queued = []
    complete = MagicMock()

    def cancel_during_lookup():
        """Cancel after a worker begins resolving the original target.

        Parameters: none.
        Returns: the vibe project set for the superseded request.
        """
        print("parameters=none")
        if cancel == "unplug":
            router.reset_after_input_loss(reason="keyboard unplugged")
        else:
            code = SECTION if cancel == "new_section" else ecodes.KEY_ESC
            assert router.route(_event(code, 1)) == (False, None, None)
        result = {"demo"}
        print(result)
        return result

    router._review = CodeReviewController(
        overlay=overlay,
        vibe_project_provider=cancel_during_lookup,
        resolve_note_ids_for_title=lambda _: ["old-note"],
        complete_note=complete,
        submit=queued.append,
    )
    router._kitty_title_provider = lambda: "Old task - Demo - feature/old"
    router.route(_event(ecodes.KEY_F4, 1))
    assert router._review.preparing_open
    queued.pop(0)()
    assert not router.in_review_mode
    assert router._review.pending_vibe_complete is None
    assert router._context.active == (cancel == "new_section")
    overlay.show.assert_not_called()
    complete.assert_not_called()
    print(None)
