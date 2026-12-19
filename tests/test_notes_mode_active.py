"""Tests for test_notes_mode: active scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



# -- In Progress / Todo workflow --------------------------------------------


def test_active_view_renders_in_progress_above_todo(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("todo task")
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    in_progress_store.add("active task", priority="high")
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        in_progress_store=in_progress_store,
        done_store=NotesStore(path=path, collection="done_notes", max_entries=200),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    ip_pos = rendered.find("In Progress")
    todo_pos = rendered.find("Todo")
    assert ip_pos != -1 and todo_pos != -1
    assert ip_pos < todo_pos
    assert "▶ active task" in rendered
    assert "  todo task" in rendered
    assert PRIORITY_ROW_MARKERS["high"] in rendered




def test_active_view_renders_three_blocks_in_progress_todo_blocked(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    store.add("todo task")
    in_progress_store = NotesStore(path=path, collection="in_progress_notes")
    in_progress_store.add("active task", priority="high")
    blocked_store = NotesStore(path=path, collection="blocked_notes")
    blocked_store.add("stuck task", priority="medium")
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=overlay,
        in_progress_store=in_progress_store,
        blocked_store=blocked_store,
        done_store=NotesStore(path=path, collection="done_notes", max_entries=200),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    rendered = overlay.last_update()
    ip_pos = rendered.find("In Progress")
    todo_pos = rendered.find("Todo")
    blocked_pos = rendered.find("Blocked")
    assert ip_pos != -1 and todo_pos != -1 and blocked_pos != -1
    assert ip_pos < todo_pos < blocked_pos
    assert "▶ active task" in rendered
    assert "  todo task" in rendered
    assert "stuck task" in rendered
    assert PRIORITY_ROW_MARKERS["high"] in rendered




def test_active_rows_never_get_the_benched_background(tmp_path):
    """Only benched notes are washed grey; ordinary rows keep their color."""
    # The newest note ("bench me") is the selected top row when the list opens.
    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())

    grey_prefix = DEADLINE_BG_ROW_MARKER + BENCHED_BACKGROUND_HEX
    for line in controller._render_view().split("\n"):
        if "keep" in line:
            assert grey_prefix not in line
