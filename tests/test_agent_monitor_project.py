"""Tests for test_agent_monitor: project scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import map_tracker_agents_to_note_statuses



def test_project_handoffs_match_individual_agent_feature_key_sessions():
    """Same-project handoffs must keep each agent's pane activity separate."""
    project = "/home/mk/projects/demo"
    agents = [
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(hours=2)).isoformat(),
            "kind": "claude",
            "feature_key": "launch-alpha",
            "command": "claude 'alpha task'",
            "cwd": project,
        },
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(hours=1)).isoformat(),
            "kind": "claude",
            "feature_key": "launch-beta",
            "command": "claude 'beta task'",
            "cwd": project,
        },
    ]
    registry = [
        {
            "kind": "claude",
            "project_path": project,
            "tmux_name": "acc-claude-alpha",
            "launch_env": {"ACC_FEATURE_KEY": "launch-alpha"},
        },
        {
            "kind": "claude",
            "project_path": project,
            "tmux_name": "acc-claude-beta",
            "launch_env": {"ACC_FEATURE_KEY": "launch-beta"},
        },
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-alpha",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="alpha task",
        ),
        HandoffNote(
            note_id="note-beta",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="beta task",
        ),
    ]

    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-claude-alpha", "acc-claude-beta"],
        registry=registry,
        handoff_notes=handoff_notes,
        tmux_writes={
            "acc-claude-alpha": NOW - timedelta(hours=3),
            "acc-claude-beta": NOW - timedelta(seconds=9),
        },
        now=NOW,
    )

    assert mapped["note-alpha"].last_activity_at == NOW - timedelta(hours=2)
    assert mapped["note-beta"].last_activity_at == NOW - timedelta(seconds=9)
