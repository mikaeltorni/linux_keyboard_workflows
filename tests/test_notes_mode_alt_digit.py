"""Tests for test_notes_mode: alt_digit scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_alt_digit_tags_compose_draft_without_ctrl(tmp_path):
    # Alt+digit quick-tags the note being written without requiring Ctrl,
    # mirroring the browse-list Alt+digit quick-tag binding.
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT, ctrl_down=True)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(
        _event(ecodes.KEY_2), shift_down=set(), alt_down=True
    )
    assert TAG_ROW_MARKER in overlay.last_update()
    assert store.read_entries_sorted() == []
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "hi"
    assert saved.tags == [store.read_tags()[1].id]




def test_alt_digit_does_not_insert_digit_into_note_text(tmp_path):
    # Alt held with a digit must be swallowed by the tag binding instead of
    # typing the digit into the compose buffer.
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    # No tag exists for slot 1, so the key is swallowed but types nothing.
    assert saved.text == "hi"
    assert saved.tags == []




def test_alt_digit_tag_slot_converges_across_marked_notes(tmp_path):
    """Alt+1 with a multi-selection tags every marked note, not just the cursor."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c", "d"])
    _add_tags(store, "release")
    tag_id = store.read_tags()[0].id
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "d" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark d
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c

    # Cursor now rests on "b"; the tag lands on it and on the marked notes.
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)

    tagged = {
        entry.text: list(entry.tags) for entry in store.read_entries_sorted()
    }
    assert tagged["b"] == [tag_id]
    assert tagged["c"] == [tag_id] and tagged["d"] == [tag_id]
    # The note outside both the cursor row and the selection is untouched.
    assert tagged["a"] == []




def test_alt_digit_tag_slot_untags_every_marked_note(tmp_path):
    """A second Alt+1 removes the tag from the whole selection, not one row."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    _add_tags(store, "release")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)
    assert all(entry.tags for entry in store.read_entries_sorted())

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), alt_down=True)

    assert all(entry.tags == [] for entry in store.read_entries_sorted())
