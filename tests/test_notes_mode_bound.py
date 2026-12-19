"""Tests for test_notes_mode: bound scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_bound_acc_completion_promotes_alert_above_pinned_notes(tmp_path, monkeypatch):
    """Show a completed bound ACC session above pinned notes in the notes menu.

    Parameters: tmp_path - isolated notes directory; monkeypatch - isolated ACC payload.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding
    from src.notes.acc_completion import AccCompletionPoller, read_note_bindings

    row = {"session_id": "session-7", "tmux_name": "acc-seven", "key": "run-7",
           "title": "Research agent", "phase": "RUNNING", "ready_completed_at": ""}
    monkeypatch.setattr(notes_mode_acc_binding, "read_taskbar_payload", lambda: {
        "providers": [{"kind": "codex", "agents": [row]}]
    })
    controller, overlay, store = _controller(tmp_path, notes=["pinned task", "dependent task"])
    pinned = next(i for i, item in enumerate(store.read_entries_sorted()) if item.text == "pinned task")
    store.toggle_pin_at(pinned)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._entry_at_unified_index(controller.cursor).text != "dependent task":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(ecodes.KEY_B), shift_down={ecodes.KEY_LEFTSHIFT}, ctrl_down=True)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    poller = AccCompletionPoller(lambda: read_note_bindings([store]),
                                 notes_mode_acc_binding.read_taskbar_payload,
                                 controller.update_acc_completion_alerts)
    poller.poll_once()
    row.update(phase="DONE", ready_completed_at="2026-11-07T19:00:00+00:00")
    poller.poll_once()
    controller.request_agent_monitor_refresh()
    controller.drain_agent_monitor_refresh()
    text = overlay.last_update()
    assert text.index("dependent task") < text.index("pinned task")
    alert = next(line for line in text.splitlines() if "dependent task" in line)
    assert "!" in alert and "Research agent" in alert
    assert DEADLINE_BG_ROW_MARKER in alert
    print(None)




def test_bound_acc_alert_flashes_without_moving_or_editing_note(tmp_path, monkeypatch):
    """Alternate alert row colors while preserving the bound note in its store.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture controlling the animation clock.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_acc_binding

    controller, overlay, store = _controller(tmp_path, notes=["dependent task"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    note = store.read_entries_sorted()[0]
    controller.update_acc_completion_alerts({note.id: ("stamp", "Research agent")})
    monkeypatch.setattr(notes_mode_acc_binding.time, "monotonic", lambda: 0.0)
    controller.drain_agent_monitor_refresh()
    first = next(line for line in overlay.last_update().splitlines() if "dependent task" in line)
    monkeypatch.setattr(notes_mode_acc_binding.time, "monotonic", lambda: 0.6)
    controller.update_acc_completion_alerts({note.id: ("stamp", "Research agent")})
    controller.drain_agent_monitor_refresh()
    second = next(line for line in overlay.last_update().splitlines() if "dependent task" in line)
    assert first != second
    assert DEADLINE_BG_ROW_MARKER in first and DEADLINE_BG_ROW_MARKER in second
    assert store.read_entries_sorted()[0] == note
    print(None)




def test_bound_session_stays_visible_on_note_before_completion(tmp_path):
    """Show the saved session and a readable marker for bound active notes.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, store = _controller(tmp_path, notes=["bound task", "ordinary task"])
    entry = next(item for item in store.read_entries_sorted() if item.text == "bound task")
    store.set_watched_acc_session_by_id(entry.id, "session-7", "acc-seven", "Research agent", "run-7")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    raw = overlay.last_update()
    bound = next(line for line in raw.splitlines() if "bound task" in line)
    ordinary = next(line for line in raw.splitlines() if "ordinary task" in line)
    assert DEADLINE_BG_ROW_MARKER in bound
    assert "Research agent" in bound
    assert "Research agent" not in ordinary
    shown = format_notes_overlay_text(raw, 80)
    plain, markup = notes_overlay_markup(shown)
    bound = next(line for line in plain.splitlines() if "bound task" in line)
    assert bound.rstrip().endswith("Research agent")
    assert 'background="#3e203d"' in markup
    print(None)




def test_bound_note_alerts_when_source_task_is_done_and_session_disappears(tmp_path):
    """Promote the dependent when its bound session's source task enters Done.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.acc_completion import AccCompletionPoller, read_note_bindings

    controller, overlay, store = _controller(tmp_path, notes=["pinned", "dependent"], in_progress=["syntax highlighting"])
    source = controller.in_progress_store.read_entries_sorted()[0]
    dependent = next(item for item in store.read_entries_sorted() if item.text == "dependent")
    pinned = next(i for i, item in enumerate(store.read_entries_sorted()) if item.text == "pinned")
    store.toggle_pin_at(pinned)
    store.set_watched_acc_session_by_id(dependent.id, "session-7", "acc-seven", "Syntax highlighting", "turn-7")
    payload = {"providers": [{"agents": [{"session_id": "session-7", "tmux_name": "acc-seven", "phase": "RUNNING"}]}]}
    registry = [{"id": "session-7", "summary": "Syntax highlighting", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": source.id}}]
    poller = AccCompletionPoller(lambda: read_note_bindings([store]), lambda: payload, controller.update_acc_completion_alerts,
                                 read_done_sessions=lambda: (registry, {item.id for item in controller.done_store.read_entries_sorted()}))
    controller.set_acc_completion_poller(poller)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert poller.poll_once() == {}
    assert controller.in_progress_store.move_by_id(source.id, "done_notes") is not None
    payload["providers"][0]["agents"].clear()
    alerts = poller.poll_once()
    controller.drain_agent_monitor_refresh()
    assert dependent.id in alerts
    text = overlay.last_update()
    assert text.index("dependent") < text.index("pinned")
    line = next(line for line in text.splitlines() if "dependent" in line)
    assert "!" in line and "Syntax highlighting" in line and DEADLINE_BG_ROW_MARKER in line
    assert store.read_entries_sorted()[0].text == "pinned"
    poller.acknowledge(dependent.id)
    assert poller.poll_once() == {}
    print(None)




def test_bound_note_alerts_for_source_already_done_at_startup(tmp_path):
    """Recover an unacknowledged completed source even after an app restart.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.acc_completion import AccCompletionPoller, read_note_bindings

    controller, overlay, store = _controller(tmp_path, notes=["dependent"], done=["syntax highlighting"])
    source = controller.done_store.read_entries_sorted()[0]
    dependent = store.read_entries_sorted()[0]
    store.set_watched_acc_session_by_id(dependent.id, "session-7", "acc-seven", "Syntax highlighting", "turn-7")
    registry = [{"id": "session-7", "summary": "Syntax highlighting", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": source.id}}]
    poller = AccCompletionPoller(lambda: read_note_bindings([store]), lambda: {"providers": []}, controller.update_acc_completion_alerts,
                                 read_done_sessions=lambda: (registry, {source.id}))
    controller.set_acc_completion_poller(poller)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert dependent.id in poller.poll_once()
    controller.drain_agent_monitor_refresh()
    assert "! Syntax highlighting" in overlay.last_update()
    print(None)
