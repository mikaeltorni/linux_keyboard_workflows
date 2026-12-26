"""Tests for test_notes_mode: navigation scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_navigation_on_empty_list_closes_view(tmp_path):
    controller, overlay, _ = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert decision == (False, None, None)
    assert controller.active is False
    assert overlay.calls[-1] == ("hide",)




def test_navigation_indices_follows_flat_section_order_for_chained_notes(tmp_path):
    """Navigation follows section order when chained notes render in Blocked."""
    controller, overlay, _ = _controller(
        tmp_path,
        notes=["child task", "later task", "parent task"],
        blocked=["standalone blocked"],
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Chain "child task" behind "parent task".
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    indices = list(range(len(controller.notes)))
    entries = [controller._entry_at_unified_index(i) for i in indices]
    texts = [entry.text for entry in entries if entry is not None]
    assert controller._navigation_order() is None
    assert texts.index("parent task") < texts.index("child task")
    assert texts.index("later task") < texts.index("child task")
    manually_blocked = next(
        line for line in overlay.last_update().splitlines()
        if "standalone blocked" in line
    )
    assert "Manually blocked" in manually_blocked




def test_navigation_stays_fast_under_repeated_down_moves(tmp_path):
    """Moving through a long list must not slow down with its length.

    Parameters: tmp_path - isolated notes store.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path, notes=[f"task {i}" for i in range(2000)])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.cursor = 0
    start = time.perf_counter()
    for _ in range(200):
        controller._move_down()
    elapsed = time.perf_counter() - start
    assert controller.cursor == 200
    assert elapsed < 0.05, f"navigation took {elapsed * 1000:.0f}ms for 200 moves"
    print(None)


def test_held_arrows_keep_rendered_selection_within_repeat_interval(tmp_path):
    """Include the helper's row measurement and markup in the repeat budget.

    Parameters: tmp_path - isolated Notes store.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from statistics import median

    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup
    from tests.test_notes_display_support import _measure_stub

    notes = [f"Task {index:02} 🔔 <draft> " + "browse " * 22 for index in range(48)]
    controller, overlay, _ = _controller(tmp_path, notes=notes)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    durations = []
    # The store shows the newest task first. Follow a full press, repeat
    # and release sequence in each direction without relying on cursor state.
    for key, expected in ((ecodes.KEY_DOWN, range(46, 40, -1)), (ecodes.KEY_UP, range(42, 48))):
        for step, index in enumerate(expected):
            event = _event(key, 2 if step else 1)
            start = time.thread_time()
            assert controller.handle(event, shift_down=set()) == (False, None, None)
            formatted = format_notes_overlay_text(overlay.last_update(), 240, measure=_measure_stub)
            plain, markup = notes_overlay_markup(formatted)
            if step:
                durations.append(time.thread_time() - start)
            selected = [line for line in plain.splitlines() if line.startswith("▶ ")]
            assert len(selected) == 1 and selected[0].startswith(f"▶ Task {index:02} 🔔 <draft>")
            assert f"▶ Task {index:02} 🔔 &lt;draft&gt;" in markup
        controller.handle(_event(key, 0), shift_down=set())

    # A 33 Hz keyboard leaves about 30 ms per frame. Use median CPU time
    # so scheduling delays and one-off initialization do not count as lag.
    assert median(durations) < 0.030, f"median repeat took {median(durations) * 1000:.1f} ms"
    print(None)
