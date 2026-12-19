"""Tests for test_notes_mode: f10 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



# -- Last-edited sort (F10) -------------------------------------------------

def test_f10_sorts_the_active_list_by_edit_recency(tmp_path):
    """F10 re-orders the list already on screen — it opens nothing."""
    controller, overlay, store = _controller(
        tmp_path, notes=["todo one", "todo two", "todo three"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    oldest = next(
        entry for entry in store.read_entries_sorted() if entry.text == "todo one"
    )
    assert store.update_text_by_id(oldest.id, "todo one edited") is not None
    controller._reload_active_lists()

    decision = controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert decision == (False, None, None)  # F10 is swallowed
    assert controller.list_kind == "active"  # no view of its own
    assert controller.cursor == 0
    assert controller.notes == ["todo one edited", "todo three", "todo two"]
    assert "🕒 last edited" in overlay.last_update()




def test_f10_keeps_notes_inside_their_own_section(tmp_path):
    """Each section sorts independently, so no note migrates between lists."""
    controller, _, _ = _controller(
        tmp_path,
        notes=["todo one", "todo two"],
        in_progress=["wip one"],
        blocked=["blocked one"],
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert [entry.text for entry in controller.in_progress_entries] == ["wip one"]
    assert [entry.text for entry in controller.blocked_entries] == ["blocked one"]
    assert sorted(entry.text for entry in controller.entries) == [
        "todo one",
        "todo two",
    ]




def test_f10_sort_ignores_pinning(tmp_path):
    """"What did I touch last?" must not be reshuffled by a pinned note."""
    controller, _, store = _controller(tmp_path, notes=["todo one", "todo two"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    pinned_index = next(
        index
        for index, entry in enumerate(store.read_entries_sorted())
        if entry.text == "todo one"
    )
    assert store.toggle_pin_at(pinned_index) is not None
    controller._reload_active_lists()
    assert controller.notes[0] == "todo one"  # pin leads under the normal sort

    controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert controller.notes == ["todo two", "todo one"]




def test_f10_again_restores_the_normal_ordering(tmp_path):
    """F10 is a toggle, not a one-way sort."""
    controller, overlay, _ = _controller(tmp_path, notes=["todo one", "todo two"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = list(controller.notes)
    controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert controller.list_kind == "active"
    assert controller.notes == before
    assert "🕒 last edited" not in overlay.last_update()




def test_f10_on_an_empty_store_stays_on_the_active_list(tmp_path):
    """With nothing to sort F10 must not dismiss the overlay as unbound."""
    controller, _, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    decision = controller.handle(_event(LAST_EDITED_KEYCODE, 1), shift_down=set())

    assert decision == (False, None, None)
    assert controller.active is True
    assert controller.list_kind == "active"
