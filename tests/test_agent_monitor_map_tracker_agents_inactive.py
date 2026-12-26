"""Tests for test_agent_monitor: map_tracker_agents_inactive scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import DEFAULT_IDLE_DONE_THRESHOLD_SECONDS
from tests.agent_monitor_harness import map_tracker_agents_to_note_statuses



def test_map_tracker_agents_inactive_grace_with_draft_reports_draft():
    """Within inactive grace, a non-empty draft still shows DRAFT not RUNNING."""
    agents = [
        {
            "phrase_automation_note_id": "grace-draft",
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-grace-draft",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-grace-draft"],
        tmux_writes={"acc-grok-grace-draft": NOW - timedelta(seconds=30)},
        pane_texts={
            "acc-grok-grace-draft": "Last line\n› typing during grace\n"
        },
        inactive_done_seconds=120,
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    )
    assert mapped["grace-draft"].phase == AgentRunPhase.DRAFT




def test_map_tracker_agents_inactive_shell_draft_reports_draft_not_running():
    """Ended-turn live shell with only a draft box is DRAFT after idle grace."""
    agents = [
        {
            "phrase_automation_note_id": "idle-draft",
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-idle-draft",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-idle-draft"],
        tmux_writes={"acc-grok-idle-draft": NOW - timedelta(minutes=3)},
        pane_texts={
            "acc-grok-idle-draft": "Last agent line\n› next idea\n  gpt · Context 20% left\n"
        },
        inactive_done_seconds=120,
        now=NOW,
    )
    assert mapped["idle-draft"].phase == AgentRunPhase.DRAFT




def test_map_tracker_agents_inactive_live_shell_turns_done_after_timeout():
    """An ended turn cannot remain RUNNING forever just because its shell lives."""
    agents = [
        {
            "phrase_automation_note_id": "stale-note",
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-stale",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-stale"],
        tmux_writes={"acc-grok-stale": NOW - timedelta(minutes=3)},
        inactive_done_seconds=120,
        now=NOW,
    )

    assert mapped["stale-note"].phase == AgentRunPhase.DONE
