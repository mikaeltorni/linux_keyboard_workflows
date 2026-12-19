"""Tests for test_notes_mode: ctrl_e scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_ctrl_e_removes_event_while_editing(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["dated"])
    store.update_event_date_at(0, "2030-01-02T03:04:00+00:00")
    store.update_notify_before_at(0, "00:15:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"

    controller.handle(
        _event(ecodes.KEY_E), shift_down=set(), ctrl_down=True
    )

    assert store.read_entries_sorted()[0].event_date_datetime() is None
    assert store.read_entries_sorted()[0].notify_before_duration() is None
    assert controller.mode == "view"
    assert controller._event_value is None




def test_ctrl_e_removes_auto_created_event_while_editing(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["plain"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"
    assert store.read_entries_sorted()[0].event_date_datetime() is not None

    controller.handle(
        _event(ecodes.KEY_E), shift_down=set(), ctrl_down=True
    )

    assert store.read_entries_sorted()[0].event_date_datetime() is None
    assert controller.mode == "view"
    assert controller._event_value is None




def test_ctrl_e_removes_event_and_notify_before_from_plain_list(tmp_path):
    """Ctrl+E clears an event and its event-only notification offset."""
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    store.update_notify_before_at(0, "01:00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set(), ctrl_down=True)

    saved = store.read_entries_sorted()[0]
    assert saved.event_date is None
    assert saved.notify_before is None
    assert controller.mode == "view"
    assert "📅" not in overlay.last_update()




def test_ctrl_e_is_noop_for_non_event_notes(tmp_path):
    """Ctrl+E only removes events and does not launch VS Code otherwise."""
    controller, _, _ = _controller(tmp_path, notes=["plain note"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._external_edit_selected = MagicMock(return_value=(False, None, None))

    controller.handle(_event(ecodes.KEY_E), shift_down=set(), ctrl_down=True)

    controller._external_edit_selected.assert_not_called()
