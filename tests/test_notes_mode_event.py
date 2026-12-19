"""Tests for test_notes_mode: event scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_event_row_shows_calendar_prefix_in_list(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["launch"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    event = store.read_entries_sorted()[0].event_date_datetime().astimezone()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    assert "📅" in rendered
    assert event.strftime("%H:%M") in rendered
    assert "launch" in rendered




def test_event_row_shows_notify_before_and_event_date(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["phase"])
    store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    store.update_notify_before_at(0, "01:30:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    assert "📅" in rendered
    assert "🔔 01:30:00" in rendered
    assert "phase" in rendered




# -- Weekday recurrence picker inside the event editor (1-7) -----------------


def test_event_editor_digits_toggle_weekdays(tmp_path):
    """1-7 inside the event editor toggle Mon-Sun and write immediately."""
    controller, overlay, store = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"

    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO"
    controller.handle(_event(ecodes.KEY_3), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:MO,WE"
    # The editor stays open and surfaces the rule in its hint row.
    assert controller.mode == "event"
    assert "Mon, Wed" in overlay.last_update()

    # Re-pressing a selected weekday removes it again.
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:WE"
    controller.handle(_event(ecodes.KEY_3), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None




def test_event_editor_zero_clears_the_whole_rule(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    for code in (ecodes.KEY_2, ecodes.KEY_4, ecodes.KEY_7):
        controller.handle(_event(code), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence == "weekly:TU,TH,SU"

    controller.handle(_event(ecodes.KEY_0), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None
    assert controller.mode == "event"




def test_event_editor_hint_documents_the_weekday_picker(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["standup"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert "1-7 weekly" in overlay.last_update()
    assert "F4 close" in overlay.last_update()




def test_event_editor_is_a_centered_popup_with_plain_arrow_controls(tmp_path):
    """E opens the date popup and arrows edit its focused field without Alt."""
    popup = RecordingOverlay()
    controller, _overlay, store = _controller(
        tmp_path, notes=["standup"], confirm_overlay=popup
    )
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    assert controller.mode == "event"
    assert controller._date_editor_popup["kind"] == "event"
    assert any(call[0] == "show" and call[2] is True for call in popup.calls)
    assert "event date" in popup.last_update().lower()
    before = store.read_entries_sorted()[0].event_date_datetime()

    controller.handle(_event(ecodes.KEY_UP), shift_down=set())

    after = store.read_entries_sorted()[0].event_date_datetime()
    assert after - before == timedelta(hours=1)
    assert controller._date_editor_popup["field"] == 0

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._date_editor_popup is None
    assert controller.mode == "view"




# -- Monthly (M) and yearly (Y) recurrence inside the event editor -----------


def test_event_editor_m_repeats_monthly_on_the_event_day(tmp_path):
    """M inside the event editor repeats the event on its day of the month."""
    controller, overlay, store = _controller(tmp_path, notes=["rent"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    day = store.read_entries_sorted()[0].event_date_datetime().astimezone().day
    assert store.read_entries_sorted()[0].recurrence == f"monthly:{day}"
    assert controller.mode == "event"
    assert f"Monthly {day}." in overlay.last_update()

    # Pressing M again turns the rule back off.
    controller.handle(_event(ecodes.KEY_M), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None




def test_event_editor_y_repeats_yearly_on_the_event_date(tmp_path):
    """Y inside the event editor repeats the event on its month and day."""
    controller, overlay, store = _controller(tmp_path, notes=["birthday"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    local = store.read_entries_sorted()[0].event_date_datetime().astimezone()
    assert store.read_entries_sorted()[0].recurrence == (
        f"yearly:{local.month:02d}-{local.day:02d}"
    )
    assert f"Yearly {local.day}.{local.month:02d}." in overlay.last_update()

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert store.read_entries_sorted()[0].recurrence is None
