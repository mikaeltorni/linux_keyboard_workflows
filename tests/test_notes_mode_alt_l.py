"""Tests for test_notes_mode: alt_l scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_alt_l_model_cycle_converges_across_marked_notes(tmp_path):
    """Alt+L copies the cursor's harness/model/effort onto every marked note."""
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c", "d"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "d" (newest)
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark d
    controller.handle(_event(ecodes.KEY_SPACE), shift_down=set())  # mark c

    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)

    by_text = {entry.text: entry for entry in store.read_entries_sorted()}
    cursor = by_text["b"]
    assert cursor.agent_model is not None
    for text in ("c", "d"):
        assert by_text[text].agent_harness == cursor.agent_harness
        assert by_text[text].agent_model == cursor.agent_model
        assert by_text[text].agent_effort == cursor.agent_effort
    # The note outside the selection stays unconfigured.
    assert by_text["a"].agent_model is None



# -- Alt+K / Alt+L model fast-cycle -----------------------------------------

def test_alt_l_advances_model_across_providers(tmp_path):
    """Alt+L steps a todo note's model forward through the cross-provider cycle."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # No model yet -> first Alt+L lands on a concrete model (gpt-6-astra).
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_model == "gpt-6-astra"
    assert controller.active is True
    # Advance a few more steps; it must keep cycling distinct model ids.
    seen = {store.read_entries_sorted()[0].agent_model}
    for _ in range(3):
        controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
        seen.add(store.read_entries_sorted()[0].agent_model)
    assert len(seen) >= 2
    _assert_help_documents("Alt+K / Alt+L", "previous / next model")




def test_alt_l_preserves_reasoning_effort_when_supported(tmp_path):
    """Alt+L keeps the stored effort when the new model supports it."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Raise effort from blank to "low" via the existing Alt+. nudge.
    controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "low"
    # Step the model forward; gpt-6-astra supports low, so effort stays.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_model == "gpt-6-astra"
    assert store.read_entries_sorted()[0].agent_effort == "low"




def test_alt_l_snaps_unsupported_effort_to_closest_rung(tmp_path):
    """Alt+L from ultra on GPT-6 Astra to gpt-5.5 snaps effort down to xhigh."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Raise effort to ultra (gpt-6-astra ladder).
    for _ in range(6):
        controller.handle(_event(ecodes.KEY_DOT), shift_down=set(), alt_down=True)
    assert store.read_entries_sorted()[0].agent_effort == "ultra"
    # Cycle forward until the model becomes gpt-5.5 (no ultra/max rung).
    for _ in range(20):
        controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
        entry = store.read_entries_sorted()[0]
        if entry.agent_model == "gpt-5.5":
            # gpt-5.5 ladder stops at xhigh: ultra must snap down to xhigh.
            assert entry.agent_effort == "xhigh"
            break
    else:
        raise AssertionError("never reached gpt-5.5 in the cycle")




def test_alt_l_works_on_in_progress_note(tmp_path):
    """Alt+K/L retunes an in-progress note's stored model ahead of a Ctrl+R retry."""
    controller, overlay, store = _controller(
        tmp_path, notes=["todo"], in_progress=["run"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "in_progress":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._cursor_section() == "in_progress"
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert (
        controller.in_progress_store.read_entries_sorted()[0].agent_model
        == "gpt-6-astra"
    )
    # Alt+K steps back to the cleared slot, proving both directions write.
    controller.handle(_event(ecodes.KEY_K), shift_down=set(), alt_down=True)
    assert controller.in_progress_store.read_entries_sorted()[0].agent_model is None




def test_alt_l_works_on_blocked_note(tmp_path):
    """Blocked notes respond to Alt+K/L just like todo notes."""
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller.blocked_store.read_entries_sorted()[0].agent_model == "gpt-6-astra"




def test_alt_l_cycle_is_cross_provider(tmp_path):
    """The cycle visits models from more than one launcher (ca and cca)."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    models: set[str] = set()
    for _ in range(40):
        controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
        model = store.read_entries_sorted()[0].agent_model
        if model is not None:
            models.add(model)
        if len(models) >= 2:
            # Confirm at least two distinct providers appear: a gpt-5.x id and
            # an opus/fable id.
            has_gpt = any(m.startswith("gpt-") for m in models)
            has_opus = any(m.startswith(("opus", "fable")) for m in models)
            if has_gpt and has_opus:
                break
    else:
        raise AssertionError("cycle did not cross providers in 40 steps")
    assert has_gpt and has_opus




def test_alt_l_updates_provider_and_snaps_effort_for_cross_provider_model(tmp_path):
    """A model from another launcher carries its provider and nearest effort."""
    controller, _, store = _controller(tmp_path, notes=["task"])
    store.update_text_and_metadata_at(
        0,
        "task",
        deadline=None,
        event_date=None,
        notify_before=None,
        notify=False,
        priority=None,
        project=None,
        daily=False,
        tags=[],
        agent_harness="ca",
        agent_model="gpt-5.3-codex-spark",
        agent_effort="ultra",
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    # Claude owns the destination provider and supports max as the closest
    # enabled rung below ultra.
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)

    entry = store.read_entries_sorted()[0]
    assert entry.agent_harness == "cca"
    assert entry.agent_model == "opus 1m"
    assert entry.agent_effort == "max"




def test_alt_l_shows_corner_toast(tmp_path):
    """Alt+L changes the model and surfaces a corner toast with the new value."""
    toast_overlay = WorkflowRecordingOverlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, overlay, store = _controller(
        tmp_path, notes=["task"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    updates = [call[1] for call in toast_overlay.calls if call[0] == "update"]
    color_calls = [call for call in toast_overlay.calls if call[0] == "set_color"]
    positions = [call[1] for call in toast_overlay.calls if call[0] == "set_position"]
    assert updates, "expected a corner toast after changing model"
    assert any("GPT-6-ASTRA" in text for text in updates)
    assert color_calls, "expected a high-contrast toast color to be applied"
    assert "top-center" in positions




def test_alt_l_keys_ignored_in_history_view(tmp_path):
    """Alt+K/L must not mutate a note while browsing the archive/history."""
    controller, _, _ = _controller(
        tmp_path, notes=["a"], history=["used one"], with_done_store=False
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME), shift_down=set())  # history view
    controller.handle(_event(ecodes.KEY_L), shift_down=set(), alt_down=True)
    assert controller.history_store.read_entries_sorted()[0].agent_model is None
    assert controller.list_kind == "history"
