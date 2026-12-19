"""Tests for test_event_router_notes: misc1 scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



@pytest.mark.parametrize(
    ("key", "workspace"),
    [(ecodes.KEY_1, 1), (ecodes.KEY_8, 8), (ecodes.KEY_0, 10)],
)
def test_project_menu_right_control_digit_sets_highlighted_workspace(
    tmp_path, key, workspace
):
    """Set the highlighted project's workspace through physical key events.

    Parameters: tmp_path - isolated notes directory; key - number-row keycode;
        workspace - expected one-based workspace.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} key={key} workspace={workspace}")
    overlay = _RecordingOverlay()
    router, store = _router(tmp_path, notes=["task"], overlay=overlay)
    for slot in range(1, 11):
        store.add_project(f"project-{slot:02}", (10, 20, 30))
    highlighted = store.read_projects()[1]

    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_P, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._notes.mode == "project"
    router.route(_event(ecodes.KEY_RIGHTCTRL, 1))
    assert router.route(_event(key, 1)) == (False, None, None)
    router.route(_event(key, 0))
    router.route(_event(ecodes.KEY_RIGHTCTRL, 0))

    assert router._notes.mode == "project"
    reopened = NotesStore(tmp_path / "notes.json")
    assert {
        project.id: project.workspace
        for project in reopened.read_projects()
        if project.workspace is not None
    } == {highlighted.id: workspace}
    assert reopened.read_entries_sorted()[0].project is None
    assert any(
        highlighted.name in line and f"W{workspace}" in line
        for line in overlay.last_update().splitlines()
    )
    print(None)




def test_f9_opens_codex_instance_picker(tmp_path):
    """Bare F9 opens the Codex login picker, not a sequence."""
    router, _ = _router(tmp_path, notes=["a"])
    router._codex_tmux_provider = lambda: "acc-codex0"
    forward, binding, flush = router.route(_event(ecodes.KEY_F9, 1))
    assert (forward, binding, flush) == (False, None, None)
    assert router.in_notes_mode is True
    assert router._notes.mode == "codex_instance"
    assert router._notes._codex_instance_picker["tmux_name"] == "acc-codex0"




def test_old_section_cx_chords_no_longer_open_the_picker(tmp_path):
    """§+¨ and §+å flushed to sequences when the picker moved to bare F9."""
    router, _ = _router(tmp_path, notes=["a"])
    for code in (ecodes.KEY_RIGHTBRACE, ecodes.KEY_LEFTBRACE):
        router.route(_event(SECTION, 1))
        forward, binding, flush = router.route(_event(code, 1))
        assert (forward, binding) == (False, None)
        assert flush == [code]
        assert router._notes.mode != "codex_instance"
        assert router._notes._codex_instance_picker is None




def test_codex_picker_renders_rows_after_notes_close_and_reopen(tmp_path):
    """A prior Notes close must not discard the CX picker's visible updates."""
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, notes=["temporary test note"], overlay=overlay)
    router._notes.overlay._active = lambda: False
    router._codex_tmux_provider = lambda: "acc-codex-focused"
    router._notes._codex_instance_rows = lambda: [
        {"id": 1, "remaining": "54·36", "selected": True},
        {"id": 2, "remaining": "90·83", "selected": False},
    ]
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_ESC, 1))
    assert router.in_notes_mode is False

    # Repeated picker opens must work too: closing it uses the same suppression.
    for _ in range(2):
        overlay.calls.clear()
        router.route(_event(ecodes.KEY_F9, 1))
        text = overlay.last_update()
        assert text is not None, "CX rows were suppressed after closing Notes"
        assert "acc-codex-focused" in text
        assert "▶ CX1" in text and "CX2" in text
        assert "54·36" in text and "90·83" in text
        router.route(_event(ecodes.KEY_DOWN, 1))
        assert "▶ CX2" in overlay.last_update()
        router.route(_event(ecodes.KEY_ESC, 1))
        assert router.in_notes_mode is False




