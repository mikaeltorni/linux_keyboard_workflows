"""Tests for test_notes_mode: default scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_default_agent_launcher_spawns_single_terminal_without_tmux_inheritance(
    monkeypatch, tmp_path,
):
    """Spawn one isolated Kitty terminal with the note link and no inherited identity.

    Parameters: monkeypatch - child environment fixture; tmp_path - temporary launch directory.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    monkeypatch.setenv("TMUX", "/tmp/tmux-0/phrase_automation,1,0")
    monkeypatch.setenv("TMUX_PANE", "%1")
    monkeypatch.setenv("CODEX_AGENT_LABEL", "Stale parent agent")
    monkeypatch.setenv("CODEX_AGENT_FEATURE_KEY", "stale-parent-feature")
    monkeypatch.setenv("CODEX_AGENT_RUN_ID", "stale-parent-run")
    monkeypatch.setenv("AGENT_COMMAND_CENTER_SESSION_RUN", "1")
    monkeypatch.setenv("AGENT_COMMAND_CENTER_RAW_LAUNCH", "1")
    monkeypatch.setenv("ACC_WORKFLOW_FILE", str(tmp_path / "parent.md"))
    cwd = str(tmp_path)
    argv = ["ga", "ship it"]
    extra = {PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV: "note-99"}

    def fake_which(name):
        """Choose the deterministic terminal executable for this launch.

        Parameters: name - requested executable name.
        Returns: the fixture Kitty path or None for other tools.
        """
        print(f"name={name}")
        result = "/usr/bin/kitty" if name == "kitty" else None
        print(result)
        return result

    from src.notes.workspace_runtime import launch_terminal_window as real_launch
    monkeypatch.setattr("src.hotkey.notes_agent_launch.launch_terminal_window",
        lambda *args, **kwargs: real_launch(*args, which=fake_which, **kwargs))
    launch_logger = MagicMock()
    with (
        patch("shutil.which", side_effect=fake_which),
        # Kitty only gets ``--class`` when a per-agent icon exists in the real
        # user HOME; pin it off so the assertion does not depend on desktop state.
        patch(
            "src.notes.workspace_runtime.ensure_agent_window_icon",
            return_value=None,
        ),
        # _default_agent_launcher passes popen=subprocess.Popen from its own
        # module (notes_agent_launch), not the notes_mode re-export. Patch the
        # defining module so spawn stays fully stubbed and no real kitty window
        # opens on the desktop.
        patch("src.hotkey.notes_agent_launch.subprocess.Popen") as popen,
    ):
        _default_agent_launcher(argv, cwd, logger=launch_logger, extra_env=extra)

    popen.assert_called_once()
    command, kwargs = popen.call_args.args[0], popen.call_args.kwargs
    assert command == [
        "/usr/bin/kitty",
        "--hold",
        "--directory",
        cwd,
        "ga",
        "ship it",
    ]
    assert kwargs["cwd"] == cwd
    assert kwargs["start_new_session"] is True
    child_env = kwargs["env"]
    assert "TMUX" not in child_env
    assert "TMUX_PANE" not in child_env
    assert "CODEX_AGENT_LABEL" not in child_env
    assert "CODEX_AGENT_FEATURE_KEY" not in child_env
    assert child_env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == "note-99"
    launch_logger.info.assert_any_call(
        "workspace_runtime.py:agent_ownership_scrubbed",
        keys=["CODEX_AGENT_FEATURE_KEY", "CODEX_AGENT_LABEL", "CODEX_AGENT_RUN_ID",
              "AGENT_COMMAND_CENTER_SESSION_RUN", "AGENT_COMMAND_CENTER_RAW_LAUNCH", "ACC_WORKFLOW_FILE"],
    )

    print(None)
