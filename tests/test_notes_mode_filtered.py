"""Tests for test_notes_mode: filtered scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_filtered_empty_list_stays_open_and_s_reopens_picker(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["alpha"])
    pa = store.add_project("aa", (1, 2, 3))  # no note tagged with it
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    assert controller.notes == []
    assert "no notes matching proj:aa" in overlay.last_update()
    # S must still work to change the filter on the empty filtered list.
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert controller.mode == "filter"




def test_filtered_mark_done_moves_the_selected_note(tmp_path):
    """Right on a filtered list must mark the highlighted note done, not another.

    Regression: display indices from the filtered list were passed straight to
    the store, so the wrong note was moved and the selected one "disappeared"
    without ever reaching the done view.
    """
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # filter to bb (beta)
    assert controller.notes == ["beta"]
    controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())  # mark done
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes")
    assert [entry.text for entry in done.read_entries_sorted()] == ["beta"]
    active = [entry.text for entry in store.read_entries_sorted()]
    assert sorted(active) == ["alpha", "gamma"]




def test_filtered_enter_opens_agent_not_paste(tmp_path):
    """Plain Enter on a filtered todo promotes and opens agent, never paste."""
    controller, overlay, store, pa, pb = _filter_setup(tmp_path)
    # Agent send only promotes notes whose project has a tagged repo path.
    repo = tmp_path / "filter_repo"
    (repo / ".git").mkdir(parents=True)
    store.set_project_path(pa.id, str(repo))
    store.set_project_path(pb.id, str(repo))
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # filter to bb (beta)
    forward, binding, _ = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert forward is False and binding is None
    assert controller.in_progress_store.read_newest_first() == ["beta"]
    done = NotesStore(path=tmp_path / "notes.json", collection="done_notes")
    assert done.read_entries_sorted() == []
    assert sorted(entry.text for entry in store.read_entries_sorted()) == [
        "alpha",
        "gamma",
    ]
