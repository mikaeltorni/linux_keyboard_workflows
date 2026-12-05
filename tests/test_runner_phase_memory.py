"""Runner-level checks that sticky phases survive a monitor restart.

After a reboot the tmux panes that proved a run was INTERRUPTED/STOPPED/DRAFT
are gone, so the freshly derived status loses that badge. ``AgentMonitorRunner``
journals sticky phases through ``PhaseMemory`` and replays them onto dead runs;
these tests exercise that path end to end through ``poll_once``.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.agent_monitor.runner import AgentMonitorRunner
from src.agent_monitor.status import AgentRunPhase


def _now() -> datetime:
    """Return a fresh aware instant for the poll reference clock."""
    return datetime.now(timezone.utc)


def _write_snapshot(state_dir: Path, note_id: str, phase: str, now: datetime) -> None:
    """Publish an ACC status snapshot naming ``note_id`` in ``phase``.

    Args:
        state_dir: Directory the runner reads the published snapshot from.
        note_id: Note the published status belongs to.
        phase: Phase name as ACC would publish it (e.g. ``"INTERRUPTED"``).
        now: Reference instant used for the snapshot and activity timestamps.
    """
    snapshot = {
        "updated_at": now.isoformat(),
        "by_note_id": {
            note_id: {
                "phase": phase,
                "last_activity_at": (now - timedelta(seconds=9)).isoformat(),
                "run_token": "tok-sticky",
                "kind": "claude",
            }
        },
    }
    (state_dir / "agent_status_snapshot.json").write_text(
        json.dumps(snapshot), encoding="utf-8"
    )


def _runner(state_dir: Path) -> AgentMonitorRunner:
    """Build a runner with no tmux/tracker input beyond the published snapshot."""
    return AgentMonitorRunner(
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        read_handoff_notes=lambda: [],
        list_tmux_sessions=lambda: [],
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _s: None,
        history_size_for=lambda _s: None,
        state_dir=state_dir,
        poll_seconds=0.2,
    )


def test_sticky_phase_survives_runner_restart(tmp_path: Path, monkeypatch):
    """A remembered INTERRUPTED badge is replayed after the monitor restarts."""
    journal = tmp_path / "agent-phase-memory.json"
    monkeypatch.setattr(
        "src.agent_monitor.phase_memory.default_phase_memory_path", lambda: journal
    )
    now = _now()
    note_id = "note-sticky"

    _write_snapshot(tmp_path, note_id, "INTERRUPTED", now)
    first = _runner(tmp_path)
    assert first.poll_once(now=now)[note_id].phase is AgentRunPhase.INTERRUPTED
    assert journal.exists()

    # Reboot: the pane is gone, so ACC now publishes a plain DONE for the run.
    later = now + timedelta(minutes=5)
    _write_snapshot(tmp_path, note_id, "DONE", later)
    second = _runner(tmp_path)
    assert second.poll_once(now=later)[note_id].phase is AgentRunPhase.INTERRUPTED


def test_sticky_phase_is_dropped_for_a_new_run(tmp_path: Path, monkeypatch):
    """A different run token clears the memory instead of mislabeling the run."""
    journal = tmp_path / "agent-phase-memory.json"
    monkeypatch.setattr(
        "src.agent_monitor.phase_memory.default_phase_memory_path", lambda: journal
    )
    now = _now()
    note_id = "note-restarted"

    _write_snapshot(tmp_path, note_id, "STOPPED", now)
    assert _runner(tmp_path).poll_once(now=now)[note_id].phase is AgentRunPhase.STOPPED

    later = now + timedelta(minutes=5)
    snapshot = {
        "updated_at": later.isoformat(),
        "by_note_id": {
            note_id: {
                "phase": "RUNNING",
                "last_activity_at": later.isoformat(),
                "run_token": "tok-fresh",
                "kind": "claude",
            }
        },
    }
    (tmp_path / "agent_status_snapshot.json").write_text(
        json.dumps(snapshot), encoding="utf-8"
    )
    assert _runner(tmp_path).poll_once(now=later)[note_id].phase is AgentRunPhase.RUNNING
