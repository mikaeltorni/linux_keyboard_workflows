"""Tests for test_notes_mode: compose_event scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



@pytest.mark.parametrize(("hour", "next_hour"), ((12, 13), (23, 0)))
def test_compose_event_toggle_opens_the_same_date_popup(tmp_path, hour, next_hour):
    """Open a draft event's date popup and cycle its focused hour.

    Parameters: tmp_path - isolated Notes directory; hour - initial hour; next_hour - expected hour after Up.
    Returns: None after verifying the same date and continued compose mode.
    """
    print(f"tmp_path={tmp_path}, hour={hour}, next_hour={next_hour}")
    popup = RecordingOverlay()
    controller, _overlay, _store = _controller(tmp_path, confirm_overlay=popup)
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)

    assert controller.mode == "compose"
    assert controller._date_editor_popup["kind"] == "event"
    assert "event date" in popup.last_update().lower()
    before = controller._event_value.replace(hour=hour)
    controller._event_value = before
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller._event_value == before.replace(hour=next_hour)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._date_editor_popup is None
    assert controller.mode == "compose"
    print(None)




def test_compose_event_shortcut_clears_existing_deadline(tmp_path):
    """Replace a draft deadline when the event shortcut adds an event.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert controller._deadline_value is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    assert controller._event_value is not None
    assert controller._deadline_value is None
    print(None)




def test_compose_event_removal_clears_notify_before(tmp_path):
    """Clear the draft notification offset when its event is removed.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert controller._notify_before_value is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_V), shift_down=set(), ctrl_down=True)
    assert controller._event_value is None
    assert controller._notify_before_value is None
    print(None)
