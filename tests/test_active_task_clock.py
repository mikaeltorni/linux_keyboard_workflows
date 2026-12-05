"""Public Notes badge regressions for missing task clock metadata."""

from datetime import datetime, timedelta, timezone

import pytest

from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
from src.agent_monitor.status_prefix import (
    format_agent_status_badge,
    format_agent_status_badge_parts,
    format_agent_status_prefix,
)


@pytest.mark.parametrize("goal", [False, True])
def test_running_badges_always_use_clock_text(goal):
    """Keep the visible active badge clock-shaped and its lifecycle key yellow.

    Parameters: goal - whether the active task is pursuing a goal.
    Returns: None.
    """
    print(f"goal={goal}")
    now = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)
    missing = AgentRunStatus(AgentRunPhase.RUNNING, now, goal_active=goal)
    assert format_agent_status_prefix(missing, now=now) == "[--:-- — 0s ago] "
    assert format_agent_status_badge(missing, now=now) == ("--:-- — 0s ago", "RUNNING")
    assert format_agent_status_badge_parts(missing, now=now) == ("--:--", "— 0s ago", "RUNNING")
    known = AgentRunStatus(AgentRunPhase.RUNNING, now,
        run_started_at=now - timedelta(seconds=17), goal_active=goal)
    assert format_agent_status_prefix(known, now=now) == "[0:17 — 0s ago] "
    assert format_agent_status_prefix(known, now=now + timedelta(seconds=2)) == "[0:19 — 2s ago] "
    print(None)
