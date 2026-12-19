"""Tests for test_notes_mode: enter scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_enter_send_keeps_cursor_row(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["todo1", "todo2"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    # Cursor on "todo2" (the top todo row after newest-first ordering).
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # "todo2" was promoted into in-progress and the agent flow opened, but the
    # cursor stays on the same list row it sat on before the promotion.
    assert controller.cursor == 0
    # The agent menu is pointed at the promoted note (by stable id), not the
    # row under the restored cursor.
    assert controller._agent_note_id is not None




# -- Selection (paste + delete / keep) --------------------------------------

def test_enter_opens_agent_not_paste_when_probe_blocks(tmp_path):
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=["a", "b"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    for index in range(2):
        store.set_project_at(index, project.id)
    probe = MagicMock()
    probe.editable_text_focused.return_value = False
    controller.focus_probe = probe
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set()
    )
    # Plain Enter sends to agent; never paste, forward, or beep.
    assert forward is False and binding is None and flush is None
    assert store.read_newest_first() == ["a"]
    assert controller.in_progress_store.read_newest_first() == ["b"]
    assert controller.active is True
    assert not any(
        "Can't paste" in call[1] for call in overlay.calls if call[0] == "show"
    )




def test_enter_opens_agent_menu_not_paste(tmp_path):
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=["a"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    probe = MagicMock()
    probe.editable_text_focused.return_value = None
    controller.focus_probe = probe
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, _ = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert forward is False and binding is None
    assert controller.in_progress_store.read_newest_first() == ["a"]




def test_enter_sends_all_selected_notes_to_agent(tmp_path):
    """Shift multi-select + Enter promotes every repo-ready note into IP."""
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=["a", "b", "c"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    for index in range(3):
        store.set_project_at(index, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down={ecodes.KEY_LEFTSHIFT})
    forward, binding, _ = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set()
    )
    assert forward is False and binding is None
    # Both selected notes promote to in progress; one selector run fans out.
    assert sorted(controller.in_progress_store.read_newest_first()) == ["b", "c"]
    assert store.read_newest_first() == ["a"]
    assert controller.mode == "agent"
    assert "2 selected notes" in overlay.last_update()




def test_enter_on_in_progress_attaches_live_acc_session(tmp_path, monkeypatch, session_placement):
    """Check session reopening through the Notes interface.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} session_placement={session_placement}')
    controller, _, store = _controller(
        tmp_path, notes=["a"], in_progress=["working"]
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(
        (argv, cwd, extra_env)
    )
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_session_provider(
        lambda note_id: "sess-42" if note_id == entry.id else None
    )
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert decision == (False, None, None)
    assert launched == [
        (
            ["agent-command-center", "sessions", "attach", "sess-42"],
            controller.projects_root,
            {"PHRASE_AUTOMATION_WORKSPACE": "6", "_NOTES_SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT": "1"},
        )
    ]
    # The note stays exactly where it was: attach never mutates the lists.
    assert controller.in_progress_store.read_newest_first() == ["working"]
    assert store.read_newest_first() == ["a"]
    assert session_placement, "session reopen must place the unassigned window"
    print(None)




def test_enter_on_open_in_progress_focuses_window_without_relaunch(tmp_path, monkeypatch, session_placement):
    """Check session reopening through the Notes interface.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} session_placement={session_placement}')
    controller, _, store = _controller(
        tmp_path, notes=["a"], in_progress=["working"]
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_session_provider(lambda note_id: "sess-42")
    controller.set_live_tmux_provider(lambda note_id: "acc-working")
    # The session already owns an on-screen Kitty window.
    monkeypatch.setattr(controller, "_resolve_session_window", lambda nid, tmux: 4242)
    activated = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: activated.append(window_id) or True,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert decision == (False, None, None)
    # No duplicate attach; the existing window is activated (switching to its
    # workspace when different) instead.
    assert launched == []
    assert activated == ["4242"]
    assert controller.in_progress_store.read_newest_first() == ["working"]
    assert session_placement, "session reopen must place the unassigned window"
    print(None)




def test_enter_on_closed_in_progress_launches_attach(tmp_path, monkeypatch, session_placement):
    """Check session reopening through the Notes interface.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} session_placement={session_placement}')
    controller, _, _ = _controller(tmp_path, in_progress=["working"])
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    controller.set_agent_session_provider(lambda note_id: "sess-42")
    controller.set_live_tmux_provider(lambda note_id: "acc-working")
    # No window resolves for the live session, so a fresh attach must launch.
    monkeypatch.setattr(controller, "_resolve_session_window", lambda nid, tmux: 0)
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    activated = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: activated.append(window_id) or True,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert launched == [["agent-command-center", "sessions", "attach", "sess-42"]]
    assert activated == []
    assert session_placement, "session reopen must place the unassigned window"
    print(None)




