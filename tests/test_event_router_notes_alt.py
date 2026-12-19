"""Tests for test_event_router_notes: alt scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_alt_enter_while_editing_todo_just_saves_and_stops_editing(tmp_path):
    """Alt+Enter no longer sends while editing: it saves the text and exits edit.

    F2 now edits the note's text in place inside the list; Enter/Esc (with or
    without Alt) only stop editing, so the note stays a todo and sending is the
    normal list Enter afterwards.
    """
    router, store = _router(tmp_path, notes=["task"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_F2, 1))
    assert router._notes.mode == "text_edit"
    router.route(_event(ecodes.KEY_LEFTALT, 1))

    decision = router.route(_event(ecodes.KEY_ENTER, 1))

    assert decision == (False, None, None)
    # Saved and back to browsing; the note is still an unpromoted todo.
    assert router._notes.mode == "view"
    assert store.read_newest_first() == ["task"]
    assert router._notes.in_progress_store.read_newest_first() == []
    assert router.in_notes_mode is True




def test_alt_shift_left_opens_brain_dump_from_the_desktop(tmp_path):
    """The global chord opens the brain dump with no § prefix and no overlay open."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)

    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
    decision = router.route(_event(ecodes.KEY_LEFT, 1))

    assert decision == (False, None, None)
    assert router.in_notes_mode is True
    assert router._notes.mode == "compose"
    assert router._notes._brain_dump is True
    assert ("set_color", BRAIN_DUMP_OVERLAY_COLOR) in overlay.calls




def test_alt_shift_left_mid_sequence_opens_brain_dump(tmp_path):
    """The chord abandons an in-progress § capture rather than being eaten by it."""
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))

    router.route(_event(ecodes.KEY_LEFT, 1))

    assert router.in_notes_mode is True
    assert router._notes._brain_dump is True
    assert router._context.active is False




def test_alt_shift_left_ignored_while_command_mode_owns_the_keyboard(tmp_path):
    """Modes that swallow every key keep priority over the global chord."""
    router, _ = _router(tmp_path)
    router._command_mode.active = True

    router.route(_event(ecodes.KEY_LEFTALT, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))

    assert router.in_notes_mode is False
