"""Tests for test_agent_monitor: exact scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import active_handoff_agents_by_note_id, contested_handoff_note_ids



def test_exact_prompt_claim_beats_a_project_only_claim_on_the_same_agent():
    """A weaker project-only correlation must not void the real owner."""
    project = "/home/mk/projects/demo"
    agents = [
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=5)).isoformat(),
            "kind": "claude",
            "feature_key": "launch-alpha",
            "token": "token-alpha",
            "command": "claude 'alpha task'",
            "cwd": project,
        },
    ]
    notes = [
        HandoffNote(
            note_id="note-alpha",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="alpha task",
        ),
        HandoffNote(
            note_id="note-other",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="a completely different task",
        ),
    ]

    matched = active_handoff_agents_by_note_id(
        agents,
        notes,
        tmux_sessions={"acc-claude-alpha"},
        registry_tmux_by_note={},
    )

    assert list(matched) == ["note-alpha"]
    assert (
        contested_handoff_note_ids(
            agents,
            notes,
            tmux_sessions={"acc-claude-alpha"},
            registry_tmux_by_note={},
        )
        == {}
    )
