"""Tests for test_notes_mode: main scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_main_list_i_compresses_selected_note_project(tmp_path):
    """Main browse I exports the selected note's project (not only projects menu)."""
    from src.notes.project_export import ProjectExportCompressResult

    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()
    compress.compress.return_value = ProjectExportCompressResult(
        "ok",
        "# Key features\n\n- Shipped export\n",
        note_count=2,
        status_counts=[("Done", 2)],
    )
    controller, overlay, store = _controller(
        tmp_path,
        notes=["tagged task"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_export_thread_runner=queued.append,
    )
    project = store.add_project("PhraseAutomation", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_I), shift_down=set())

    assert controller.mode == "project_export"
    assert "project features export" in overlay.last_update().lower()
    assert len(queued) == 1
    compress.compress.assert_not_called()
    queued[0]()
    controller.drain_project_export_progress()
    compress.compress.assert_called_once()
    call_project = compress.compress.call_args.args[0]
    assert call_project.id == project.id
    clipboard.write_text.assert_called_once()
    assert "Shipped export" in clipboard.write_text.call_args.args[0]




def test_main_list_ctrl_i_raw_history_for_selected_project(tmp_path):
    """Main browse Ctrl+I copies full raw history without calling the compressor."""
    queued: list[object] = []
    clipboard = MagicMock()
    clipboard.write_text.return_value = True
    compress = MagicMock()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["active idea"],
        done=["shipped feature"],
        history=["pasted checklist"],
        clipboard_manager=clipboard,
        project_export_compress_service=compress,
        project_export_thread_runner=queued.append,
    )
    project = store.add_project("Web", (10, 20, 30))
    store.set_project_at(0, project.id)
    controller.done_store.set_project_at(0, project.id)
    controller.history_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_I), shift_down=set(), ctrl_down=True)

    assert controller.mode == "view"
    assert len(queued) == 1
    queued[0]()
    compress.compress.assert_not_called()
    document = clipboard.write_text.call_args.args[0]
    assert document.startswith("# Project notes: Web")
    assert "pasted checklist" in document
    assert "## History" in document




def test_main_list_shift_i_opens_images_even_when_project_tagged(tmp_path):
    """Shift+I always opens the image manager, including on project-tagged notes."""
    controller, overlay, store = _controller(tmp_path, notes=["tagged card"])
    project = store.add_project("Web", (1, 2, 3))
    store.set_project_at(0, project.id)
    entry = store.read_entries_sorted()[0]
    assert store.add_image_by_id(entry.id, "a" * 32 + ".png")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_I),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )

    assert controller.mode == "images"
    assert "🖼 card images" in overlay.last_update()




def test_main_view_shows_project_completion_footer(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task a"])
    alpha = store.add_project("alpha", (10, 20, 30))
    store.set_project_at(0, alpha.id)
    # A done note under the same project drives the percentage up.
    done_store = controller.done_store
    done_store.add("task done", project=alpha.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()
    # The footer packs the colored square, the gauge, the percent and done/total.
    assert "alpha" in text
    assert "50% 1/2" in text
    assert "█" in text and "░" in text
