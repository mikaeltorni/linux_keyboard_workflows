"""Tests for test_notes_mode: github scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_github_activity_log_refreshes_after_background_poll(tmp_path):
    """Entering the log queues a scan and repaints when its result is ready."""
    from src.hotkey.notes_keymap import PROJECT_ACTIVITY_LOG_KEYCODE
    from src.notes.notes_store import GithubActivityEntry

    controller, overlay, store = _controller(tmp_path, notes=[])
    requested = []
    wakeups = []
    controller.set_github_activity_refresh(lambda: requested.append(True))
    controller.set_external_edit_wakeup(lambda: wakeups.append(True))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(PROJECT_ACTIVITY_LOG_KEYCODE), shift_down=set())

    assert requested == [True]
    assert "checking GitHub" in overlay.last_update()

    store.append_github_activity([
        GithubActivityEntry(
            kind="starred",
            repository="mikaeltorni/programming_prompts",
            username="mikaeltorni",
            occurred_at="2026-09-20T20:00:00Z",
            detected_at="2026-09-20T20:01:00Z",
        )
    ])
    controller.queue_github_activity_poll_complete(store.read_github_activity())
    assert wakeups == [True]
    controller.drain_github_activity_poll_complete()

    assert "★ @mikaeltorni starred mikaeltorni/programming_prompts" in overlay.last_update()
    assert "checking GitHub" not in overlay.last_update()




def test_github_activity_log_never_reads_notes_store_on_input_thread(tmp_path):
    """Opening and repainting the log must not block grabbed device input."""
    from src.hotkey.notes_keymap import PROJECT_ACTIVITY_LOG_KEYCODE
    from src.notes.notes_store import GithubActivityEntry

    controller, overlay, store = _controller(tmp_path, notes=[])
    entry = GithubActivityEntry(
        kind="starred", repository="owner/repo", username="alice",
        occurred_at="2026-09-18T10:00:00Z", detected_at="2026-09-18T10:01:00Z",
    )
    controller.queue_github_activity_poll_complete([entry])
    store.read_github_activity = lambda: (_ for _ in ()).throw(
        AssertionError("notes I/O on input thread")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(PROJECT_ACTIVITY_LOG_KEYCODE), shift_down=set())
    controller.drain_github_activity_poll_complete()

    assert "★ @alice starred owner/repo" in overlay.last_update()




@pytest.mark.parametrize("keycode", [ecodes.KEY_ENTER, ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE])
def test_github_activity_exit_keys_return_to_projects(tmp_path, keycode):
    """Return from the activity log using each supported exit key.

    Parameters: tmp_path - isolated notes directory; keycode - activity exit key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} keycode={keycode}")
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = "github_activity"
    assert controller.handle(_event(keycode), shift_down=set()) == (False, None, None)
    assert controller.mode == "project"
    print(None)
