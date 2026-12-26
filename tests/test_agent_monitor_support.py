"""Shared helpers for tests/test_agent_monitor_*.py (split from tests/test_agent_monitor.py)."""
from __future__ import annotations



import json


from datetime import datetime, timedelta, timezone


from unittest.mock import MagicMock



import pytest









from src.agent_monitor.last_activity import format_duration_compact, format_last_activity_ago


from src.agent_monitor.handoff_notes import HandoffNote, handoff_notes_from_stores


from tests.agent_monitor_harness import map_tracker_agents_to_note_statuses


from src.overlay.notes_display import AGENT_PHASE_BADGE_COLORS, build_agent_badge


from src.agent_monitor.runner import (
    DEFAULT_POLL_SECONDS,
    MIN_POLL_SECONDS,
    AgentMonitorRunner,
)


from tests.agent_monitor_harness import meaningful_pane_lines, pane_write_fingerprint


from tests.agent_monitor_harness import (
    live_text_box_draft_text,
    live_text_box_has_draft,
    strip_live_text_box_draft,
)


from src.agent_monitor.status import AgentRunPhase, AgentRunStatus


from src.agent_monitor.status_prefix import format_agent_status_prefix


from tests.agent_monitor_harness import make_runner


from src.agent_monitor.tracker_state import registry_rows_with_phrase_automation_link






NOW = datetime(2026, 7, 10, 12, 0, 0, tzinfo=timezone.utc)




# Grok's selected/unselected message rendering. Clicking a pane (or moving the
# selection with the keyboard) redraws the same text inside a box and swaps the
# footer legend. Nothing was written by the agent, so both captures must reduce
# to the identical meaningful content.
GROK_MESSAGE_UNSELECTED = (
    "Merged as eec9720 and the app was reloaded.\n"
    "\n"
    "• Clone progress on the bottom-right job panel\n"
    "◆ session_start  [hooks: 2]\n"
    "╭──────────────────────────────╮\n"
    "│ ❯                            │\n"
    "╰──────────────────────────────╯\n"
    "Shift+Tab:mode  │  Ctrl+x:shortcuts\n"
)


GROK_MESSAGE_SELECTED = (
    "┌────────────────────────────────────────────────┐\n"
    "│ Merged as eec9720 and the app was reloaded.    │\n"
    "│                                                │\n"
    "│ • Clone progress on the bottom-right job panel │\n"
    "└────────────────────────────────────────────────┘\n"
    "◆ session_start  [hooks: 2]█\n"
    "╭──────────────────────────────╮\n"
    "│ ❯                            │\n"
    "╰──────────────────────────────╯\n"
    "-:expand  │  Enter:open  │  Ctrl+x:shortcuts\n"
)




def _apostrophe_bug_agents_and_notes():
    """Return the shape that leaked one agent's title onto foreign notes.

    One live agent in a project, three in-progress notes tagged with the same
    project: two carrying the identical prompt that launched it and one
    unrelated task. Every one of them used to correlate to that single run.
    """
    project = "/home/mk/projects/linux_configuration_setup"
    prompt = "Make that the console doesnt take ' at all"
    agents = [
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=5)).isoformat(),
            "kind": "claude",
            "feature_key": "launch-apostrophe",
            "token": "token-apostrophe",
            "command": f"claude '{prompt}'",
            "cwd": project,
        },
    ]
    notes = [
        HandoffNote(
            note_id="note-duplicate-old",
            notes_file="/tmp/notes.json",
            project_path=project,
            text=prompt,
        ),
        HandoffNote(
            note_id="note-duplicate-new",
            notes_file="/tmp/notes.json",
            project_path=project,
            text=prompt,
        ),
        HandoffNote(
            note_id="note-unrelated",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="Add background research and once condition is met",
        ),
    ]
    return project, agents, notes



def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
    return (
        int(hex_color[0:2], 16),
        int(hex_color[2:4], 16),
        int(hex_color[4:6], 16),
    )
