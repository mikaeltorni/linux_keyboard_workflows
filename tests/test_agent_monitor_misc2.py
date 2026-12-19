"""Tests for test_agent_monitor: misc2 scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



def test_attention_pulses_ttl(pulses_path):
    record_attention_pulse(
        "pulse-note",
        at=NOW - timedelta(seconds=10),
        pulses_path=pulses_path,
    )
    assert "pulse-note" in active_attention_note_ids(
        now=NOW, ttl_seconds=120, pulses_path=pulses_path
    )
    assert "pulse-note" not in active_attention_note_ids(
        now=NOW, ttl_seconds=5, pulses_path=pulses_path
    )




def test_list_acc_tmux_sessions_filters_prefix():
    names = list_acc_tmux_sessions(lambda: ["phrase_automation", "acc-codex-abc", "shell"])
    assert names == ["acc-codex-abc"]


def test_map_tracker_agents_dead_linked_run_reports_done():
    """A tracker row that lost its turn and tmux backing renders DONE."""
    agents = [
        {
            "phrase_automation_note_id": "done-note",
            "active_turn": False,
            "started_at": (NOW - timedelta(minutes=30)).isoformat(),
            "ended_at": (NOW - timedelta(minutes=2)).isoformat(),
            "kind": "codex",
            "token": "codex-finished",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(agents, tmux_sessions=[], now=NOW)
    assert mapped["done-note"].phase == AgentRunPhase.DONE
    prefix = format_agent_status_prefix(mapped["done-note"], now=NOW)
    assert prefix.startswith("[DONE — ")




def test_map_tracker_agents_recent_inactive_live_shell_stays_running():
    """A recently active shell receives the inactivity grace period."""
    agents = [
        {
            "phrase_automation_note_id": "recent-note",
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-recent",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-recent"],
        tmux_writes={"acc-grok-recent": NOW - timedelta(seconds=30)},
        inactive_done_seconds=120,
        now=NOW,
    )

    assert mapped["recent-note"].phase == AgentRunPhase.RUNNING




def test_map_tracker_agents_active_turn_ignores_inactivity_timeout():
    """A genuinely active turn may think quietly longer than the shell timeout."""
    agents = [
        {
            "phrase_automation_note_id": "thinking-note",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-thinking",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-thinking"],
        tmux_writes={"acc-grok-thinking": NOW - timedelta(minutes=3)},
        inactive_done_seconds=120,
        now=NOW,
    )

    assert mapped["thinking-note"].phase == AgentRunPhase.RUNNING




def test_map_tracker_agents_pane_write_after_pulse_flips_attn_back():
    """A pane write newer than the pulse means the question was answered."""
    pulse_at = NOW - timedelta(seconds=20)
    agent = {
        "phrase_automation_note_id": "n-resume",
        "active_turn": True,
        "active_started_at": (NOW - timedelta(seconds=3)).isoformat(),
        "tmux_name": "acc-codex-resume",
        "kind": "codex",
    }
    stale = map_tracker_agents_to_note_statuses(
        [agent],
        tmux_sessions=["acc-codex-resume"],
        attention_pulse_at={"n-resume": pulse_at},
        tmux_writes={"acc-codex-resume": pulse_at - timedelta(seconds=5)},
        now=NOW,
    )
    assert stale["n-resume"].phase == AgentRunPhase.ATTN
    resumed = map_tracker_agents_to_note_statuses(
        [agent],
        tmux_sessions=["acc-codex-resume"],
        attention_pulse_at={"n-resume": pulse_at},
        tmux_writes={"acc-codex-resume": NOW - timedelta(seconds=2)},
        now=NOW,
    )
    assert resumed["n-resume"].phase == AgentRunPhase.RUNNING




def test_map_tracker_agents_dead_run_ignores_stale_pulse():
    """DONE wins over a leftover attention pulse from the finished run."""
    agents = [
        {
            "phrase_automation_note_id": "n-dead",
            "active_turn": False,
            "ended_at": (NOW - timedelta(seconds=30)).isoformat(),
            "kind": "claude",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=[],
        attention_pulse_at={"n-dead": NOW - timedelta(seconds=45)},
        now=NOW,
    )
    assert mapped["n-dead"].phase == AgentRunPhase.DONE




def test_latest_attention_pulse_at_keeps_newest_per_note(pulses_path):
    older = NOW - timedelta(seconds=90)
    newer = NOW - timedelta(seconds=10)
    record_attention_pulse("n-multi", at=older, pulses_path=pulses_path)
    record_attention_pulse("n-multi", at=newer, pulses_path=pulses_path)
    latest = latest_attention_pulse_at(now=NOW, pulses_path=pulses_path)
    assert latest["n-multi"] == newer




def test_record_attention_pulse_prunes_expired_entries(pulses_path):
    ancient = NOW - timedelta(seconds=PULSE_RETENTION_SECONDS + 60)
    record_attention_pulse("n-old", at=ancient, pulses_path=pulses_path)
    record_attention_pulse("n-new", at=NOW, pulses_path=pulses_path)
    stored = json.loads(pulses_path.read_text(encoding="utf-8"))["pulses"]
    ids = {entry["note_id"] for entry in stored}
    assert ids == {"n-new"}




def test_default_tmux_history_sizes_batches_every_pane(monkeypatch):
    """One tmux call must return history sizes for the whole fleet."""
    from types import SimpleNamespace

    from src.agent_monitor import tmux_activity

    calls: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        return SimpleNamespace(
            returncode=0,
            stdout="acc-a\t10\nacc-a\t42\nacc-b\t7\nmalformed\n\t9\n",
        )

    monkeypatch.setattr(tmux_activity.shutil, "which", lambda _name: "/usr/bin/tmux")
    monkeypatch.setattr(tmux_activity.subprocess, "run", fake_run)

    sizes = tmux_activity.default_tmux_history_sizes()

    assert sizes == {"acc-a": 42, "acc-b": 7}
    assert len(calls) == 1
    assert "list-panes" in calls[0]




# --- shutdown working-session reporting --------------------------------------


def test_working_sessions_uses_the_running_write_threshold():
    """Only panes that wrote inside the RUNNING window count as working.

    Regression: the banner used the live tmux fleet size, so 13 parked windows
    reported "13 agents still working" while two agents were actually busy.
    """
    runner = AgentMonitorRunner()
    now = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)
    threshold = runner._idle_done_threshold_seconds
    tmux_writes = {
        "acc-busy": now,
        "acc-just-inside": now - timedelta(seconds=threshold * 0.9),
        "acc-parked": now - timedelta(seconds=threshold + 60),
    }

    working = runner._working_sessions(tmux_writes, now)

    assert working == {"acc-busy", "acc-just-inside"}




def test_working_sessions_treats_future_writes_as_working():
    """Clock skew must not demote a pane that just wrote."""
    runner = AgentMonitorRunner()
    now = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)

    working = runner._working_sessions({"acc-a": now + timedelta(seconds=5)}, now)

    assert working == {"acc-a"}




def test_working_sessions_empty_when_threshold_disabled():
    """A non-positive threshold disables the RUNNING rule entirely."""
    runner = AgentMonitorRunner()
    runner._idle_done_threshold_seconds = 0
    now = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)

    assert runner._working_sessions({"acc-a": now}, now) == set()
