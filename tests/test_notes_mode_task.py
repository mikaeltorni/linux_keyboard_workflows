"""Tests for test_notes_mode: task scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_task_split_r_opens_centered_reprompt_and_regenerates(tmp_path):
    from src.notes.task_split import TaskSplitResult

    queued = []
    popup = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["Build settings"],
        confirm_overlay=popup,
    )
    controller._task_split_thread_runner = queued.append
    service = MagicMock()
    service.generate.side_effect = [
        TaskSplitResult("ready", ("Add controls", "Save changes")),
        TaskSplitResult("ready", ("Design fields", "Add a11y", "Test fields")),
    ]
    controller.task_split_service = service
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop(0)()
    controller.drain_task_split_progress()

    controller.handle(_event(ecodes.KEY_R), shift_down=set())

    assert controller.mode == "task_split_prompt"
    assert ("show", "", True) in popup.calls
    assert "Revise task split" in popup.last_update()
    _type(controller, "split into more tasks")
    assert "split into more tasks" in popup.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "task_split"
    assert popup.calls[-1] == ("hide",)
    assert len(queued) == 1
    assert store.read_newest_first() == ["Build settings"]
    queued.pop(0)()
    controller.drain_task_split_progress()

    service.generate.assert_called_with(
        controller._task_split_target,
        instructions="split into more tasks",
    )
    review = overlay.last_update()
    assert "3 proposed tasks" in review
    assert "Add a11y" in review




def test_task_split_reprompt_escape_keeps_current_proposal(tmp_path):
    from src.notes.task_split import TaskSplitResult

    queued = []
    popup = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path, notes=["Parent"], confirm_overlay=popup
    )
    controller._task_split_thread_runner = queued.append
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Child one", "Child two")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop(0)()
    controller.drain_task_split_progress()
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    _type(controller, "discard this")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "task_split"
    assert "Child one" in overlay.last_update()
    assert store.read_newest_first() == ["Parent"]
    assert not queued




@pytest.mark.parametrize("mode,keycode", [("goal_refinement", ecodes.KEY_LEFT), ("task_split", ecodes.KEY_LEFT), ("backlog_review", ecodes.KEY_ESC)])
def test_task_review_exit_keys_return_to_prior_view(tmp_path, mode, keycode):
    """Route task review exit keys through the public input handler.

    Parameters: tmp_path - isolated notes directory; mode - review screen; keycode - exit key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} mode={mode} keycode={keycode}")
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = mode
    controller._return_from_backlog_action = MagicMock()
    if mode == "goal_refinement":
        controller._goal_refinement_running = True
        controller._goal_refinement_applying = False
        controller._cancel_goal_generation = MagicMock()
    elif mode == "task_split":
        controller._task_split_running = True
        controller._task_split_applying = False
    else:
        controller._backlog_review_active = True
    assert controller.handle(_event(keycode), shift_down=set()) == (False, None, None)
    controller._return_from_backlog_action.assert_called_once_with()
    print(None)
