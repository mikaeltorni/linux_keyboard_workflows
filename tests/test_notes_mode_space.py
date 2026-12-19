"""Tests for test_notes_mode: space scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_space_multi_select_ctrl_enter_pastes_all_marked_notes(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    # Space marks "c" and steps to "b"; space again marks "b".
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    assert "☑" in overlay.last_update()
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True
    )
    assert binding is not None and binding.action == "paste_command"
    # Marked notes paste top-to-bottom, joined by a blank line.
    assert binding.command == "c\n\nb"
    # Ctrl+Enter pastes but keeps every marked note in the active list.
    assert store.read_newest_first() == ["c", "b", "a"]
    assert controller.done_store.read_newest_first() == []
    assert controller.active is False




def test_space_multi_select_marks_all_done_on_right(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    forward, binding, flush = controller.handle(
        _event(TODO_DONE_KEYCODE), shift_down=set()
    )
    assert (forward, binding, flush) == (False, None, None)
    assert store.read_newest_first() == ["a"]
    assert sorted(controller.done_store.read_newest_first()) == ["b", "c"]
    assert controller.active is True




def test_space_multi_select_enter_promotes_all_repo_ready_to_in_progress(tmp_path):
    """Space multi-select + Enter lands every eligible note in In Progress."""
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["alpha", "beta", "gamma"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    for index in range(3):
        store.set_project_at(index, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Newest-first: gamma, beta, alpha. Space marks and steps down.
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # gamma
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # beta

    forward, binding, _ = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set()
    )

    assert forward is False and binding is None
    assert sorted(controller.in_progress_store.read_newest_first()) == [
        "beta",
        "gamma",
    ]
    assert store.read_newest_first() == ["alpha"]
    assert controller.mode == "agent"
    assert "2 selected notes" in overlay.last_update()
    launcher.assert_not_called()




def test_space_toggle_unmarks_note(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c, move to b
    # Move back up to c and toggle it off.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    assert "☑" not in overlay.last_update()
    # Toggling off also stepped down to "b"; move back to "c".
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    # With nothing marked, Ctrl+Enter pastes the single selected note.
    _, binding, _ = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True
    )
    assert binding.command == "c"
    assert store.read_newest_first() == ["c", "b", "a"]




def test_space_toggles_multiple_projects_into_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    # Rows: all, none(untagged), aa, bb — so aa needs two downs from "all".
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle aa
    assert controller.mode == "filter"  # picker stays open
    assert "☑" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle bb
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # apply both
    assert controller.mode == "view"
    assert controller._project_filter == {pa.id, pb.id}
    # Both tagged notes show; untagged alpha is hidden.
    assert controller.notes == ["gamma", "beta"]




def test_space_toggle_off_removes_project_from_filter_draft(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle aa on
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # toggle aa off
    assert controller._filter_draft["projects"] == set()
    assert controller._project_filter == set()
