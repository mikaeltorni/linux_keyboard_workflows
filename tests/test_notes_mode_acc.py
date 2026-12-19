"""Tests for test_notes_mode: acc scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_acc_session_binding_hotkey_opens_picker(tmp_path, monkeypatch):
    """Open session binding for the selected note from the public key handler.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {"entries": []})
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [])
    controller, overlay, _store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    decision = controller.handle(
        _event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True
    )
    assert decision == (False, None, None)
    assert controller.mode == "acc_session_binding"
    assert "session" in overlay.last_update().lower()
    print(None)




def test_acc_session_binding_selects_and_persists_exact_session(tmp_path, monkeypatch):
    """Bind the highlighted note to the chosen live ACC session.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [
            {"tmux_name": "acc-first", "kind": "codex", "phase": "RUNNING"},
            {"tmux_name": "acc-second", "kind": "claude", "phase": "RUNNING"},
        ]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "session-1", "tmux_name": "acc-first", "summary": "First agent"},
        {"id": "session-2", "tmux_name": "acc-second", "summary": "Second agent"},
        {"id": "session-old", "tmux_name": "acc-old", "summary": "Old agent"},
    ])
    controller, overlay, store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert "First agent" in overlay.last_update()
    assert "Second agent" in overlay.last_update()
    assert "Old agent" not in overlay.last_update()
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    note = store.read_entries_sorted()[0]
    assert note.watched_acc_session_id == "session-2"
    assert note.watched_acc_tmux_name == "acc-second"
    assert note.watched_acc_session_name == "Second agent"
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert "✓ Second agent" in overlay.last_update()
    print(None)




def test_acc_session_binding_cancel_does_not_change_note(tmp_path, monkeypatch):
    """Cancel the session picker without changing the selected note.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {"entries": []})
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [])
    controller, _overlay, store = _controller(tmp_path, notes=["dependent task"])
    before = store.read_entries_sorted()[0]
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "view"
    assert store.read_entries_sorted()[0] == before
    print(None)




def test_acc_session_binding_workers_do_not_block_input(tmp_path, monkeypatch):
    """Keep input responsive while ACC discovery or note saving is pending.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    pending = []
    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-a", "phase": "RUNNING"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "a", "tmux_name": "acc-a", "summary": "A"}
    ])
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller._session_open_thread_runner = pending.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True) == (False, None, None)
    assert "Loading" in overlay.last_update()
    assert len(pending) == 1
    assert controller.handle(_event(ecodes.KEY_DOWN), shift_down=set()) == (False, None, None)
    pending.pop(0)()
    assert "A" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "view"
    assert len(pending) == 1
    assert not store.read_entries_sorted()[0].watched_acc_tmux_name
    assert controller.handle(_event(ecodes.KEY_DOWN), shift_down=set()) == (False, None, None)
    pending.pop(0)()
    assert store.read_entries_sorted()[0].watched_acc_tmux_name == "acc-a"
    print(None)




def test_acc_binding_preserves_unknown_shared_document_fields(tmp_path, monkeypatch):
    """Keep newer shared-document fields while saving a session association.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-a", "phase": "RUNNING"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "a", "tmux_name": "acc-a", "summary": "A"}
    ])
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    document = json.loads(store.path.read_text())
    document["version"] = 9999
    document["future_top_level"] = {"retained": True}
    document["current_notes"][0]["future_note_field"] = {"retained": True}
    store.path.write_text(json.dumps(document))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    after = json.loads(store.path.read_text())
    assert after["version"] == 9999
    assert after["future_top_level"] == {"retained": True}
    assert after["current_notes"][0]["future_note_field"] == {"retained": True}
    assert after["current_notes"][0]["watched_acc_session_id"] == "a"
    print(None)




def test_acc_binding_lists_unregistered_session_by_tracker_key(tmp_path, monkeypatch):
    """Allow an ACC taskbar session without a tmux registry entry to be bound.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"key": "tracker-42", "kind": "codex", "task_description": "Direct agent"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [])
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert "Direct agent" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    note = store.read_entries_sorted()[0]
    assert note.watched_acc_key == "tracker-42"
    assert note.watched_acc_tmux_name == ""
    print(None)




def test_acc_session_picker_restores_after_help_and_forwards_release(tmp_path, monkeypatch):
    """Restore the session picker after help and preserve forwarded key releases.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    pending = []
    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-a", "kind": "codex"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "a", "tmux_name": "acc-a", "summary": "Agent A"}
    ])
    controller, overlay, _store = _controller(tmp_path, notes=["task"])
    controller._session_open_thread_runner = pending.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    forward = MagicMock(return_value=(True, None, None))
    released = _event(ecodes.KEY_RIGHTALT, 0)
    assert controller.handle(released, shift_down=set(), forwarded_down={ecodes.KEY_RIGHTALT}, forward=forward) == (True, None, None)
    forward.assert_called_once_with(released)
    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "help"
    pending.pop(0)()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller.mode == "acc_session_binding"
    assert "Agent A" in overlay.last_update()
    print(None)




