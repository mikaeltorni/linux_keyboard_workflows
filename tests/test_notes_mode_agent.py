"""Tests for test_notes_mode: agent scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_agent_preset_menu_adds_a_model_and_reasoning_effort(tmp_path):
    """Preset creation reuses the agent selector instead of duplicating its catalog."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # first ca model
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # high

    preset = store.read_agent_presets()[0]
    assert preset.harness == "ca"
    assert preset.model is not None
    assert preset.effort == "high"




def test_agent_preset_menu_keeps_single_option_values(tmp_path):
    """Adding an OpenRouter preset records its fixed model and effort instantly."""
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_5), shift_down=set())  # oa

    preset = store.read_agent_presets()[0]
    assert (preset.harness, preset.model, preset.effort) == ("oa", "stealth/ox-alpha", "high")




# -- Repo tagging & Enter send-to-agent flow ---------------------------------


def test_agent_launch_env_strips_tmux_markers_for_outer_terminal(monkeypatch):
    """Outer kitty launches must not inherit nested-tmux markers from phrase_automation."""
    monkeypatch.setenv("TMUX", "/tmp/tmux-0/phrase_automation,1,0")
    monkeypatch.setenv("TMUX_PANE", "%1")
    monkeypatch.setenv("CODEX_AGENT_FEATURE_KEY", "stale-parent-feature")
    monkeypatch.setenv("CODEX_AGENT_LABEL", "Stale parent agent")
    monkeypatch.setenv(ACC_CODEX_INSTANCE_ENV, "3")
    monkeypatch.setenv("HOME", "/home/tester")
    extra = {
        PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: "note-42",
        PHRASE_AUTOMATION_NOTES_FILE_ENV: "/tmp/notes.json",
    }
    env = _agent_launch_env(extra)
    assert "TMUX" not in env
    assert "TMUX_PANE" not in env
    assert "CODEX_AGENT_FEATURE_KEY" not in env
    assert "CODEX_AGENT_LABEL" not in env
    assert ACC_CODEX_INSTANCE_ENV not in env
    assert env["HOME"] == "/home/tester"
    assert env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == "note-42"
    assert env[PHRASE_AUTOMATION_NOTES_FILE_ENV] == "/tmp/notes.json"




def test_agent_menu_enter_never_forwards(tmp_path):
    """Enter inside the agent menu is swallowed even when paste would be blocked."""
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    probe = MagicMock()
    probe.editable_text_focused.return_value = False
    controller.focus_probe = probe
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set()
    )
    assert (forward, binding, flush) == (False, None, None)
    assert controller.mode == "agent"
    assert controller._agent_stage == "model"
    launcher.assert_not_called()




def test_agent_menu_esc_steps_back_through_stages(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cca → model
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # back to cli
    assert controller.mode == "agent"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())  # leave flow
    assert controller.mode == "view"
    launcher.assert_not_called()




def test_agent_project_picker_opens_repo_picker_for_pathless_project(tmp_path):
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    api = store.add_project("api", (1, 2, 3))  # no repo tagged
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Untagged note: a Shift+Del-style confirmation stands before the picker.
    assert controller._pending_agent_untagged is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # confirm uncategorized send
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # pick api → repo picker
    assert controller.mode == "project_repo"
    assert "repo for api" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # tag api/svc
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert store.read_projects()[0].path == str(root / "api" / "svc")
    assert controller.in_progress_store.read_entries_sorted()[0].project == api.id
    launcher.assert_not_called()




def test_agent_project_stage_r_opens_repo_picker(tmp_path):
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    store.add_project("api", (1, 2, 3))  # no repo tagged
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # confirm uncategorized send
    controller.handle(_event(ecodes.KEY_R), shift_down=set())
    assert controller.mode == "project_repo"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    launcher.assert_not_called()




def test_agent_config_esc_clears_config_state(tmp_path):
    """Backing out of the config editor drops the per-note edit context."""
    controller, _overlay, store, _launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set())
    assert controller._agent_config_store is not None
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert controller._agent_config_store is None




