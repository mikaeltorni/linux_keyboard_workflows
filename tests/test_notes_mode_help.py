"""Tests for test_notes_mode: help scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_help_catalog_advertises_priority_keys(tmp_path):
    """Priority keys are documented under ORGANIZING on the F1 screen."""
    controller, overlay, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "h/m/l-priority" not in overlay.last_update().splitlines()[-1]
    _assert_help_documents("ORGANIZING", "H / M / L", "high / medium / low priority")




def test_help_catalog_chords_match_handlers_for_ctrl_shift_m_ctrl_e_and_bench(
    tmp_path,
):
    """Drive the real controller: catalog modifier wording must match handlers.

    The F1 sheet lists Ctrl+Shift+M (model catalog), Ctrl+E (remove event),
    F6 (bench). Each must do what the sheet says — not the adjacent bare key.
    """
    controller, overlay, store = _controller(tmp_path, notes=["meeting"])
    store.update_event_date_at(0, "2030-05-10T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Catalog claims Ctrl+Shift+M opens the model catalog.
    _assert_help_documents("Ctrl+Shift+M", "browse the model catalog")
    controller.handle(
        _event(ecodes.KEY_M),
        shift_down=_SHIFT,
        ctrl_down=True,
    )
    assert controller.mode == "model_catalog"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"

    # Plain Ctrl+M must NOT open the catalog (medium priority / no-op on event).
    controller.handle(_event(ecodes.KEY_M), shift_down=set(), ctrl_down=True)
    assert controller.mode != "model_catalog"

    # Catalog claims plain E opens the popup and Ctrl+E removes the event.
    _assert_help_documents("E", "open the note's calendar-event popup")
    _assert_help_documents("Ctrl+E", "remove the note's calendar event")
    controller.handle(_event(ecodes.KEY_E), shift_down=set())
    assert controller.mode == "event"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].event_date is not None
    controller.handle(_event(ecodes.KEY_E), shift_down=set(), ctrl_down=True)
    assert store.read_entries_sorted()[0].event_date is None

    # Catalog claims F6 benches.
    _assert_help_documents("F6", "bench")
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    assert any(e.benched for e in store.read_entries_sorted())




def test_help_pages_horizontally_only(tmp_path):
    """Page horizontally and leave vertical keys unused in F1.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._max_visible_rows = 16
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    _wait_help_render(controller)
    _assert_help_documents("Ctrl+→ (review)", "next worktree without checking")
    first = overlay.last_update()
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_UP), shift_down=set())
    assert controller._help_page == 0
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    _wait_help_render(controller)
    assert controller._help_page == 1 and overlay.last_update() != first
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    _wait_help_render(controller)
    assert controller._help_page == 0 and overlay.last_update() == first
    print(None)




def test_help_catalog_advertises_chain_key(tmp_path):
    """A (chain after another note) is documented under TASK FLOW."""
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "a-chain" not in overlay.last_update()
    _assert_help_documents("chain the note after another one")




def test_help_catalog_advertises_alt_effort_keys(tmp_path):
    """Reasoning-effort keys are documented under AGENTS & MODELS."""
    controller, overlay, _ = _controller(tmp_path, notes=["a"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "alt+,/.effort" not in overlay.last_update().splitlines()[-1]
    _assert_help_documents("AGENTS & MODELS", "Alt+, / Alt+.", "lower / raise reasoning effort")




def test_help_catalog_advertises_the_chronotype_key(tmp_path):
    """F5 is discoverable in the help overlay next to the bench keys."""
    entries = [
        entry
        for section in HELP_SECTIONS
        for entry in section.entries
        if entry.keys == "F5"
    ]
    assert len(entries) == 1
    assert "chronotype" in entries[0].action.lower()




def test_help_catalog_advertises_the_chronotype_sort_key(tmp_path):
    """F11 is discoverable in the help overlay next to the F10 sort."""
    entries = [
        entry
        for section in HELP_SECTIONS
        for entry in section.entries
        if entry.keys == "F11"
    ]
    assert len(entries) == 1
    assert "chronotype" in entries[0].action.lower()




def test_help_search_backspace_and_esc_restore_the_full_sheet(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    _wait_help_render(controller)
    full = overlay.last_update()
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    for code in (ecodes.KEY_A, ecodes.KEY_G):
        controller.handle(_event(code), shift_down=set())
    assert controller._help_search_query == "ag"

    controller.handle(_event(ecodes.KEY_BACKSPACE), shift_down=set())
    assert controller._help_search_query == "a"

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._help_search_query == ""
    assert controller.mode == "help"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._help_search_active is False
    assert controller.mode == "help"
    _wait_help_render(controller)
    assert overlay.last_update() == full
    print(None)




def test_help_search_enter_keeps_the_filter_and_f1_closes_the_sheet(tmp_path):
    """Verify the requested F1 interaction.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _ = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    controller.handle(_event(HELP_SEARCH_KEYCODE), shift_down=set(), ctrl_down=True)
    for code in (ecodes.KEY_A, ecodes.KEY_G):
        controller.handle(_event(code), shift_down=set())

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._help_search_active is False
    assert controller._help_search_query == "ag"
    _wait_help_render(controller)
    assert "Ctrl+F search" in overlay.last_update()

    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller.mode == "view"
    # Reopening the sheet starts from a clean, unfiltered catalog.
    controller.handle(_event(HELP_KEYCODE), shift_down=set())
    assert controller._help_search_query == ""
    _wait_help_render(controller)
    _assert_main_help_sheet(overlay.last_update())
    print(None)
