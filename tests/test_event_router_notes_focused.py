"""Tests for test_event_router_notes: focused scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_focused_review_keeps_routing_input_during_notes_lock(tmp_path):
    """Keep evdev routing live while F4 waits for the notes document.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, store = _router(tmp_path)
    title = "Ship it - Demo - feature/x"
    lookup_started = threading.Event()
    input_routed = threading.Event()
    shown = threading.Event()
    overlay = MagicMock()
    overlay.show.side_effect = lambda *args, **kwargs: shown.set()
    complete = MagicMock()

    def read_vibe_projects():
        """Read projects using the same real document lock as the service.

        Parameters: none.
        Returns: names of projects treated as vibe projects in this scenario.
        """
        print("parameters=none")
        lookup_started.set()
        store.read_projects()
        result = {"demo"}
        print(result)
        return result

    router._review = CodeReviewController(
        overlay=overlay,
        vibe_project_provider=read_vibe_projects,
        resolve_note_ids_for_title=lambda focused: ["note-1"] if focused == title else [],
        complete_note=complete,
    )
    router._kitty_title_provider = lambda: title
    decisions = []

    def route_keys():
        """Route the review shortcut and a complete ordinary keypress.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        for code, value in [
            (ecodes.KEY_F4, 1), (ecodes.KEY_F4, 0), (ecodes.KEY_A, 1),
            (ecodes.KEY_A, 2), (ecodes.KEY_A, 0),
        ]:
            decisions.append(router.route(_event(code, value)))
        decisions.append(router.route(_wheel_event(1)))
        input_routed.set()
        print(None)

    worker = threading.Thread(target=route_keys, daemon=True)
    try:
        with document_lock(store.path):
            worker.start()
            assert lookup_started.wait(2)
            assert input_routed.wait(0.5), "the grabbed input thread waited on the notes lock"
            assert decisions == [
                (False, None, None), (False, None, None),
                (True, None, None), (True, None, None), (True, None, None),
                (True, None, None),
            ]
            assert not shown.is_set()
        assert shown.wait(2)
        assert router.in_review_mode
        assert router._review.pending_vibe_complete == ("note-1",)
        router.route(_event(ecodes.KEY_ESC, 1))
        assert not router.in_review_mode
        complete.assert_not_called()
    finally:
        worker.join(timeout=2)
    print(None)
