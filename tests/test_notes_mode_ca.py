"""Tests for test_notes_mode: ca scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_ca_effort_menu_matches_per_model_reasoning_levels(tmp_path, tmp_path_factory):
    """Effort rows mirror each model's catalog, including Sol's max ceiling."""
    assert _ca_effort_labels(tmp_path_factory.mktemp("astra"), "-gpt-6-astra") == [
        "low", "medium", "high", "xhigh", "max", "ultra",
    ]
    assert _ca_effort_labels(tmp_path_factory.mktemp("sol"), "-gpt-6.1-sol") == [
        "low", "medium", "high", "xhigh", "max",
    ]
    # GPT-5.5/5.4/5.4-mini expose only the four shared levels.
    for model in ("-gpt-5.5", "-gpt-5.4", "-gpt-5.4-mini", "-gpt-5.3-codex-spark"):
        assert _ca_effort_labels(tmp_path_factory.mktemp(model), model) == [
            "low", "medium", "high", "xhigh",
        ], model




def test_ca_terra_effort_menu_launches_high_reasoning(tmp_path):
    """Select Terra and high effort in Notes and launch the exact Codex flags.

    Parameters: tmp_path - isolated Notes state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cli
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    model_flags = [flag for _label, flag in controller._agent_options()]
    terra_index = model_flags.index("-gpt-6.1-terra")
    for _ in range(terra_index):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # Terra → effort
    for _ in range(2):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # high → launch

    launcher.assert_called_once_with(
        ["ca", "-gpt-6.1-terra", "-h", "ship it" + STARTUP_SUFFIX],
        str(root / "web"),
        ANY,
    )
    print(None)




def test_ca_launch_without_note_override_drops_process_level_override(
    tmp_path, monkeypatch
):
    """An unconfigured note follows ACC's saved default, not app process env."""
    monkeypatch.setenv(ACC_CODEX_INSTANCE_ENV, "3")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    store.set_project_at(0, project.id)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert ACC_CODEX_INSTANCE_ENV not in launcher.call_args.args[2]
