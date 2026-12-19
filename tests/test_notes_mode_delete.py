"""Tests for test_notes_mode: delete scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_delete_clears_end_when_editing_end(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["existing"])
    store.update_event_date_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    controller.handle(_event(ecodes.KEY_E), shift_down=set())  # editing end

    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert store.read_entries_sorted()[0].event_end is None
    # Event itself survives; editor stays open on the start.
    assert store.read_entries_sorted()[0].event_date_datetime() is not None
    assert controller.mode == "event"
    assert controller._event_editing_end is False




# -- Delete & used-notes history --------------------------------------------

def test_delete_removes_note_but_keeps_list_open(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    decision = controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert decision == (False, None, None)
    # Removed from the active stash, but the overlay stays open in view mode.
    assert store.read_newest_first() == ["b", "a"]
    assert controller.active is True
    assert controller.mode == "view"
    assert overlay.calls[-1][0] == "update"
    assert "▶ b" in overlay.last_update()




def test_delete_records_into_used_history(tmp_path):
    controller, _, _ = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.history_store.read_newest_first() == ["c"]




def test_delete_in_progress_deactivates_its_linked_session(tmp_path):
    """Deleting a live task queues the same session cleanup as marking it done."""
    controller, _, _ = _controller(tmp_path, in_progress=["working"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    cleaned: list[str] = []
    controller.set_agent_session_provider(
        lambda note_id: "sess-42" if note_id == entry.id else None
    )
    controller.set_session_cleanup(
        lambda session_id: cleaned.append(session_id) or True,
        thread_runner=lambda target: target(),
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())

    assert controller.in_progress_store.read_entries_sorted() == []
    assert controller.history_store.read_newest_first() == ["working"]
    assert cleaned == ["sess-42"]




def test_delete_archives_every_marked_note(tmp_path):
    """Plain Delete with a multi-selection archives the whole selection."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark b
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert store.read_newest_first() == ["a"]
    assert sorted(controller.history_store.read_newest_first()) == ["b", "c"]
    # The selection is consumed so the next Delete acts on the cursor row only.
    assert controller._marked_ids == set()




def test_delete_in_picker_clears_filter(tmp_path):
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller._project_filter == set()
    assert controller.notes == ["gamma", "beta", "alpha"]




def test_delete_removes_highlighted_tag_in_tag_menu(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    tag_id = store.read_tags()[0].id
    assert store.read_entries_sorted()[0].tags == [tag_id]
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "tag"
    assert store.read_entries_sorted()[0].tags == []
    assert store.read_tags() == []




def test_delete_removes_highlighted_tag_in_tag_menu_with_tag_filter(tmp_path):
    controller, _, store, ta, tb = _tag_filter_setup(tmp_path)
    # Filter to tb only: beta is the sole visible row (display index 0, store index 1).
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    _switch_filter_category(controller, "tags")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # all -> none
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # none -> aa
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # aa -> bb
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.mode == "tag"
    entries = {e.text: e for e in store.read_entries_sorted()}
    assert entries["beta"].tags == []
    assert entries["gamma"].tags == [ta.id]
    assert [t.id for t in store.read_tags()] == [ta.id]




def test_delete_done_note_removes_it_without_confirmation(tmp_path):
    """Delete from the Done list immediately using isolated notes data.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path, done=["finished task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())
    assert controller.list_kind == "done"
    controller.handle(_event(ecodes.KEY_DELETE), shift_down=set())
    assert controller.done_store.read_newest_first() == []
    assert controller._pending_delete is None
    print(None)
