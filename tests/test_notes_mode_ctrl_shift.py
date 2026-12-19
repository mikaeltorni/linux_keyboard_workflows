"""Tests for test_notes_mode: ctrl_shift scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_ctrl_shift_down_jumps_to_section_bottom_then_next_section(tmp_path):
    """Ctrl+Shift+Down goes to the section's last row, then crosses sections."""
    controller, _, _ = _controller(
        tmp_path,
        notes=["t1", "t2", "t3"],
        in_progress=["ip1", "ip2"],
        blocked=["b1"],
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.cursor == 0
    controller.handle(
        _event(ecodes.KEY_DOWN),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 1  # bottom of In Progress
    controller.handle(
        _event(ecodes.KEY_DOWN),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 4  # bottom of Todo
    controller.handle(
        _event(ecodes.KEY_DOWN),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 5  # bottom of Blocked
    # Clamps at the very bottom instead of wrapping.
    controller.handle(
        _event(ecodes.KEY_DOWN),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 5




def test_ctrl_shift_up_jumps_to_section_top_then_previous_section(tmp_path):
    """Ctrl+Shift+Up goes to the section's first row, then crosses sections."""
    controller, _, _ = _controller(
        tmp_path,
        notes=["t1", "t2", "t3"],
        in_progress=["ip1", "ip2"],
        blocked=["b1"],
    )
    controller.open_for_trigger(ecodes.KEY_UP)
    assert controller.cursor == 5
    controller.handle(
        _event(ecodes.KEY_UP),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 2  # top of Todo
    controller.handle(
        _event(ecodes.KEY_UP),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 0  # top of In Progress
    # Clamps at the very top instead of wrapping.
    controller.handle(
        _event(ecodes.KEY_UP),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 0




def test_ctrl_shift_up_from_mid_section_stops_at_section_top(tmp_path):
    """From the middle of a section, Ctrl+Shift+Up stops at its first row."""
    controller, _, _ = _controller(
        tmp_path, notes=["t1", "t2", "t3"], in_progress=["ip1"]
    )
    controller.open_for_trigger(ecodes.KEY_UP)
    assert controller.cursor == 3
    controller.handle(
        _event(ecodes.KEY_UP),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )
    assert controller.cursor == 1  # top of Todo, not into In Progress




def test_ctrl_shift_jump_spans_scheduled_section_too(tmp_path):
    """Section jumps treat every _SECTION_ORDER block uniformly (extensible)."""
    controller, _, _ = _controller(
        tmp_path, notes=["t1"], in_progress=["ip1"], blocked=["b1"]
    )
    controller.scheduled_store.add("timed", schedule_duration="01:00:00")
    controller.enter_view(from_top=True, paginated=False)
    seen = [controller.cursor]
    for _ in range(4):
        controller.handle(
            _event(ecodes.KEY_DOWN),
            shift_down={ecodes.KEY_LEFTSHIFT},
            ctrl_down=True,
        )
        seen.append(controller.cursor)
    # Visits the bottom of each of the four sections, one per press.
    assert seen == [0, 1, 2, 3, 3]




def test_ctrl_shift_r_reuses_open_path_for_all_in_progress_sessions(
    tmp_path, monkeypatch
):
    controller, _, _ = _controller(
        tmp_path, in_progress=["one", "two", "three"]
    )
    entries = controller.in_progress_store.read_entries_sorted()
    sessions = {entry.id: f"sess-{entry.text}" for entry in entries}
    controller.set_agent_session_provider(lambda note_id: sessions.get(note_id))
    controller.set_live_tmux_provider(lambda note_id: "acc-live")
    # "two" is already on screen; the other two have no window.
    open_ids = {entries[1].id}
    monkeypatch.setattr(
        controller,
        "_resolve_session_window",
        lambda nid, tmux: 999 if nid in open_ids else 0,
    )
    monkeypatch.setattr(controller, "_wait_for_session_windows", lambda *_args, **_kwargs: {})
    activated = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: activated.append(window_id) or True,
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv[-1])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(
        _event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert decision == (False, None, None)
    # Bulk reopen attaches closed sessions without activating existing windows.
    assert sorted(launched) == ["sess-one", "sess-three"]
    assert activated == []




def test_ctrl_shift_r_without_sessions_is_a_noop(tmp_path):
    controller, _, _ = _controller(tmp_path, in_progress=["one"])
    controller.set_agent_session_provider(lambda note_id: None)
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(
        _event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert decision == (False, None, None)
    assert launched == []




def test_ctrl_shift_g_opens_tag_submenu_from_compose_and_saves_tag(tmp_path):
    controller, overlay, store = _controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_LEFT)
    _type(controller, "hi")
    controller.handle(_event(ecodes.KEY_G), shift_down=_SHIFT, ctrl_down=True)
    assert controller.mode == "tag"
    _add_tag(controller, "hab")
    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert controller.mode == "compose"
    assert TAG_ROW_MARKER in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    saved = store.read_entries_sorted()[0]
    assert saved.text == "hi"
    assert saved.tags == [store.read_tags()[0].id]




def test_ctrl_shift_e_opens_external_edit_for_non_event_notes(tmp_path):
    """Ctrl+Shift+E is the external-editor shortcut for ordinary notes."""
    controller, _, _ = _controller(tmp_path, notes=["plain note"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller._external_edit_selected = MagicMock(return_value=(False, None, None))

    controller.handle(
        _event(ecodes.KEY_E),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )

    controller._external_edit_selected.assert_called_once_with(False)




def test_ctrl_shift_w_keeps_the_previous_unprojected_workspace_view(tmp_path):
    controller, overlay, store, _a, _b = _workspace_filter_setup(tmp_path, workspace=2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    with patch(
        "src.hotkey.notes_mode_browse.current_workspace", return_value=2
    ):
        controller.handle(
            _event(ecodes.KEY_W),
            shift_down={ecodes.KEY_LEFTSHIFT},
            ctrl_down=True,
            right_ctrl_down=False,
        )
    assert controller._workspace_filter_active is True
    assert controller._workspace_filter_include_unprojected is True
    assert "on-workspace" in controller.notes
    assert "unprojected" in controller.notes
    assert "other-workspace" not in controller.notes

    from src.notes.browse_filter import FILTER_NONE
    assert FILTER_NONE in controller._workspace_filter




def test_ctrl_shift_w_filter_scopes_the_cycle_and_the_new_note_default(tmp_path):
    # Ctrl+Shift+W (workspace filter that also shows unprojected notes) must
    # scope the cycle exactly like Ctrl+W. Its filter set carries FILTER_NONE,
    # so the scope has to come from the project's workspace assignment, not
    # from the filter set itself.
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    on_a = store.add_project("aa", (10, 20, 30))
    on_b = store.add_project("bb", (40, 50, 60))
    off = store.add_project("cc", (70, 80, 90))
    store.set_project_workspace(on_a.id, 2)
    store.set_project_workspace(on_b.id, 2)
    store.set_project_workspace(off.id, 5)
    store.set_project_at(0, on_a.id)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    _enable_workspace_filter(controller, workspace=2, shift=True)

    controller.enter_compose()
    assert controller._compose_project == on_a.id

    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == on_b.id
    _cycle(controller, ecodes.KEY_RIGHT)
    assert controller._compose_project == on_a.id




def test_ctrl_shift_r_never_launches_benched_tasks_even_when_revealed(tmp_path, monkeypatch):
    controller, _, _ = _controller(tmp_path, in_progress=["one", "two"])
    entries = controller.in_progress_store.read_entries_sorted()
    sessions = {entry.id: f"sess-{entry.text}" for entry in entries}
    controller.set_agent_session_provider(lambda note_id: sessions.get(note_id))
    controller.set_live_tmux_provider(lambda note_id: "acc-live")
    monkeypatch.setattr(controller, "_resolve_session_window", lambda nid, tmux: 0)
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: True,
    )
    launched = []
    controller.agent_launcher = lambda argv, cwd, extra_env=None: launched.append(argv[-1])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F6), shift_down=set())
    benched_session = sessions[controller.in_progress_store.read_entries_sorted()[0].id]
    # Reveal the bench first: being on screen must not make it launchable.
    controller.handle(_event(ecodes.KEY_F7), shift_down=set())
    controller.handle(
        _event(ecodes.KEY_R), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert benched_session not in launched
    assert len(launched) == 1