def test_bare_rightbrace_is_forwarded_without_opening_picker(tmp_path):
    """The ¨ key remains inert unless the user pressed § first."""
    router, _ = _router(tmp_path, notes=["a"])
    router._codex_tmux_provider = lambda: pytest.fail(
        "bare ¨ must not inspect the focused tmux client"
    )
    forward, binding, flush = router.route(_event(ecodes.KEY_RIGHTBRACE, 1))
    assert (forward, binding, flush) == (True, None, None)
    assert router.in_notes_mode is False
    assert router._notes._codex_instance_picker is None




def test_failed_codex_switch_keeps_picker_and_displays_error(tmp_path):
    """A rejected retarget is visible and does not masquerade as success."""
    from types import SimpleNamespace

    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, overlay=overlay)
    router._notes.overlay._active = lambda: False
    router._codex_tmux_provider = lambda: "acc-codex-test"
    router._notes._codex_instance_rows = lambda: [{"id": 2, "remaining": "90·83"}]
    router._notes._codex_retarget_run = lambda *a, **k: SimpleNamespace(
        returncode=2, stdout="", stderr="acc ca instance: conversation is missing"
    )
    router.route(_event(ecodes.KEY_F9, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert router.in_notes_mode
    assert router._notes.mode == "codex_instance"
    assert "Switch failed" in overlay.last_update()
    assert "conversation is missing" in overlay.last_update()
    assert "CX2" in overlay.last_update()




def test_bare_aring_key_does_not_open_codex_instance_picker(tmp_path):
    """Ordinary å typing must not open the picker."""
    router, _ = _router(tmp_path, notes=["a"])
    forward, binding, flush = router.route(_event(ecodes.KEY_LEFTBRACE, 1))
    assert forward is True
    assert router.in_notes_mode is False




def test_f8_routes_goal_refinement_without_any_modifier_state(tmp_path):
    """The physical F8 event opens Goal refinement without touching R routing."""
    router, _ = _router(tmp_path, notes=["make auth better"])
    queued = []
    router._notes._goal_refinement_thread_runner = queued.append
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))

    decision = router.route(_event(ecodes.KEY_F8, 1))

    assert decision == (False, None, None)
    assert router._notes.mode == "goal_refinement"
    assert len(queued) == 1




def test_ctrl_alt_enter_on_in_progress_reaches_chat_handoff(tmp_path):
    """The physical Ctrl+Alt+Enter chord reaches only the chat-handoff path."""
    router, _store = _router(tmp_path, notes=["task"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_RIGHT, 1))
    router._notes._handoff_chat_to_agent = MagicMock(
        return_value=(False, None, None)
    )
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_LEFTALT, 1))

    decision = router.route(_event(ecodes.KEY_ENTER, 1))

    assert decision == (False, None, None)
    router._notes._handoff_chat_to_agent.assert_called_once_with(0)




def test_router_passes_plain_arrows_to_compose_deadline_popup(tmp_path):
    router, store = _router(tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    router.route(_event(ecodes.KEY_H, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_T, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    initial = router._notes._deadline_value

    router.route(_event(ecodes.KEY_UP, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_N, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    router.route(_event(ecodes.KEY_ENTER, 1))

    assert store.read_entries_sorted()[0].deadline is not None
    assert store.read_entries_sorted()[0].deadline_datetime() != initial
    assert store.read_entries_sorted()[0].notify is False




def test_arrow_without_section_is_not_captured(tmp_path):
    router, _ = _router(tmp_path, notes=["a"])
    # No § prefix: a bare Down arrow must forward normally, not open notes.
    forward, binding, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    assert forward is True
    assert router.in_notes_mode is False




def test_arrow_after_a_sequence_char_navigates_suggestions_not_notes(tmp_path):
    # A "kd" binding keeps the capture active after "k" (prefix match), so the
    # subsequent Down arrives mid-sequence with a non-empty buffer.
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, notes=["a"], bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))  # buffer now "k", still capturing
    # Buffer is non-empty, so Down highlights the live suggestion list rather
    # than opening the notes browse menu or flushing the sequence.
    forward, binding_out, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    assert router.in_notes_mode is False
    assert (forward, binding_out, flush) == (False, None, None)




def test_right_after_a_sequence_char_selects_the_highlighted_suggestion(tmp_path):
    # §k narrows to the single "kd" binding; Right executes it without the user
    # having to type the final "d".
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, notes=["a"], bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))  # buffer "k", suggestion list shows "kd"
    forward, binding_out, flush = router.route(_event(ecodes.KEY_RIGHT, 1))
    assert forward is False and flush is None
    assert binding_out is binding




def test_left_after_a_sequence_char_opens_note_compose(tmp_path):
    # Left has no role while narrowing a sequence, so it starts a new note.
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, store = _router(tmp_path, bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))  # buffer "k"
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    router.route(_event(ecodes.KEY_H, 1))
    router.route(_event(ecodes.KEY_I, 1))
    router.route(_event(ecodes.KEY_ENTER, 1))
    assert store.read_newest_first() == ["hi"]




