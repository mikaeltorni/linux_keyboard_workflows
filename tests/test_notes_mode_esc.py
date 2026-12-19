"""Tests for test_notes_mode: esc scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_esc_saves_project_config(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "hab")
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())  # name -> label
    _type(controller, "acc")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # Esc saves, not cancels
    assert controller.mode == "project"
    assert [(p.name, p.label) for p in store.read_projects()] == [("hab", "acc")]




def test_esc_on_blank_new_project_exits_without_trapping(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # nothing to save
    assert controller.mode == "project"
    assert store.read_projects() == []




def test_esc_saves_tag_config(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)  # open tag menu
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _type(controller, "ship")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # Esc saves
    assert controller.mode == "tag"
    assert [t.name for t in store.read_tags()] == ["ship"]




def test_esc_cancels_chain_pick_without_saving(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._chain_pick is None
    assert controller.blocked_store.read_newest_first() == []
    assert sorted(store.read_newest_first()) == ["child task", "parent task"]
    # The overlay stays open in plain browse mode, hover affordances gone.
    assert controller.active is True
    assert "⛓" not in overlay.last_update()




def test_esc_while_rechaining_child_returns_it_to_todo(tmp_path):
    """Cancelling a picked chained child detaches it from its old parent."""
    controller, _, store = _controller(
        tmp_path, notes=["child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())

    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.blocked_store.read_newest_first() == []
    assert sorted(store.read_newest_first()) == ["child task", "parent task"]
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None and selected.text == "child task"




def test_esc_with_empty_query_closes_search_box(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    assert controller.mode == "search"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert controller._search_query == ""




def test_esc_with_query_keeps_search_applied(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F), shift_down=set(), ctrl_down=True)
    _type(controller, "alpha")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert controller._search_query == "alpha"
    # The browse list is still narrowed by the applied query.
    assert [e.text for e in controller.entries] == ["alpha"]




def test_esc_cancels_paste_without_adding(tmp_path):
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_paste is None
    assert "pasted note" not in [e.text for e in store.read_entries_sorted()]
    assert "paste text from clipboard" not in overlay.last_update()




def test_esc_leaves_the_prompt_but_keeps_the_date_popup(tmp_path):
    """Esc is a one-level back out of the prompt, not out of the editor."""
    controller, _overlay, _store = _open_event_popup(tmp_path)
    controller.handle(_event(DATE_PHRASE_PROMPT_KEYCODE), shift_down=set())
    _type(controller, "tomorrow")
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller._date_editor_popup is not None
    assert controller._date_editor_popup["prompt_active"] is False
    assert controller.mode == "event"
