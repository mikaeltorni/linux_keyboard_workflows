"""Tests for test_notes_mode: backlog scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_backlog_review_visits_all_todos_and_opens_one_split(tmp_path):
    from src.notes.task_split import TaskSplitResult

    controller, overlay, store = _controller(
        tmp_path, notes=["Build settings", "Write docs"], in_progress=["Ongoing"]
    )
    queued = []
    controller._task_split_thread_runner = queued.append
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Add controls", "Save settings")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)

    assert controller.mode == "backlog_review"
    assert "1/2" in overlay.last_update()
    assert "Ongoing" not in overlay.last_update()
    _assert_help_documents("Ctrl+F12", "every todo")
    first = controller._backlog_review_ids[0]
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    assert controller.mode == "task_split"
    assert len(queued) == 1
    assert store.read_newest_first() == ["Write docs", "Build settings"]
    queued.pop()()
    controller.drain_task_split_progress()
    assert controller._task_split_target.id == first
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "backlog_review"
    assert "1/2" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert "2/2" in overlay.last_update()




def test_backlog_review_passes_project_to_split_worker(tmp_path):
    from src.notes.task_split import TaskSplitResult

    controller, overlay, store = _controller(tmp_path, notes=["Build settings"])
    project = store.add_project("Widget", (20, 30, 40))
    entry = store.read_entries_sorted()[0]
    store.set_project_by_id(entry.id, project.id)
    queued = []
    controller._task_split_thread_runner = queued.append
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Add controls", "Save settings")
    )
    controller.project_prompt_service = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)
    assert "Project: Widget" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop()()

    kwargs = controller.task_split_service.generate.call_args.kwargs
    assert kwargs["project"].id == project.id
    assert kwargs["stores"]["Todo"] is store
    assert kwargs["project_prompt_service"] is controller.project_prompt_service




def test_backlog_review_refines_one_task_then_advances(tmp_path):
    from src.notes.goal_refinement import GoalRefinedNote, GoalRefinementResult
    import shutil

    controller, overlay, store = _controller(tmp_path, notes=["First", "Second"])
    queued = []
    controller._goal_refinement_thread_runner = queued.append
    controller._notes_backup = lambda source: shutil.copy2(source, tmp_path / "review-backup.json")
    service = MagicMock()
    controller.goal_refinement_service = service
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)
    first = controller._backlog_review_ids[0]
    service.generate.return_value = GoalRefinementResult(
        "ready", refined_notes=(GoalRefinedNote(first, "First clarified"),)
    )
    controller.handle(_event(ecodes.KEY_F8), shift_down=set())
    assert controller.mode == "goal_refinement"
    assert controller._goal_refinement_targets[0].id == first
    assert len(queued) == 1
    assert {entry.text for entry in store.read_entries_sorted()} == {"First", "Second"}
    queued.pop()()
    controller.drain_goal_refinement_progress()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    queued.pop()()
    controller.drain_goal_refinement_progress()
    assert controller.mode == "backlog_review"
    assert "2/2" in overlay.last_update()
    assert {entry.text for entry in store.read_entries_sorted()} == {
        "First", "First clarified"
    }




def test_backlog_review_accepts_split_then_marks_parent_unavailable(tmp_path):
    from src.notes.task_split import TaskSplitResult
    import shutil

    controller, overlay, store = _controller(tmp_path, notes=["Build settings", "Write docs"])
    queued = []
    controller._task_split_thread_runner = queued.append
    controller._notes_backup = lambda source: shutil.copy2(source, tmp_path / "split-backup.json")
    controller.task_split_service = MagicMock()
    controller.task_split_service.generate.return_value = TaskSplitResult(
        "ready", ("Add controls", "Save settings")
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    queued.pop()()
    controller.drain_task_split_progress()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    queued.pop()()
    controller.drain_task_split_progress()

    assert controller.mode == "backlog_review"
    assert "2/2" in overlay.last_update()
    assert {entry.text for entry in store.read_entries_sorted()} == {
        "Build settings", "Add controls", "Save settings"
    }
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert "split or moved" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_F12), shift_down=set())
    assert controller.mode == "backlog_review"




def test_backlog_review_can_cancel_one_generation_and_start_next(tmp_path):
    from src.notes.goal_refinement import GoalRefinedNote, GoalRefinementResult

    controller, overlay, store = _controller(tmp_path, notes=["First", "Second"])
    queued = []
    controller._goal_refinement_thread_runner = queued.append
    service = MagicMock()
    controller.goal_refinement_service = service
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F12), shift_down=set(), ctrl_down=True)
    first, second = controller._backlog_review_ids
    controller.handle(_event(ecodes.KEY_F8), shift_down=set())
    old_run = queued.pop()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "backlog_review"
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_F8), shift_down=set())
    new_run = queued.pop()
    service.generate.side_effect = [
        GoalRefinementResult("ready", refined_notes=(GoalRefinedNote(second, "Second ready"),)),
        GoalRefinementResult("ready", refined_notes=(GoalRefinedNote(first, "First stale"),)),
    ]
    new_run()
    old_run()
    controller.drain_goal_refinement_progress()
    assert controller._goal_refinement_targets[0].id == second
    assert "Second ready" in overlay.last_update()
    assert "First stale" not in overlay.last_update()
    assert {item.text for item in store.read_entries_sorted()} == {"First", "Second"}
