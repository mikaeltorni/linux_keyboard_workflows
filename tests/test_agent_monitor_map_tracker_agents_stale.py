"""Tests for test_agent_monitor: map_tracker_agents_stale scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import DEFAULT_IDLE_DONE_THRESHOLD_SECONDS
from tests.agent_monitor_harness import map_tracker_agents_to_note_statuses



def test_map_tracker_agents_stale_pane_write_with_draft_reports_draft():
    """Stale tmux writes must not force RUNNING when the user is only typing.

    Live sessions almost always have a historical pane_write_at from earlier
    agent output. Typing into the text box must still resolve to DRAFT once
    genuine activity is older than the short idle threshold.
    """
    agents = [
        {
            "phrase_automation_note_id": "stale-write-draft",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-codex-stale-draft",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-stale-draft"],
        tmux_writes={"acc-codex-stale-draft": NOW - timedelta(minutes=3)},
        pane_texts={
            "acc-codex-stale-draft": (
                "Prior agent output\n"
                "› hello from the text box\n"
                "  gpt · Context 40% left\n"
            )
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
        inactive_done_seconds=120,
    )
    assert mapped["stale-write-draft"].phase == AgentRunPhase.DRAFT




def test_map_tracker_agents_stale_pane_write_empty_box_reports_done():
    """Stale write + empty box + active_turn past short idle → DONE, not RUNNING."""
    agents = [
        {
            "phrase_automation_note_id": "stale-write-empty",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-codex-stale-empty",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-stale-empty"],
        tmux_writes={"acc-codex-stale-empty": NOW - timedelta(minutes=3)},
        pane_texts={
            "acc-codex-stale-empty": (
                "Prior agent output\n"
                "› \n"
                "  gpt · Context 40% left\n"
            )
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
        inactive_done_seconds=120,
    )
    # Empty box while idle: DONE. (Thinking-quietly without a draft still
    # stays RUNNING — covered by active_turn_ignores_inactivity_timeout.)
    # With an explicit empty live prompt the session is waiting on the user.
    assert mapped["stale-write-empty"].phase == AgentRunPhase.DONE




def test_map_tracker_agents_stale_write_thinking_without_prompt_stays_running():
    """Active turn with no live prompt (mid-think) keeps RUNNING despite stale write."""
    agents = [
        {
            "phrase_automation_note_id": "thinking-no-prompt",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-codex-thinking",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-thinking"],
        tmux_writes={"acc-codex-thinking": NOW - timedelta(minutes=3)},
        pane_texts={
            "acc-codex-thinking": "• Working (3m 12s • esc to interrupt)\n"
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
        inactive_done_seconds=120,
    )
    assert mapped["thinking-no-prompt"].phase == AgentRunPhase.RUNNING




def test_map_tracker_agents_stale_pane_fallback_reports_stopped():
    agents = [
        {
            "phrase_automation_note_id": "pane-stopped",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-pane",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-pane"],
        pane_texts={
            "acc-grok-pane": "Selected model is at capacity. Stop and wait for limit to reset."
        },
        now=NOW,
    )
    assert mapped["pane-stopped"].phase == AgentRunPhase.STOPPED
