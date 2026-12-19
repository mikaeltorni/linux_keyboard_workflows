"""Tests for test_event_router_notes: section scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_section_then_down_opens_notes(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    assert (forward, binding, flush) == (False, None, None)
    assert router.in_notes_mode is True




def test_section_then_f1_opens_help_without_opening_notes_first(tmp_path):
    """Open terminal help without activating the Notes menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    import time
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, notes=["a"], overlay=overlay)

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_F1, 1))

    assert decision == (False, None, None)
    assert router.in_section_help_mode is True
    assert router.in_notes_mode is False
    deadline = time.monotonic() + 5
    while router._async_section_help._running and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not router._async_section_help._running
    assert "TERMINAL HOTKEYS" in overlay.last_update()
    assert "F4" in overlay.last_update()
    assert "NOTES HOTKEYS" not in overlay.last_update()

    close_decision = router.route(_event(ecodes.KEY_ESC, 1))
    assert close_decision == (False, None, None)
    assert router.in_section_help_mode is False
    assert router.in_notes_mode is False
    print(None)




def test_section_then_right_opens_worktree_review_without_blocking_router(tmp_path):
    review = MagicMock()
    review.active = False

    def open_review(*args, **kwargs):
        review.active = True
        return False, None, None

    review.open.side_effect = open_review
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    router.route(_event(SECTION, 1))
    # Plain Right opens the review without forcing vibe-mode override.
    decision = router.route(_event(ecodes.KEY_RIGHT, 1))

    assert decision == (False, None, None)
    assert router.in_review_mode is True
    review.open.assert_called_once_with(force=False)




def test_section_then_enter_untagged_note_neither_pastes_nor_promotes(tmp_path):
    """Enter no longer pastes, and the repo gate holds the note in place.

    Enter used to return a ``paste_command`` binding; it now starts the
    send-to-agent flow instead. An untagged note must not leave the todo
    collection while the user is still being asked to tag a project, so the
    key is swallowed, nothing is promoted, and the overlay stays open.
    """
    router, store = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))  # cursor on "b" (newest)
    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))
    assert forward is False and flush is None
    assert binding is None
    assert store.read_newest_first() == ["b", "a"]
    assert router._notes.in_progress_store.read_newest_first() == []
    assert router.in_notes_mode is True




def test_section_then_enter_promotes_repo_tagged_note_to_in_progress(tmp_path):
    """A note whose project resolves to a repo is promoted and opens the menu."""
    router, store = _router(tmp_path, notes=["a", "b"])
    _tag_note_with_repo_project(store, "b", tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))  # cursor on "b" (newest)
    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))
    assert forward is False and flush is None
    assert binding is None
    assert store.read_newest_first() == ["a"]
    assert router._notes.in_progress_store.read_newest_first() == ["b"]
    assert router._notes.mode == "agent"
    assert router.in_notes_mode is True




def test_section_then_left_composes_and_saves(tmp_path):
    router, store = _router(tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    router.route(_event(ecodes.KEY_H, 1))
    router.route(_event(ecodes.KEY_I, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert store.read_newest_first() == ["hi"]
    assert router.in_notes_mode is False




def test_section_ctrl_left_opens_todo_quick_compose(tmp_path):
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_LEFT, 1))
    assert (forward, binding, flush) == (False, None, None)
    assert router.in_notes_mode is True
    assert router._notes.mode == "compose"
    assert router._notes._todo_quick is True
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) in overlay.calls
    assert "add straight to the In Progress list" in overlay.last_update()




