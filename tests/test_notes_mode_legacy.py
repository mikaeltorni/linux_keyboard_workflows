"""Tests for test_notes_mode: legacy scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_legacy_oa_preset_displays_and_applies_fixed_defaults(tmp_path):
    """Existing harness-only OpenRouter presets remain fully informative."""
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_agent_preset("oa", None, None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    assert "oa · stealth/ox-alpha · high" in overlay.last_update()

    controller.mode = "compose"
    controller._apply_compose_agent_preset(store.read_agent_presets()[0])
    assert (
        controller._compose_agent_harness,
        controller._compose_agent_model,
        controller._compose_agent_effort,
    ) == ("oa", "stealth/ox-alpha", "high")




@pytest.mark.parametrize("model", ["gpt-6-astra", "-gpt-6-astra", "gpt-6-astra"])
def test_legacy_nvidia_gpt_launch_uses_codex_without_editing_note(tmp_path, model):
    """Old catalog selections route to Codex with prompt and account intact.

    Parameters: tmp_path - isolated notes directory; model - selected model identifier.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} model={model}")
    controller, _overlay, store, launcher, root, target = _configured_controller(
        tmp_path, harness="na", model=model, effort="xhigh", in_progress=True
    )
    target.update_agent_codex_instance_by_id(target.read_entries_sorted()[0].id, 2)
    before = controller.in_progress_store.path.read_bytes()
    flag = controller._agent_model_flag_for("na", model)
    controller._launch_agent_now(
        "na", flag, "-xh", "Resolve skill agent conflicts with quoted 'words'",
        str(root / "web"), entry=target.read_entries_sorted()[0],
    )
    argv = launcher.call_args.args[0]
    assert argv == [
        "ca", "-" + model.lstrip("-"), "-xh",
        "Resolve skill agent conflicts with quoted 'words'" + STARTUP_SUFFIX,
    ]
    assert launcher.call_args.args[2]["ACC_CODEX_INSTANCE"] == "2"
    assert controller.in_progress_store.path.read_bytes() == before
    print(None)




@pytest.mark.parametrize("mode", ["event", "deadline", "notify_before", "schedule"])
@pytest.mark.parametrize("keycode", [ecodes.KEY_BACKSPACE, ecodes.KEY_KPENTER])
def test_legacy_time_editor_alternate_close_keys(tmp_path, mode, keycode):
    """Close each legacy time editor using either alternate close key.

    Parameters: tmp_path - isolated notes directory; mode - editor mode; keycode - key to press.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, mode={mode}, keycode={keycode}")
    controller, _, _ = _controller(tmp_path, notes=["isolated task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.mode = mode
    controller._date_editor_popup = None
    controller.handle(_event(keycode), shift_down=set())
    assert controller.mode == "view", (mode, keycode)
    print(None)
