"""Tests for test_agent_monitor: format scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



def test_format_duration_compact_units():
    assert format_duration_compact(5) == "5s"
    assert format_duration_compact(90) == "1m"
    assert format_duration_compact(3 * 3600 + 5) == "3h"
    assert format_duration_compact(4 * 86400 + 60) == "4d"




def test_format_last_activity_ago():
    text = format_last_activity_ago(NOW - timedelta(seconds=5), now=NOW)
    assert text == "5s ago"




def test_format_agent_status_prefix_covers_every_phase():
    """Check the public task clock behavior.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert set(AgentRunPhase) == {
        AgentRunPhase.RUNNING,
        AgentRunPhase.ATTN,
        AgentRunPhase.DONE,
        AgentRunPhase.DRAFT,
        AgentRunPhase.STOPPED,
        AgentRunPhase.RATE,
        AgentRunPhase.INTERRUPTED,
        AgentRunPhase.TRANSFERRED,
    }
    running = AgentRunStatus(
        phase=AgentRunPhase.RUNNING,
        last_activity_at=NOW - timedelta(minutes=1),
    )
    attn = AgentRunStatus(
        phase=AgentRunPhase.ATTN,
        last_activity_at=NOW - timedelta(hours=3),
    )
    done = AgentRunStatus(
        phase=AgentRunPhase.DONE,
        last_activity_at=NOW - timedelta(minutes=10),
    )
    draft = AgentRunStatus(
        phase=AgentRunPhase.DRAFT,
        last_activity_at=NOW - timedelta(seconds=20),
    )
    transferred = AgentRunStatus(
        phase=AgentRunPhase.TRANSFERRED,
        last_activity_at=NOW - timedelta(minutes=2),
    )
    assert format_agent_status_prefix(running, now=NOW) == "[--:-- — 1m ago] "
    assert format_agent_status_prefix(attn, now=NOW) == "[ATTN — 3h ago] "
    assert format_agent_status_prefix(done, now=NOW) == "[DONE — 10m ago] "
    assert format_agent_status_prefix(draft, now=NOW) == "[DRAFT — 20s ago] "
    assert format_agent_status_prefix(transferred, now=NOW) == "[TRANSFERRED — 2m ago] "
    assert format_agent_status_prefix(done, now=NOW, transferred=True) == (
        "[TRANSFERRED — 10m ago] "
    )
    print(None)
