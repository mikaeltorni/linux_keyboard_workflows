"""Finish the reported counted-title session after its tracker record expires."""

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from evdev import ecodes

from src.agent_monitor.handoff_notes import HandoffNote
from src.agent_monitor.runner import AgentMonitorRunner
from src.code_review.sessions import build_review_sessions, match_note_ids_for_agent_title
from src.notes.agent_title import split_acc_title
from tests.test_review_session_cleanup import review_context

TITLE = "Restore cursor pointer - linux_window_selection_indicator_fix-restore-pointer ·2"
WORKTREE = "/home/mk/projects/.worktrees/linux_window_selection_indicator/linux_window_selection_indicator_fix-restore-pointer"


@pytest.fixture
def restored_review(review_context, tmp_path, monkeypatch):
    """Wire a real monitor and completion builder to temporary notes and fake panes.

    Parameters: review_context - isolated runtime wiring; tmp_path - scratch root;
        monkeypatch - dependency injector.
    Returns: controller, monitor, stores, selected note, cleanup events, jobs, state and registry.
    """
    print(f"review_context={review_context} tmp_path={tmp_path} monkeypatch={monkeypatch}")
    builder, controller, stores, selected, events, jobs = review_context
    stores["in_progress_notes"].update_agent_task_by_id(selected.id, "Restore cursor pointer - no worktree")
    registry = [{
        "id": "selected-session", "kind": "codex", "project_name": "Installation scripts",
        "project_path": "/home/mk/projects/installation_scripts", "tmux_name": "acc-selected",
        "summary": "Restore cursor pointer", "launch_command": ["codex", "/goal Selected task"],
        "runtime_session_id": "01a12073-d1aa-7ee3-8668-35e6dc0d075c", "launch_env": {},
    }]
    state = {"agents": {}}
    live = ["acc-selected"]
    handoff = HandoffNote(selected.id, str(stores["in_progress_notes"].path),
                          "/home/mk/projects/installation_scripts", "Selected task",
                          "Restore cursor pointer - no worktree")
    monitor = AgentMonitorRunner(
        state_dir=tmp_path / "tracker", logger=MagicMock(), phase_memory=MagicMock(),
        list_tmux_sessions=lambda: list(live), list_tmux_window_titles=lambda: {"acc-selected": TITLE},
        list_tmux_session_starts=lambda: {}, read_state=lambda: state,
        read_registry=lambda: registry, read_handoff_notes=lambda: [handoff],
        capture_pane_tail=lambda _name: "Goal achieved\n› Ask Codex to do anything\n",
        history_size_for=lambda _name: 1, record_observed_model=lambda *args: True,
    )
    monitor._review_worktree_resolver.resolve = MagicMock(return_value=WORKTREE)
    builder._review_note_session_provider = monitor.get_attachable_session_id
    builder._review_live_title_note_matcher = monitor.note_ids_for_window_title
    controller.set_session_provider(monitor.get_review_sessions)
    controller._vibe_project_provider = lambda: {"installation_scripts"}
    result = controller, monitor, stores, selected, events, jobs, state, registry, live
    print(result)
    return result


