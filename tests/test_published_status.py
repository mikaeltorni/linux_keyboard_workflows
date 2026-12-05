"""Tests that PA consumes ACC-published agent status for badges."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import src.agent_monitor.published_status as published_module
from src.agent_monitor.published_status import (
    load_published_note_statuses,
    merge_published_statuses,
    statuses_from_published_snapshot,
)
from src.agent_monitor.phase_memory import PhaseMemory
from src.agent_monitor.runner import AgentMonitorRunner
from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
from src.agent_monitor.status_prefix import (
    format_agent_status_badge,
    format_agent_status_badge_parts,
    format_agent_status_prefix,
)


def test_queued_reset_badge_inherits_acc_deadline():
    """A linked note uses ACC's timer and never derives its own quota state."""
    now = datetime(2026, 9, 27, 10, 0, tzinfo=timezone.utc)
    snapshot = {"by_note_id": {"note-1": {
        "phase": "STOPPED", "last_activity_at": now.isoformat(),
        "queued_reset_at": (now + timedelta(minutes=82)).isoformat(),
        "run_token": "queued", "kind": "codex",
    }}}
    status = statuses_from_published_snapshot(snapshot, now=now)["note-1"]
    assert format_agent_status_prefix(status, now=now).startswith("[-1:22:00 STOPPED")
    assert format_agent_status_badge_parts(status, now=now)[0] == "-1:22:00"


def _now() -> datetime:
    return datetime(2026, 7, 23, 12, 0, 0, tzinfo=timezone.utc)


