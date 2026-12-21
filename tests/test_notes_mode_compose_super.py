"""Tests for test_notes_mode: compose_super scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_compose_super_digit_applies_agent_preset_to_draft(tmp_path):
    """Ctrl+Super+1 applies the slot-1 agent preset while composing a new note.

    This mirrors the browse-list and inline-editor Ctrl+Super+digit slot so the
    model slot is reachable the same way in every note-text context.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, store = _controller(tmp_path)
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True, meta_down=True)

    assert controller.mode == "compose"
    # The "1" was applied as a slot, not typed into the note text.
    assert controller._editor.buffer == "hi"
    assert (
        controller._compose_agent_harness,
        controller._compose_agent_model,
        controller._compose_agent_effort,
    ) == ("ca", "gpt-6-astra", "high")
    print(None)




def test_compose_super_digit_toggles_preset_off_when_repressed(tmp_path):
    """Re-pressing the slot clears the draft's agent config, matching browse.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, store = _controller(tmp_path)
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True, meta_down=True)
    assert controller._compose_agent_model == "gpt-6-astra"

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True, meta_down=True)

    assert (
        controller._compose_agent_harness,
        controller._compose_agent_model,
        controller._compose_agent_effort,
    ) == (None, None, None)
    assert controller._editor.buffer == "hi"
    print(None)




def test_compose_super_digit_empty_slot_is_noop(tmp_path):
    """An out-of-range Ctrl+Super+digit slot leaves the draft untouched and open.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")

    controller.handle(_event(ecodes.KEY_9), shift_down=set(), ctrl_down=True, meta_down=True)

    assert controller.mode == "compose"
    assert controller._editor.buffer == "hi"
    assert controller._compose_agent_model is None
    print(None)
