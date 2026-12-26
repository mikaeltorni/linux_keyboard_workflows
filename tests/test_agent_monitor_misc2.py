"""Tests for test_agent_monitor: misc2 scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import DEFAULT_IDLE_DONE_THRESHOLD_SECONDS, TmuxPaneActivityState, make_runner, map_tracker_agents_to_note_statuses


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


# --- shutdown working-session reporting --------------------------------------


def test_working_sessions_uses_the_running_write_threshold() -> None:
    """Only panes that wrote inside the RUNNING window count as working.

    Regression: the banner used the live tmux fleet size, so 13 parked windows
    reported "13 agents still working" while two agents were actually busy.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    now = datetime(2026, 8, 3, 0, 12, tzinfo=timezone.utc)
    threshold = DEFAULT_IDLE_DONE_THRESHOLD_SECONDS
    state = TmuxPaneActivityState()
    texts = {"acc-busy": "a", "acc-just-inside": "a", "acc-parked": "a"}
    for name, age in ((None, 90), ("acc-parked", 60), ("acc-just-inside", threshold * 0.9), ("acc-busy", 0)):
        if name:
            texts[name] = "new output"
        report = state.look(texts, now - timedelta(seconds=age))
    assert report["working"] == ["acc-busy", "acc-just-inside"]
    print(None)


def test_working_sessions_treats_future_writes_as_working() -> None:
    """Clock skew must not demote a pane that just wrote.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    now = datetime(2026, 8, 3, 0, 12, tzinfo=timezone.utc)
    state = TmuxPaneActivityState()
    state.look({"acc-a": "old"}, now)
    state.look({"acc-a": "new"}, now + timedelta(seconds=5))
    assert state.look({"acc-a": "new"}, now)["working"] == ["acc-a"]
    print(None)


def test_working_sessions_empty_when_threshold_disabled() -> None:
    """A non-positive threshold disables the RUNNING rule entirely.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    now = datetime(2026, 8, 3, 0, 12, tzinfo=timezone.utc)
    state = TmuxPaneActivityState(idle_done_threshold_seconds=0)
    state.look({"acc-a": "old"}, now)
    assert state.look({"acc-a": "new"}, now)["working"] == []
    print(None)
