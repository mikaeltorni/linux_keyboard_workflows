"""Tests for test_event_router_notes: wheel scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_wheel_moves_selection_like_arrows_in_open_list(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b", "c"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_wheel_event(-1))
    assert router._notes.cursor == 1
    router.route(_wheel_event(1))
    assert router._notes.cursor == 0




def test_wheel_up_at_top_wraps_to_bottom(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b", "c"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._notes.cursor == 0
    router.route(_wheel_event(1))
    assert router._notes.cursor == 2




def test_wheel_down_at_bottom_wraps_to_top(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b", "c"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_UP, 1))
    assert router._notes.cursor == 2
    router.route(_wheel_event(-1))
    assert router._notes.cursor == 0




def test_wheel_without_section_forwards(tmp_path):
    router, _ = _router(tmp_path, notes=["a"])
    forward, binding, flush = router.route(_wheel_event(1))
    assert forward is True
    assert router.in_notes_mode is False




def test_wheel_forwards_in_compose_mode(tmp_path):
    router, _ = _router(tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    assert router._notes.mode == "compose"
    forward, binding, flush = router.route(_wheel_event(1))
    assert forward is True
    assert binding is None and flush is None




def test_wheel_mid_sequence_scrolls_suggestions(tmp_path):
    # After typing "k" the capture buffer is non-empty, so a wheel step must
    # scroll the live suggestion list (swallowing the step) rather than being
    # forwarded to the focused app.
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, notes=["a"], bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    forward, binding_out, flush = router.route(_wheel_event(1))
    assert (forward, binding_out, flush) == (False, None, None)
    assert router.in_notes_mode is False
    # A wheel-up step without an arrow press must also scroll, not open notes.
    router2, _ = _router(tmp_path, notes=["a"], bindings=[binding])
    router2.route(_event(SECTION, 1))
    router2.route(_event(ecodes.KEY_K, 1))
    fwd2, _, _ = router2.route(_wheel_event(-1))
    assert fwd2 is False




def test_wheel_after_prefix_highlight_moves_like_arrows(tmp_path):
    # §c opens the suggestion list for every c* binding; wheel-down/up should
    # move the highlight the same way Down/Up arrows do.
    c_bindings = [
        HotkeyBinding(sequence="cm", action="type_command", description="cm", command="cm"),
        HotkeyBinding(sequence="cat", action="type_command", description="cat", command="cat"),
        HotkeyBinding(sequence="casb", action="type_command", description="casb", command="casb"),
    ]
    char_map = {
        ecodes.KEY_C: "c",
        ecodes.KEY_M: "m",
        ecodes.KEY_A: "a",
        ecodes.KEY_T: "t",
        ecodes.KEY_S: "s",
        ecodes.KEY_B: "b",
    }
    router, _ = _router_with_chars(tmp_path, char_map, notes=["a"], bindings=c_bindings)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_C, 1))
    assert router._context.buffer == "c"
    assert router._context.selection == 0
    forward, _, _ = router.route(_wheel_event(-1))  # down -> row 1
    assert (forward, router._context.selection) == (False, 1)
    forward, _, _ = router.route(_wheel_event(-1))  # down -> row 2
    assert (forward, router._context.selection) == (False, 2)
    forward, _, _ = router.route(_wheel_event(1))  # up -> back to row 1
    assert (forward, router._context.selection) == (False, 1)




def test_wheel_after_prefix_wraps_around_ends(tmp_path):
    c_bindings = [
        HotkeyBinding(sequence="cm", action="type_command", description="cm", command="cm"),
        HotkeyBinding(sequence="cat", action="type_command", description="cat", command="cat"),
    ]
    char_map = {
        ecodes.KEY_C: "c",
        ecodes.KEY_M: "m",
        ecodes.KEY_A: "a",
        ecodes.KEY_T: "t",
    }
    router, _ = _router_with_chars(tmp_path, char_map, notes=["a"], bindings=c_bindings)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_C, 1))
    # At top (row 0), wheel-up wraps to the bottom row.
    forward, _, _ = router.route(_wheel_event(1))
    assert (forward, router._context.selection) == (False, 1)




def test_wheel_after_prefix_opens_notes_only_with_empty_buffer(tmp_path):
    # With a non-empty buffer the wheel scrolls suggestions, never notes.
    char_map = {ecodes.KEY_C: "c", ecodes.KEY_M: "m"}
    binding = HotkeyBinding(sequence="cm", action="type_command", description="x", command="x")
    router, _ = _router_with_chars(tmp_path, char_map, notes=["a"], bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_C, 1))
    router.route(_wheel_event(-1))
    assert router.in_notes_mode is False
    # With an empty buffer (bare §) the wheel still opens notes.
    router2, _ = _router(tmp_path, notes=["a", "b"])
    router2.route(_event(SECTION, 1))
    router2.route(_wheel_event(-1))
    assert router2.in_notes_mode is True
