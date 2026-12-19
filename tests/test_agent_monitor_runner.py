"""Tests for test_agent_monitor: runner scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



def test_runner_records_live_model_changes_once_and_exposes_note_model():
    """A live pane model is persisted only when it first changes."""
    note_id = "model-note"
    registry = [
        {
            "id": "session-1",
            "kind": "codex",
            "tmux_name": "acc-codex-demo",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": note_id,
            },
        }
    ]
    pane = {"value": "gpt-6-astra xhigh · ~/projects/demo · Context 80% left"}
    recorded: list[tuple[str, str]] = []

    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-codex-demo"],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: registry,
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _session: pane["value"],
        history_size_for=lambda _session: 1,
        record_observed_model=lambda session, model: recorded.append((session, model)) or True,
        logger=MagicMock(),
    )

    runner.poll_once(now=NOW)
    runner.poll_once(now=NOW + timedelta(seconds=1))
    assert runner.get_live_model(note_id) == "gpt-6-astra"
    assert recorded == [("acc-codex-demo", "gpt-6-astra")]

    pane["value"] = "gpt-5.5 high · ~/projects/demo · Context 80% left"
    runner.poll_once(now=NOW + timedelta(seconds=2))
    assert runner.get_live_model(note_id) == "gpt-5.5"
    assert recorded == [
        ("acc-codex-demo", "gpt-6-astra"),
        ("acc-codex-demo", "gpt-5.5"),
    ]




def test_runner_records_openrouter_and_opencode_models_from_acc_session_names():
    records = []
    panes = {
        "acc-openrouter-demo": "tencent/hy3:free high · ~/projects/demo · Context 80% left",
        "acc-opencode-demo": "┃ Build · GLM-5.2 OpenCode Go · high",
    }
    registry = [
        {
            "id": "oa-1",
            "kind": "openrouter",
            "tmux_name": "acc-openrouter-demo",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "oa-note"},
        },
        {
            "id": "oca-1",
            "kind": "opencode",
            "tmux_name": "acc-opencode-demo",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "oca-note"},
        },
    ]
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: list(panes),
        read_state=lambda: {"agents": {}},
        read_registry=lambda: registry,
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda session: panes[session],
        history_size_for=lambda _session: 1,
        record_observed_model=lambda session, model: records.append((session, model)) or True,
        logger=MagicMock(),
    )

    runner.poll_once(now=NOW)

    assert records == [
        ("acc-opencode-demo", "opencode-go/glm-5.2"),
        ("acc-openrouter-demo", "tencent/hy3:free"),
    ]
    assert runner.get_live_model("oa-note") == "tencent/hy3:free"
    assert runner.get_live_model("oca-note") == "opencode-go/glm-5.2"




def test_runner_does_not_infer_completion_when_linked_console_disappears(tmp_path):
    """A vanished console must not complete, forward, or otherwise mutate a task."""
    from src.notes.notes_store import NotesStore

    notes_file = tmp_path / "notes.json"
    in_progress_store = NotesStore(path=notes_file, collection="in_progress_notes")
    in_progress_store.add("task")
    note_id = in_progress_store.read_entries_sorted()[0].id
    started = {
        "agents": {
            "run-1": {
                "token": "run-1",
                "kind": "codex",
                "phrase_automation_note_id": note_id,
                "phrase_automation_notes_file": str(notes_file),
                "active_turn": True,
                "active_started_at": NOW.isoformat(),
            }
        }
    }
    state_reads = [started, {"agents": {}}]
    changes: list[int] = []

    def read_state():
        return state_reads.pop(0) if state_reads else {"agents": {}}

    runner = AgentMonitorRunner(
        on_change=lambda: changes.append(1),
        list_tmux_sessions=lambda: [],
        read_state=read_state,
        read_registry=lambda: [],
        logger=MagicMock(),
    )
    runner.poll_once(now=NOW)
    assert runner.get_status(note_id).phase == AgentRunPhase.RUNNING
    runner.poll_once(now=NOW + timedelta(seconds=2))
    assert runner.get_status(note_id) is None
    assert runner.snapshot_prefixes() == {}
    assert changes, "monitor should notify overlay on status change"
    assert in_progress_store.read_newest_first() == ["task"]




def test_runner_restores_rebooted_inactive_bookmark_as_done_on_initial_poll():
    """The first post-reboot poll restores a persisted bookmark as DONE."""
    note_id = "note-rebooted"
    registry = [
        {
            "id": "session-rebooted",
            "kind": "codex",
            "tmux_name": "acc-codex-rebooted",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": note_id,
            },
        }
    ]
    logger = MagicMock()

    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: [],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: registry,
        logger=logger,
    )

    runner.poll_once(now=NOW)

    status = runner.get_status(note_id)
    assert status is not None
    assert status.phase == AgentRunPhase.DONE
    assert runner.snapshot_prefixes()[note_id].startswith("[DONE — ")
    assert runner.get_attachable_session_id(note_id) == "session-rebooted"
    assert any(
        call.args == ("agent_monitor/runner.py:status_phase_changed",)
        and call.kwargs.get("note_id") == note_id
        and call.kwargs.get("phase") == "DONE"
        for call in logger.info.call_args_list
    )




def test_runner_arms_shutdown_after_agent_pane_goes_quiet():
    """The monitor folds live panes into the controller and powers off once idle."""
    from src.agent_monitor.auto_shutdown import AutoShutdownConfig, AutoShutdownController

    pane = {"value": "agent line 1"}
    fired: list[bool] = []
    controller = AutoShutdownController(
        AutoShutdownConfig(idle_seconds=100.0, arm_on_start=True),
        trigger=lambda: fired.append(True),
        logger=MagicMock(),
    )
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-codex-quiet"],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _session: pane["value"],
        history_size_for=lambda _session: 1,
        auto_shutdown=controller,
        logger=MagicMock(),
    )

    # Establish the fingerprint, then register a genuine write.
    runner.poll_once(now=NOW)
    pane["value"] = "agent line 2"
    runner.poll_once(now=NOW + timedelta(seconds=1))
    # Pane now stays constant (agent stopped printing).
    runner.poll_once(now=NOW + timedelta(seconds=90))
    assert fired == []
    runner.poll_once(now=NOW + timedelta(seconds=101))
    assert fired == [True]
    assert controller.has_fired is True




def test_runner_without_controller_does_not_shutdown():
    """A ``None`` controller keeps the monitor entirely free of shutdown behavior."""
    pane = {"value": "line"}
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-codex-quiet"],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _session: pane["value"],
        history_size_for=lambda _session: 1,
        logger=MagicMock(),
    )
    # Should complete polls without error and never attempt a shutdown.
    runner.poll_once(now=NOW)
    runner.poll_once(now=NOW + timedelta(seconds=500))
