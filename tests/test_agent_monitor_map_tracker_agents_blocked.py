"""Tests for test_agent_monitor: map_tracker_agents_blocked scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import map_tracker_agents_to_note_statuses



def test_map_tracker_agents_blocked_phases_override_draft_text_box():
    interrupted_agents = [
        {
            "phrase_automation_note_id": "int-draft",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-int-draft",
            "kind": "grok",
            "run_phase": "INTERRUPTED",
        }
    ]
    interrupted_pane = (
        "■ Conversation interrupted - tell the model what to do differently.\n"
        "› some draft\n"
        "  gpt · Context 10% left\n"
    )
    mapped_int = map_tracker_agents_to_note_statuses(
        interrupted_agents,
        tmux_sessions=["acc-grok-int-draft"],
        pane_texts={"acc-grok-int-draft": interrupted_pane},
        now=NOW,
    )
    assert mapped_int["int-draft"].phase == AgentRunPhase.INTERRUPTED

    stopped_agents = [
        {
            "phrase_automation_note_id": "stop-draft",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-stop-draft",
            "kind": "grok",
            "run_phase": "STOPPED",
        }
    ]
    mapped_stop = map_tracker_agents_to_note_statuses(
        stopped_agents,
        tmux_sessions=["acc-grok-stop-draft"],
        pane_texts={"acc-grok-stop-draft": "› draft while stopped\n"},
        now=NOW,
    )
    assert mapped_stop["stop-draft"].phase == AgentRunPhase.STOPPED

    attn_agents = [
        {
            "phrase_automation_note_id": "attn-draft",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-codex-attn-draft",
            "kind": "codex",
        }
    ]
    mapped_attn = map_tracker_agents_to_note_statuses(
        attn_agents,
        tmux_sessions=["acc-codex-attn-draft"],
        attention_pulse_at={"attn-draft": NOW - timedelta(seconds=5)},
        pane_texts={"acc-codex-attn-draft": "› draft during attn\n"},
        now=NOW,
    )
    assert mapped_attn["attn-draft"].phase == AgentRunPhase.ATTN
