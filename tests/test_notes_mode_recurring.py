"""Tests for test_notes_mode: recurring scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_recurring_note_row_shows_the_repeat_label(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["standup"])
    store.update_event_date_at(0, "2030-05-10T09:00:00+00:00")
    store.update_recurrence_at(0, "weekly:MO,WE")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()
    assert "🔁" in text
    assert "Mon, Wed" in text




def test_recurring_tab_shows_the_current_week(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path, weekdays="weekly:MO")

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    assert _week_label() in overlay.last_update()




def test_recurring_tab_left_right_move_weeks(tmp_path):
    controller, overlay, _ = _recurring_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert _week_label(1) in overlay.last_update()
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert _week_label() in overlay.last_update()




def test_recurring_tab_lists_every_weekday_instance(tmp_path):
    controller, overlay, _ = _recurring_controller(
        tmp_path, weekdays="weekly:MO,TU,WE,TH,FR,SA,SU", text="daily ping"
    )

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    rendered = overlay.last_update()
    assert rendered.count("daily ping") >= 7




def test_recurring_tab_skips_plain_events(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["one off"])
    store.update_event_date_at(0, "2030-05-10T09:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    rendered = overlay.last_update()
    assert "one off" not in rendered
    assert "no recurring events" in rendered




def test_recurring_tab_f3_closes_back_to_the_list(tmp_path):
    controller, _, _ = _recurring_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_F3), shift_down=set())
    assert controller.mode == "recurring"

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    assert controller.mode == "view"




def test_recurring_tab_esc_closes_back_to_the_list(tmp_path):
    controller, _, _ = _recurring_controller(tmp_path)
    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"




def test_recurring_tab_shows_the_window_on_the_template_row(tmp_path):
    controller, overlay, store = _recurring_controller(
        tmp_path, weekdays="weekly:MO"
    )
    store.update_recurrence_window_at(0, "2020-01-06", None)

    controller.handle(_event(ecodes.KEY_F3), shift_down=set())

    assert "from 06.01.2020" in overlay.last_update()




def test_recurring_tab_lists_monthly_and_yearly_events(tmp_path):
    """The recurring tab renders non-weekly templates with their own label."""
    controller, overlay, store = _controller(tmp_path, notes=["rent"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    store.update_recurrence_at(0, "monthly:10")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F3), shift_down=set())
    assert "Monthly 10." in overlay.last_update()
