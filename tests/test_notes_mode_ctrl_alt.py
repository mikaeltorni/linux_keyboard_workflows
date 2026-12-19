"""Tests for test_notes_mode: ctrl_alt scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_ctrl_alt_digit_tags_compose_draft_in_memory(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT, ctrl_down=True)
    _add_tag(controller, "a")
    _add_tag(controller, "b")
    controller.handle(_event(ecodes.KEY_LEFT), shift_down=set())
    controller.handle(
        _event(ecodes.KEY_2), shift_down=set(), alt_down=True, ctrl_down=True
    )
    # In-memory compose tag: shows in the draft but not yet persisted.
    assert TAG_ROW_MARKER in overlay.last_update()
    assert store.read_entries_sorted() == []  # nothing saved yet
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "hi"
    assert saved.tags == [store.read_tags()[1].id]




def test_ctrl_alt_c_copies_and_marks_todo_note_cannot_one_agent(tmp_path):
    clipboard = _ClipboardManagerSpy()
    confirm = RecordingOverlay()
    controller, overlay, store = _controller(
        tmp_path,
        notes=["paste me into cursor"],
        clipboard_manager=clipboard,
        confirm_overlay=confirm,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True, alt_down=True
    )

    assert _wait_for_copy(clipboard) == "paste me into cursor"
    entries = store.read_entries_sorted()
    # The note stays a single todo entry -- nothing is duplicated.
    assert [entry.text for entry in entries] == ["paste me into cursor"]
    assert entries[0].cannot_one_agent is True
    body = confirm.last_update()
    assert "copied" in body and "todo" in body
    assert "\U0001F916\U0001F6D1" in body  # robot + stop mark




def test_ctrl_alt_c_moves_in_progress_note_back_into_todo_queue(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path,
        in_progress=["hand this to cursor"],
        clipboard_manager=clipboard,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True, alt_down=True
    )

    assert _wait_for_copy(clipboard) == "hand this to cursor"
    assert controller.in_progress_store.read_newest_first() == []
    todo = store.read_entries_sorted()
    assert [entry.text for entry in todo] == ["hand this to cursor"]
    assert todo[0].cannot_one_agent is True




def test_ctrl_alt_c_queues_a_copy_from_the_done_view(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, done=["already finished"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())  # done view

    controller.handle(
        _event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True, alt_down=True
    )

    assert _wait_for_copy(clipboard) == "already finished"
    todo = store.read_entries_sorted()
    assert [entry.text for entry in todo] == ["already finished"]
    assert todo[0].cannot_one_agent is True
    # The archived note is untouched -- history is never consumed by a copy.
    assert controller.done_store.read_newest_first() == ["already finished"]




def test_ctrl_alt_c_leaves_plain_ctrl_c_copy_untouched(tmp_path):
    clipboard = _ClipboardManagerSpy()
    controller, overlay, store = _controller(
        tmp_path, notes=["plain copy"], clipboard_manager=clipboard
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_C, 1), shift_down=set(), ctrl_down=True)

    assert _wait_for_copy(clipboard) == "plain copy"
    assert store.read_entries_sorted()[0].cannot_one_agent is False




def test_ctrl_alt_enter_opens_picker_then_hands_chat_to_selected_model(tmp_path):
    controller, launcher, root = _handoff_controller(tmp_path)
    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    assert decision == (False, None, None)
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    assert "handoff chat" in controller._render_agent_menu()
    launcher.assert_not_called()

    # Pick Claude Code, its second model, and medium effort to prove the
    # receiving model is chosen at handoff time instead of copied from the note.
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # cca → model
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # fable → effort
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())  # medium → launch

    (argv, cwd, extra_env), _ = launcher.call_args
    repo_path = root / "web"
    assert cwd == f"{repo_path}/.claude/worktrees/agent-handoff-x"
    assert argv[:3] == ["cca", "-fable", "-m"]
    assert "-ng" not in argv
    prompt = argv[-1]
    matching = list(Path(cwd, "tmp").glob("handoff-transcript-*.md"))
    assert len(matching) == 1
    assert "chat of sess-42" in matching[0].read_text(encoding="utf-8")
    assert str(matching[0].resolve()) in prompt
    assert GOAL_READ_INSTRUCTION in prompt
    assert "--- BEGIN CHAT TRANSCRIPT ---" not in prompt
    assert "ship it" in prompt
    assert extra_env["ACC_TRANSFER_SOURCE_TMUX"] == "sess-42"
    assert not prompt.lstrip().startswith("/goal")
    transferred = controller.in_progress_store.read_entries_sorted()[0]
    assert transferred.agent_transferred is True
    assert transferred.system_tags == [TRANSFER_NOTE_SYSTEM_TAG]
    assert controller.mode == "view"




def test_ctrl_alt_enter_falls_back_to_repo_when_worktree_fails(tmp_path):
    controller, launcher, root = _handoff_controller(tmp_path)
    controller._handoff_worktree_factory = lambda repo: None
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    _complete_default_handoff(controller)
    (argv, cwd, _extra_env), _ = launcher.call_args
    assert cwd == str(root / "web")
    assert argv[:2] == ["ca", "-gpt-6-astra"]
    assert "-ng" not in argv
    matching = list(Path(cwd, "tmp").glob("handoff-transcript-*.md"))
    assert len(matching) == 1




def test_ctrl_alt_enter_without_live_session_is_a_noop(tmp_path):
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller.set_agent_session_provider(lambda note_id: None)
    decision = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    assert decision == (False, None, None)
    launcher.assert_not_called()




def test_ctrl_alt_enter_abandons_handoff_when_transcript_is_empty(tmp_path):
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller._chat_capturer = lambda session_id: None
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    _complete_default_handoff(controller)
    launcher.assert_not_called()
    assert controller.mode == "view"




def test_ctrl_alt_enter_abandons_handoff_when_transcript_write_fails(tmp_path):
    controller, launcher, _root = _handoff_controller(tmp_path)
    controller._handoff_transcript_writer = lambda cwd, transcript: None
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    _complete_default_handoff(controller)
    launcher.assert_not_called()
    assert controller.mode == "view"




def test_ctrl_alt_enter_without_stored_agent_config_opens_receiver_picker(tmp_path):
    controller, _overlay, _store, launcher, _root = _repo_controller(
        tmp_path, in_progress=["ship it"]
    )
    controller.set_agent_session_provider(lambda note_id: "sess-42")
    controller._handoff_thread_runner = lambda target: target()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"
    launcher.assert_not_called()




def test_ctrl_alt_enter_handoff_appends_night_mode_suffix_when_flagged(tmp_path):
    """A night-mode in-progress note hands off with the autonomous night suffix.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, launcher, root = _handoff_controller(tmp_path)
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.in_progress_store.toggle_night_mode_at(
        controller.in_progress_store.read_entries_sorted().index(entry)
    )
    # The handoff reads the flag from the controller's cached entries, so
    # reload the active lists as the live UI would after a toggle.
    controller._reload_active_lists()
    controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=True, alt_down=True
    )
    _complete_default_handoff(controller)
    (argv, cwd, _extra_env), _ = launcher.call_args
    prompt = argv[-1]
    assert NIGHT_MODE_PROMPT_SUFFIX in prompt
    # The overnight no-questions instruction lands once at the very end.
    assert prompt.endswith(STARTUP_SUFFIX + NIGHT_MODE_PROMPT_SUFFIX)
    assert prompt.count(NIGHT_MODE_PROMPT_SUFFIX) == 1
    matching = list(Path(cwd, "tmp").glob("handoff-transcript-*.md"))
    assert len(matching) == 1
    assert "chat of sess-42" in matching[0].read_text(encoding="utf-8")
    assert str(matching[0].resolve()) in prompt
    assert GOAL_READ_INSTRUCTION in prompt
    assert "ship it" in prompt
    print(None)




