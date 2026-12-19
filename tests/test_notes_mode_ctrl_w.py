"""Tests for test_notes_mode: ctrl_w scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_ctrl_w_hides_unprojected_notes_from_workspace_filter(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
    assert controller._workspace_filter_active is True
    assert "on-workspace" in controller.notes
    assert "unprojected" not in controller.notes
    # Notes tagged to a different workspace must stay hidden.
    assert "other-workspace" not in controller.notes




def test_ctrl_w_without_any_assigned_project_shows_no_notes(tmp_path):
    # No project is assigned to the active workspace (both projects live on
    # another workspace), so the project-only filter has no matching notes.
    controller, overlay, store = _controller(
        tmp_path, notes=["on-other", "unprojected"]
    )
    pa = store.add_project("aa", (10, 20, 30))
    pb = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(pa.id, 1)
    store.set_project_workspace(pb.id, 1)
    store.set_project_at(1, pa.id)  # "on-other" lives on workspace 1
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=5
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
    assert controller._workspace_filter_active is True
    assert controller.notes == []




def test_ctrl_w_filter_set_excludes_none(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
    # Plain Ctrl+W is the project-only view.
    from src.notes.browse_filter import FILTER_NONE
    assert FILTER_NONE not in controller._workspace_filter
    assert len(controller._workspace_filter) == 1  # one project id




def test_ctrl_w_toggle_off_clears_filter_and_shows_everything(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
        assert "other-workspace" not in controller.notes
        controller.handle(
            _event(ecodes.KEY_W), shift_down=set(), ctrl_down=True, right_ctrl_down=False
        )
    assert controller._workspace_filter_active is False
    assert sorted(controller.notes) == [
        "on-workspace",
        "other-workspace",
        "unprojected",
    ]
