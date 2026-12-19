"""Tests for test_notes_mode: f9 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_f9_arms_restore_prompt_with_original_preview(tmp_path):
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    controller, overlay, store = _controller(tmp_path)
    _refined_note(store, "buy milk", "Purchase whole milk from the corner shop")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    forward, binding, flush = controller.handle(
        _event(ORIGINAL_RESTORE_KEYCODE), shift_down=set()
    )

    assert (forward, binding, flush) == (False, None, None)
    assert controller._pending_original_restore is not None
    footer = overlay.last_update().splitlines()[-1]
    assert "restore original form" in footer
    assert "buy milk" in footer
    assert "enter-restore" in footer
    assert "esc-cancel" in footer




def test_f9_enter_restores_original_text(tmp_path):
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    controller, _, store = _controller(tmp_path)
    _refined_note(store, "buy milk", "Purchase whole milk")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "buy milk"
    # The undo copy is consumed so a later rewrite can capture a fresh one.
    assert entry.original_text is None
    assert controller._pending_original_restore is None
    assert controller.active is True




def test_f9_esc_leaves_refined_text_untouched(tmp_path):
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    controller, _, store = _controller(tmp_path)
    _refined_note(store, "buy milk", "Purchase whole milk")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "Purchase whole milk"
    assert entry.original_text == "buy milk"
    assert controller._pending_original_restore is None
    assert controller.active is True




def test_f9_on_note_without_saved_original_says_so(tmp_path):
    from src.hotkey.notes_mode import (
        NO_ORIGINAL_TEXT_MESSAGE,
        ORIGINAL_RESTORE_KEYCODE,
    )

    controller, overlay, store = _controller(tmp_path, notes=["never rewritten"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    forward, binding, flush = controller.handle(
        _event(ORIGINAL_RESTORE_KEYCODE), shift_down=set()
    )

    # Swallowed so the key never leaks to the focused window, but no prompt.
    assert (forward, binding, flush) == (False, None, None)
    assert controller._pending_original_restore is None
    assert store.read_entries_sorted()[0].text == "never rewritten"
    # A silent no-op reads as a dead key — the overlay has to explain itself.
    assert NO_ORIGINAL_TEXT_MESSAGE in overlay.last_update()




def test_f9_without_saved_original_flashes_red_popup_that_self_dismisses(
    tmp_path, monkeypatch
):
    from src.hotkey import notes_mode as notes_mode_module
    from src.hotkey.notes_mode import (
        CONFIRM_OVERLAY_COLOR,
        NO_ORIGINAL_TEXT_MESSAGE,
        ORIGINAL_RESTORE_KEYCODE,
    )

    monkeypatch.setattr(notes_mode_module, "MISSING_ORIGINAL_FLASH_SECONDS", 0.05)
    confirm = RecordingOverlay()
    controller, _, _ = _controller(
        tmp_path, notes=["never rewritten"], confirm_overlay=confirm
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    hides_before = confirm.calls.count(("hide",))

    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    # Danger red, not the purple restore color: nothing is being recovered.
    assert confirm.calls[-3] == ("set_color", CONFIRM_OVERLAY_COLOR)
    assert NO_ORIGINAL_TEXT_MESSAGE in confirm.last_update()
    assert controller._pending_original_restore is None
    # It is a warning, not a prompt: it goes away without any keypress.
    deadline = time.time() + 3.0
    while time.time() < deadline and confirm.calls.count(("hide",)) == hides_before:
        time.sleep(0.02)
    assert confirm.calls.count(("hide",)) == hides_before + 1




def test_f9_restore_prompt_swallows_unrelated_keys(tmp_path):
    from src.hotkey.notes_mode import ORIGINAL_RESTORE_KEYCODE

    controller, _, store = _controller(tmp_path)
    _refined_note(store, "buy milk", "Purchase whole milk")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ORIGINAL_RESTORE_KEYCODE), shift_down=set())

    for code in (ecodes.KEY_DOWN, ecodes.KEY_UP, ecodes.KEY_A):
        forward, binding, flush = controller.handle(_event(code), shift_down=set())
        assert (forward, binding, flush) == (False, None, None)

    assert controller._pending_original_restore is not None
    assert store.read_entries_sorted()[0].text == "Purchase whole milk"
