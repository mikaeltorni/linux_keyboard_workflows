"""Tests for test_notes_mode: history scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_history_right_pastes_used_note(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a"], history=["x", "y"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    _, binding, _ = controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert binding is not None
    assert binding.command == "y"  # newest used note
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)




def test_history_delete_drops_from_history_only(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["a"], history=["x", "y"], with_done_store=False
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())  # arm drop "y"
    assert controller.history_store.read_newest_first() == ["y", "x"]
    assert "enter-confirm" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.history_store.read_newest_first() == ["x"]
    assert controller.list_kind == "history"
    assert controller.active is True
    assert store.read_newest_first() == ["a"]  # active list untouched




def test_history_r_recovers_note_to_active_list(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a"], history=["x", "y"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())

    controller.handle(_event(ecodes.KEY_R), shift_down=set())

    assert store.read_newest_first() == ["y", "a"]
    assert controller.history_store.read_newest_first() == ["x"]
    assert controller.list_kind == "history"
    assert controller.active is True
    _assert_help_documents("recover the note into the active list")




def test_history_escape_returns_to_active_list(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a"], history=["x"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.list_kind == "active"
    assert controller.active is True




def test_history_merge_key_is_reexported_and_scoped_to_history():
    """Publish F3's history meaning while retaining the recurring-tab binding.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.hotkey.notes_mode import PROMPT_HISTORY_MERGE_KEYCODE
    from src.hotkey.notes_keymap import RECURRING_TAB_KEYCODE
    assert PROMPT_HISTORY_MERGE_KEYCODE == ecodes.KEY_F3
    assert RECURRING_TAB_KEYCODE == ecodes.KEY_F3
    assert any(entry.keys == "F3 (history)" and "merge" in entry.action
               for section in HELP_SECTIONS for entry in section.entries)
    print(None)
