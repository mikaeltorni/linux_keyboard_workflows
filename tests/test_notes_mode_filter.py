"""Tests for test_notes_mode: filter scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_filter_esc_applies_tag_filter(tmp_path):
    controller, overlay, store, ta, tb = _tag_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert controller._tag_filter == {tb.id}
    shown = overlay.last_update()
    assert "beta" in shown
    assert "alpha" not in shown and "gamma" not in shown




def test_filter_left_cancels_without_applying_tag_filter(tmp_path):
    controller, overlay, store, ta, tb = _tag_filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # draft only
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "view"
    assert controller._tag_filter == set()
    assert "beta" in overlay.last_update()
    assert "alpha" in overlay.last_update()




def test_filter_picker_arrows_select_and_enter_applies(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._project_filter == {pb.id}
    assert controller.notes == ["beta"]




def test_filter_all_notes_row_clears_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # filter to aa
    assert controller.notes == ["gamma"]
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    # Rows: all(0), none(1), aa(2), bb(3); two ups from aa land back on "all".
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())  # aa -> none
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())  # none -> all
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._project_filter == set()
    assert controller.notes == ["gamma", "beta", "alpha"]




def test_filter_hint_toggles_between_filter_and_clear(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    assert "s-filter" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert "s-clear filter" in overlay.last_update()




def test_filter_picker_opens_on_project_of_active_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # filter to bb
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    # Rows: all, none, aa, bb — bb sits at slot 3.
    assert controller._filter_cursor == 3  # cursor sits on bb, not "all"




def test_filter_hint_clears_after_group_filter(tmp_path):
    controller, overlay, *_ = _group_filter_setup(tmp_path)
    assert "s-filter" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "groups")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert "s-clear filter" in overlay.last_update()
