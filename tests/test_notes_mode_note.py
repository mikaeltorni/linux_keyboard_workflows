"""Tests for test_notes_mode: note scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_note_with_a_visible_notification_gets_the_dark_blue_wash(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["alerting", "quiet"])
    # Overdue + bell on + never acknowledged: the notifier is showing this one.
    store.update_text_and_metadata_at(
        _index_of(store, "alerting"),
        "alerting",
        deadline="2000-01-02T03:04:00+00:00",
        notify=True,
        priority=None,
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)

    rows = overlay.last_update().splitlines()
    alert_row = next(
        row
        for row in rows
        if "alerting" in row and row.startswith(DEADLINE_BG_ROW_MARKER)
    )
    quiet_row = next(row for row in rows if "quiet" in row)
    # The dark blue outranks the overdue red that would otherwise wash the row,
    # and the note with no alert on screen keeps no wash at all.
    assert alert_row.startswith(DEADLINE_BG_ROW_MARKER + NOTIFYING_BACKGROUND_HEX)
    assert not quiet_row.startswith(DEADLINE_BG_ROW_MARKER)




def test_note_codex_instance_override_is_forwarded_for_ca_launch(tmp_path):
    """A selected CX account is a one-launch env override for the note."""
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    entry = store.read_entries_sorted()[0]
    store.update_agent_codex_instance_by_id(entry.id, 2)
    store.set_project_at(0, project.id)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    launch_env = launcher.call_args.args[2]
    assert launch_env[ACC_CODEX_INSTANCE_ENV] == "2"




def test_note_row_shows_agent_config_badge(tmp_path):
    """A note with a stored config renders a 🤖 harness/model/effort badge."""
    controller, overlay, store, _launcher, _root, target_store = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="xhigh", in_progress=True
    )
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    text = overlay.last_update()
    assert build_agent_config_badge("ca", "gpt-6-astra", "xhigh") in text




def test_note_row_shows_codex_instance_left_of_model(tmp_path):
    """A note override renders CXn MODEL EFFORT in the browse row."""
    controller, overlay, _store, _launcher, _root, target_store = (
        _configured_controller(
            tmp_path,
            harness="ca",
            model="gpt-6-astra",
            effort="xhigh",
            in_progress=True,
        )
    )
    entry = target_store.read_entries_sorted()[0]
    target_store.update_agent_codex_instance_by_id(entry.id, 2)
    controller._reload_active_lists()
    controller.overlay.update(controller._render_view())

    plain, _markup = notes_overlay_markup(overlay.last_update())
    row = next(line for line in plain.splitlines() if "ship it" in line)
    assert row.index("CX2") < row.index("GPT-6-ASTRA") < row.index("XHIGH")




def test_note_images_are_forwarded_to_every_agent_harness(tmp_path):
    """Every notes-menu harness receives each cached image before the prompt.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["inspect both images"])
    launcher = MagicMock()
    controller.agent_launcher = launcher
    entry = store.read_entries_sorted()[0]
    image_names = ["a" * 32 + ".png", "b" * 32 + ".jpg"]
    for image_name in image_names:
        assert store.add_image_by_id(entry.id, image_name)
    entry = store.read_entries_sorted()[0]
    expected_paths = [
        str(controller.image_manager.path_for(image_name))
        for image_name in image_names
    ]

    for cli in ("ca", "cca", "ga", "cla", "oa", "na", "qa", "oca"):
        launcher.reset_mock()
        controller._launch_agent_now(
            cli,
            None,
            None,
            "inspect both images carefully",
            str(tmp_path),
            entry=entry,
        )

        argv, _cwd, _env = launcher.call_args.args
        assert argv[0] == cli
        assert argv[-1] == "inspect both images carefully" + STARTUP_SUFFIX
        assert argv[1:-1] == [
            "--image",
            expected_paths[0],
            "--image",
            expected_paths[1],
        ]
    print(None)




def test_note_row_shows_the_recurrence_window(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["standup"])
    store.update_event_date_at(0, "2030-05-06T09:00:00+00:00")
    store.update_recurrence_at(0, "weekly:MO")
    store.update_recurrence_window_at(0, None, "2030-06-24")
    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert "until 24.06.2030" in overlay.last_update()




@pytest.mark.parametrize("registered", [True, False])
def test_note_send_ignores_removed_project_codex_account(tmp_path, monkeypatch, registered):
    """Launch an AFK task with an existing account, preserving its saved project.

    Parameters: tmp_path - isolated notes root; monkeypatch - environment overrides; registered - whether the saved login still exists.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, registered={registered}")
    state = tmp_path / "acc-state"
    state.mkdir()
    (state / "codex-instances.json").write_text(json.dumps({
        "selected": 1,
        "instances": [{"id": 1}, *([{"id": 3}] if registered else [])],
    }))
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(state))
    controller, _overlay, store, launcher, root = _repo_controller(tmp_path, notes=["Create an afk indicator"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_codex_instance(project.id, 3)
    store.update_text_and_metadata_at(
        0, "Create an afk indicator", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6.1-terra", agent_effort="high",
    )
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once()
    argv, cwd, launch_env = launcher.call_args.args
    assert argv[:3] == ["ca", "-gpt-6.1-terra", "-h"]
    assert argv[-1].startswith("Create an afk indicator\n\nSession startup:")
    assert cwd == str(root / "web")
    assert launch_env.get(ACC_CODEX_INSTANCE_ENV) == ("3" if registered else None)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    assert launch_env["PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"] == entry.id
    assert store.read_projects()[0].agent_codex_instance == 3
    print(None)
