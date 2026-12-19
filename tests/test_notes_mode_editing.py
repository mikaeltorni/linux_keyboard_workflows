"""Tests for test_notes_mode: editing scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_editing_in_progress_note_remains_available(tmp_path):
    """The collection guard must not prevent editing the running task itself."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["active"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    _type(controller, " updated")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.in_progress_store.read_entries_sorted()[0].text == "active updated"
    assert controller.scheduled_store.read_entries_sorted() == []




def test_editing_used_note_returns_to_used_notes_menu(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["active"], history=["used"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " a")

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.active is True
    assert controller.mode == "view"
    assert controller.list_kind == "history"
    assert "▶ used a" in overlay.last_update()




def test_editing_note_preserves_its_project_tag(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())  # edit note
    _type(controller, " a")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "task a"
    assert saved.project == store.read_projects()[0].id




def test_editing_a_todo_then_enter_saves_then_enter_sends_to_agent(tmp_path):
    """F2 edits text in place; a second Enter (in the list) sends it to agents.

    The old one-shot Alt+Enter edit-and-send is gone by design: Enter/Esc just
    stop editing, so sending is the normal list Enter afterwards.
    """
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["task"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " updated")

    # First Enter: save the text and stop editing, staying in the list.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert store.read_newest_first() == ["task updated"]

    # Second Enter: send the (now edited) selected note to an agent.
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert decision == (False, None, None)
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["task updated"]
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    launcher.assert_not_called()
