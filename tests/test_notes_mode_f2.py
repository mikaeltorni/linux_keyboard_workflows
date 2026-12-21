"""Tests for test_notes_mode: f2 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_f2_edit_of_multiline_note_preserves_line_breaks(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    store.add("line1\nline2", multiline=True)
    assert store.read_newest_first() == ["line1\nline2"]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    # F2 edits the note in place inside the list, not in a separate box.
    assert controller.mode == "text_edit"
    assert controller._editor.buffer == "line1\nline2"
    # The list is still rendered: the edited row shows the live editor.
    assert "📝" in overlay.last_update()
    # Append a third line inline, then save (and stop editing) with Enter.
    controller.handle(_event(ecodes.KEY_END), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT)
    _type(controller, "l")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == ["line1\nline2\nl"]
    assert controller.mode == "view"  # back to plain browsing
    assert controller.active is True  # list stays open




def test_f2_text_edit_leaves_metadata_alone_and_list_ctrl_t_removes_time(tmp_path):
    """F2 edits only text; a note's deadline is removed with the list's Ctrl+T."""
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # F2 enters inline text editing without touching the deadline metadata.
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "text_edit"
    _type(controller, " x")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].text == "hi x"
    assert store.read_entries_sorted()[0].deadline is not None  # preserved

    # Removing the deadline is done straight from the list with Ctrl+T.
    controller.handle(_event(ecodes.KEY_T), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].deadline is None




def test_f2_edits_selected_note_and_preserves_metadata(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    store.set_priority_at(0, "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    # Editing happens in place; the list is still on screen with the edited
    # row shown as a live editor.
    assert controller.mode == "text_edit"
    assert "📝" in overlay.last_update()
    assert "hi" in overlay.last_update()
    _type(controller, " a")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "hi a"
    assert entry.priority == "high"  # metadata preserved through a text edit
    assert controller.active is True
    assert controller.mode == "view"
    assert controller.list_kind == "active"
    assert "▶ hi a" in overlay.last_update()




def test_f2_keeps_all_other_notes_visible_while_editing(tmp_path):
    """The whole list stays on screen; only the selected row becomes an editor.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, store = _controller(tmp_path, notes=["first", "second", "third"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "third" (newest)

    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "text_edit"
    rendered = overlay.last_update()
    # Every other note is still listed while the selected one is edited.
    assert "first" in rendered
    assert "second" in rendered
    assert "📝 third█" in rendered
    # The editing hint is shown at the bottom, listing the metadata keymap.
    assert "📝 editing" in rendered
    assert "Enter/Esc save & stop" in rendered
    assert "Ctrl+H/M/L priority" in rendered
    assert "Ctrl+Super+1-0 model" in rendered
    print(None)




def test_f2_editing_row_uses_expanded_caret_so_long_text_auto_wraps(tmp_path):
    """The edited row carries the ▶⤷ expanded caret so its text wraps instead of
    being cut with an ellipsis at the screen edge (auto-expand while editing)."""
    from src.overlay.notes_display import format_notes_overlay_text

    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " " + "word " * 40)

    rendered = overlay.last_update()
    edit_row = next(line for line in rendered.splitlines() if "📝" in line and "editing" not in line)
    assert edit_row.startswith("▶⤷ ")  # expanded caret, not the truncating "▶ "

    # Through the display formatter the long row wraps to several lines with no
    # ellipsis, so the whole note stays visible while typing.
    formatted = format_notes_overlay_text(edit_row, 40)
    assert "…" not in formatted
    assert len(formatted.splitlines()) > 1
    assert formatted.replace("\n", " ").count("word") == 40




def test_f2_esc_also_saves_the_text_edit_and_stops_editing(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " there")

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.mode == "view"
    assert controller.active is True  # Esc stops editing, does not close the list
    assert store.read_entries_sorted()[0].text == "hi there"




def test_f2_esc_stays_on_the_edited_note_instead_of_jumping_to_the_top(tmp_path):
    """Esc saves in place: the cursor stays on the note, like Enter."""
    controller, _, store = _controller(
        tmp_path, notes=["t1"], in_progress=["ip1"]
    )
    controller.enter_view(from_top=False, paginated=False)
    controller.expanded = True
    assert controller.cursor == 1  # the Todo row, below the In Progress block
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " x")

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert store.read_entries_sorted()[0].text == "t1 x"
    # The row is resolved across every rendered block, so the saved note keeps
    # the selection rather than dropping back to row 0.
    assert controller.cursor == 1
    # The view is refreshed in place, never reopened, so view state survives.
    assert controller.expanded is True




def test_f2_enter_stays_on_the_edited_note_across_blocks(tmp_path):
    """Enter saves in place too, keeping the cursor on the edited note."""
    controller, _, _ = _controller(tmp_path, notes=["t1"], in_progress=["ip1"])
    controller.enter_view(from_top=False, paginated=False)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " x")

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.cursor == 1




def test_f2_edits_selected_project(tmp_path):
    """F2 opens project config for the selected project; plain e does not."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "a")
    # Plain e must no longer open project edit/config.
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "project"
    assert "🏷 edit project" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "project_config"
    assert "🏷 edit project" in overlay.last_update()
    _type(controller, "b")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_projects()[0].name == "ab"




def test_f2_edits_selected_note(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    _type(controller, " updated")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert store.read_entries_sorted()[0].text == "task updated"
