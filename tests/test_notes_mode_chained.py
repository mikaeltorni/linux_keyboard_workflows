"""Tests for test_notes_mode: chained scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_chained_notes_render_as_a_two_column_blocked_table(tmp_path):
    """Waiting tasks are shown as flat rows with their dependency beside them."""
    controller, overlay, _ = _controller(
        tmp_path, notes=["child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    lines = overlay.last_update().splitlines()
    blocked_header = next(index for index, line in enumerate(lines) if "⛔ Blocked" in line)
    table_header = next(index for index, line in enumerate(lines) if "WAITING TASK" in line)
    child_row = next(index for index, line in enumerate(lines) if "child task" in line)
    assert table_header > blocked_header
    assert "STARTS AFTER" in lines[table_header]
    assert "│" in lines[table_header]
    assert child_row > table_header
    assert "parent task" in lines[child_row]
    assert "│" in lines[child_row]
    assert "⛓↳" not in lines[child_row]




def test_chained_task_still_shows_live_inline_editor(tmp_path):
    """The compact table must keep a selected task's F2 editor visible."""
    controller, overlay, _ = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    _select_note(controller, "child task")

    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " more")
    assert "▶⤷ " in overlay.last_update()
    assert "📝 child task more█" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    edited = controller.blocked_store.read_entries_sorted()[0]
    assert edited.text == "child task more"
    assert edited.blocked_on is not None




def test_chained_table_keeps_persisted_agent_summary(tmp_path):
    """A waiting task's saved AI summary remains visible beside its dependency."""
    controller, _, _ = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    child = controller.blocked_store.read_entries_sorted()[0]
    controller.blocked_store.update_agent_task_by_id(
        child.id, "🪟Repair parser · phrase_automation · feature/repair-parser"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    controller._reload_active_lists()

    rendered = controller._render_view()
    assert "Repair parser" in rendered
    assert "parent task" in next(line for line in rendered.splitlines() if "Repair parser" in line)




def test_chained_table_keeps_dependency_visible_with_long_task(tmp_path):
    """A long first-column task cannot crowd its dependency off the screen."""
    from src.overlay.notes_display import text_display_width

    controller, _, _ = _controller(
        tmp_path, notes=["🎯" * 80 + " child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "🎯" * 80 + " child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller._completion_max_line_chars = lambda: 50

    row = next(
        line for line in controller._render_view().splitlines()
        if "│" in line and "parent task" in line
    )
    assert "…" in row.split("│")[0]
    assert row.endswith("parent task")
    assert text_display_width(row) <= 50
