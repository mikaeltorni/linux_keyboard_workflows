"""Tests for test_notes_mode: alt_effort scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_alt_effort_is_noop_for_grok_models_without_reasoning_control(tmp_path):
    """Grok model rows cannot acquire an unsupported reasoning-effort value."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, _, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    store.update_text_and_metadata_at(
        0,
        "task",
        deadline=None,
        event_date=None,
        notify_before=None,
        notify=False,
        priority=None,
        project=None,
        daily=False,
        tags=[],
        agent_harness="ga",
        agent_model="grok-composer-2.5-fast",
        agent_effort=None,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)

    assert store.read_entries_sorted()[0].agent_effort is None
    assert not [call for call in toast_overlay.calls if call[0] == "update"]
    assert controller.active is True




def test_alt_effort_keys_ignored_without_alt(tmp_path):
    """Plain comma/dot (no Alt) must not change effort; they stay unbound."""
    controller, _, store = _controller(tmp_path, notes=["task"], in_progress=["run"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set())
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set())
    assert store.read_entries_sorted()[0].agent_effort is None




def test_alt_effort_works_on_in_progress_note(tmp_path):
    """Alt+,/. retunes an in-progress note's stored effort ahead of a Ctrl+R retry."""
    controller, overlay, store = _controller(tmp_path, notes=["todo"], in_progress=["run"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Move into the in-progress block.
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._cursor_section() == "in_progress"
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller.in_progress_store.read_entries_sorted()[0].agent_effort == "low"
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller.in_progress_store.read_entries_sorted()[0].agent_effort is None
    assert controller.active is True




def test_alt_effort_works_on_blocked_note(tmp_path):
    """Blocked notes respond to Alt+,/. just like todo and scheduled notes."""
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller.blocked_store.read_entries_sorted()[0].agent_effort == "low"
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller.blocked_store.read_entries_sorted()[0].agent_effort is None




def test_alt_effort_works_on_scheduled_note(tmp_path):
    """Scheduled notes respond to Alt+,/. just like todo and blocked notes."""
    controller, overlay, store = _controller(tmp_path, scheduled=["later"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "scheduled":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller.scheduled_store.read_entries_sorted()[0].agent_effort == "low"




def test_alt_effort_keys_ignored_in_history_view(tmp_path):
    """Alt+,/. must not mutate a note while browsing the archive/history."""
    controller, _, _ = _controller(tmp_path, notes=["a"], history=["used one"], with_done_store=False)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller.history_store.read_entries_sorted()[0].agent_effort is None
    assert controller.list_kind == "history"




def test_alt_effort_change_shows_no_corner_toast(tmp_path):
    """Alt+. raises the effort silently: no corner popup interrupts the user."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "low"
    assert not toast_overlay.calls, "effort nudges must not raise a corner toast"
