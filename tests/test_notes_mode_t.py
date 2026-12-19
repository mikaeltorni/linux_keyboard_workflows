"""Tests for test_notes_mode: t scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_t_edits_time_in_a_popup_with_plain_arrows(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    first_deadline = store.read_entries_sorted()[0].deadline
    assert first_deadline is not None
    assert "deadline" in overlay.last_update().lower()
    assert "Alt+" not in overlay.last_update()

    # Plain ↑ adjusts the highlighted (hour) field and writes it immediately.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert store.read_entries_sorted()[0].deadline != first_deadline
    # Plain → moves to the minute field.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller._deadline_field == 1
    # Enter finishes and the temporary hint row disappears.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert "deadline" not in overlay.last_update().lower()




def test_t_hold_alt_arrow_adjusts_time_repeatedly(tmp_path):
    """Holding Alt+↓ must keep adjusting the deadline field across repeats.

    Before this fix Alt+↑/↓ was single-fire in the inline time editor, so a
    held key adjusted the value exactly once and the user had to tap the arrow
    once per step.
    """
    controller, _, store = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    # Move to the minute field so the change is visible in the ISO string, and
    # so plain-list navigation (which shared the ↑/↓ keys) is not involved.
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set(), alt_down=True)
    assert controller._deadline_field == 1
    start = store.read_entries_sorted()[0].deadline

    for _ in range(5):
        controller.handle(
            _event(ecodes.KEY_DOWN, value=2), shift_down=set(), alt_down=True
        )
    end = store.read_entries_sorted()[0].deadline
    # Five repeated Alt+Down steps must move the minute field by five minutes
    # (Down decreases the value). The point of the test is that repeats keep
    # adjusting rather than applying the change only once; we check the minute
    # field modulo 60 so a wrap past 00 does not break the assertion.
    assert end != start
    from datetime import datetime
    start_dt = datetime.fromisoformat(start)
    end_dt = datetime.fromisoformat(end)
    assert (start_dt.minute - end_dt.minute) % 60 == 5




def test_t_hold_alt_left_right_cycles_field_repeatedly(tmp_path):
    """Holding Alt+→ must keep cycling the active time field across repeats."""
    controller, _, _ = _controller(tmp_path, notes=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    assert controller._deadline_field == 0
    for _ in range(3):
        controller.handle(
            _event(ecodes.KEY_RIGHT, value=2), shift_down=set(), alt_down=True
        )
    assert controller._deadline_field == 3




def test_t_plain_arrows_adjust_time_without_leaving_the_popup(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["second", "first"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "deadline"
    start = controller._deadline_value

    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())

    assert controller.mode == "deadline"
    assert controller._deadline_value != start
    assert "deadline" in overlay.last_update().lower()




def test_t_edits_existing_deadline(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_T), shift_down=set())

    assert controller._deadline_value.isoformat() == "2030-01-02T03:04:00+00:00"




def test_t_on_event_enters_notify_before_editor(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["gig"])
    store.update_event_date_at(0, "2030-05-10T00:00:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_T), shift_down=set())
    assert controller.mode == "notify_before"
    assert store.read_entries_sorted()[0].notify_before == "01:00:00"
    assert store.read_entries_sorted()[0].deadline is None
    assert "←/→ field" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_UP), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].notify_before != "01:00:00"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
