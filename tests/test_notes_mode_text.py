"""Tests for test_notes_mode: text scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_text_edit_right_ctrl_digit_assigns_second_bank_project(tmp_path):
    """Right Ctrl+1 assigns project index 10 while editing note text inline."""
    controller, _, store = _controller(tmp_path, notes=["hi"])
    _add_projects(store, *_twenty_project_names())
    projects = store.read_projects()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        left_ctrl_down=False,
        right_ctrl_down=True,
    )

    assert controller.mode == "text_edit"
    assert controller._editor.buffer == "hi"
    assert store.read_entries_sorted()[0].project == projects[10].id




def test_text_edit_only_changes_text_and_keeps_all_other_metadata(tmp_path):
    """Inline F2 editing writes only the note text; metadata is left intact.

    (Priority/deadline/etc. are changed straight from the list with their own
    keys — no longer inside the note editor, which is text-only now.)
    """
    controller, _, store = _controller(tmp_path, notes=["hi"])
    store.set_priority_at(0, "low")
    store.update_deadline_at(0, "2030-01-02T03:04:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    _type(controller, " there")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    entry = store.read_entries_sorted()[0]
    assert entry.text == "hi there"
    assert entry.priority == "low"  # untouched
    assert entry.deadline is not None  # untouched




def test_text_edit_ctrl_hml_sets_priority_without_typing(tmp_path):
    """Ctrl+H/M/L set priority while editing; the letters are not typed as text."""
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)

    assert controller.mode == "text_edit"  # still editing in place
    assert controller._editor.buffer == "hi"  # "h" was not inserted
    assert store.read_entries_sorted()[0].priority == "high"
    # Pressing the same priority again clears it.
    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].priority is None




def test_text_edit_ctrl_digit_assigns_project(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    _add_projects(store, "alpha", "beta")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True)

    assert controller.mode == "text_edit"
    assert controller._editor.buffer == "hi"  # the "1" was not typed
    assert store.read_entries_sorted()[0].project == store.read_projects()[0].id




def test_text_edit_super_digit_applies_agent_preset_model(tmp_path):
    """Ctrl+Super+1 assigns the agent preset (model) in slot 1 while editing text.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, store = _controller(tmp_path, notes=["hi"])
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True, meta_down=True)

    assert controller.mode == "text_edit"
    assert controller._editor.buffer == "hi"  # the "1" was not typed
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "high"
    )
    print(None)




def test_text_edit_priority_resort_keeps_editor_on_the_same_note(tmp_path):
    """A priority change re-sorts the list but the editor stays on its note."""
    controller, overlay, store = _controller(tmp_path, notes=["aaa", "bbb", "ccc"])
    controller.open_for_trigger(ecodes.KEY_UP)  # cursor on oldest "aaa" (bottom)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller._editor.buffer == "aaa"

    # High priority sorts "aaa" to the top; the editor must follow it, not the row.
    controller.handle(_event(ecodes.KEY_H), shift_down=set(), ctrl_down=True)
    assert controller._editor.buffer == "aaa"
    assert "📝 aaa█" in overlay.last_update()

    # Saving writes the edit to the correct (moved) note.
    _type(controller, " x")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    entry = next(e for e in store.read_entries_sorted() if e.text.startswith("aaa"))
    assert entry.text == "aaa x"
    assert entry.priority == "high"
