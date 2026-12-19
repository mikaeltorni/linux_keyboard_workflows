"""Tests for test_notes_mode: ctrl_left scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_ctrl_left_in_browse_opens_todo_quick_compose(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True
    )
    assert controller.mode == "compose"
    assert controller._todo_quick is True
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) in overlay.calls
    assert "add straight to the In Progress list" in overlay.last_update()
    assert "Enter/Esc add to in progress" in overlay.last_update()




def test_ctrl_left_in_compose_moves_cursor_word_left(tmp_path):
    # While the user can type, Ctrl+Left must stay word-left cursor motion
    # (fast editing) and never hijack the draft into the quick-add variant.
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi there")
    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True
    )
    assert controller._todo_quick is False
    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi there"
    assert controller._editor.cursor == len("hi ")
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) not in overlay.calls




def test_ctrl_left_in_text_edit_moves_cursor_word_left(tmp_path):
    """Ctrl+Left in the F2 inline editor stays word-left cursor motion.

    It must not fire the global Ctrl+Left quick-add-to-In-Progress opener,
    which would silently abandon the in-progress F2 edit and drop its text.
    The user saves/stops the edit (Enter/Esc) first, then Ctrl+Left opens
    quick-add from plain browse — matching the compose editor's contract.
    """
    controller, overlay, store = _controller(tmp_path, notes=["hi there"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "text_edit"
    assert controller._editor.cursor == len("hi there")

    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True
    )

    assert controller._todo_quick is False
    assert controller.mode == "text_edit"  # still editing in place
    assert controller._editor.buffer == "hi there"  # edit text preserved
    assert controller._editor.cursor == len("hi ")  # caret jumped one word left
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) not in overlay.calls
    # The note text in the store is unchanged (the edit was not forced out).
    assert store.read_entries_sorted()[0].text == "hi there"




def test_ctrl_left_in_browse_still_opens_todo_quick_after_text_edit_saved(tmp_path):
    """After the F2 edit is saved back to view, Ctrl+Left opens quick-add."""
    controller, overlay, _ = _controller(tmp_path, notes=["hi there"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    # Stop the edit (Enter saves), returning to plain browse.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"

    controller.handle(
        _event(ecodes.KEY_LEFT), shift_down=set(), ctrl_down=True
    )

    assert controller._todo_quick is True
    assert controller.mode == "compose"
    assert ("set_color", TODO_QUICK_OVERLAY_COLOR) in overlay.calls
