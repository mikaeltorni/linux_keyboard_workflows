"""Tests for test_notes_mode: compose_alt scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_compose_alt_l_cycles_draft_model_forward(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.enter_compose()
    cycle = controller._model_cycle()
    assert len(cycle) > 2

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)

    expected_model, expected_cli = cycle[1]
    assert controller.mode == "compose"
    assert controller._compose_agent_model == expected_model
    assert controller._compose_agent_harness == expected_cli
    # The draft badge now shows the selected model in the compose overlay.
    assert expected_model.upper() in overlay.last_update()
    # No note text was typed by the Alt-chorded key.
    assert controller._editor.buffer == ""




def test_compose_alt_k_cycles_draft_model_back_and_wraps(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.enter_compose()
    cycle = controller._model_cycle()

    controller.handle(_event(ecodes.KEY_K), shift_down=set(), alt_down=True)

    expected_model, expected_cli = cycle[-1]
    assert controller._compose_agent_model == expected_model
    assert controller._compose_agent_harness == expected_cli

    # Stepping forward from the last entry wraps back to the cleared slot.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller._compose_agent_model is None
    assert controller._compose_agent_harness is None




def test_compose_alt_backspace_clears_draft_model_in_one_press(tmp_path):
    """Alt+Backspace clears the draft's model+provider without stepping the cycle."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, overlay, _store = _controller(
        tmp_path, workflow_notifier=notifier
    )
    controller.enter_compose()
    cycle = controller._model_cycle()
    assert len(cycle) > 2

    # Set a concrete model on the draft.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller._compose_agent_model is not None
    assert controller._compose_agent_harness is not None

    # Alt+Backspace clears it in one press.
    controller.handle(
        _event(ecodes.KEY_BACKSPACE), shift_down=set(), alt_down=True
    )

    assert controller._compose_agent_model is None
    assert controller._compose_agent_harness is None
    assert controller.mode == "compose"
    # No note text was typed by the chorded key.
    assert controller._editor.buffer == ""
    # The clear toast uses the dedicated "✕" marker.
    updates = [call[1] for call in toast_overlay.calls if call[0] == "update"]
    last_update = updates[-1]
    assert "NO MODEL" in last_update
    assert "✕" in last_update




def test_compose_alt_dot_and_comma_nudge_draft_reasoning_effort(tmp_path):
    controller, _overlay, _store = _controller(tmp_path)
    controller.enter_compose()

    # Raising from empty lands on the bottom canonical rung.
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort == _REASONING_EFFORT_LEVELS[0]

    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort == _REASONING_EFFORT_LEVELS[1]

    # Lowering steps back down, and lowering the bottom rung clears it.
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort == _REASONING_EFFORT_LEVELS[0]
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort is None
    # Lowering from cleared stays a no-op.
    controller.handle(_event(ecodes.KEY_COMMA), shift_down=set(), alt_down=True)
    assert controller._compose_agent_effort is None
    assert controller.mode == "compose"




def test_compose_alt_enter_instasends_configured_draft(tmp_path):
    """Alt+Enter saves the draft and launches its agent without any menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, store, launcher, root = _compose_send_controller(tmp_path)

    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )

    assert decision == (False, None, None)
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    # The note was promoted out of todo into In Progress by the send.
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    assert controller.mode == "view"
    print(None)




def test_compose_alt_enter_opens_agent_menu_without_agent_config(tmp_path):
    """An unconfigured draft is saved, then the interactive selector opens."""
    controller, store, launcher, _root = _compose_send_controller(
        tmp_path, configured=False
    )

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_not_called()
    assert controller.active is True
    assert controller.mode == "agent"
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]




def test_compose_alt_enter_on_untagged_draft_keeps_note_in_todo(tmp_path):
    """Without a resolvable repo the draft stays in todo while the flow asks."""
    controller, store, launcher, _root = _compose_send_controller(
        tmp_path, tagged=False
    )

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_not_called()
    assert controller.active is True
    assert controller.mode != "compose"
    assert store.read_newest_first() == ["ship it"]
    assert controller.in_progress_store.read_newest_first() == []




def test_compose_alt_enter_instasends_quick_add_draft(tmp_path):
    """A Ctrl+Left quick-add draft also sends instantly on Alt+Enter.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _store, launcher, root = _compose_send_controller(
        tmp_path, quick=True
    )

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    assert controller.mode == "view"
    print(None)




def test_compose_alt_enter_on_empty_draft_just_closes(tmp_path):
    """An empty buffer has nothing to save and nothing to send."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, notes=()
    )
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)

    launcher.assert_not_called()
    assert controller.active is False
    assert store.read_newest_first() == []




def test_compose_alt_enter_shift_enter_still_inserts_newline(tmp_path):
    """Shift+Alt+Enter keeps the newline behavior instead of sending."""
    controller, _store, launcher, _root = _compose_send_controller(tmp_path)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=_SHIFT, alt_down=True)

    launcher.assert_not_called()
    assert controller.mode == "compose"
    assert controller._editor.buffer == "ship it\n"
