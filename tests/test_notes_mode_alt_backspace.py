"""Tests for test_notes_mode: alt_backspace scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_alt_backspace_clears_model_in_one_press(tmp_path):
    """Alt+Backspace jumps straight to the cleared model slot without cycling."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, _, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Land on a concrete model first.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model) != (None, None)

    # Alt+Backspace clears it in one press, without stepping the cycle.
    controller.handle(
        _event(ecodes.KEY_BACKSPACE), shift_down=set(), alt_down=True
    )

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness is None
    assert entry.agent_model is None
    # The overlay stayed open (plain Backspace closes it; Alt must not).
    assert controller.active is True
    # The clear toast uses the dedicated "✕" marker, not the cycle arrow.
    updates = [call[1] for call in toast_overlay.calls if call[0] == "update"]
    # Earlier Alt+L toast also has the ✕ only on the LAST clear toast:
    # the final update is the clear's toast (the WorkflowNotifier's hide
    # re-renders the underlying overlay, not a corner toast).
    last_update = updates[-1]
    assert "NO MODEL" in last_update
    assert "✕" in last_update
    assert "◀" not in last_update and "▶" not in last_update




def test_alt_backspace_preserves_reasoning_effort(tmp_path):
    """Clearing the model keeps the stored effort across the cleared slot."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    raise_event = _event(ecodes.KEY_DOT)
    controller.handle(raise_event, shift_down=set(), alt_down=True)
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort is not None

    controller.handle(
        _event(ecodes.KEY_BACKSPACE), shift_down=set(), alt_down=True
    )

    # Effort survives the cleared slot via the fallback ladder.
    assert store.read_entries_sorted()[0].agent_effort is not None
    assert store.read_entries_sorted()[0].agent_model is None
