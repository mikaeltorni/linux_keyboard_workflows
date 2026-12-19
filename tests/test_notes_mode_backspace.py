"""Tests for test_notes_mode: backspace scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



@pytest.mark.parametrize("view_key", [ecodes.KEY_D, ecodes.KEY_HOME])
def test_backspace_returns_from_daily_and_history_views(tmp_path, view_key):
    """Return from a secondary notes list with Backspace.

    Parameters: tmp_path - isolated notes directory; view_key - key selecting the secondary list.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, view_key={view_key}")
    controller, _, _ = _controller(tmp_path, notes=["active"], history=["old"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(view_key), shift_down=set())
    assert controller.list_kind != "active"
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.list_kind == "active"
    assert controller.active
    print(None)




def test_backspace_backs_out_of_tag_menu_and_keeps_assignment(tmp_path):
    """Backspace backs out of the tag submenu without deleting anything.

    It mirrors Left/Esc and every sibling submenu (project, group, repo,
    worktree, agent presets), where Backspace is a non-destructive back. The
    tag definition and the note's existing tag assignment both survive.
    """
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())  # assign to note
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].tags == [store.read_tags()[0].id]
    assert [t.name for t in store.read_tags()] == ["hab"]




def test_backspace_cancels_chain_pick_without_saving(tmp_path):
    """Cancel a pending chain through the public key handler.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, store = _controller(tmp_path, notes=["child task", "parent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    assert controller._chain_pick is not None
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller._chain_pick is None
    assert controller.blocked_store.read_newest_first() == []
    assert sorted(store.read_newest_first()) == ["child task", "parent task"]
    assert controller.active
    print(None)




def test_backspace_cancels_acc_picker(tmp_path):
    """Return to the notes view when Backspace cancels the ACC picker.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = "acc_session_binding"
    controller._acc_binding_picker = {"candidates": [], "cursor": 0}
    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.mode == "view"
    assert controller._acc_binding_picker is None
    assert controller.active
    print(None)




@pytest.mark.parametrize("pending_name", ["_pending_paste", "_pending_delete", "_pending_prompt_copy", "_pending_cannot_one_agent"])
def test_backspace_cancels_notes_confirmation(tmp_path, pending_name):
    """Cancel a pending Notes confirmation without changing the note.

    Parameters: tmp_path - isolated notes directory; pending_name - confirmation state to arm.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} pending_name={pending_name}")
    controller, _, store = _controller(tmp_path, notes=["keep this note"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    setattr(controller, pending_name, {"text": "pending"})
    assert controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set()) == (False, None, None)
    assert getattr(controller, pending_name) is None
    assert store.read_newest_first() == ["keep this note"]
    print(None)
