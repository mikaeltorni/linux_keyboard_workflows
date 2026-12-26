"""Agent run phase and status snapshot types."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class AgentRunPhase(str, Enum):
    """High-level agent lifecycle phase shown in browse-row prefixes.

    ``RUNNING`` is an actively writing live run, ``ATTN`` a run waiting on user
    input, ``DONE`` an idle or finished run (including alive sessions with no
    recent pane activity), ``DRAFT`` an otherwise-idle live run whose input text
    box holds non-whitespace draft text (between DONE green and RUNNING yellow),
    ``STOPPED`` a blocked run published by Agent Command Center (capacity or
    usage-limit stalls), ``INTERRUPTED`` when the agent UI reports a
    conversation interrupt, and ``TRANSFERRED`` when the source chat was
    continued into another worktree/context via the transfer flow (preferred
    over DONE/DRAFT/STOPPED for badge display).
    """

    RUNNING = "RUNNING"
    ATTN = "ATTN"
    DONE = "DONE"
    DRAFT = "DRAFT"
    STOPPED = "STOPPED"
    RATE = "RATE"
    INTERRUPTED = "INTERRUPTED"
    TRANSFERRED = "TRANSFERRED"


@dataclass(frozen=True)
class AgentRunStatus:
    """Derived monitor snapshot for one handoff-linked in-progress note.

    Attributes:
        phase: Whether the linked run is active, needs input, or has finished.
        last_activity_at: UTC instant used to render elapsed-time prefixes
            (preferring live tmux pane writes, then tracker timestamps).
        last_worked_at: ACC's last observed work instant for this session.
            The In Progress row uses it to refresh its grey age without
            changing the note's stored text-edit timestamp.
        run_token: Tracker agent token or registry session id for dedupe.
        kind: Agent kind label (codex, claude, grok, …) when known.
        run_started_at: UTC instant ACC published for the active run, or the
            tracker turn's ``active_started_at`` when ACC is unavailable.
            Unknown and finished runs have no timer; process and tmux starts
            never substitute for a turn start.
        goal_active: Whether the run's pane shows an armed ``/goal`` hook. Set
            from the live pane capture (ACC never publishes it), and used by the
            browse row to draw that run's timer in its own purple span.
        task_time_estimate_label: ACC local forecast displayed beside run/reset
            timers; absent for missing or completed estimates.
        queued_reset_at: ACC's auto-continue deadline for a rate-limited Codex
            turn. Phrase Automation displays this value without probing quota.
    """

    phase: AgentRunPhase
    last_activity_at: datetime
    run_token: str = ""
    kind: str = ""
    run_started_at: datetime | None = None
    goal_active: bool = False
    last_worked_at: datetime | None = None
    queued_reset_at: datetime | None = None
    # ACC-owned forecast kept in monitor memory, never persisted in notes.
    task_time_estimate_label: str = ""

    @classmethod
    def from_native(cls, row: dict[str, Any]) -> AgentRunStatus:
        """Convert a status found by the native library.

        Parameters: cls - this class; row - decoded status with times as text.
        Returns: the status.
        """
        print(f"row={row}")
        times = ("last_activity_at", "run_started_at", "last_worked_at", "queued_reset_at")
        moments = {name: datetime.fromisoformat(row[name]) if row.get(name) else None for name in times}
        result = cls(**{**row, **moments, "phase": AgentRunPhase(row["phase"])})
        print(result)
        return result