def test_enter_on_in_progress_without_live_session_is_a_noop(tmp_path):
    controller, _, store = _controller(
        tmp_path, notes=["a"], in_progress=["working"]
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    controller.set_agent_session_provider(lambda note_id: None)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Swallowed with no launch, no paste, and no forward to the OS.
    assert decision == (False, None, None)
    assert launched == []
    assert controller.in_progress_store.read_newest_first() == ["working"]
    assert store.read_newest_first() == ["a"]




def test_enter_on_in_progress_without_provider_is_a_noop(tmp_path):
    controller, _, _ = _controller(tmp_path, in_progress=["working"])
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert decision == (False, None, None)
    assert launched == []
    assert controller.in_progress_store.read_newest_first() == ["working"]




def test_enter_launches_cca_with_model_and_effort(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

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
    # CLI stage: cc, cca, gk, cla → pick cca.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Model stage: opus 1m, fable 1m → pick fable 1m.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Effort stage: low, medium, high, xhigh → pick medium.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(
        ["cca", "-fable", "-m", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.mode == "view"
    print(None)




def test_enter_with_pathless_project_opens_project_picker(tmp_path):
    controller, overlay, store, launcher, _root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))  # no repo path tagged
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    # Pathless send must not promote before a repo is tagged.
    assert store.read_newest_first() == ["ship it"]
    assert controller.in_progress_store.read_newest_first() == []
    launcher.assert_not_called()




def test_enter_on_configured_in_progress_without_session_is_a_noop(tmp_path):
    """Configured in-progress work does not relaunch without a session link."""
    controller, _overlay, store, launcher, root, _target = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=True
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_not_called()
    assert controller.mode == "view"




def test_enter_on_linked_agent_session_opens_its_console_instead_of_relaunching(tmp_path, monkeypatch, session_placement):
    """Enter asks ACC to attach or restore without sending a new prompt.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} session_placement={session_placement}')
    controller, _overlay, _store, launcher, root, _target = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=True
    )
    controller._session_open_thread_runner = lambda target: target()
    controller.set_agent_session_provider(lambda note_id: "session-42")
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    launcher.assert_called_once_with(
        ["agent-command-center", "sessions", "attach", "session-42"],
        str(root / "web"),
        {"PHRASE_AUTOMATION_WORKSPACE": "6", "_NOTES_SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT": "1"},
    )
    assert controller.mode == "view"
    assert session_placement, "session reopen must place the unassigned window"
    print(None)




def test_enter_on_in_progress_without_agent_session_link_is_a_noop(tmp_path):
    """An absent session link must not start another agent run."""
    controller, _overlay, _store, launcher, _root, _target = _configured_controller(
        tmp_path, harness="ca", model="gpt-6-astra", effort="high", in_progress=True
    )
    controller.set_agent_session_provider(lambda _note_id: None)

    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    launcher.assert_not_called()
    assert controller.mode == "view"




def test_enter_on_configured_todo_promotes_and_instasends(tmp_path):
    """Enter on a configured todo promotes to in progress and launches immediately.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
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
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.mode == "view"
    entry = controller.in_progress_store.read_entries_sorted()[0]
    extra_env = launcher.call_args.args[2]
    assert extra_env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    assert extra_env[PHRASE_AUTOMATION_NOTES_FILE_ENV] == str(
        controller.in_progress_store.path
    )
    print(None)




def test_enter_on_configured_blocked_promotes_and_instasends(tmp_path):
    """Enter on a configured blocked note promotes and launches without a menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    root = tmp_path / "projects_root"
    (root / "web" / ".git").mkdir(parents=True)
    controller, _overlay, store = _controller(tmp_path, blocked=["send me"])
    launcher = MagicMock()
    controller.agent_launcher = launcher
    controller.projects_root = str(root)
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    controller.blocked_store.update_text_and_metadata_at(
        0, "send me", deadline=None, notify=True, priority=None,
        agent_harness="ca", agent_model="gpt-6-astra", agent_effort="high",
    )
    controller.blocked_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["send me"]
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "send me" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.mode == "view"
    entry = controller.in_progress_store.read_entries_sorted()[0]
    extra_env = launcher.call_args.args[2]
    assert extra_env[PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV] == entry.id
    assert extra_env[PHRASE_AUTOMATION_NOTES_FILE_ENV] == str(
        controller.in_progress_store.path
    )
    print(None)




def test_enter_on_todo_without_full_config_opens_agent_menu_after_promotion(tmp_path):
    """Enter on an unconfigured todo still promotes then opens the agent selector."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, notes=["send me"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["send me"]
    assert controller.mode == "agent"
    launcher.assert_not_called()




def test_enter_on_in_progress_without_config_or_session_is_a_noop(tmp_path):
    """An in-progress task without a registry link must not open a new flow."""
    controller, _overlay, store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    launcher.assert_not_called()




def test_enter_on_oa_legacy_todo_promotes_and_uses_fixed_defaults(tmp_path):
    """A harness-only OpenRouter todo inherits hy3/high when it launches.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.update_text_and_metadata_at(
        0, "ship it", deadline=None, notify=True, priority=None,
        agent_harness="oa", agent_model=None, agent_effort=None,
    )
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    launcher.assert_called_once_with(["oa", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY)
    assert controller.mode == "view"
    print(None)




def test_enter_chains_picked_note_behind_highlighted_parent(tmp_path):
    controller, overlay, store = _controller(
        tmp_path, notes=["child task", "parent task"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "child task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    _select_note(controller, "parent task")
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    blocked = controller.blocked_store.read_entries_sorted()
    assert [entry.text for entry in blocked] == ["child task"]
    parent = next(
        entry for entry in store.read_entries_sorted() if entry.text == "parent task"
    )
    assert blocked[0].blocked_on == parent.id
    assert controller._chain_pick is None
    # The browse list stays open with the parent still selected.
    assert controller.active is True
    selected = controller._entry_at_unified_index(controller.cursor)
    assert selected is not None and selected.id == parent.id




def test_enter_on_picked_note_itself_keeps_hovering(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["only task", "other"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _select_note(controller, "only task")
    controller.handle(_event(ecodes.KEY_A), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._chain_pick is not None
    assert controller.blocked_store.read_newest_first() == []




def test_enter_confirms_paste_and_adds_note(tmp_path):
    clipboard = _PasteClipboardSpy("pasted note")
    controller, overlay, store = _controller(
        tmp_path, notes=["existing"], clipboard_manager=clipboard
    )
    assert _arm_paste(controller, clipboard) is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_paste is None
    assert "pasted note" in [e.text for e in store.read_entries_sorted()]
    assert "paste text from clipboard" not in overlay.last_update()




@pytest.mark.parametrize("live", [True, False])
def test_enter_on_recovered_duplicate_link_queues_attach_without_editing_notes(tmp_path, monkeypatch, live, session_placement):
    """The real Notes Enter path consumes recovered identities off-thread.

    Parameters: tmp_path - temporary notes directory; monkeypatch - dependency fixture; live - test fixture or case parameter; session_placement - captured workspace switch and move calls.
    Returns: None.
    """
    print(f'tmp_path={tmp_path} monkeypatch={monkeypatch} live={live} session_placement={session_placement}')
    from src.agent_monitor.handoff_notes import HandoffNote
    from src.agent_monitor.runner import AgentMonitorRunner

    prompt = "Remove the UM tags"
    title = "Remove UM tags - project_fix-remove-um-tags"
    controller, _overlay, store = _controller(tmp_path, in_progress=[prompt])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    registry = [{
        "id": "saved-session", "tmux_name": "acc-codex-saved",
        "project_path": "/project", "summary": "Remove UM tags",
        "launch_command": ["codex", "/goal " + prompt],
        "launch_env": {
            "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "duplicate",
            "PHRASE_AUTOMATION_NOTES_FILE": str(store.path),
        },
    }]
    monitor = AgentMonitorRunner(logger=MagicMock())
    monitor._update_attachable_session_ids(
        [], registry, registry, {"acc-codex-saved"} if live else set(),
        handoff_notes=[HandoffNote(entry.id, str(store.path), "/project", prompt, title)],
    )
    controller.set_agent_session_provider(monitor.get_attachable_session_id)
    controller.set_live_tmux_provider(monitor.get_live_tmux_session)
    workers = []
    launched = []
    controller._session_open_thread_runner = workers.append
    controller.agent_launcher = lambda argv, *_args: launched.append(argv)
    monkeypatch.setattr(controller, "_resolve_session_window", lambda *_args: 0)
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = store.path.read_bytes()

    assert controller.handle(_event(ecodes.KEY_ENTER), shift_down=set()) == (False, None, None)
    assert launched == []
    assert len(workers) == 1
    workers[0]()
    assert launched == [["agent-command-center", "sessions", "attach", "saved-session"]]
    assert store.path.read_bytes() == before
    assert session_placement, "session reopen must place the unassigned window"
    print(None)