def test_delete_archives_note_through_router(tmp_path):
    router, store = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_DELETE, 1))
    assert store.read_newest_first() == ["a"]
    assert router._notes.history_store.read_newest_first() == ["b"]




def test_shift_delete_through_router_arms_confirmation(tmp_path):
    router, store = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
    router.route(_event(ecodes.KEY_DELETE, 1))
    assert store.read_newest_first() == ["b", "a"]
    assert router._notes.history_store.read_newest_first() == []
    assert router._notes._pending_delete is not None




def test_pagedown_opens_used_archive_not_done_through_router(tmp_path):
    router, _ = _router(
        tmp_path, notes=["a"], history=["archived"], done=["finished"]
    )
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_HOME, 1))
    assert router._notes.list_kind == "done"
    router.route(_event(ecodes.KEY_PAGEDOWN, 1))
    assert router._notes.list_kind == "history"
    assert router._notes.history_store.read_newest_first() == ["archived"]




def test_notes_disabled_without_store(tmp_path):
    translator = MagicMock()
    translator.keycode_to_char.side_effect = lambda code: None
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
    )
    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    # With no store, §+Down is just a charless capture key -> flush, no notes.
    assert router.in_notes_mode is False
    assert flush is not None




def test_mouse_button_forwards_while_notes_browse_open(tmp_path):
    router, _ = _router(tmp_path, notes=["a", "b"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router.in_notes_mode is True
    # A left-click press/release must reach the desktop, not be swallowed by the
    # browse list handler while the overlay is open.
    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert (forward, binding, flush) == (True, None, None)
    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 0))
    assert (forward, binding, flush) == (True, None, None)




def test_mouse_button_forwards_while_notes_compose_open(tmp_path):
    router, _ = _router(tmp_path)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router.in_notes_mode is True
    assert router._notes.mode == "compose"
    forward, binding, flush = router.route(_button_event(ecodes.BTN_RIGHT, 1))
    assert forward is True




def test_mouse_button_forwards_during_capture_without_overlay_nav(tmp_path):
    binding = HotkeyBinding(sequence="kd", action="type_command", description="x", command="x")
    router, _ = _router(tmp_path, bindings=[binding])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_K, 1))
    assert router._context.active is True
    forward, binding_out, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert forward is True




def test_mouse_button_does_not_open_notes(tmp_path):
    router, _ = _router(tmp_path, notes=["a"])
    # A click with no § prefix must forward and must NOT start notes mode.
    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert forward is True
    assert router.in_notes_mode is False




