"""Tests for test_notes_mode: calendar scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_calendar_left_right_move_months(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["ev"])
    store.update_event_date_at(0, "2030-03-10T00:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert "March" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert "April" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert "March" in overlay.last_update()




def test_calendar_c_closes_back_to_list(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["x"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "calendar"

    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    assert controller.mode == "view"




def test_calendar_opens_on_this_month_when_only_recurring(tmp_path):
    # The template's own date is just the rule's start (2020 here), so it must
    # not drag the calendar back to a long-past month.
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")

    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    today = datetime.now().astimezone()
    assert controller._calendar_month == today.month
    assert controller._calendar_year == today.year
    assert "no events yet" not in overlay.last_update()




def test_calendar_marks_every_recurring_instance_day(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")

    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    rendered = overlay.last_update()
    for day in _weekdays_in_shown_month(0):
        assert f"•{day:>2d}" in rendered




def test_calendar_lists_recurring_instances_with_the_repeat_marker(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")

    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    rendered = overlay.last_update()
    mondays = _weekdays_in_shown_month(0)
    assert rendered.count("🔁") == len(mondays)
    assert rendered.count("standup") == len(mondays)




def test_calendar_shows_recurrences_in_a_browsed_month(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")
    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert "standup" in overlay.last_update()




def test_calendar_keeps_plain_events_alongside_recurrences(tmp_path):
    controller, overlay, store = _recurring_controller(tmp_path, weekdays="weekly:MO")
    store.add("one off")  # appended after the template, so index 1
    store.update_event_date_at(1, "2030-07-15T09:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    rendered = overlay.last_update()
    assert "July" in rendered and "2030" in rendered
    assert "one off" in rendered
    assert "standup" in rendered  # the rule keeps firing in a browsed month