def test_section_ctrl_left_mid_sequence_opens_todo_quick_compose(tmp_path):
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, store = _router(tmp_path, bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    assert router._notes._todo_quick is True
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    router.route(_event(ecodes.KEY_H, 1))
    router.route(_event(ecodes.KEY_I, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert router._notes.in_progress_store.read_newest_first() == ["hi"]
    assert store.read_newest_first() == []




def test_section_then_wheel_down_opens_notes_at_top(tmp_path):
    router, _ = _router(tmp_path, notes=["old", "new"])
    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_wheel_event(-1))
    assert (forward, binding, flush) == (False, None, None)
    assert router.in_notes_mode is True
    assert router._notes.cursor == 0




def test_section_then_wheel_up_opens_notes_at_bottom(tmp_path):
    router, _ = _router(tmp_path, notes=["old", "mid", "new"])
    router.route(_event(SECTION, 1))
    router.route(_wheel_event(1))
    assert router.in_notes_mode is True
    assert router._notes.cursor == 2




def test_section_then_ctrl_right_forces_review_open(tmp_path):
    review = MagicMock(active=False)
    captured = {}

    def open_review(*args, **kwargs):
        captured.update(kwargs)
        review.active = True
        return False, None, None

    review.open.side_effect = open_review
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    router.route(_event(SECTION, 1))
    # Holding Ctrl overrides vibe mode and forces the review to include its sessions.
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    decision = router.route(_event(ecodes.KEY_RIGHT, 1))

    assert decision == (False, None, None)
    assert router.in_review_mode is True
    review.open.assert_called_once_with(force=True)




def test_section_then_8_escape_cancels_without_copying(tmp_path):
    """Esc cancels the focused prompt copy without invoking ACC."""
    launcher = MagicMock()
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_prompt_copy_launcher = launcher
    router._arm_focused_prompt_copy("AI - Demo - codex")

    assert router.route(_event(ecodes.KEY_ESC, 1)) == (False, None, None)
    launcher.confirm.assert_not_called()
    assert router._pending_focused_prompt_copy_title is None




def test_section_dismisses_vibe_result_and_opens_notes(tmp_path):
    """§ must reopen the notes menu on top of a background §+0 result card."""
    review = MagicMock(active=True)
    review.input_passthrough = True

    def close():
        review.active = False
        review.input_passthrough = False
        return False, None, None

    review.close.side_effect = close
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    assert router.route(_event(SECTION, 1)) == (False, None, None)
    review.close.assert_called_once_with()
    review.handle_key.assert_not_called()
    assert router.route(_event(ecodes.KEY_DOWN, 1)) == (False, None, None)
    assert router.in_notes_mode is True




def test_section_release_still_passes_through_vibe_result(tmp_path):
    """Only the § press dismisses the card; its release keeps passing through."""
    review = MagicMock(active=True)
    review.input_passthrough = True
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    assert router.route(_event(SECTION, 0)) == (True, None, None)
    review.close.assert_not_called()




def test_section_then_right_opens_review_without_force(tmp_path):
    review = MagicMock(active=False)
    captured = {}

    def open_review(*args, **kwargs):
        captured.update(kwargs)
        review.active = True
        return False, None, None

    review.open.side_effect = open_review
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_RIGHT, 1))

    assert decision == (False, None, None)
    assert router.in_review_mode is True
    review.open.assert_called_once_with(force=False)




def test_section_then_home_returns_the_focused_window_task_to_todo(tmp_path):
    """§ + Home on an agent window confirms a move back to the todo list."""
    review = MagicMock(active=False)

    def open_for_title_action(title, action):
        review.active = True
        return False, None, None

    review.open_for_title_action.side_effect = open_for_title_action
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_HOME, 1))

    assert decision == (False, None, None)
    review.open_for_title_action.assert_called_once_with(
        "Ship it - Demo - feature/x", "todo"
    )
    assert router._notes.active is False  # the browse list did not open




def test_section_then_home_still_opens_the_paginated_browse_list(tmp_path):
    """Outside an agent window § + Home keeps its paginated notes opener."""
    review = MagicMock(active=False)
    review.open_for_title_action.return_value = None
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "plain shell"

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_HOME, 1))

    assert decision == (False, None, None)
    review.open_for_title_action.assert_called_once_with("plain shell", "todo")
    assert router._notes.active is True
    assert router._notes.paginated is True





@pytest.mark.parametrize("reset", [False, True])
def test_section_f1_returns_while_terminal_help_render_is_delayed(tmp_path, monkeypatch, reset):
    """Keep global F1 responsive and discard its result after input reset.

    Parameters: tmp_path - isolated notes directory; monkeypatch - worker replacement; reset - whether to reset input state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, reset={reset}")
    from threading import Event, Thread

    overlay = _RecordingOverlay()
    router, _store = _router(tmp_path, notes=["task"], overlay=overlay)
    started, release, finished = Event(), Event(), Event()
    workers = []

    def delayed_start(request, results, wakeup):
        """Start a controlled render without waiting for its result.

        Parameters: request - render settings; results - result queue; wakeup - completion callback.
        Returns: the started test worker.
        """
        print(f"request={request}, results={results}, wakeup={wakeup}")
        def run():
            """Deliver terminal help after the test releases the worker.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            started.set()
            release.wait(3)
            results.put({"text": "terminal help", "pages": 1})
            wakeup()
            finished.set()
            print(None)
        worker = Thread(target=run, daemon=True)
        workers.append(worker)
        worker.start()
        print(worker)
        return worker

    returned = Event()

    def press_f1():
        """Send the section-key F1 sequence and signal when routing returns.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        router.route(_event(SECTION, 1))
        router.route(_event(ecodes.KEY_F1, 1))
        returned.set()
        print(None)

    monkeypatch.setattr("src.hotkey.help_worker.start_help_render", delayed_start)
    input_thread = Thread(target=press_f1, daemon=True)
    input_thread.start()
    try:
        assert started.wait(1), "terminal F1 did not start its render"
        assert returned.wait(0.5), "terminal F1 waited for its render"
        assert router.in_section_help_mode
        if reset:
            router.reset_after_input_loss(reason="test")
    finally:
        release.set()
        input_thread.join(timeout=3)
        for worker in workers:
            worker.join(timeout=3)
    assert finished.wait(1)
    if reset:
        assert overlay.last_update() != "terminal help"
    print(None)