def test_external_edit_suspends_notes_and_forwards_mouse(tmp_path):
    """Ctrl+Shift+E must hide the browse UI and release pointer/keyboard capture."""
    import threading
    import time

    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, notes=["edit me"], overlay=overlay)
    started = threading.Event()

    def editor(note_id, text, logger=None):
        started.set()
        time.sleep(0.3)
        return text

    router._notes._external_editor = editor
    router._notes.set_external_edit_wakeup(router._notes.drain_external_edit_completion)

    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router.in_notes_mode is True
    # External edit lives on Ctrl+Shift+E; plain Ctrl+E is reserved for event
    # removal (see notes_mode._handle_browse_key ctrl_e dispatch).
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_LEFTSHIFT, 1))
    router.route(_event(ecodes.KEY_E, 1))
    assert started.wait(timeout=2)
    assert router._notes._external_edit_in_progress is True
    assert router.in_notes_mode is False
    assert ("hide",) in overlay.calls

    move = MagicMock()
    move.type = ecodes.EV_REL
    move.code = ecodes.REL_Y
    move.value = -3
    forward, binding, flush = router.route(move)
    assert (forward, binding, flush) == (True, None, None)

    forward, binding, flush = router.route(_button_event(ecodes.BTN_LEFT, 1))
    assert (forward, binding, flush) == (True, None, None)

    forward, binding, flush = router.route(_wheel_event(1))
    assert (forward, binding, flush) == (True, None, None)




def test_f4_opens_title_scoped_review_when_kitty_focused(tmp_path):
    """F4 routes to open_for_title when a kitty window title is available."""
    review = MagicMock(active=False)
    review.open_for_title.return_value = (False, None, None)
    review.active = False

    def open_for_title(title):
        review.active = True
        return False, None, None

    review.open_for_title.side_effect = open_for_title
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    decision = router.route(_event(ecodes.KEY_F4, 1))

    assert decision == (False, None, None)
    assert router.in_review_mode is True
    review.open_for_title.assert_called_once_with("Ship it - Demo - feature/x")
    review.open.assert_not_called()




def test_kp0_no_longer_opens_title_scoped_review(tmp_path):
    """Keypad 0 flushed to a sequence when the review entry moved to bare F4."""
    review = MagicMock(active=False)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    router.route(_event(SECTION, 1))
    decision = router.route(_event(ecodes.KEY_KP0, 1))

    assert decision == (False, None, [ecodes.KEY_KP0])
    review.open_for_title.assert_not_called()




def test_f4_forwards_without_kitty_title(tmp_path):
    """Non-kitty focus must not swallow F4 into a broken title-review path."""
    review = MagicMock(active=False)
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: None

    decision = router.route(_event(ecodes.KEY_F4, 1))

    review.open_for_title.assert_not_called()
    assert decision == (True, None, None)
    assert router.in_review_mode is False




def test_f6_launches_focused_transfer_and_returns_immediately(tmp_path):
    """F6 swallows the key and delegates without blocking the input loop."""
    launched: list[bool] = []
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_transfer_launcher = lambda: launched.append(True)

    decision = router.route(_event(ecodes.KEY_F6, 1))

    assert decision == (False, None, None)
    assert launched == [True]
    assert router._context.active is False




def test_f7_launches_stopped_batch_without_blocking(tmp_path):
    """F7 reaches ACC's batch picker without an active note."""
    launched: list[bool] = []
    router, _ = _router(tmp_path, notes=["a"])
    router._stopped_batch_transfer_launcher = lambda: launched.append(True)

    assert router.route(_event(ecodes.KEY_F7, 1)) == (False, None, None)
    assert launched == [True]
    assert router._context.active is False




def test_f8_launches_focused_prompt_history_without_blocking(tmp_path):
    """F8 hands off to a worker and leaves the evdev loop free."""
    launched: list[bool] = []
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_prompt_history_launcher = lambda: launched.append(True)

    assert router.route(_event(ecodes.KEY_F8, 1)) == (False, None, None)
    assert launched == [True]
    assert router._context.active is False




def test_f8_is_available_without_notes_overlay():
    """The focused console history shortcut does not depend on notes state."""
    launched: list[bool] = []
    router = EventRouter(
        section_keycodes=[SECTION], section_chars=[], bindings=[],
        translator=MagicMock(),
        focused_prompt_history_launcher=lambda: launched.append(True),
    )
    assert router.route(_event(ecodes.KEY_F8, 1)) == (False, None, None)
    assert launched == [True]




