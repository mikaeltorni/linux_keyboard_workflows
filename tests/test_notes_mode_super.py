"""Tests for test_notes_mode: super scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_super_agent_preset_quick_apply_slots_1_2_3(tmp_path):
    """Ctrl+Super+digit instantly applies browse-list presets without leaving view.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.mode == "view"

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True, meta_down=True)
    assert controller.mode == "view"
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "cca", "fable", "low"
    )

    controller.handle(_event(ecodes.KEY_2), shift_down=set(), ctrl_down=True, meta_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "medium"
    )

    controller.handle(_event(ecodes.KEY_3), shift_down=set(), ctrl_down=True, meta_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "oa", None, None
    )
    assert build_agent_config_badge("oa", "stealth/ox-alpha", "high") in overlay.last_update()
    print(None)




def test_super_agent_preset_toggles_off_when_repressed(tmp_path):
    """Pressing the same Ctrl+Super+digit again clears a matching agent preset.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True, meta_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "cca", "fable", "low"
    )
    assert build_agent_config_badge("cca", "fable", "low") in overlay.last_update()

    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True, meta_down=True)
    entry = store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        None, None, None
    )
    assert "🤖" not in overlay.last_update().split("task")[0]
    print(None)




def test_super_agent_preset_empty_slot_is_noop(tmp_path):
    """Ctrl+Super+digit on an empty preset slot leaves the note unchanged.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, _, store = _controller(tmp_path, notes=["task"])
    store.add("other", agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = store.read_entries_sorted()[0]
    controller.handle(_event(ecodes.KEY_1), shift_down=set(), ctrl_down=True, meta_down=True)
    after = store.read_entries_sorted()[0]
    assert (
        after.agent_harness,
        after.agent_model,
        after.agent_effort,
    ) == (
        before.agent_harness,
        before.agent_model,
        before.agent_effort,
    )
    assert controller.mode == "view"
    print(None)




def test_super_agent_preset_in_progress_note(tmp_path):
    """Ctrl+Super+digit applies the preset through the in-progress backing store.
    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"{tmp_path=}")
    controller, _, store = _controller(tmp_path, notes=["waiting"], in_progress=["active"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set(), ctrl_down=True, meta_down=True)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert (entry.agent_harness, entry.agent_model, entry.agent_effort) == (
        "ca", "gpt-6-astra", "medium"
    )
    assert controller.mode == "view"
    print(None)




def test_super_agent_preset_does_not_interfere_with_project_or_tag_shortcuts(tmp_path):
    """Plain digit, Alt+digit, Ctrl+U, and U bindings stay unchanged."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    _seed_fable_astra_oa_presets(store)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    _add_project(controller, "a")
    _add_project(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    assert store.read_entries_sorted()[0].project == store.read_projects()[1].id
    assert store.read_entries_sorted()[0].agent_harness is None

    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(_event(ecodes.KEY_2), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].tags == [store.read_tags()[1].id]

    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller.mode == "agent"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    assert controller.mode == "agent_presets"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