@pytest.mark.parametrize("tracker_present", [False, True])
def test_reported_hotkey_confirms_done_and_closes_only_its_session(restored_review, tracker_present):
    """Drive focused completion through monitor recovery, confirmation and the real Done move.

    Parameters: restored_review - isolated runtime; tracker_present - retain or expire tracker row.
    Returns: None.
    """
    print(f"restored_review={restored_review} tracker_present={tracker_present}")
    controller, monitor, stores, selected, events, jobs, state, _registry, _live = restored_review
    if tracker_present:
        state["agents"]["target"] = {
            "token": "target", "kind": "codex", "project_path": "/home/mk/projects/installation_scripts",
            "active_turn": False, "phrase_automation_note_id": "",
        }
    before = stores["in_progress_notes"].read_entries_sorted()
    monitor.poll_once(now=datetime(2026, 10, 9, 18, 38, tzinfo=timezone.utc))
    assert monitor.get_attachable_session_id(selected.id) == "selected-session"
    sessions = monitor.get_review_sessions()
    assert [(s.note_id, s.project_path) for s in sessions] == [(selected.id, WORKTREE)]
    controller.open_for_title(TITLE)
    assert controller.pending_vibe_complete == (selected.id,)
    assert stores["in_progress_notes"].read_entries_sorted() == before
    assert events == []
    jobs.enqueue.assert_not_called()
    controller.handle_key(ecodes.KEY_ENTER)
    jobs.enqueue.assert_called_once()
    assert stores["in_progress_notes"].read_entries_sorted() == before
    assert events == []
    jobs.enqueue.call_args.kwargs["work"](lambda percent, message: None)
    assert [n.id for n in stores["done_notes"].read_entries_sorted()] == [selected.id]
    assert [n.text for n in stores["in_progress_notes"].read_entries_sorted()] == ["Keep sibling"]
    assert events == [("resolve", "acc-selected"), ("kill", "acc-selected"), ("close", 111)]
    assert list((stores["done_notes"].path.parent / "backups").glob("notes-*.json"))
    print(None)


@pytest.mark.parametrize("rejected", ["cancel", "unrelated", "nonlive", "duplicate-prompt"])
def test_restored_completion_rejects_without_note_or_session_changes(restored_review, rejected):
    """Keep populated notes and both panes unchanged on unsafe or cancelled completion.

    Parameters: restored_review - isolated runtime; rejected - rejection class.
    Returns: None.
    """
    print(f"restored_review={restored_review} rejected={rejected}")
    controller, monitor, stores, selected, events, jobs, _state, registry, live = restored_review
    if rejected == "nonlive":
        live.clear()
    elif rejected == "duplicate-prompt":
        registry.append({**registry[0], "id": "other-session", "tmux_name": "acc-other"})
        live.append("acc-other")
    before = stores["in_progress_notes"].read_entries_sorted()
    monitor.poll_once(now=datetime(2026, 10, 9, 18, 38, tzinfo=timezone.utc))
    controller.open_for_title("Unrelated shell" if rejected == "unrelated" else TITLE)
    if rejected == "cancel":
        assert controller.pending_vibe_complete == (selected.id,)
        controller.handle_key(ecodes.KEY_ESC)
    else:
        if rejected != "unrelated":
            assert monitor.get_review_sessions() == []
        controller.handle_key(ecodes.KEY_ENTER)
    assert stores["in_progress_notes"].read_entries_sorted() == before
    assert stores["done_notes"].read_entries_sorted() == []
    assert events == []
    jobs.enqueue.assert_not_called()
    controller.close()
    print(None)


@pytest.mark.parametrize("title", [TITLE, TITLE + " [↑1 ↓2]", TITLE.replace(" ·2", " ·17"),
                                   "Restore cursor pointer - installation_scripts - no worktree ·2"])
def test_counted_title_matches_saved_note_summary(title):
    """Ignore only ACC's trailing count badge when recovering the persisted summary.

    Parameters: title - counted current or legacy ACC title.
    Returns: None.
    """
    print(f"title={title}")
    parts = split_acc_title(title)
    assert parts is not None and parts[0] == "Restore cursor pointer"
    assert match_note_ids_for_agent_title([("target", "Restore cursor pointer - no worktree")], title) == ["target"]
    assert match_note_ids_for_agent_title([("other", "Different task - no worktree")], title) == []
    print(None)