def test_statuses_from_published_snapshot_representative_phases():
    """Check the public task clock behavior.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    now = _now()
    snapshot = {
        "updated_at": now.isoformat(),
        "by_note_id": {
            "n-run": {
                "phase": "RUNNING",
                "last_activity_at": (now - timedelta(seconds=2)).isoformat(),
                "run_token": "tok-run",
                "kind": "codex",
            },
            "n-done": {
                "phase": "DONE",
                "last_activity_at": (now - timedelta(minutes=1)).isoformat(),
                "run_token": "tok-done",
                "kind": "claude",
            },
            "n-stopped": {
                "phase": "STOPPED",
                "last_activity_at": now.isoformat(),
                "run_token": "tok-stop",
                "kind": "grok",
            },
            "n-draft": {
                "phase": "DRAFT",
                "last_activity_at": (now - timedelta(seconds=5)).isoformat(),
            },
            "n-attn": {
                "phase": "ATTN",
                "last_activity_at": now.isoformat(),
            },
        },
    }
    statuses = statuses_from_published_snapshot(snapshot, now=now)
    assert statuses["n-run"].phase == AgentRunPhase.RUNNING
    assert statuses["n-done"].phase == AgentRunPhase.DONE
    assert statuses["n-stopped"].phase == AgentRunPhase.STOPPED
    assert statuses["n-draft"].phase == AgentRunPhase.DRAFT
    assert statuses["n-attn"].phase == AgentRunPhase.ATTN
    # Badge/prefix observables use the published phase + elapsed activity.
    prefix = format_agent_status_prefix(statuses["n-run"], now=now)
    assert prefix.startswith("[--:-- — ")
    badge = format_agent_status_badge(statuses["n-done"], now=now)
    assert badge is not None
    assert badge[1] == "DONE"
    assert badge[0].startswith("DONE — ")
    print(None)


def test_load_published_note_statuses_reads_fresh_snapshot(tmp_path: Path):
    now = _now()
    path = tmp_path / "agent_status_snapshot.json"
    path.write_text(
        json.dumps(
            {
                "updated_at": now.isoformat(),
                "by_note_id": {
                    "note-a": {
                        "phase": "RUNNING",
                        "last_activity_at": now.isoformat(),
                        "run_token": "t1",
                        "kind": "codex",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    loaded = load_published_note_statuses(
        path=path, now=now, max_age_seconds=30.0
    )
    assert loaded["note-a"].phase == AgentRunPhase.RUNNING
    assert loaded["note-a"].run_token == "t1"


def test_load_published_note_statuses_rejects_stale(tmp_path: Path):
    now = _now()
    path = tmp_path / "agent_status_snapshot.json"
    path.write_text(
        json.dumps(
            {
                "updated_at": (now - timedelta(seconds=120)).isoformat(),
                "by_note_id": {
                    "note-a": {
                        "phase": "RUNNING",
                        "last_activity_at": now.isoformat(),
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    assert (
        load_published_note_statuses(path=path, now=now, max_age_seconds=30.0)
        == {}
    )


def test_merge_published_statuses_prefers_acc():
    now = _now()
    local = {
        "n1": AgentRunStatus(
            phase=AgentRunPhase.RUNNING,
            last_activity_at=now,
            run_token="local",
        ),
        "n2": AgentRunStatus(
            phase=AgentRunPhase.DONE,
            last_activity_at=now,
        ),
    }
    published = {
        "n1": AgentRunStatus(
            phase=AgentRunPhase.STOPPED,
            last_activity_at=now,
            run_token="acc",
        ),
    }
    merged = merge_published_statuses(local, published)
    assert merged["n1"].phase == AgentRunPhase.STOPPED
    assert merged["n1"].run_token == "acc"
    assert merged["n2"].phase == AgentRunPhase.DONE


def test_live_acc_entry_wins_over_stale_done_by_note_id():
    """A live ACC run is not shown as DONE when by_note_id is a stale idle row."""
    now = _now()
    started = now - timedelta(minutes=12, seconds=34)
    snapshot = {
        "updated_at": now.isoformat(),
        "by_note_id": {
            "note-rename": {
                "phase": "DONE",
                "last_activity_at": (now - timedelta(minutes=30)).isoformat(),
                "run_token": "dead",
                "kind": "codex",
                "tmux_name": "",
                "run_active": False,
                "run_started_at": "",
            }
        },
        "entries": [
            {
                "note_id": "note-rename",
                "phase": "RUNNING",
                "last_activity_at": now.isoformat(),
                "run_token": "live",
                "kind": "codex",
                "tmux_name": "acc-codex-934ea9aef33e",
                "run_active": True,
                "run_started_at": started.isoformat(),
            }
        ],
    }
    statuses = statuses_from_published_snapshot(snapshot, now=now)
    status = statuses["note-rename"]
    assert status.phase == AgentRunPhase.RUNNING
    assert status.run_started_at == started
    badge = format_agent_status_badge(status, now=now)
    assert badge is not None
    assert badge[1] == "RUNNING"
    assert "DONE" not in badge[0]


def test_merge_published_live_run_does_not_keep_local_done():
    """Consuming a fresh ACC RUNNING snapshot does not leave a local DONE badge."""
    now = _now()
    started = now - timedelta(minutes=3)
    local = {
        "n-live": AgentRunStatus(
            phase=AgentRunPhase.DONE,
            last_activity_at=now - timedelta(minutes=10),
            run_token="local",
        )
    }
    published = {
        "n-live": AgentRunStatus(
            phase=AgentRunPhase.RUNNING,
            last_activity_at=now,
            run_token="acc",
            run_started_at=started,
        )
    }
    merged = merge_published_statuses(local, published)
    assert merged["n-live"].phase == AgentRunPhase.RUNNING
    assert merged["n-live"].run_started_at == started
    badge = format_agent_status_badge(merged["n-live"], now=now)
    assert badge is not None
    assert "DONE" not in badge[0]


def test_agent_monitor_runner_consumes_published_status_without_outline_io(
    tmp_path: Path,
):
    """poll_once uses ACC snapshot for badges and never calls outline sync."""
    now = _now()
    note_id = "note-published"
    snapshot = {
        "updated_at": now.isoformat(),
        "by_note_id": {
            note_id: {
                "phase": "DONE",
                "last_activity_at": (now - timedelta(seconds=12)).isoformat(),
                "run_token": "tok-pub",
                "kind": "codex",
            }
        },
    }
    (tmp_path / "agent_status_snapshot.json").write_text(
        json.dumps(snapshot), encoding="utf-8"
    )

    class _Outline:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        def sync(self, **kwargs):
            self.calls.append(kwargs)
            return {}

    outline = _Outline()
    runner = AgentMonitorRunner(
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        read_handoff_notes=lambda: [],
        list_tmux_sessions=lambda: [],
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _s: None,
        history_size_for=lambda _s: None,
        outline_sync=outline,
        state_dir=tmp_path,
        poll_seconds=0.2,
    )
    mapped = runner.poll_once(now=now)
    assert note_id in mapped
    assert mapped[note_id].phase == AgentRunPhase.DONE
    prefix = runner.snapshot_prefixes()[note_id]
    assert prefix.startswith("[DONE — ")
    # PA must not own outline apply I/O (ACC does).
    assert outline.calls == []


def test_runner_accepts_acc_snapshot_published_during_tmux_probe(tmp_path: Path):
    """A snapshot written after poll start remains fresh when PA reads it."""
    note_id = "note-live"
    snapshot_path = tmp_path / "agent_status_snapshot.json"

    def publish_during_probe() -> list[str]:
        time.sleep(0.01)
        published_at = datetime.now(timezone.utc)
        snapshot_path.write_text(
            json.dumps(
                {
                    "updated_at": published_at.isoformat(),
                    "by_note_id": {
                        note_id: {
                            "phase": "RUNNING",
                            "run_active": True,
                            "run_started_at": (published_at - timedelta(minutes=2)).isoformat(),
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        return []

    runner = AgentMonitorRunner(
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        read_handoff_notes=lambda: [],
        list_tmux_sessions=publish_during_probe,
        list_tmux_window_titles=lambda: {},
        state_dir=tmp_path,
        phase_memory=PhaseMemory(path=tmp_path / "phase-memory.json"),
    )

    mapped = runner.poll_once()

    assert mapped[note_id].phase is AgentRunPhase.RUNNING
    assert mapped[note_id].run_started_at is not None


def test_runner_accepts_acc_snapshot_updated_during_file_read(tmp_path: Path, monkeypatch):
    """The freshness clock is sampled after ACC's snapshot has been read."""
    note_id = "note-read-race"

    def read_new_snapshot(_path):
        time.sleep(0.01)
        published_at = datetime.now(timezone.utc)
        return {
            "updated_at": published_at.isoformat(),
            "by_note_id": {
                note_id: {
                    "phase": "RUNNING",
                    "run_active": True,
                    "run_started_at": (published_at - timedelta(seconds=3)).isoformat(),
                }
            },
        }

    monkeypatch.setattr(published_module, "read_published_snapshot", read_new_snapshot)
    runner = AgentMonitorRunner(
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        read_handoff_notes=lambda: [],
        list_tmux_sessions=lambda: [],
        list_tmux_window_titles=lambda: {},
        state_dir=tmp_path,
        phase_memory=PhaseMemory(path=tmp_path / "phase-memory.json"),
    )

    mapped = runner.poll_once()

    assert mapped[note_id].phase is AgentRunPhase.RUNNING
    assert mapped[note_id].run_started_at is not None


