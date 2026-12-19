"""Tests for test_notes_mode: commit scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_commit_log_marks_pushed_and_local_rows(tmp_path, monkeypatch):
    """C in the project menu lists commits with a pushed/local indicator.

    ✓ marks history already contained in the upstream, ● marks work that only
    exists locally — the whole point of the view is answering "what did I push".
    """
    controller, overlay, store, _launcher, root = _repo_controller(tmp_path)
    _project_with_repo(root, store)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_transfer.list_recent_commits",
        lambda path: _commit_log_fixture(),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    assert controller.mode == "commit_log"
    _await_commit_log(controller)
    rendered = overlay.last_update()
    assert "● 24c4787" in rendered
    assert "✓ 53ac210" in rendered
    # Header carries the branch/upstream context and the outstanding count.
    assert "feat/x → origin/feat/x" in rendered
    assert "1 unpushed" in rendered




def test_commit_log_without_repo_tag_explains_how_to_tag(tmp_path, monkeypatch):
    """An untagged project opens the view with guidance, not an empty pane."""
    controller, overlay, store, _launcher, _root = _repo_controller(tmp_path)
    store.add_project("web", (10, 20, 30))
    calls = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_transfer.list_recent_commits",
        lambda path: calls.append(path),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())

    assert controller.mode == "commit_log"
    assert calls == []  # no repo → no Git work at all
    assert "no repo tagged" in overlay.last_update()




def test_commit_log_scrolls_wraps_and_returns_to_project_menu(tmp_path, monkeypatch):
    """↑↓ wrap around the rows and ←/esc returns to the project menu."""
    controller, overlay, store, _launcher, root = _repo_controller(tmp_path)
    _project_with_repo(root, store)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_transfer.list_recent_commits",
        lambda path: _commit_log_fixture(),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    _await_commit_log(controller)

    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._commit_log_cursor == 1
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._commit_log_cursor == 0  # wraps at the end
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller._commit_log_cursor == 1  # wraps backwards too

    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    assert controller.mode == "project"
    assert controller._commit_log is None




def test_commit_log_drops_result_for_a_project_left_behind(tmp_path):
    """A worker finishing after the user switched projects is discarded.

    Without the guard the slow read of project A would paint itself over the
    log of project B and silently misattribute the commits.
    """
    controller, overlay, store, _launcher, _root = _repo_controller(tmp_path)
    controller._commit_log_project_id = "project-b"
    controller._commit_log_project_name = "beta"
    controller.mode = "commit_log"
    with controller._commit_log_lock:
        controller._commit_log_result = ("project-a", _commit_log_fixture(), None)

    controller._drain_commit_log()

    assert controller._commit_log is None




def test_commit_log_read_failure_surfaces_in_the_view(tmp_path, monkeypatch):
    """A Git failure is reported in the pane instead of leaving it blank."""
    controller, overlay, store, _launcher, root = _repo_controller(tmp_path)
    _project_with_repo(root, store)

    def _boom(path):
        raise OSError("git missing")

    monkeypatch.setattr("src.hotkey.notes_mode_transfer.list_recent_commits", _boom)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_C), shift_down=set())
    _await_commit_log(controller)

    assert "git read failed: git missing" in overlay.last_update()
    assert controller._commit_log_pending is False




def test_commit_log_window_start_keeps_cursor_visible():
    """The row window slides with the cursor and never runs past the end."""
    from src.hotkey.notes_mode import (
        _COMMIT_LOG_ROWS,
        _commit_log_window_start,
    )

    # Everything fits → always start at the top.
    assert _commit_log_window_start(5, _COMMIT_LOG_ROWS) == 0
    total = _COMMIT_LOG_ROWS + 8
    # Early cursors stay pinned to the top rather than scrolling negatively.
    assert _commit_log_window_start(0, total) == 0
    # A deep cursor stays inside the window...
    start = _commit_log_window_start(total - 1, total)
    assert start <= total - 1 < start + _COMMIT_LOG_ROWS
    # ...and the window never scrolls past the final row.
    assert start == total - _COMMIT_LOG_ROWS
