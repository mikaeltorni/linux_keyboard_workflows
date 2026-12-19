"""Tests for test_notes_mode: plain scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_plain_compose_keeps_the_single_note_editor(tmp_path):
    """Only the brain dump swaps the renderer; plain compose is untouched."""
    controller, overlay, _ = _controller(tmp_path)
    controller.enter_compose()
    _type(controller, "x")
    controller.overlay.update(controller._render_compose())

    text = overlay.last_update()
    assert "Ctrl+P project" in text
    assert "Brain dump" not in text




def test_plain_g_and_alt_s_do_not_open_filter_picker(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_G), shift_down=set())
    assert controller.mode == "view"
    assert "group filter" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_S), shift_down=set(), alt_down=True)
    assert controller.mode == "view"




def test_plain_p_from_browse_list_still_enters_project_mode(tmp_path):
    """Browse-list plain P opens the project submenu (not prompt generation)."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    store.add_project("Web", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert controller.mode == "project"




def test_plain_x_toggles_multiline_expand_not_plain_w(tmp_path, monkeypatch):
    """Multiline expand is X only; plain W cycles the timeline window instead."""
    controller, _overlay, store, _launcher, _root = _worktree_controller(
        tmp_path, monkeypatch, notes=("line one",)
    )
    # ``add`` collapses newlines; only external-editor round-trips persist
    # multiline text, so write the second line the same way the app does.
    entry = store.read_entries_sorted()[0]
    store.update_text_by_id(entry.id, "line one\nline two", multiline=True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Plain W no longer expands multiline rows — it steps the next timeline
    # window (Q/W adjacent cycle). Expand remains on X.
    controller.handle(_event(ecodes.KEY_W), shift_down=set())
    assert controller.mode == "view"
    assert controller.multiline_expanded is False
    assert controller._timeline_direction == "next"
    assert controller._timeline_hours == 48
    controller.handle(_event(ecodes.KEY_X), shift_down=set())
    assert controller.multiline_expanded is True




def test_plain_e_enters_event_editor(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_E), shift_down=set())

    assert controller.mode == "event"
    assert store.read_entries_sorted()[0].event_date is not None




def test_plain_v_does_not_open_event_editor(tmp_path):
    """Plain V is reserved for vibe mode; it must not open the event editor.

    Event editing is owned by E, and V toggles vibe mode (projects submenu),
    so a bare V in the notes list must leave the browse mode intact rather
    than switching into the event editor.
    """
    controller, _, store = _controller(tmp_path, notes=["one-off"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_V), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].event_date is None




def test_plain_alt_enter_on_in_progress_does_not_start_handoff(tmp_path):
    """The existing Alt+Enter chord stays free of the new handoff behavior."""
    controller, launcher, _root = _handoff_controller(tmp_path)

    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )

    assert decision == (False, None, None)
    assert controller.mode == "view"
    assert controller._handoff_session_id is None
    launcher.assert_not_called()




def test_plain_backspace_in_browse_still_closes_overlay(tmp_path):
    """Plain Backspace keeps closing the browse overlay, not clearing the model."""
    controller, _, _store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.active is True

    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller.active is False




def test_plain_s_still_opens_filter_with_shutdown_wired(tmp_path):
    controller, overlay, _ = _controller(tmp_path, notes=["a", "b"], in_progress=["work"])
    shutdown, _fired = _shutdown_controller()
    controller.set_auto_shutdown_controller(shutdown)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Plain S (no Alt) must remain the filter action, not arm shutdown.
    controller.handle(_event(ecodes.KEY_S), shift_down=set())
    assert shutdown.is_armed is False
    assert controller.mode == "filter"




def test_plain_r_in_done_view_still_recovers_the_note(tmp_path):
    controller, _overlay = _done_note_ready_for_continue(tmp_path)

    controller.handle(_event(ecodes.KEY_R), shift_down=set())

    # The note left done (recovered back into the active list) and nothing armed.
    assert controller.done_store.read_entries_sorted() == []
