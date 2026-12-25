"""Tests for test_notes_mode: autopush scenarios (moved from tests/test_notes_mode.py)."""

from tests.native_tools import run_pa
from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_autopush_toggle_repaints_open_browse_without_moving_rows(tmp_path, monkeypatch):
    """Adopt both live setting transitions without editing notes or status positions.

    Parameters: tmp_path - scratch root; monkeypatch - patch fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    import time
    controller, overlay, config = _autopush_footer_controller(tmp_path, monkeypatch, True)
    original_notes = controller.store.path.read_bytes()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = notes_overlay_markup(format_notes_overlay_text(overlay.last_update(), wrap_char_count=240))[0].splitlines()
    for enabled in (False, True, False, True):
        run_pa(tmp_path, tmp_path / "cache", "ap", "on" if enabled else "off", KBW_NOTES_GIT_CONFIG=str(config))
        deadline = time.monotonic() + 3
        while ("AUTO-PUSH OFF" in format_notes_overlay_text(overlay.last_update(), wrap_char_count=240)) is enabled and time.monotonic() < deadline:
            time.sleep(0.01)
        after = notes_overlay_markup(format_notes_overlay_text(overlay.last_update(), wrap_char_count=240))[0].splitlines()
        assert ("AUTO-PUSH OFF" in "\n".join(after)) is (not enabled)
        assert len(after) == len(before)
        for original, current in zip(before, after):
            if "unpushed" in original:
                assert original.index("unpushed") == current.index("unpushed")
                assert original.index("TOTAL") == current.index("TOTAL")
            else:
                assert current == original
        assert controller.store.path.read_bytes() == original_notes
    controller.active = False
    print(None)




def test_autopush_setting_io_does_not_block_browse_input(tmp_path, monkeypatch):
    """Return from browse open and input while the configuration reader is stalled.

    Parameters: tmp_path - scratch root; monkeypatch - patch fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    import threading
    import time
    controller, overlay, config = _autopush_footer_controller(tmp_path, monkeypatch, False)
    entered = threading.Event()
    release = threading.Event()

    def blocked_read():
        """Hold the simulated config read on its worker until released.

        Parameters: none.
        Returns: False.
        """
        print("parameters=none")
        entered.set()
        release.wait(3)
        print(False)
        return False

    monkeypatch.setattr(controller.store.sync, "_live_auto_push", blocked_read)
    try:
        started = time.monotonic()
        controller.open_for_trigger(ecodes.KEY_DOWN)
        assert time.monotonic() - started < 0.5
        assert entered.wait(1)
        started = time.monotonic()
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
        assert time.monotonic() - started < 0.5
    finally:
        controller.active = False
        release.set()
    print(None)
