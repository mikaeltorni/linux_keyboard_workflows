"""Tests for test_notes_mode: priority scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_priority_rows_carry_color_markers(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["low", "medium", "high"])
    for text, priority in (("high", "high"), ("medium", "medium"), ("low", "low")):
        index = [entry.text for entry in store.read_entries_sorted()].index(text)
        store.set_priority_at(index, priority)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    for text, priority in (("high", "high"), ("medium", "medium"), ("low", "low")):
        row = next(row for row in rows if text in row)
        assert row.startswith(PRIORITY_ROW_MARKERS[priority])




def test_priority_setting_reorders_list_and_keeps_selection(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["older", "newer"])
    controller.open_for_trigger(ecodes.KEY_UP)  # cursor on "older" (bottom)
    assert controller.cursor == 1  # "older" at the bottom
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    # The list re-sorts so "older" (now high priority) jumps to the top, but
    # the cursor stays on the same list row it was on (the bottom), not on the
    # note that moved. The selection therefore follows the row, not the note.
    assert store.read_newest_first() == ["older", "newer"]
    assert controller.cursor == 1
    # After a HIGH priority the bottom row is now "newer"; the highlight is on
    # it rather than on the relocated "older".
    assert "▶ newer" in overlay.last_update()
    assert "▶ older" not in overlay.last_update()




def test_priority_setting_keeps_cursor_row(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["top", "mid", "bottom"])
    # Newest notes land at the top; DOWN walks toward the oldest ("top").
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.cursor == 2  # landed on "top"
    controller.handle(_event(ecodes.KEY_H), shift_down=set())  # make "top" HIGH
    # The list re-sorts so "top" jumps to the top, but the cursor stays on the
    # same list row (index 2), not on the note that moved.
    assert controller.cursor == 2
    # The row under the cursor is no longer the promoted note.
    assert controller._entry_at_unified_index(2).text != "top"
    assert "▶ top" not in overlay.last_update()




def test_priority_keys_ignored_in_history_view(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a"], history=["used one"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    assert controller.history_store.read_entries_sorted()[0].priority is None
    assert controller.list_kind == "history"




def test_priority_key_applies_to_all_marked_notes(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    # Shift+Down marks "c" and "b"; H must set BOTH high, not just the cursor.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    priorities = {e.text: e.priority for e in store.read_entries_sorted()}
    assert priorities["b"] == "high"
    assert priorities["c"] == "high"
    assert priorities["a"] is None




def test_priority_converges_mixed_selection_instead_of_toggling(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    # "c" is already high; the cursor note "b" is not. Pressing H with both
    # marked converges the pair on the cursor note's resulting state (high)
    # rather than toggling "c" back off.
    index = [e.text for e in store.read_entries_sorted()].index("c")
    store.set_priority_at(index, "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    controller.handle(_event(ecodes.KEY_H), shift_down=set())
    priorities = {e.text: e.priority for e in store.read_entries_sorted()}
    assert priorities["b"] == "high"
    assert priorities["c"] == "high"




def test_priority_low_keeps_l_while_picker_uses_z(tmp_path, monkeypatch):
    """l stays the priority-low hotkey; only z reaches the skill picker.

    Regression guard for the first binding of this picker, which used l and was
    silently shadowed by ``PRIORITY_KEYS`` earlier in the browse handler: the
    note simply became low priority and the picker never opened.
    """
    controller, _overlay, store = _picker_controller(tmp_path, monkeypatch)
    controller.handle(_event(ecodes.KEY_L), shift_down=set())

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].priority == "low"

    controller.handle(_event(ecodes.KEY_Z), shift_down=set())
    assert controller.mode == "dispatch_skills"
