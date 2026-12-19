"""Tests for test_notes_mode: oa scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_oa_schedule_uses_fixed_model_without_a_warning(tmp_path):
    """Verify launch operands and startup instructions remain intact.

    Parameters: tmp_path - isolated test fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path)
    store.add("run through oa", schedule_duration="00:00:01", agent_harness="oa")
    entry = store.read_entries_sorted()[0]
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)

    controller.enter_view(from_top=True, paginated=False)
    assert "⚠ model" not in overlay.last_update()
    assert controller.run_due_schedules(entry.schedule_due_at()) == 1
    assert launched[0][0] == "oa"
    assert launched[0][-1] == "run through oa" + STARTUP_SUFFIX
    print(None)




def test_oa_and_na_appear_in_agent_cli_menu(tmp_path):
    """The agent CLI menu lists OpenRouter and NVIDIA alongside ca/cca/ga/cla."""
    controller, overlay, store, launcher, _root = _repo_controller(tmp_path, in_progress=["ship it"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # The config editor reaches the CLI list directly without a project prompt.
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    text = overlay.last_update()
    for label in ("ca — Codex", "cca — Claude Code", "ga — Grok", "cla — Cline",
                  "oa — OpenRouter", "na — NVIDIA", "qa — Local/Qwen",
                  "oca — OpenCode"):
        assert label in text




def test_oa_send_flow_resolves_fixed_model_and_effort_instantly(tmp_path):
    """Picking OpenRouter auto-selects its only model and effort level.

    Parameters: tmp_path - isolated notes directory.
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
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    controller.handle(_event(ecodes.KEY_5), shift_down=set())  # oa — OpenRouter
    launcher.assert_called_once_with(["oa", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY)
    assert controller.mode == "view"
    print(None)




def test_oa_legacy_in_progress_without_session_is_a_noop(tmp_path):
    """Older harness-only OpenRouter tasks also require a linked ACC session."""
    controller, _overlay, store, launcher, root, _target = _configured_controller(
        tmp_path, harness="oa", model=None, effort=None, in_progress=True
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_not_called()
    assert controller.mode == "view"




def test_oa_note_row_shows_fixed_model_and_effort(tmp_path):
    """A configured OpenRouter note displays the fixed model and effort."""
    controller, overlay, _store, _launcher, _root, _target = _configured_controller(
        tmp_path, harness="oa", model="stealth/ox-alpha", effort="high", in_progress=True
    )
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert build_agent_config_badge("oa", "stealth/ox-alpha", "high") in overlay.last_update()




def test_oa_legacy_note_row_shows_implicit_model_and_effort(tmp_path):
    """Existing harness-only OpenRouter notes display their fixed defaults."""
    controller, overlay, _store, _launcher, _root, _target = _configured_controller(
        tmp_path, harness="oa", model=None, effort=None, in_progress=True
    )
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert build_agent_config_badge("oa", "stealth/ox-alpha", "high") in overlay.last_update()




def test_oa_fixed_values_are_available_to_agent_filters(tmp_path):
    """The unified browse filters include OpenRouter's fixed metadata."""
    from src.hotkey.notes_mode import NotesModeController

    assert ("Ox Alpha", "stealth/ox-alpha") in NotesModeController._filter_model_choices()
    assert ("high", "high") in NotesModeController._filter_effort_choices()
