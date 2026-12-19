"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/agent_monitor/mapper.py (SRP split): config.

The facade mapper.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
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

import importlib as _importlib


def _facade():
    """Return the facade module agent_monitor.mapper (lazy import avoids a cycle).

    Parameters: none.
    Returns: the agent_monitor.mapper module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'mapper')


# Alive runs with no meaningful pane activity longer than this render as DONE
# (or DRAFT when the live text box has typed content). Kept sub-second-class so
# RUNNING → DONE/DRAFT flips on the next monitor cycle rather than multi-second lag.
DEFAULT_IDLE_DONE_THRESHOLD_SECONDS = 0.75

# How long after its tmux session is created a run may still be starting up.
# A terminal paints a shell prompt, the launcher line and the harness splash
# before any run exists; that paint is activity, but not a run, so the phase
# must not read RUNNING (and the badge must not tick a timer) until the pane
# actually shows agent output. Bounded so a genuine run whose pane capture is
# unavailable is only held back for the harness boot window.
DEFAULT_STARTUP_SETTLE_SECONDS = 15.0

#: Claim strength when the note's full prompt text is present in the tracker
#: row (a launch-time identifier); beats a project-only correlation.
_CLAIM_EXACT = 2

#: Claim strength when only the project path correlates note and agent.
_CLAIM_PROJECT = 1