def test_acc_binding_canceled_before_discovery_does_not_reopen(tmp_path, monkeypatch):
    """Ignore an ACC discovery result after its picker has been canceled.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)

    pending = []
    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-a", "kind": "codex"}]
    })
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [
        {"id": "a", "tmux_name": "acc-a", "summary": "Agent A"}
    ])
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller._session_open_thread_runner = pending.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    before = overlay.last_update()
    pending.pop(0)()
    assert controller.mode == "view"
    assert overlay.last_update() == before
    assert not store.read_entries_sorted()[0].watched_acc_tmux_name
    print(None)




def test_acc_binding_uses_the_taskbar_published_sessions(tmp_path, monkeypatch):
    """Choose the session name and identity actually published to the taskbar.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"kind": "codex", "agents": [
            {"session_id": "session-7", "tmux_name": "acc-seven", "key": "run-7", "title": "Taskbar title"}
        ]}]
    })
    controller, overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert "Taskbar title" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    note = store.read_entries_sorted()[0]
    assert (note.watched_acc_session_id, note.watched_acc_tmux_name, note.watched_acc_key, note.watched_acc_session_name) == (
        "session-7", "acc-seven", "run-7", "Taskbar title"
    )
    print(None)




def test_acc_binding_chord_preserves_plain_blocked_action(tmp_path):
    """Keep plain B assigned to the existing blocked-list action.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert controller.handle(_event(ecodes.KEY_B), shift_down=set()) == (False, None, None)
    assert not store.read_entries_sorted()
    assert controller.blocked_store.read_newest_first() == ["task"]
    print(None)




def test_acc_binding_most_recent_choice_wins_when_workers_finish_out_of_order(tmp_path, monkeypatch):
    """Keep the last selection if delayed background saves run out of order.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture for ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"agents": [
            {"session_id": "a", "tmux_name": "acc-a", "title": "A"},
            {"session_id": "b", "tmux_name": "acc-b", "title": "B"},
        ]}]
    })
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    pending = []
    controller._session_open_thread_runner = pending.append
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    pending.pop(0)()
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    first_save = pending.pop(0)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    pending.pop(0)()
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    pending.pop(0)()
    first_save()
    assert store.read_entries_sorted()[0].watched_acc_session_id == "b"
    print(None)




def test_acc_binding_chord_does_not_interrupt_delete_confirmation(tmp_path):
    """Leave an existing delete confirmation in control of the browse overlay.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_DELETE), shift_down={ecodes.KEY_LEFTSHIFT})
    assert controller._pending_delete is not None
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert controller.mode != "acc_session_binding"
    assert controller._pending_delete is not None
    assert store.read_newest_first() == ["task"]
    print(None)




def test_acc_alert_navigation_follows_promoted_display_order(tmp_path):
    """Navigate from a promoted alert to the pinned row immediately below it.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, store = _controller(tmp_path, notes=["other task", "pinned task", "dependent task"])
    pinned = next(i for i, item in enumerate(store.read_entries_sorted()) if item.text == "pinned task")
    store.toggle_pin_at(pinned)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    target = next(entry for entry in store.read_entries_sorted() if entry.text == "dependent task")
    controller.update_acc_completion_alerts({target.id: ("stamp", "Agent")})
    controller.drain_agent_monitor_refresh()
    controller._focus_note_id(target.id)
    controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller._entry_at_unified_index(controller.cursor).text == "pinned task"
    print(None)




def test_acc_completion_monitor_does_not_block_keyboard_while_reader_waits(tmp_path):
    """Keep navigation and forwarded releases working while polling is blocked.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    import threading
    from src.notes.acc_completion import AccCompletionPoller

    started = threading.Event()
    release = threading.Event()
    def read_bindings():
        """Wait for the test to release the simulated slow notes reader.

        Parameters: none.
        Returns: an empty binding map.
        """
        print("parameters=none")
        started.set()
        release.wait(2)
        result = {}
        print(result)
        return result
    controller, _overlay, _store = _controller(tmp_path, notes=["one", "two"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    poller = AccCompletionPoller(read_bindings, lambda: {}, controller.update_acc_completion_alerts)
    poller.start()
    try:
        assert started.wait(2)
        before = controller.cursor
        assert controller.handle(_event(ecodes.KEY_DOWN), shift_down=set()) == (False, None, None)
        assert controller.cursor != before
        forward = MagicMock(return_value=(True, None, None))
        event = _event(ecodes.KEY_RIGHTALT, 0)
        assert controller.handle(event, shift_down=set(), forwarded_down={ecodes.KEY_RIGHTALT}, forward=forward) == (True, None, None)
        forward.assert_called_once_with(event)
    finally:
        release.set()
        poller.stop()
    print(None)




def test_acc_alert_does_not_duplicate_when_flash_changes_mid_render(tmp_path, monkeypatch):
    """Render one promoted alert even if its flash phase changes mid-frame.

    Parameters: tmp_path - isolated notes directory; monkeypatch - controlled animation clock.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, _overlay, store = _controller(tmp_path, notes=["pinned task", "dependent task"])
    pinned = next(i for i, entry in enumerate(store.read_entries_sorted()) if entry.text == "pinned task")
    store.toggle_pin_at(pinned)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    target = next(entry for entry in store.read_entries_sorted() if entry.text == "dependent task")
    controller.update_acc_completion_alerts({target.id: ("stamp", "Agent")})
    ticks = iter([0.0, 0.6])
    monkeypatch.setattr(notes_mode_acc_binding, "time", SimpleNamespace(monotonic=lambda: next(ticks, 0.6)))
    rendered = controller._render_active_view()
    assert rendered.count("dependent task") == 1
    assert rendered.index("dependent task") < rendered.index("pinned task")
    print(None)




