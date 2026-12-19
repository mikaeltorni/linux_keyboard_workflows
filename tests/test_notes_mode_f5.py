"""Tests for test_notes_mode: f5 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_f5_cycles_selected_note_through_the_chronotype_bands(tmp_path):
    """F5 walks day order and the press after "night" clears the band."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    for expected in ("morning", "midday", "night"):
        controller.handle(_event(ecodes.KEY_F5), shift_down=set())
        assert store.read_entries_sorted()[0].chronotype == expected
    # One more press unsets the band, so the same key both sets and clears.
    controller.handle(_event(ecodes.KEY_F5), shift_down=set())
    assert store.read_entries_sorted()[0].chronotype is None
    assert controller.active is True




def test_f5_chronotype_applies_to_all_marked_notes(tmp_path):
    """A multi-selection converges on the cursor note's resulting band."""
    controller, _overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})

    controller.handle(_event(ecodes.KEY_F5), shift_down=set())

    bands = {e.text: e.chronotype for e in store.read_entries_sorted()}
    assert bands["b"] == "morning"
    assert bands["c"] == "morning"
    assert bands["a"] is None




def test_f5_converges_mixed_chronotype_selection_instead_of_cycling_each(tmp_path):
    """Marked notes are set to the cursor's band, not stepped individually."""
    controller, _overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    index = [e.text for e in store.read_entries_sorted()].index("c")
    store.set_chronotype_at(index, "night")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})

    controller.handle(_event(ecodes.KEY_F5), shift_down=set())

    bands = {e.text: e.chronotype for e in store.read_entries_sorted()}
    # The cursor note "b" was unset, so it steps to "morning"; "c" is dragged
    # back from "night" to match rather than advancing past it.
    assert bands["b"] == "morning"
    assert bands["c"] == "morning"




def test_f5_ignored_in_history_view(tmp_path):
    """Finished notes have no energy band left to decide anything."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.enter_history_view()

    controller.handle(_event(ecodes.KEY_F5), shift_down=set())

    assert all(e.chronotype is None for e in store.read_entries_sorted())
