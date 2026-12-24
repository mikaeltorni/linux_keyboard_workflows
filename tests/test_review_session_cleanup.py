"""Exercise focused confirmation cleanup through the runtime builder wiring."""

from unittest.mock import MagicMock, patch

import pytest
from evdev import ecodes

from src.interceptor_builder import HotkeyInterceptorBuilder
from src.notes.notes_store import NotesStore
from src.notes.workspace_runtime import deactivate_session_by_id


@pytest.fixture
def review_context(tmp_path, monkeypatch):
    """Build a real reviewer with temporary notes and isolated cleanup effects.

    Parameters: tmp_path - temporary project root; monkeypatch - dependency injector.
    Returns: builder, controller, stores, selected note, cleanup events and queued jobs.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    stores = {name: NotesStore(tmp_path / "notes.json", collection=name) for name in (
        "current_notes", "in_progress_notes", "done_notes", "used_notes",
    )}
    source = stores["in_progress_notes"]
    source.add("Selected task")
    selected = source.read_entries_sorted()[0]
    source.update_agent_task_by_id(selected.id, "Hotkey input blocking - no worktree")
    source.add("Keep sibling")
    events = []
    rows = [
        {"id": "selected-session", "tmux_name": "acc-selected", "launch_env": {}},
        {"id": "sibling-session", "tmux_name": "acc-sibling", "launch_env": {}},
    ]
    builder = HotkeyInterceptorBuilder(logger=MagicMock())
    builder._review_note_session_provider = lambda note_id: (
        "selected-session" if any(entry.id == note_id for entry in source.read_entries_sorted()) else None
    )

    def cleanup(session_id, **kwargs):
        """Exercise the real scoped cleanup owner against isolated sessions.

        Parameters: session_id - captured ACC identity; kwargs - injected logger.
        Returns: whether the selected fake session was stopped.
        """
        print(f"session_id={session_id} kwargs={kwargs}")
        result = deactivate_session_by_id(
            session_id, session_rows=rows,
            resolve_window=lambda name: events.append(("resolve", name)) or 111,
            kill=lambda name: events.append(("kill", name)) or True,
            close_window=lambda wid: events.append(("close", wid)) or True,
            retile_after_close=lambda wid: events.append(("retile", wid)) or True,
        )
        print(result)
        return result

    # Patch the module which owns the call; never permit a real tmux/window effect.
    monkeypatch.setattr("src.interceptor_builder.deactivate_session_by_id", cleanup, raising=False)
    monkeypatch.setattr("src.interceptor_builder.deactivate_session_by_note_id", lambda note_id, **kw: events.append(("direct", note_id)))
    monkeypatch.setattr("src.code_review.notes_completion.default_notes_backup_dir", lambda: tmp_path / "backups")
    jobs = MagicMock()
    with patch.object(builder.feature_flags, "is_enabled", return_value=True):
        controller = builder._build_code_review_controller(
            overlay=MagicMock(), notes_store=stores["current_notes"],
            notes_in_progress_store=source, notes_done_store=stores["done_notes"],
            notes_history_store=stores["used_notes"], workflow_notifier=None,
            job_coordinator=jobs,
        )
    controller.submit = lambda work: work()
    controller.focused_window_center_provider = lambda: None
    controller._vibe_project_provider = lambda: {"linux_taskbar_agentic_coding_cli_status_bar"}
    result = builder, controller, stores, selected, events, jobs
    print(result)
    return result


@pytest.mark.parametrize("action,destination", [
    ("complete", "done_notes"), ("archive", "used_notes"),
    ("delete", None), ("todo", "current_notes"),
])
def test_confirmed_window_action_closes_recovered_session(review_context, action, destination):
    """Capture recovered ownership before each confirmed source-store mutation.

    Parameters: review_context - isolated runtime; action - window action; destination - target collection.
    Returns: None.
    """
    print(f"review_context={review_context} action={action} destination={destination}")
    builder, controller, stores, selected, events, jobs = review_context
    title = "Hotkey input blocking - linux_taskbar_agentic_coding_cli_status_bar_fix-taskbar-hotkeys"
    if action == "complete":
        controller.open_for_title(title)
    else:
        controller.open_for_title_action(title, action)
    assert events == []
    assert len(stores["in_progress_notes"].read_entries_sorted()) == 2
    controller.handle_key(ecodes.KEY_ENTER)
    if action == "complete":
        assert not controller.active
        jobs.enqueue.assert_called_once()
        jobs.enqueue.call_args.kwargs["work"](lambda percent, message: None)
    else:
        jobs.enqueue.assert_not_called()
        controller.close()
    assert [entry.text for entry in stores["in_progress_notes"].read_entries_sorted()] == ["Keep sibling"]
    assert builder._review_note_session_provider(selected.id) is None
    for name in ("done_notes", "used_notes", "current_notes"):
        assert [entry.id for entry in stores[name].read_entries_sorted()] == ([selected.id] if name == destination else [])
    assert events == [("resolve", "acc-selected"), ("retile", 111), ("kill", "acc-selected"), ("close", 111)]
    print(None)


def test_cancel_keeps_note_and_sessions(review_context):
    """Cancel the focused card without changing either populated notes or sessions.

    Parameters: review_context - isolated runtime.
    Returns: None.
    """
    print(f"review_context={review_context}")
    _builder, controller, stores, _selected, events, jobs = review_context
    before = stores["in_progress_notes"].read_entries_sorted()
    controller.open_for_title("Hotkey input blocking - linux_taskbar_agentic_coding_cli_status_bar_fix-taskbar-hotkeys")
    assert controller.pending_vibe_complete == (_selected.id,)
    controller.handle_key(ecodes.KEY_ESC)
    assert stores["in_progress_notes"].read_entries_sorted() == before
    assert stores["done_notes"].read_entries_sorted() == []
    assert events == []
    jobs.enqueue.assert_not_called()
    print(None)


def test_unmatched_title_keeps_note_and_sessions(review_context):
    """Reject an unrelated focused title without selecting another task.

    Parameters: review_context - isolated runtime.
    Returns: None.
    """
    print(f"review_context={review_context}")
    _builder, controller, stores, _selected, events, jobs = review_context
    before = stores["in_progress_notes"].read_entries_sorted()
    assert controller.open_for_title_action("Unrelated shell", "archive") is None
    assert stores["in_progress_notes"].read_entries_sorted() == before
    assert stores["used_notes"].read_entries_sorted() == []
    assert events == []
    jobs.enqueue.assert_not_called()
    print(None)


def test_missing_note_does_not_close_cached_session(review_context):
    """A stale completion request cannot close a cached session or mutate siblings.

    Parameters: review_context - isolated runtime.
    Returns: None.
    """
    print(f"review_context={review_context}")
    builder, controller, stores, _selected, events, _jobs = review_context
    builder._review_note_session_provider = lambda note_id: "selected-session"
    before = stores["in_progress_notes"].read_entries_sorted()
    assert controller.complete_note("missing-note") is None
    assert stores["in_progress_notes"].read_entries_sorted() == before
    assert stores["done_notes"].read_entries_sorted() == []
    assert events == []
    print(None)


def test_direct_link_cleanup_remains_available(review_context):
    """Retain the legacy note-id cleanup when no monitor identity is cached.

    Parameters: review_context - isolated runtime.
    Returns: None.
    """
    print(f"review_context={review_context}")
    builder, controller, stores, selected, events, _jobs = review_context
    builder._review_note_session_provider = lambda note_id: None
    assert controller.complete_note(selected.id).id == selected.id
    assert events == [("direct", selected.id)]
    assert [entry.id for entry in stores["done_notes"].read_entries_sorted()] == [selected.id]
    assert [entry.text for entry in stores["in_progress_notes"].read_entries_sorted()] == ["Keep sibling"]
    print(None)


def test_monitor_wires_completion_session_provider(review_context):
    """Bind window cleanup to the same monitor identity provider used by Notes.

    Parameters: review_context - isolated runtime.
    Returns: None.
    """
    print(f"review_context={review_context}")
    builder, _controller, stores, _selected, _events, _jobs = review_context
    monitor = MagicMock()
    tracker = MagicMock()
    with patch.object(builder.feature_flags, "is_enabled", return_value=True), patch(
        "src.interceptor_builder.AgentMonitorRunner", return_value=monitor,
    ), patch.object(builder, "_build_auto_shutdown_controller", return_value=None):
        builder._build_agent_monitor_runner(
            sequence_tracker=tracker, notes_store=stores["current_notes"],
            notes_in_progress_store=stores["in_progress_notes"],
        )
    assert builder._review_note_session_provider == monitor.get_attachable_session_id
    tracker.set_agent_session_provider.assert_called_once_with(monitor.get_attachable_session_id)
    print(None)


def test_cleanup_failure_preserves_successful_move(review_context, monkeypatch):
    """Keep the completed note when its session cleanup raises an exception.

    Parameters: review_context - isolated runtime; monkeypatch - dependency injector.
    Returns: None.
    """
    print(f"review_context={review_context} monkeypatch={monkeypatch}")
    _builder, controller, stores, selected, events, _jobs = review_context

    def unavailable(session_id, **kwargs):
        """Simulate an unavailable cleanup dependency.

        Parameters: session_id - captured identity; kwargs - optional logger.
        Returns: None; raises OSError instead of completing normally.
        """
        print(f"session_id={session_id} kwargs={kwargs}")
        raise OSError("tmux unavailable")

    monkeypatch.setattr("src.interceptor_builder.deactivate_session_by_id", unavailable)
    assert controller.complete_note(selected.id).id == selected.id
    assert [entry.id for entry in stores["done_notes"].read_entries_sorted()] == [selected.id]
    assert [entry.text for entry in stores["in_progress_notes"].read_entries_sorted()] == ["Keep sibling"]
    assert events == []
    print(None)


@pytest.mark.parametrize("operation", ["complete", "archive", "delete", "todo"])
def test_stack_confirmation_keeps_exact_tmux_identity(review_context, tmp_path, monkeypatch, operation):
    """Retain the session selected in review even if Notes has a different cached owner.

    Parameters: review_context - isolated runtime; tmp_path - isolated repository paths;
        monkeypatch - environment isolation; operation - confirmed note action.
    Returns: None.
    """
    print(f"review_context={review_context} tmp_path={tmp_path} monkeypatch={monkeypatch} operation={operation}")
    from src.code_review.models import ReviewSession
    from tests.test_code_review_controller import _Repository, _workspace

    builder, controller, stores, selected, events, jobs = review_context
    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"Demo"}]')
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    builder._review_note_session_provider = lambda _: "sibling-session"
    controller.repository = _Repository(_workspace(tmp_path))
    controller.session_provider = lambda: [
        ReviewSession("selected-session", selected.id, str(tmp_path), "Demo", "codex", 1,
                      "Selected task", source_project_path=str(tmp_path / "Demo"), tmux_name="acc-selected")
    ]
    if operation == "complete":
        controller.open_for_title("Selected task", tmux_name="acc-selected")
    else:
        controller.open_for_title_action("Selected task", operation, tmux_name="acc-selected")
    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
    assert events == []
    controller.handle_key(ecodes.KEY_ENTER)
    if operation == "complete":
        jobs.enqueue.call_args.kwargs["work"](lambda *_: None)
    else:
        controller.close()
    assert [entry.text for entry in stores["in_progress_notes"].read_entries_sorted()] == ["Keep sibling"]
    assert events == [("resolve", "acc-selected"), ("retile", 111), ("kill", "acc-selected"), ("close", 111)]
    print(None)