def test_acc_picker_shows_session_model_and_its_linked_note_priority(tmp_path, monkeypatch):
    """Show each ACC session's model and linked task priority in its picker row.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, overlay, _store = _controller(tmp_path, notes=["dependent task"], in_progress=["source task"])
    source_store = controller.in_progress_store
    source_store.set_priority_at(0, "high")
    source = source_store.read_entries_sorted()[0]
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"kind": "codex", "agents": [
            {"session_id": "a", "tmux_name": "acc-a", "title": "Research agent", "note_id": source.id,
             "kind": "codex", "model": "gpt-6.1-terra", "phase": "RUNNING"},
            {"session_id": "b", "tmux_name": "acc-b", "title": "Independent", "kind": "claude", "model": "fable"},
        ]}]
    })
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    lines = overlay.last_update().splitlines()
    linked = next(line for line in lines if "Research agent" in line)
    direct = next(line for line in lines if "Independent" in line)
    assert "gpt-6.1-terra" in linked.lower() and "high" in linked.lower()
    assert "fable" in direct.lower() and "high" not in direct.lower()
    assert linked.startswith(PRIORITY_ROW_MARKERS["high"])
    rendered = format_notes_overlay_text(overlay.last_update(), 160)
    plain, markup = notes_overlay_markup(rendered)
    assert "GPT-6.1-TERRA" in plain and "HIGH" in plain
    assert 'foreground="' in markup
    print(None)




def test_acc_picker_keeps_model_and_priority_visible_before_long_task(tmp_path, monkeypatch):
    """Keep key session details visible when the task title must be truncated.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, overlay, _store = _controller(tmp_path, notes=["dependent"], in_progress=["source"])
    controller.in_progress_store.set_priority_at(0, "high")
    source = controller.in_progress_store.read_entries_sorted()[0]
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"agents": [{"session_id": "a", "tmux_name": "acc-a", "note_id": source.id,
          "title": "A very long task title " * 8, "kind": "codex", "model": "model-x"}]}]
    })
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    shown, _markup = notes_overlay_markup(format_notes_overlay_text(overlay.last_update(), 60))
    assert "HIGH" in shown and "MODEL-X" in shown
    print(None)




def test_acc_picker_uses_linked_note_model_when_taskbar_omits_it(tmp_path, monkeypatch):
    """Show configured model and effort when ACC does not publish a live model.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, overlay, _store = _controller(tmp_path, notes=["dependent"], in_progress=["source"])
    source_store = controller.in_progress_store
    source_store.update_text_and_metadata_at(0, "source", deadline=None, notify=True,
        priority="medium", agent_harness="ca", agent_model="model-fallback", agent_effort="high")
    source = source_store.read_entries_sorted()[0]
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"agents": [{"session_id": "a", "tmux_name": "acc-a", "note_id": source.id,
                                    "title": "Working agent", "kind": "codex"}]}]
    })
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    shown, _markup = notes_overlay_markup(format_notes_overlay_text(overlay.last_update(), 120))
    assert "MODEL-FALLBACK" in shown and "MEDIUM" in shown and "HIGH" in shown
    print(None)




def test_acc_picker_uses_configured_help_key(tmp_path, monkeypatch):
    """Open and close help from the ACC picker with the configured key.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing key and ACC data.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_keymap, notes_mode_acc_binding, notes_mode_input

    monkeypatch.setattr(notes_keymap, "HELP_KEYCODE", ecodes.KEY_F13)
    monkeypatch.setattr(notes_mode_input, "HELP_KEYCODE", ecodes.KEY_F13)
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: None)
    monkeypatch.setattr(notes_mode_acc_binding, "read_published_snapshot", lambda: {"entries": []})
    monkeypatch.setattr(notes_mode_acc_binding, "read_session_registry", lambda: [])
    controller, _, _ = _controller(tmp_path, notes=["task"])
    controller._session_open_thread_runner = lambda work: None
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    assert controller.mode == "acc_session_binding"
    controller.handle(_event(ecodes.KEY_F1), shift_down=set())
    assert controller.mode == "acc_session_binding"
    controller.handle(_event(ecodes.KEY_F13), shift_down=set())
    assert controller.mode == "help"
    controller.handle(_event(ecodes.KEY_F13), shift_down=set())
    assert controller.mode == "acc_session_binding"
    print(None)