def test_history_time_uses_relative_today_and_dates_for_older_days():
    zone = timezone(timedelta(hours=3))
    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    assert _format_history_timestamp("2026-09-24T11:53:00Z", now, zone) == (
        "14:53 · 7 minutes ago"
    )
    assert _format_history_timestamp("2026-09-24T11:59:00Z", now, zone) == (
        "14:59 · 1 minute ago"
    )
    assert _format_history_timestamp("2026-09-24T09:45:00Z", now, zone) == (
        "12:45 · 2 hours ago"
    )
    assert _format_history_timestamp("2026-09-24T11:00:00Z", now, zone) == (
        "14:00 · 1 hour ago"
    )
    assert _format_history_timestamp("2026-09-23T11:00:00Z", now, zone) == (
        "23 Sep 14:00"
    )
    assert _format_history_timestamp("2026-01-02T11:00:00Z", now, zone) == (
        "2 Jan 14:00"
    )
    just_after_midnight = datetime(2026, 9, 23, 21, 10, tzinfo=timezone.utc)
    assert _format_history_timestamp("2026-09-23T20:50:00Z", just_after_midnight, zone) == (
        "23 Sep 23:50"
    )
    assert _format_history_timestamp("2025-09-23T11:00:00Z", now, zone) == (
        "23 Sep 2025 14:00"
    )
    assert _format_history_timestamp("bad", now, zone) == ""




def test_history_time_can_omit_repeated_age_on_today_agent_reply():
    zone = timezone(timedelta(hours=3))
    now = datetime(2026, 9, 24, 12, 0, tzinfo=timezone.utc)
    assert _format_history_timestamp(
        "2026-09-24T09:45:00Z", now, zone, include_relative_age=False,
    ) == "12:45"
    assert _format_history_timestamp(
        "2026-09-23T11:00:00Z", now, zone, include_relative_age=False,
    ) == "23 Sep 14:00"




def test_f6_is_independent_of_notes_overlay(tmp_path):
    """The global transfer launcher remains available when notes are disabled."""
    translator = MagicMock()
    launched: list[bool] = []
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
        focused_transfer_launcher=lambda: launched.append(True),
    )

    assert router.route(_event(ecodes.KEY_F6, 1)) == (False, None, None)
    assert launched == [True]




def test_f5_arms_prompt_copy_and_enter_confirms_without_closing_source(
    tmp_path,
):
    """F5 confirms the focused prompt copy while leaving the agent untouched."""
    launcher = MagicMock()
    overlay = _RecordingOverlay()
    router, _ = _router(tmp_path, notes=["a"])
    router._focused_prompt_copy_launcher = launcher
    router._confirm_overlay = overlay

    assert router.route(_event(ecodes.KEY_F5, 1)) == (False, None, None)
    launcher.launch.assert_called_once_with()
    assert router._context.active is False

    router._arm_focused_prompt_copy("AI - Demo - codex")
    assert "enter-confirm" in overlay.last_update()
    assert router.route(_event(ecodes.KEY_ENTER, 1)) == (False, None, None)
    launcher.confirm.assert_called_once_with("AI - Demo - codex")
    assert router._pending_focused_prompt_copy_title is None
    assert ("hide",) in overlay.calls




def test_vibe_result_forwards_keys_and_wheel_without_capture(tmp_path):
    """A completed §+0 card is visual-only while its auto-close timer runs."""
    review = MagicMock(active=True)
    review.input_passthrough = True
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review

    assert router.route(_event(ecodes.KEY_LEFTCTRL, 1)) == (True, None, None)
    assert router.route(_event(ecodes.KEY_ESC, 1)) == (True, None, None)
    assert router.route(_event(ecodes.KEY_A, 2)) == (True, None, None)
    assert router.route(_wheel_event(1)) == (True, None, None)
    assert router.route(_event(ecodes.KEY_LEFTCTRL, 0)) == (True, None, None)
    assert router.wheel_capture_active is False
    review.handle_key.assert_not_called()




def test_movement_event_forwards_while_notes_open(tmp_path):
    router, _ = _router(tmp_path, notes=["a"])
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router.in_notes_mode is True
    move = MagicMock()
    move.type = ecodes.EV_REL
    move.code = ecodes.REL_X
    move.value = 12
    forward, binding, flush = router.route(move)
    assert forward is True




