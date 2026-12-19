"""Tests for test_notes_mode: u scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_u_opens_config_menu_for_selected_in_progress_note(tmp_path):
    """u on an in-progress note opens the agent selector in configure mode."""
    controller, overlay, store, _launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str((tmp_path / "projects_root" / "web")))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_config_store is not None
    text = overlay.last_update()
    assert "configure note" in text
    assert "configure note — pick CLI" in text




def test_u_config_menu_saves_harness_model_effort_to_note(tmp_path):
    """Picking ca + gpt-6-luna + medium writes that config onto the note."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    # CLI stage: top row is ca.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    # Model stage: gpt-6-astra, gpt-6.1-sol, gpt-6-luna … pick gpt-6-luna (third row).
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # gpt-6-luna → effort
    # Effort stage: low, medium … pick medium (second row).
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # medium → save
    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ca"
    assert entry.agent_model == "gpt-6-luna"
    assert entry.agent_effort == "medium"
    assert controller.mode == "view"




def test_u_config_menu_prefills_stored_harness_model_effort(tmp_path):
    """Opening the config editor on a configured note resumes its selections."""
    controller, overlay, store, _launcher, _root, _target = _configured_controller(
        tmp_path, harness="cca", model="fable", effort="max", in_progress=True
    )
    # Move cursor onto the in-progress note (it is the only entry).
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller.mode == "agent"
    # The stored harness is cca (second CLI row) and model/effort are prefilled.
    assert controller._agent_cli == "cca"
    assert controller._agent_model_flag == "-fable"
    assert controller._agent_effort_flag == "-max"




def test_u_config_menu_saves_oa_fixed_model_and_effort(tmp_path):
    """Picking OpenRouter stores its fixed model and high reasoning level."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller._agent_stage == "cli"
    controller.handle(_event(ecodes.KEY_5), shift_down=set())  # oa — OpenRouter
    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "oa"
    assert entry.agent_model == "stealth/ox-alpha"
    assert entry.agent_effort == "high"
    assert controller.mode == "view"




def test_u_config_menu_saves_ga_composer_model(tmp_path):
    """Picking Grok then Composer stores the exact model without an effort row."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # ga — Grok
    assert controller._agent_stage == "model"
    controller.handle(_event(ecodes.KEY_1), shift_down=set())  # Composer 2.5
    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-composer-2.5-fast"
    assert entry.agent_effort is None
    assert controller.mode == "view"




def test_u_config_menu_saves_ga_grok_4_7_model(tmp_path):
    """Picking Grok then Grok 4.7 stores the default xAI model."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # ga — Grok
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # Grok 4.7

    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-4.7"
    assert entry.agent_effort is None
    assert controller.mode == "view"




def test_u_config_menu_saves_ga_grok_4_6_model(tmp_path):
    """Picking Grok then Grok 4.6 keeps the previous xAI model selectable."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # ga — Grok
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # Grok 4.6

    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-4.6"
    assert entry.agent_effort is None
    assert controller.mode == "view"




def test_u_config_menu_saves_ga_grok_4_5_model(tmp_path):
    """Picking Grok then Grok 4.5 stores the older xAI model."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    controller.handle(_event(ecodes.KEY_3), shift_down=set())  # ga — Grok
    controller.handle(_event(ecodes.KEY_4), shift_down=set())  # Grok 4.5

    launcher.assert_not_called()
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert entry.agent_harness == "ga"
    assert entry.agent_model == "grok-4.5"
    assert entry.agent_effort is None
    assert controller.mode == "view"
