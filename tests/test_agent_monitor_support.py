"""Shared helpers for tests/test_agent_monitor_*.py (split from tests/test_agent_monitor.py)."""
from __future__ import annotations



import json


from datetime import datetime, timedelta, timezone


from unittest.mock import MagicMock



import pytest



from src.agent_monitor.attention_events import (
    classify_attention_payload,
    is_claude_attention_event,
    is_grok_attention_event,
    is_idle_claude_notification,
    synthesize_cline_clarify_payload,
)


from src.agent_monitor.attention_log_watcher import (
    NotifyLogTailState,
    ingest_attention_from_notify_logs,
    payload_from_notify_log_line,
)


from src.agent_monitor.attention_pulses import (
    PULSE_RETENTION_SECONDS,
    active_attention_note_ids,
    clear_in_memory_pulses_for_tests,
    latest_attention_pulse_at,
    record_attention_pulse,
)


from src.agent_monitor.last_activity import format_duration_compact, format_last_activity_ago


from src.agent_monitor.handoff_notes import HandoffNote, handoff_notes_from_stores


from src.agent_monitor.mapper import (
    DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    active_handoff_agents_by_note_id,
    contested_handoff_note_ids,
    map_tracker_agents_to_note_statuses,
    resolve_last_activity_at,
)


from src.overlay.notes_display import AGENT_PHASE_BADGE_COLORS, build_agent_badge


from src.agent_monitor.runner import (
    DEFAULT_PANE_POLL_SECONDS,
    DEFAULT_POLL_SECONDS,
    MIN_PANE_POLL_SECONDS,
    MIN_POLL_SECONDS,
    AgentMonitorRunner,
)


from src.agent_monitor.tmux_activity import (
    TmuxPaneActivityState,
    meaningful_pane_lines,
    pane_write_fingerprint,
    resolve_tmux_session_for_agent,
    update_tmux_pane_activity,
)


from src.agent_monitor.stale_pane import (
    live_text_box_draft_text,
    live_text_box_has_draft,
    strip_live_text_box_draft,
    strip_pane_styling,
)


from src.agent_monitor.status import AgentRunPhase, AgentRunStatus


from src.agent_monitor.status_prefix import format_agent_status_prefix


from src.agent_monitor.tmux_probe import list_acc_tmux_sessions


from src.agent_monitor.tracker_state import registry_rows_with_phrase_automation_link


from src.notes.kitty_outline import resolve_outline_color




NOW = datetime(2026, 7, 10, 12, 0, 0, tzinfo=timezone.utc)




@pytest.fixture
def pulses_path(tmp_path):
    """Isolated attention pulse store so tests never touch live tracker state."""
    return tmp_path / "attention_pulses.json"




@pytest.fixture(autouse=True)
def _clear_attention_pulses():
    clear_in_memory_pulses_for_tests()
    yield
    clear_in_memory_pulses_for_tests()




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
