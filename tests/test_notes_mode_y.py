"""Tests for test_notes_mode: y scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_y_enters_schedule_editor_and_writes_immediately(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    # Adding a schedule relocates the note into the Scheduled tab immediately.
    assert store.read_entries_sorted() == []
    saved = controller.scheduled_store.read_entries_sorted()[0]
    assert saved.schedule_duration_value() == timedelta(hours=1)
    # A newly added schedule starts counting immediately (not frozen).
    assert saved.schedule_started_at is not None
    assert "←/→ field" in overlay.last_update()
    assert "▶ [01]:00:00" in overlay.last_update()

    # Alt+↑ adjusts the highlighted (hour) field by one hour.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert controller.mode == "schedule"
    assert controller.scheduled_store.read_entries_sorted()[
        0
    ].schedule_duration_value() == timedelta(hours=2)

    # Enter finishes schedule editing.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert "←/→ field" not in overlay.last_update()




def test_y_ctrl_y_toggles_schedule_off_from_view(tmp_path):
    """Plain Y toggles the schedule on; Ctrl+Y removes it from the plain list."""
    controller, overlay, store = _controller(tmp_path, notes=["remind me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Plain Y adds a schedule (starts at 01:00:00), opens the editor, and
    # relocates the note into the Scheduled tab.
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    scheduled = controller.scheduled_store.read_entries_sorted()
    assert scheduled[0].schedule_duration_value() is not None
    assert controller.mode == "schedule"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"

    # Ctrl+Y (from the plain list) clears the schedule and returns the note
    # to the todo list.
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.mode == "view"




def test_y_ctrl_y_clears_schedule_from_inline_editor(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["tick"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert (
        controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
        is not None
    )
    assert controller.mode == "schedule"

    # Ctrl+Y inside the inline editor clears the schedule, exits it, and
    # returns the note to the todo list.
    controller.handle(_event(ecodes.KEY_Y), shift_down=set(), ctrl_down=True)
    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.mode == "view"




def test_y_delete_clears_schedule_and_exits_editor(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["one-off"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert (
        controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
        is not None
    )

    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.scheduled_store.read_entries_sorted() == []
    assert store.read_entries_sorted()[0].schedule_duration_value() is None
    assert controller.mode == "view"




def test_y_alt_left_right_cycles_schedule_field(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["loop"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    assert controller._schedule_field == 0

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    assert controller._schedule_field == 1
    # Alt+↑ on the minute field (index 1) advances the schedule by 60 seconds.
    start = controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    end = controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
    assert end != start
    assert (end - start).total_seconds() == 60
    # A third RIGHT wraps back to the second field (index 2).
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    assert controller._schedule_field == 2




def test_y_plain_arrows_adjust_schedule_without_moving_selection(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["second", "first"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    start = controller.cursor
    before = controller._schedule_value

    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())

    assert controller.mode == "schedule"
    assert controller.cursor == start
    assert controller._schedule_value < before
    assert "←/→ field" in overlay.last_update()




def test_y_edits_existing_schedule(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_schedule_at(0, "03:04:05")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_Y), shift_down=set())

    assert controller._schedule_value == timedelta(hours=3, minutes=4, seconds=5)
    # The stored schedule is preserved, not reset to 01:00:00.
    assert store.read_entries_sorted()[0].schedule_duration_value() == timedelta(
        hours=3, minutes=4, seconds=5
    )




def test_y_schedule_row_brackets_active_field_while_editing(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["countdown"])
    store.update_schedule_at(0, "02:30:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    rendered = overlay.last_update()
    assert "02:[30]:00" in rendered  # active minute field bracketed
    assert "⏳ schedule" in rendered




def test_y_hold_alt_arrow_adjusts_schedule_repeatedly(tmp_path):
    """Holding Alt+↑ must keep adjusting the schedule field across repeats.

    Before this fix Alt+↑/↓ was single-fire in the inline schedule editor, so a
    held key adjusted the value exactly once and the user had to tap the arrow
    once per step, unlike the deadline/event editors.
    """
    controller, _, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    # Stay on the hour field so the change is a clean +1 hour per repeat.
    assert controller._schedule_field == 0
    start = controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()

    for _ in range(5):
        controller.handle(
            _event(ecodes.KEY_UP, value=2), shift_down=set(), alt_down=True
        )
    end = controller.scheduled_store.read_entries_sorted()[0].schedule_duration_value()
    # Five repeated Alt+Up steps must advance the hour field by five hours.
    assert end != start
    assert (end - start).total_seconds() == 5 * 3600




def test_y_hold_alt_left_right_cycles_schedule_field_repeatedly(tmp_path):
    """Holding Alt+→ must keep cycling the active schedule field across repeats."""
    controller, _, _ = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_Y), shift_down=set())
    assert controller.mode == "schedule"
    assert controller._schedule_field == 0
    # Two repeats on the three-field cycle land on the second field (field 2).
    for _ in range(2):
        controller.handle(
            _event(ecodes.KEY_RIGHT, value=2), shift_down=set(), alt_down=True
        )
    assert controller._schedule_field == 2
    # A third repeat wraps back to the first field (field 0).
    controller.handle(
        _event(ecodes.KEY_RIGHT, value=2), shift_down=set(), alt_down=True
    )
    assert controller._schedule_field == 0
