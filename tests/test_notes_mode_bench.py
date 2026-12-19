"""Tests for test_notes_mode: bench scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_bench_footer_counts_hidden_tasks_and_f7_reveals_them(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    view = controller._render_view()
    assert "1 benched task" in view
    assert "bench me" not in view
    # F7 reveals the bench in place; the count stays on screen while shown.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    revealed = controller._render_view()
    assert "bench me" in revealed
    assert "1 benched task shown" in revealed
    assert len(controller.notes) == 2
    # F7 again re-hides it.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert len(controller.notes) == 1




def test_bench_colors_are_purple():
    """Benched rows and their footer share the parked-purple palette."""
    from src.overlay.notes_display import (
        BENCHED_BACKGROUND_HEX,
        BENCH_FOOTER_TEXT_COLOR,
    )

    assert BENCHED_BACKGROUND_HEX == "5b3f8f"
    assert BENCH_FOOTER_TEXT_COLOR == "#c0a6e8"




def test_bench_footer_is_purple_status_text_under_the_in_progress_block(tmp_path):
    from src.overlay.notes_display import (
        BENCH_FOOTER_MARKER,
        BENCH_FOOTER_TEXT_COLOR,
        _MARKER_COLORS,
    )

    controller, _, _ = _controller(tmp_path, notes=["keep", "bench me"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())

    lines = controller._render_view().split("\n")
    bench_lines = [line for line in lines if "benched" in line]
    assert len(bench_lines) == 1
    # The marker prefixes the row so the GTK boundary paints it muted purple.
    assert bench_lines[0].startswith(BENCH_FOOTER_MARKER)
    assert _MARKER_COLORS[BENCH_FOOTER_MARKER] == BENCH_FOOTER_TEXT_COLOR
    # It closes the In Progress block instead of trailing the whole list, so it
    # sits between the In Progress header and the Scheduled header.
    bench_index = lines.index(bench_lines[0])
    in_progress_index = next(
        index for index, line in enumerate(lines) if "In Progress" in line
    )
    scheduled_index = next(
        index for index, line in enumerate(lines) if "Scheduled" in line
    )
    blocked_index = next(index for index, line in enumerate(lines) if "Blocked" in line)
    assert in_progress_index < bench_index < scheduled_index < blocked_index




def test_bench_footer_pluralizes_and_disappears_with_an_empty_bench(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["one", "two", "three"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._bench_footer_line() is None

    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert "2 benched tasks" in controller._render_view()

    # Un-benching a revealed row drops the count back to the singular wording.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert "1 benched task shown" in controller._render_view()




def test_bench_keys_are_inert_in_the_history_list(tmp_path):
    controller, _, _ = _controller(tmp_path, history=["old"])
    controller.open_for_trigger(ecodes.KEY_HOME)
    before = controller._render_view()
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    assert controller.bench_revealed is False
    assert controller._render_view() == before
