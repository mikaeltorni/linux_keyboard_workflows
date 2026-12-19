"""Tests for test_notes_mode: schedule scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_schedule_actions_keep_in_progress_note_out_of_scheduled_collection(tmp_path):
    """Scheduling an in-progress note never moves it into scheduled_notes."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["active"])
    controller.in_progress_store.update_text_and_metadata_at(
        0,
        "active",
        deadline=None,
        notify=True,
        priority=None,
        agent_harness="ca",
        agent_model="gpt-6-astra",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    assert controller.in_progress_store.read_entries_sorted()[0].schedule_duration_value() == timedelta(hours=1)
    assert controller.scheduled_store.read_entries_sorted() == []
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.in_progress_store.read_entries_sorted()[0].schedule_duration_value() is None

    controller.set_reset_schedule_provider(
        _FakeResetProvider(reset_at=datetime.now(timezone.utc) + timedelta(hours=1))
    )
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller.mode == "view"
    assert controller.in_progress_store.read_entries_sorted()[0].schedule_duration_value() is not None
    assert controller.scheduled_store.read_entries_sorted() == []

    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.mode == "view"
    assert controller.in_progress_store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.scheduled_store.read_entries_sorted() == []




def test_schedule_removal_keeps_cursor_row(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["sched"])
    # Schedule the only note so it lives in the Scheduled tab.
    store.update_schedule_at(0, __import__("datetime").timedelta(hours=1))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    sched_index = controller.cursor
    assert controller._entry_at_unified_index(sched_index).schedule_duration_value() is not None
    # Ctrl+Y removes the schedule; the note returns to the todo list but the
    # cursor stays on the same row.
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.cursor == sched_index
    # The note is no longer scheduled.
    assert controller.scheduled_store.read_entries_sorted() == []
