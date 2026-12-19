"""Tests for test_notes_mode: f11 scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_f11_sorts_the_active_list_by_the_current_energy_band(tmp_path):
    """F11 re-orders the list already on screen — it opens nothing."""
    controller, overlay, store = _chronotype_sorted_controller(
        tmp_path,
        {"night task": "night", "morning task": "morning", "anytime task": None},
        hour=8,
    )

    decision = controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    assert decision == (False, None, None)  # F11 is swallowed
    assert controller.list_kind == "active"  # no view of its own
    assert controller.cursor == 0
    # 08:00 is the morning band: morning leads, then the bands still to come,
    # and the untagged note trails as "anytime".
    assert controller.notes == ["morning task", "night task", "anytime task"]
    assert "🌓 morning first" in overlay.last_update()




def test_f11_again_restores_the_normal_ordering(tmp_path):
    """The sort is a toggle: a second press hands the list back to pin/priority."""
    controller, overlay, store = _chronotype_sorted_controller(
        tmp_path,
        {"night task": "night", "morning task": "morning"},
        hour=8,
    )
    before = list(controller.notes)

    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())
    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    assert controller._chronotype_sort is False
    assert controller.notes == before
    assert "🌓 morning first" not in overlay.last_update()




def test_f11_keeps_notes_inside_their_own_section(tmp_path):
    """Each section sorts independently, so no note migrates between lists."""
    controller, overlay, store = _controller(
        tmp_path,
        notes=["todo night", "todo morning"],
        with_in_progress_store=True,
        in_progress=["wip night"],
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    for target_store, bands in (
        (store, {"todo night": "night", "todo morning": "morning"}),
        (controller.in_progress_store, {"wip night": "night"}),
    ):
        for text, band in bands.items():
            index = next(
                i
                for i, entry in enumerate(target_store.read_entries_sorted())
                if entry.text == text
            )
            target_store.set_chronotype_at(index, band)
    controller._chronotype_sort_now = lambda: datetime(2026, 8, 5, 8, 0)
    controller._reload_active_lists()

    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    # The night-tagged in-progress note stays in its own block instead of
    # sinking behind the morning todo.
    assert controller.notes[0] == "wip night"
    assert controller.notes[1:] == ["todo morning", "todo night"]




def test_f11_state_persists_across_sessions(tmp_path):
    """The sort survives a restart, like the F7 bench reveal."""
    controller, _overlay, store = _chronotype_sorted_controller(
        tmp_path, {"morning task": "morning"}
    )

    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    assert store.read_chronotype_sort() is True
    restarted, _overlay2, _store2 = _controller(tmp_path, notes=[])
    assert restarted._chronotype_sort is True




def test_f11_is_inert_in_the_history_view(tmp_path):
    """Finished notes have no energy band left to order, so F11 does nothing."""
    controller, _overlay, _store = _chronotype_sorted_controller(
        tmp_path, {"morning task": "morning"}
    )
    controller.list_kind = "history"

    controller.handle(_event(CHRONOTYPE_SORT_KEYCODE, 1), shift_down=set())

    assert controller._chronotype_sort is False
