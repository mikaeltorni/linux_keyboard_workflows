"""Map tracker agents and tmux sessions to per-note monitor snapshots."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from .handoff_notes import (
    HandoffNote,
    agent_project_paths,
    normalize_project_path,
    registry_project_paths,
)
from .stale_pane import (
    live_text_box_has_draft,
    live_text_box_present,
    pane_has_active_goal,
    pane_shows_agent_output,
    resolve_blocked_run_phase,
)
from .status import AgentRunPhase, AgentRunStatus
from .tmux_activity import (
    note_tmux_for_agent,
    note_tmux_for_registry_entry,
    resolve_tmux_session_for_agent,
    resolve_tmux_session_for_registry_entry,
)
from .tracker_state import (
    phrase_automation_link_from_agent,
    phrase_automation_link_from_registry,
)

from .mapper_config import DEFAULT_IDLE_DONE_THRESHOLD_SECONDS, DEFAULT_STARTUP_SETTLE_SECONDS, _CLAIM_EXACT, _CLAIM_PROJECT
from .mapper_handoff import _best_agent_for_handoff, _resolve_handoff_claims, active_handoff_agents_by_note_id, active_project_handoff_tokens, contested_handoff_note_ids, handoff_notes_files
from .mapper_mapping import _agent_identity, _best_agent_for_project, _resolve_phase, _run_is_still_starting, map_tracker_agents_to_note_statuses
from .mapper_registry import _linked_agents_by_note_id, attachable_registry_entries_by_note_id, select_direct_registry_entries_by_note_id, titled_registry_entries_by_note_id
from .mapper_timestamps import _tmux_last_write_for_agent, _tmux_last_write_for_registry_entry, agent_run_is_alive, build_registry_tmux_by_note_id, parse_iso_timestamp, resolve_last_activity_at, resolve_run_started_at

