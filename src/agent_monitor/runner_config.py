"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/runner.py (SRP split): config.

The facade runner.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

from dataclasses import replace
import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from ..base_component import BaseComponent
from ..code_review.models import ReviewSession
from ..code_review.sessions import build_review_sessions
from ..code_review.worktree_resolver import ReviewWorktreeResolver
from .attention_log_watcher import NotifyLogTailState, ingest_attention_from_notify_logs
from .attention_pulses import default_pulses_path, latest_attention_pulse_at
from .auto_shutdown import AutoShutdownController
from .handoff_notes import HandoffNote
from .mapper import (
    DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    active_handoff_agents_by_note_id,
    attachable_registry_entries_by_note_id,
    contested_handoff_note_ids,
    map_tracker_agents_to_note_statuses,
    select_direct_registry_entries_by_note_id,
    titled_registry_entries_by_note_id,
)
from .model_probe import (
    ObservedAgentModel,
    observe_agent_model,
    session_kind_from_tmux_name,
)
from .phase_memory import PhaseMemory
from .terminal_recovery import TerminalRecovery
from .published_status import (
    edited_worktrees, load_published_note_statuses, merge_published_statuses,
    published_snapshot_path, read_published_snapshot, snapshot_is_fresh,
)
from .stale_pane import live_text_box_draft_text
from .status import AgentRunStatus
from .status_prefix import format_agent_status_prefix
from .tmux_activity import (
    TmuxPaneActivityState,
    default_capture_pane_tail,
    note_tmux_for_agent,
    resolve_tmux_session_for_agent,
    update_tmux_pane_activity,
)
from .tmux_probe import (
    default_record_observed_model,
    default_list_tmux_session_starts,
    default_list_tmux_sessions,
    default_list_tmux_window_titles,
    list_acc_tmux_sessions,
)
from .tracker_state import (
    all_tracker_agents,
    default_state_dir,
    phrase_automation_link_from_agent,
    phrase_automation_link_from_registry,
    read_session_registry,
    read_tracker_state,
    registry_rows_with_phrase_automation_link,
)

import importlib as _importlib


def _facade():
    """Return the facade module agent_monitor.runner (lazy import avoids a cycle).

    Parameters: none.
    Returns: the agent_monitor.runner module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'runner')


_IDENTITY_LOG_LIMIT = 10

DEFAULT_INACTIVE_DONE_SECONDS = 120.0

# Badge ages render in whole seconds, so polling faster than once per second only
# repeats the same tracker mapping and overlay wakeup. Keep custom configurations
# bounded at two polls per second to protect the input process from redraw churn.
DEFAULT_POLL_SECONDS = 1.0

MIN_POLL_SECONDS = 0.5

# Capturing every live agent pane starts one tmux client per session. Reuse the
# last pane snapshot when a caller selects a faster lightweight status cadence,
# so a large agent fleet cannot consume a CPU core beside the input loop.
DEFAULT_PANE_POLL_SECONDS = 1.0

MIN_PANE_POLL_SECONDS = 0.5

# ACC can briefly pause publication while its monitor reloads. Keep the last
# observed owner through that gap, then allow local fallback if it persists.
PUBLISHED_STATUS_GRACE_SECONDS = 15.0