def test_runner_keeps_last_acc_run_during_brief_publication_gap(tmp_path: Path):
    """A missing ACC publication cannot briefly transfer the run to local fallback."""
    now = _now()
    started = now - timedelta(minutes=2)
    snapshot_path = tmp_path / "agent_status_snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "updated_at": now.isoformat(),
                "by_note_id": {
                    "owner": {
                        "phase": "RUNNING",
                        "run_active": True,
                        "run_started_at": started.isoformat(),
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    runner = AgentMonitorRunner(
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        read_handoff_notes=lambda: [],
        list_tmux_sessions=lambda: [],
        list_tmux_window_titles=lambda: {},
        state_dir=tmp_path,
        phase_memory=PhaseMemory(path=tmp_path / "phase-memory.json"),
    )

    assert runner.poll_once(now=now)["owner"].phase is AgentRunPhase.RUNNING
    snapshot_path.unlink()
    assert runner.poll_once(now=now + timedelta(seconds=5))["owner"].phase is AgentRunPhase.RUNNING
    assert "owner" not in runner.poll_once(now=now + timedelta(seconds=16))


def test_published_owner_prevents_shared_session_alias_timer():
    """A pane linked to two notes only times the note ACC owns."""
    now = _now()
    started = now - timedelta(minutes=3)
    local = {
        "owner": AgentRunStatus(AgentRunPhase.DONE, now),
        "alias": AgentRunStatus(AgentRunPhase.RUNNING, now, run_started_at=started),
        "separate": AgentRunStatus(AgentRunPhase.RUNNING, now, run_started_at=started),
    }
    published = {
        "owner": AgentRunStatus(AgentRunPhase.RUNNING, now, run_started_at=started)
    }

    merged = merge_published_statuses(
        local,
        published,
        session_by_note={
            "owner": "acc-codex-shared",
            "alias": "acc-codex-shared",
            "separate": "acc-codex-other",
        },
    )

    assert merged["owner"].phase is AgentRunPhase.RUNNING
    assert merged["owner"].run_started_at == started
    assert merged["alias"].phase is AgentRunPhase.DONE
    assert merged["alias"].run_started_at is None
    assert merged["separate"].phase is AgentRunPhase.RUNNING


def test_published_idle_owner_prevents_shared_session_alias_draft():
    """A draft in one pane belongs only to ACC's indexed note."""
    now = _now()
    local = {
        "owner": AgentRunStatus(AgentRunPhase.DRAFT, now),
        "alias": AgentRunStatus(AgentRunPhase.DRAFT, now),
        "separate": AgentRunStatus(AgentRunPhase.DRAFT, now),
    }
    published = {"owner": AgentRunStatus(AgentRunPhase.DONE, now)}

    merged = merge_published_statuses(
        local,
        published,
        session_by_note={
            "owner": "acc-codex-shared",
            "alias": "acc-codex-shared",
            "separate": "acc-codex-other",
        },
    )

    assert merged["owner"].phase is AgentRunPhase.DONE
    assert merged["alias"].phase is AgentRunPhase.DONE
    assert merged["separate"].phase is AgentRunPhase.DRAFT


def test_fresh_acc_live_snapshot_does_not_leave_note_done():
    """A run ACC treats as live must not keep a local DONE badge."""
    now = _now()
    started = now - timedelta(minutes=12, seconds=34)
    note_id = "8a394176-c2fa-452a-9481-4c04a49e60d3"
    local = {
        note_id: AgentRunStatus(
            phase=AgentRunPhase.DONE,
            last_activity_at=now - timedelta(seconds=30),
        )
    }
    published = statuses_from_published_snapshot(
        {
            "updated_at": now.isoformat(),
            "by_note_id": {
                note_id: {
                    "phase": "DONE",
                    "run_active": True,
                    "run_started_at": started.isoformat(),
                    "last_activity_at": now.isoformat(),
                    "run_token": "tok-rename",
                    "kind": "grok",
                }
            },
        },
        now=now,
    )
    merged = merge_published_statuses(local, published)

    assert merged[note_id].phase == AgentRunPhase.RUNNING
    assert merged[note_id].run_started_at == started
    badge = format_agent_status_badge(merged[note_id], now=now)
    assert badge is not None
    text, phase = badge
    assert phase == "RUNNING"
    assert "DONE" not in text
    assert "RUNNING" not in text
    assert text.startswith("12:34")


def test_runner_prefers_live_acc_entry_over_stale_done_by_note_id(tmp_path: Path):
    """poll_once consumes ACC's live run instead of a stale DONE by_note_id row."""
    now = _now()
    note_id = "note-rename"
    started = now - timedelta(minutes=12, seconds=34)
    snapshot = {
        "updated_at": now.isoformat(),
        "by_note_id": {
            note_id: {
                "phase": "DONE",
                "last_activity_at": (now - timedelta(minutes=30)).isoformat(),
                "run_token": "dead",
                "kind": "codex",
                "tmux_name": "",
                "run_active": False,
                "run_started_at": "",
            }
        },
        "entries": [
            {
                "note_id": note_id,
                "phase": "RUNNING",
                "last_activity_at": now.isoformat(),
                "run_token": "live",
                "kind": "codex",
                "tmux_name": "acc-codex-934ea9aef33e",
                "run_active": True,
                "run_started_at": started.isoformat(),
            }
        ],
    }
    (tmp_path / "agent_status_snapshot.json").write_text(
        json.dumps(snapshot), encoding="utf-8"
    )
    runner = AgentMonitorRunner(
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        read_handoff_notes=lambda: [],
        list_tmux_sessions=lambda: ["acc-codex-934ea9aef33e"],
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _s: None,
        history_size_for=lambda _s: None,
        state_dir=tmp_path,
        poll_seconds=0.2,
    )
    mapped = runner.poll_once(now=now)
    assert mapped[note_id].phase == AgentRunPhase.RUNNING
    prefix = runner.snapshot_prefixes()[note_id]
    assert "DONE" not in prefix
    assert "RUNNING" not in prefix
    assert mapped[note_id].run_started_at == started