def test_plain_alt_left_is_forwarded_so_browser_back_still_works(tmp_path):
    """Alt+Left alone is the universal Back chord; it must reach the app."""
    router, _ = _router(tmp_path)

    router.route(_event(ecodes.KEY_LEFTALT, 1))
    forward, binding, flush = router.route(_event(ecodes.KEY_LEFT, 1))

    assert forward is True
    assert (binding, flush) == (None, None)
    assert router.in_notes_mode is False




def test_f11_archives_the_focused_window_note(tmp_path):
    """F11 routes to the archive confirm for the focused kitty note."""
    review = MagicMock(active=False)

    def open_for_title_action(title, action):
        review.active = True
        return False, None, None

    review.open_for_title_action.side_effect = open_for_title_action
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    decision = router.route(_event(ecodes.KEY_F11, 1))

    assert decision == (False, None, None)
    review.open_for_title_action.assert_called_once_with(
        "Ship it - Demo - feature/x", "archive"
    )
    review.open_for_title.assert_not_called()




def test_f11_forwards_when_no_note_resolves(tmp_path):
    """An unresolved window leaves F11 to the app instead of swallowing it."""
    review = MagicMock(active=False)
    review.open_for_title_action.return_value = None
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "plain shell"

    decision = router.route(_event(ecodes.KEY_F11, 1))

    review.open_for_title_action.assert_called_once_with("plain shell", "archive")
    assert router.in_review_mode is False
    assert decision == (True, None, None)




def test_f12_deletes_the_focused_window_note(tmp_path):
    """F12 routes to the delete warning for the focused kitty note."""
    review = MagicMock(active=False)

    def open_for_title_action(title, action):
        review.active = True
        return False, None, None

    review.open_for_title_action.side_effect = open_for_title_action
    router, _ = _router(tmp_path, notes=["a"])
    router._review = review
    router._kitty_title_provider = lambda: "Ship it - Demo - feature/x"

    decision = router.route(_event(ecodes.KEY_F12, 1))

    assert decision == (False, None, None)
    review.open_for_title_action.assert_called_once_with(
        "Ship it - Demo - feature/x", "delete"
    )




def test_default_history_worker_probes_focused_window_geometry(tmp_path, monkeypatch):
    """Use the geometry probe on the default F8 integration path.

    Parameters: tmp_path - isolated notes directory; monkeypatch - restores focus providers.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setattr(event_router, "xprop_active_kitty_window_geometry", lambda: (700, 400, 1000, 600))
    monkeypatch.setattr(event_router, "xprop_active_kitty_window_title", lambda: "ACC Demo")
    overlay = _RecordingOverlay()
    overlay.set_center_at = MagicMock()
    router, _ = _router(tmp_path, overlay=overlay)
    router._confirm_overlay = overlay
    worker = router._focused_prompt_history_launcher.__self__
    worker._process_runner = lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, '{"prompts":["hello"]}')
    router._focused_prompt_history_launcher = worker._launch_worker
    router.route(_event(ecodes.KEY_F8, 1))
    overlay.set_center_at.assert_called_once_with(700, 400, 900, 540)
    print(None)




def test_rebound_cx_function_key_opens_picker_bare(tmp_path, monkeypatch):
    """Rebinding the CX picker constant moves the bare function key with it.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the keymap binding.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import event_router, notes_keymap

    monkeypatch.setattr(notes_keymap, "FOCUSED_CODEX_INSTANCE_KEYCODE", ecodes.KEY_F13)
    monkeypatch.setattr(event_router, "FOCUSED_CODEX_INSTANCE_KEYCODE", ecodes.KEY_F13)
    router, _ = _router(tmp_path, notes=["a"])
    assert router.route(_event(ecodes.KEY_F9, 1)) == (True, None, None)
    assert not router.in_notes_mode
    assert router.route(_event(ecodes.KEY_F13, 1)) == (False, None, None)
    assert router._notes.mode == "codex_instance"
    print(None)
