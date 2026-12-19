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