@pytest.mark.parametrize("case", ["live", "nonlive", "completed-note", "shared-session", "duplicate-id"])
def test_registry_fallback_requires_one_live_in_progress_owner(case):
    """Reject stale or conflicting cached ownership while retaining a valid live note.

    Parameters: case - independently seeded registry ownership class.
    Returns: None.
    """
    print(f"case={case}")
    rows = [{"id": "session", "kind": "codex", "project_path": "/repo", "tmux_name": "live", "summary": "Task"}]
    owners = {"note": "session"}
    current = {"note", "sibling"}
    if case == "completed-note":
        current.remove("note")
    elif case == "shared-session":
        owners["sibling"] = "session"
    elif case == "duplicate-id":
        rows.append({**rows[0], "tmux_name": "other"})
    sessions = build_review_sessions([], registry=rows,
        tmux_sessions=[] if case == "nonlive" else ["live", "other"],
        in_progress_note_ids=current, note_session_ids=owners)
    assert [(item.note_id, item.source_project_path) for item in sessions] == ([('note', '/repo')] if case == 'live' else [])
    assert owners == ({"note": "session", "sibling": "session"} if case == "shared-session" else {"note": "session"})
    assert len(rows) == (2 if case == "duplicate-id" else 1)
    print(None)


@pytest.mark.parametrize("title", ["", "bash", "Ordinary prose - random-slug ·2",
    "Restore cursor pointer - linux_window_selection_indicator_fix-restore-pointer ·two"])
def test_count_badge_does_not_authorize_non_acc_titles(title):
    """Retain title-shape rejection when a count is absent or malformed.

    Parameters: title - blank, shell, prose or malformed ACC candidate.
    Returns: None.
    """
    print(f"title={title}")
    assert split_acc_title(title) is None
    print(None)


def test_first_poll_publishes_review_scope_before_ready(restored_review, monkeypatch):
    """Expose the exact edited checkout when the startup barrier releases.

    Parameters: restored_review - isolated live session; monkeypatch - ACC snapshot substitute.
    Returns: None.
    """
    print(f"restored_review={restored_review} monkeypatch={monkeypatch}")
    import threading
    from src.agent_monitor import runner

    controller, monitor, *_ = restored_review
    snapshot = {"entries": [{"tmux_name": "acc-selected", "review_worktrees": [WORKTREE]}]}
    monkeypatch.setattr(runner, "read_published_snapshot", lambda path: snapshot)
    monkeypatch.setattr(runner, "snapshot_is_fresh", lambda data: True)
    ready = threading.Event()
    controller.review_sessions_ready = monitor.review_sessions_ready = ready
    assert controller.session_provider() == []
    monitor.poll_once()
    assert ready.is_set()
    assert [(s.tmux_name, s.review_worktrees) for s in controller.session_provider()] == [
        ("acc-selected", (WORKTREE,))
    ]
    print(None)


@pytest.mark.parametrize("snapshot_state", ["missing", "stale", "duplicate"])
def test_unavailable_review_scope_never_auto_completes(restored_review, monkeypatch, snapshot_state):
    """Keep the live note and pane when ACC cannot identify one fresh scope.

    Parameters: restored_review - isolated monitor and reviewer; monkeypatch - snapshot overrides;
        snapshot_state - reason the session's scope cannot be trusted.
    Returns: None.
    """
    print(f"restored_review=<isolated> monkeypatch={monkeypatch} snapshot_state={snapshot_state}")
    from src.agent_monitor import runner

    controller, monitor, stores, selected, events, jobs, *_ = restored_review
    controller._vibe_project_provider = lambda: set()
    row = {"tmux_name": "acc-selected", "review_worktrees": [WORKTREE]}
    entries = {"missing": [], "stale": [row], "duplicate": [row, row]}[snapshot_state]
    monkeypatch.setattr(runner, "read_published_snapshot", lambda path: {"entries": entries})
    monkeypatch.setattr(runner, "snapshot_is_fresh", lambda data: snapshot_state != "stale")
    monitor.poll_once()
    controller.open_for_note(selected.id)
    jobs.enqueue.assert_not_called()
    assert controller.pending_completion is not None
    controller.handle_key(ecodes.KEY_ESC)
    assert not controller.active
    assert events == []
    assert stores["done_notes"].read_entries_sorted() == []
    assert selected.id in {entry.id for entry in stores["in_progress_notes"].read_entries_sorted()}
    print(None)
