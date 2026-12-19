"""Tests for test_notes_mode: held scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_held_right_on_in_progress_marks_only_one_done_until_release(tmp_path):
    """Duplicate press/repeat events in one Right hold must complete one task."""
    controller, _, _ = _controller(
        tmp_path, in_progress=["first", "second", "third"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.logger = MagicMock()

    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, value=2), shift_down=set())

    assert len(controller.done_store.read_entries_sorted()) == 1
    assert len(controller.in_progress_store.read_entries_sorted()) == 2
    controller.logger.info.assert_called_once_with(
        "notes_mode.py:browse_move_hold_suppressed",
        code=ecodes.KEY_RIGHT,
        list_kind="active",
    )

    # The Right latch must not disable the existing held-arrow navigation path.
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_DOWN, value=2), shift_down=set())
    assert controller.cursor == 1

    _full_release_browse_move(controller, ecodes.KEY_RIGHT)
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_RIGHT, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 2
    assert len(controller.in_progress_store.read_entries_sorted()) == 1




def test_held_f_on_todo_marks_only_one_done_until_release(tmp_path):
    """Held ``f`` (mark-done) must not multi-complete todo rows during one hold."""
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(TODO_DONE_KEYCODE, value=1), shift_down=set())
    controller.handle(_event(TODO_DONE_KEYCODE, value=1), shift_down=set())
    controller.handle(_event(TODO_DONE_KEYCODE, value=2), shift_down=set())

    assert len(controller.done_store.read_entries_sorted()) == 1
    assert len(store.read_newest_first()) == 2

    _full_release_browse_move(controller, TODO_DONE_KEYCODE)
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(TODO_DONE_KEYCODE, value=1), shift_down=set())
    assert len(controller.done_store.read_entries_sorted()) == 2
    assert len(store.read_newest_first()) == 1




def test_held_b_toggles_only_one_note_until_release(tmp_path):
    """Held ``b`` must move at most one note into blocked per physical hold."""
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_B, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_B, value=1), shift_down=set())
    controller.handle(_event(ecodes.KEY_B, value=2), shift_down=set())

    assert len(controller.blocked_store.read_entries_sorted()) == 1
    assert len(store.read_newest_first()) == 2

    _full_release_browse_move(controller, ecodes.KEY_B)
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_B, value=1), shift_down=set())
    assert len(controller.blocked_store.read_entries_sorted()) == 2
    assert len(store.read_newest_first()) == 1




def test_held_shift_left_demotes_only_one_until_release(tmp_path):
    """Held Shift+Left must demote at most one in-progress note per hold."""
    controller, _, store = _controller(
        tmp_path, in_progress=["first", "second", "third"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    shift = {ecodes.KEY_LEFTSHIFT}

    controller.handle(_event(ecodes.KEY_LEFT, value=1), shift_down=shift)
    controller.handle(_event(ecodes.KEY_LEFT, value=1), shift_down=shift)
    controller.handle(_event(ecodes.KEY_LEFT, value=2), shift_down=shift)

    assert len(controller.in_progress_store.read_entries_sorted()) == 2
    assert len(store.read_newest_first()) == 1

    _full_release_browse_move(controller, ecodes.KEY_LEFT, shift_down=shift)
    _wait_browse_move_cooldown(controller)
    controller.handle(_event(ecodes.KEY_LEFT, value=1), shift_down=shift)
    assert len(controller.in_progress_store.read_entries_sorted()) == 1
    assert len(store.read_newest_first()) == 2
