"""Tests for test_notes_mode: alt_enter scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_alt_enter_on_todo_sends_to_agent(tmp_path):
    """Alt+Enter sends a todo row through the plain-Enter agent flow."""
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )
    assert (forward, binding, flush) == (False, None, None)
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["ship it"]
    launcher.assert_not_called()




def test_alt_enter_on_blocked_sends_to_agent(tmp_path):
    """Alt+Enter sends a blocked row through the shared promotion path."""
    controller, _overlay, store = _controller(tmp_path, blocked=["blocked task"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path))
    controller.blocked_store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )

    assert decision == (False, None, None)
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert controller.blocked_store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["blocked task"]




def test_alt_enter_grok_prompts_for_composer_or_grok_models(tmp_path):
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
    # CLI stage → Grok (third row) opens Composer, Grok 4.7, 4.6, and 4.5.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._agent_stage == "model"
    assert [value for _label, value in controller._agent_options()] == [
        "-comp",
        "-grok",
        "-grok46",
        "-grok45",
    ]
    controller.handle(_event(ecodes.KEY_1), shift_down=set())
    launcher.assert_called_once_with(["ga", "-comp", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY)
    assert controller.mode == "view"
    print(None)




def test_alt_enter_ca_offers_max_and_ultra_effort(tmp_path, tmp_path_factory):
    """The ca effort stage exposes the GPT-6-astra max/ultra levels and launches them.

    Parameters: tmp_path - isolated notes directory; tmp_path_factory - test fixture or input.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} tmp_path_factory={tmp_path_factory}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    # Flow: open agent menu (cli) → pick ca (model) → pick gpt-6-astra (effort).
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cli
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # gpt-6-astra → effort
    # Effort rows: low, medium, high, xhigh, max, ultra. max is the 5th row
    # (4 downs from the top); ultra is the 6th row (5 downs).
    for _ in range(4):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # max → launch
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-max", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    launcher.reset_mock()
    # A fresh controller/note (separate scratch dir) exercises ultra: the note
    # from the first launch already moved into the in-progress store, which
    # opens a different flow. Effort rows: low, medium, high, xhigh, max, ultra
    # → 5 downs to reach ultra.
    controller2, _overlay2, store2, launcher2, root2 = _repo_controller(
        tmp_path_factory.mktemp("ultra"), notes=["ship it"]
    )
    project2 = store2.add_project("web", (10, 20, 30))
    store2.set_project_path(project2.id, str(root2 / "web"))
    store2.set_project_at(0, project2.id)
    controller2.open_for_trigger(ecodes.KEY_DOWN)
    controller2.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cli
    controller2.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ca → model
    controller2.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # gpt-6-astra → effort
    for _ in range(5):
        controller2.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller2.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # ultra → launch
    launcher2.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-ultra", "ship it" + STARTUP_SUFFIX], str(root2 / "web"), ANY
    )
    print(None)




def test_alt_enter_cca_offers_max_effort(tmp_path):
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
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cca
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # opus 1m
    # Effort stage now ends with max as the fifth row.
    for _ in range(4):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(
        ["cca", "-opus", "-max", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    print(None)




def test_alt_enter_untagged_note_picks_project_first(tmp_path):
    """A note without a project opens the project picker before the CLI menu.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    store.add_project("api", (1, 2, 3))
    web = store.add_project("web", (10, 20, 30))
    store.set_project_path(web.id, str(root / "web"))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    # Untagged note: confirm the uncategorized send first.
    assert controller._pending_agent_untagged is not None
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    controller.handle(_event(ecodes.KEY_2), shift_down=set())  # digit picks web
    assert controller._agent_stage == "cli"
    # Grok (third CLI row) then Grok 4.7 (second model) launches in the repo.
    controller.handle(_event(ecodes.KEY_3), shift_down=set())
    assert controller._agent_stage == "model"
    controller.handle(_event(ecodes.KEY_2), shift_down=set())
    launcher.assert_called_once_with(["ga", "-grok", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY)
    # Enter promotes the todo into in-progress; the project pick is saved.
    assert store.read_entries_sorted() == []
    assert controller.in_progress_store.read_entries_sorted()[0].project == web.id
    print(None)




def test_alt_enter_esc_from_cli_returns_to_project_picker(tmp_path):
    controller, _overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    web = store.add_project("web", (10, 20, 30))
    store.set_project_path(web.id, str(root / "web"))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # confirm uncategorized send
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # pick web → cli
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    launcher.assert_not_called()




def test_alt_enter_without_any_projects_warns(tmp_path):
    controller, overlay, _store, launcher, _root = _repo_controller(
        tmp_path, notes=["ship it"]
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    launcher.assert_not_called()
    assert any(
        call[0] == "show" and "No projects" in call[1] for call in overlay.calls
    )




def test_alt_enter_on_todo_moves_to_in_progress(tmp_path):
    controller, overlay, store, _launcher, root = _repo_controller(
        tmp_path, notes=["send me"]
    )
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_at(0, project.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["send me"]
    # Agent menu is open; the note is still listed under In Progress after promote.
    assert controller.mode == "agent"
    assert controller.in_progress_store.read_newest_first() == ["send me"]




def test_alt_enter_on_todo_shows_yellow_workflow_notification(tmp_path):
    """Enter-send on a repo-tagged todo promotes and fires the IP toast."""
    notifier = _workflow_notifier()
    controller, _overlay, store = _controller(
        tmp_path, notes=["send me"], workflow_notifier=notifier
    )
    project = store.add_project("web", (10, 20, 30))
    repo = tmp_path / "projects_root" / "web"
    (repo / ".git").mkdir(parents=True)
    store.set_project_path(project.id, str(repo))
    store.set_project_at(0, project.id)
    controller.projects_root = str(tmp_path / "projects_root")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    toast_overlay = notifier.overlay
    assert ("update", "send me") in toast_overlay.calls
    assert ("set_position", CORNER) in toast_overlay.calls
    assert store.read_newest_first() == []




def test_alt_enter_on_blocked_promotes_to_in_progress_then_agent(tmp_path):
    """Alt+Enter on the Blocked tab acts like the todo tab: promote then agent."""
    controller, overlay, store = _controller(tmp_path, blocked=["send me"])
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(tmp_path / "projects_root" / "web"))
    # Tag the blocked note with the repo project so the agent flow can open.
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # assign + return to list
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["send me"]
    assert controller.mode == "agent"




def test_alt_enter_on_todo_row_instasends_configured_agent(tmp_path):
    """Verify Notes launch behavior with explicit startup instructions.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, _store, launcher, root, _target = _configured_controller(
        tmp_path, in_progress=False
    )
    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True
    )
    assert decision == (False, None, None)
    launcher.assert_called_once_with(
        ["ca", "-gpt-6-astra", "-h", "ship it" + STARTUP_SUFFIX], str(root / "web"), ANY
    )
    assert controller.mode == "view"
    print(None)