def test_ctrl_alt_arrow_cycle_is_scoped_to_workspace_projects(tmp_path):
    # Two projects on workspace 2 and one elsewhere: with Ctrl+W on, the cycle
    # must visit only the workspace pair and never the outside project.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    on_a = store.add_project("aa", (10, 20, 30))
    on_b = store.add_project("bb", (40, 50, 60))
    off = store.add_project("cc", (70, 80, 90))
    store.set_project_workspace(on_a.id, 2)
    store.set_project_workspace(on_b.id, 2)
    store.set_project_workspace(off.id, 5)
    store.set_project_at(0, on_a.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _enable_workspace_filter(controller, workspace=2)

    _cycle(controller, ecodes.KEY_RIGHT)
    assert store.read_entries_sorted()[0].project == on_b.id
    # Wrapping forward off the last workspace project returns to the first
    # rather than stepping into the workspace-5 project.
    _cycle(controller, ecodes.KEY_RIGHT)
    assert store.read_entries_sorted()[0].project == on_a.id




def test_ctrl_alt_arrow_cycles_all_projects_when_workspace_has_none(tmp_path):
    # Workspace filter on but no project is assigned to this workspace: fall
    # back to the full list so the chord is never a dead key. Exercised through
    # compose, because the browse list is empty in this state (every note is
    # filtered out) and so has no row to retag.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    a = store.add_project("aa", (10, 20, 30))
    b = store.add_project("bb", (40, 50, 60))
    store.set_project_workspace(a.id, 1)
    store.set_project_workspace(b.id, 1)
    store.set_project_at(0, a.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _enable_workspace_filter(controller, workspace=2)

    controller.enter_compose()
    # No project belongs to this workspace, so there is no sensible default.
    assert controller._compose_project is None

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == a.id
    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == b.id




def test_ctrl_alt_left_wraps_from_first_project_to_last(tmp_path):
    # The user's stated requirement: on project 1, Alt-style left goes to the
    # last project, and right from there comes back to the first.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_project("aa", (10, 20, 30))
    _mid = store.add_project("bb", (40, 50, 60))
    last = store.add_project("cc", (70, 80, 90))
    store.set_project_at(0, first.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    _cycle(controller, ecodes.KEY_LEFT)
    assert store.read_entries_sorted()[0].project == last.id

    _cycle(controller, ecodes.KEY_RIGHT)
    assert store.read_entries_sorted()[0].project == first.id




def test_ctrl_alt_arrow_without_workspace_filter_cycles_every_project(tmp_path):
    # Filter off: the cycle ignores workspace assignment entirely.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    on_ws = store.add_project("aa", (10, 20, 30))
    off_ws = store.add_project("cc", (70, 80, 90))
    store.set_project_workspace(on_ws.id, 2)
    store.set_project_workspace(off_ws.id, 5)
    store.set_project_at(0, on_ws.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller._workspace_filter_active is False

    _cycle(controller, ecodes.KEY_RIGHT)

    assert store.read_entries_sorted()[0].project == off_ws.id




def test_ctrl_alt_arrow_cycles_the_compose_draft_project(tmp_path):
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    first = store.add_project("aa", (10, 20, 30))
    second = store.add_project("bb", (40, 50, 60))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.enter_compose()
    assert controller._compose_project is None

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == first.id

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == second.id
    # Nothing is written to the store until the draft is saved.
    assert store.read_entries_sorted()[0].project is None




def test_ctrl_alt_left_in_compose_does_not_open_the_brain_dump(tmp_path):
    # Alt+Left alone is the brain-dump editor; adding Ctrl must cycle instead.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("aa", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.enter_compose()

    _cycle(controller, ecodes.KEY_LEFT)

    assert controller.mode == "compose"
    assert controller._compose_project == project.id




def test_ctrl_alt_left_in_browse_does_not_open_quick_todo(tmp_path):
    # Ctrl+Left alone is the quick-add opener; adding Alt must cycle instead.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    project = store.add_project("aa", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)

    _cycle(controller, ecodes.KEY_LEFT)

    assert controller.mode == "view"
    assert store.read_entries_sorted()[0].project == project.id




def test_ctrl_alt_arrow_is_inert_without_any_project(tmp_path):
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert _cycle(controller, ecodes.KEY_RIGHT) == (False, None, None)

    assert store.read_entries_sorted()[0].project is None
    assert controller.mode == "view"




def test_ctrl_alt_arrow_release_flushes_the_batched_commit(tmp_path):
    # The cycle opens a sync batch so a held spin is one commit; releasing the
    # arrow must close it instead of leaving the batch open for the session.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    store.add_project("aa", (10, 20, 30))
    controller.open_for_trigger(ecodes.KEY_DOWN)

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._sweep_batch_open is True
    # No sweep action is armed, so ↑/↓ during the hold stay plain navigation.
    assert controller._sweep_action is None

    controller.handle(_event(ecodes.KEY_RIGHT, value=0), shift_down=set())

    assert controller._sweep_batch_open is False




def test_ctrl_alt_arrows_move_project_to_list_edges(tmp_path):
    """Jump across the quick slots in one keypress and retain the moved selection.

    Parameters: tmp_path - temporary notes and project store directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    names = list("abcdefghijkl")
    for name in names:
        _add_project(controller, name)

    for arrow, expected in (
        (ecodes.KEY_UP, names[-1:] + names[:-1]),
        (ecodes.KEY_UP, names[-1:] + names[:-1]),
        (ecodes.KEY_DOWN, names),
    ):
        assert controller.handle(
            _event(arrow), shift_down=set(), alt_down=True, ctrl_down=True
        ) == (False, None, None)
        assert [project.name for project in store.read_projects()] == expected
        selected = "▶ 1 - l" if arrow == ecodes.KEY_UP else "▶     l"
        assert selected in overlay.last_update()

    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "help"
    _assert_help_documents("P then Ctrl+Alt+↑ / Ctrl+Alt+↓", "top")
    print(None)