def test_agent_title_falls_back_to_persisted_task_after_reboot(tmp_path):
    """With no live tmux title, the row shows the stored agent_task summary."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id, "🪟Align task · phrase_automation · feature/align-task"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    controller._reload_active_lists()
    stored = controller.in_progress_entries[0]

    assert controller._agent_title_for_entry(stored) == "Align task"




def test_agent_title_survives_moving_task_to_done(tmp_path):
    """A task marked done keeps rendering its persisted AI summary.

    Regression: the row renderer only showed the AI title for in-progress rows
    in the active list, so the summary vanished the moment the task moved to
    ``done_notes`` even though ``agent_task`` was persisted on the note.
    """
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id, "🪟Align task · phrase_automation · feature/align-task"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    moved = controller.in_progress_store.move_at_to(0, "done_notes")
    assert moved is not None and moved.agent_task is not None

    controller.enter_done_view()

    assert controller.list_kind == "done"
    assert "Align task" in overlay.last_update()




def test_agent_title_survives_deleting_task_into_history(tmp_path):
    """A task deleted into the used-notes history keeps its AI summary row."""
    controller, overlay, _ = _controller(
        tmp_path, in_progress=["linked task"], with_done_store=False
    )
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id, "🪟Align task · phrase_automation · feature/align-task"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    moved = controller.in_progress_store.move_at_to(
        0, "used_notes", target_cap=controller.history_store.max_entries
    )
    assert moved is not None and moved.agent_task is not None

    controller.enter_history_view()

    assert controller.list_kind == "history"
    assert "Align task" in overlay.last_update()




def test_agent_title_survives_demotion_back_to_todo(tmp_path):
    """A note demoted from in-progress back to todo keeps its AI summary."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id, "🪟Align task · phrase_automation · feature/align-task"
    )
    controller.set_agent_title_provider(lambda note_id: None)
    assert controller.in_progress_store.move_at_to(0, "current_notes") is not None

    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert "Align task" in overlay.last_update()




def test_agent_title_keeps_worktree_but_drops_project(tmp_path):
    """``ai - project - worktree`` titles render as ``ai - worktree``."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(
        lambda note_id: (
            "Align task - phrase_automation - phrase_automation-wt-align"
            if note_id == entry.id
            else None
        )
    )

    assert (
        controller._agent_title_for_entry(entry)
        == "Align task - phrase_automation-wt-align"
    )




def test_agent_title_main_checkout_drops_duplicate_project_label(tmp_path):
    """When worktree == project (main checkout) only the AI summary shows."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(
        lambda note_id: (
            "Align task - phrase_automation - phrase_automation"
            if note_id == entry.id
            else None
        )
    )

    assert controller._agent_title_for_entry(entry) == "Align task"




def test_agent_title_hyphenated_prose_left_untouched(tmp_path):
    """`` - `` inside plain prose (segments with spaces) is not stripped."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(
        lambda note_id: (
            "Fix a bug - then run tests - and report back"
            if note_id == entry.id
            else None
        )
    )

    assert (
        controller._agent_title_for_entry(entry)
        == "Fix a bug - then run tests - and report back"
    )




def test_agent_title_for_entry_uses_no_worktree_placeholder_path(tmp_path):
    """``_agent_title_for_entry`` routes ACC main-checkout titles through the
    pure sanitizer so in-progress rows never show `` - project - no worktree``.
    """
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_title_provider(
        lambda note_id: (
            "Fix workspace display for all harnesses - phrase_automation - no worktree"
            if note_id == entry.id
            else None
        )
    )

    assert (
        controller._agent_title_for_entry(entry)
        == "Fix workspace display for all harnesses"
    )




def test_agent_title_for_entry_persisted_no_worktree_agent_task(tmp_path):
    """Persisted agent_task with ACC main-checkout shape also sanitizes."""
    controller, overlay, _ = _controller(tmp_path, in_progress=["linked task"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.update_agent_task_by_id(
        entry.id,
        "Daily 24hr timeline - phrase_automation - no worktree",
    )
    controller.set_agent_title_provider(lambda note_id: None)
    controller._reload_active_lists()
    stored = controller.in_progress_entries[0]

    assert controller._agent_title_for_entry(stored) == "Daily 24hr timeline"




def test_agent_preset_add_inserts_after_selected_slot(tmp_path):
    """Insert a new preset after the selected preset through the menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_agent_preset("ca", "gpt-6-astra", "high")
    last = store.add_agent_preset("ga", "grok-4.5", None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_5), shift_down=set())
    presets = store.read_agent_presets()
    assert [item.id for item in presets][::2] == [first.id, last.id]
    assert presets[1].harness == "oa"
    print(None)




def test_agent_preset_menu_displays_provider_branding(tmp_path):
    """Display the existing provider glyphs and colors in both preset menus.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    store.add_agent_preset("ca", "gpt-6-astra", "high")
    store.add_agent_preset("cca", "fable", "low")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
    for picking in (False, True):
        if picking:
            controller.enter_compose()
            controller.handle(_event(ecodes.KEY_U), shift_down=set(), ctrl_down=True)
        text = overlay.last_update()
        assert "\ue00910a37f✾" in text
        assert "\ue009d97757✳" in text
        assert "\ue00910a37f1 ca · gpt-6-astra · high" in text
        assert "\ue009d977572 cca · fable · low" in text
    print(None)
