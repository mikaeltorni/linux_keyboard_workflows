"""Tests for test_notes_mode: window scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_window_prompt_sets_only_a_start_day(tmp_path):
    """Answering just "from day X" leaves the end open."""
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    expected = _event_day(store) + timedelta(days=1)

    # The first ↑ seeds the empty bound from the event's day; the second moves it.
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start == expected.isoformat()
    assert entry.recurrence_end is None
    assert controller.mode == "view"




def test_window_prompt_sets_only_an_end_day(tmp_path):
    """Tab jumps to "until", so a start-free rule can still be closed off."""
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    expected = _event_day(store) + timedelta(days=1)

    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start is None
    assert entry.recurrence_end == expected.isoformat()




def test_window_prompt_sets_both_bounds(tmp_path):
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    day = _event_day(store)

    for _ in range(2):
        controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    for _ in range(4):
        controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start == (day + timedelta(days=1)).isoformat()
    assert entry.recurrence_end == (day + timedelta(days=3)).isoformat()




def test_window_prompt_left_right_pick_the_date_part(tmp_path):
    """←/→ move between day, month, and year of the focused bound."""
    controller, _, store, _ = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    day = _event_day(store)

    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start == day.replace(year=day.year + 1).isoformat()




def test_window_prompt_delete_clears_the_focused_bound(tmp_path):
    controller, _, store, popup = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "recurrence_window"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.recurrence_start is None and entry.recurrence_end is None




def test_window_prompt_refuses_an_inverted_range(tmp_path):
    """An "until" before the "from" keeps the popup open with a warning."""
    controller, _, store, popup = _rule_editor(tmp_path)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    for _ in range(3):
        controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    controller.handle(_event(ecodes.KEY_TAB), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert controller.mode == "recurrence_window"
    assert "⚠" in popup.last_update()
    assert store.read_entries_sorted()[0].recurrence_start is None
