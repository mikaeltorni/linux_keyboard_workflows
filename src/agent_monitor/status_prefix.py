"""Browse-row prefix builder for linked agent runs."""

from __future__ import annotations

from datetime import datetime, timezone

from .last_activity import format_last_activity_ago, format_run_elapsed, format_run_timer
from .status import AgentRunPhase, AgentRunStatus

# Idle/finished phases that TRANSFERRED supersedes on a transferred source note.
_TRANSFERRED_OVERRIDES = frozenset({"DONE", "DRAFT", "STOPPED", "TRANSFERRED", ""})

# Phases whose run is still in flight, and so still worth timing. Every other
# phase (ATTN, DONE, DRAFT, STOPPED, INTERRUPTED, TRANSFERRED) is idle or finished:
# its run time stopped accruing, so the badge drops the timer token entirely.
_TIMED_PHASES = frozenset({AgentRunPhase.RUNNING.value})

# Badge-color key for the run timer of a goal-driven run. It is not an
# AgentRunPhase: the phase word keeps its own color and only the timer token
# switches to purple, so the display needs a separate key to look up.
GOAL_TIMER_PHASE_KEY = "GOAL"
QUEUED_RESET_PHASE_KEY = "QUEUED_RESET"


def _display_phase(phase: str, *, transferred: bool) -> str:
    """Prefer TRANSFERRED over DONE/DRAFT/STOPPED when the note was transferred."""
    key = (phase or "").strip().upper() or "DONE"
    if not transferred:
        return key
    if key in {"RUNNING", "ATTN", "INTERRUPTED"}:
        return key
    return AgentRunPhase.TRANSFERRED.value


def _status_timer(
    status: AgentRunStatus,
    *,
    now: datetime | None,
    transferred: bool,
) -> str:
    """Return a clock token for every active task and no timer for idle tasks.

    Parameters: status - derived note status; now - optional reference clock;
        transferred - prefer TRANSFERRED over idle phases when true.
    Returns: Elapsed/reset clock, ``--:--`` for an unknown active start, or
        empty text for an idle task. RUNNING remains only a lifecycle/color key.
    """
    print(f"status={status} now={now} transferred={transferred}")
    phase = _display_phase(status.phase.value, transferred=transferred)
    reset_at = status.queued_reset_at
    if not transferred and reset_at is not None:
        reference = now or datetime.now(timezone.utc)
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)
        if reset_at.tzinfo is None:
            reset_at = reset_at.replace(tzinfo=timezone.utc)
        remaining = int((reset_at - reference).total_seconds())
        if remaining > 0:
            timer = f"-{format_run_timer(remaining)}"
            label = status.task_time_estimate_label
            result = f"{timer} · {label}" if label else timer
            print(result)
            return result
    if phase not in _TIMED_PHASES:
        print("")
        return ""
    timer = format_run_elapsed(getattr(status, "run_started_at", None), now=now) or "--:--"
    label = status.task_time_estimate_label
    result = f"{timer} · {label}" if label else timer
    print(result)
    return result


def _status_text(
    status: AgentRunStatus,
    *,
    now: datetime | None,
    transferred: bool,
) -> str:
    """Build the shared ``[timer ]PHASE — Ns ago`` body used by both renderers.

    Args:
        status: Derived monitor snapshot for the note.
        now: Reference clock for both elapsed values.
        transferred: When True, prefer ``TRANSFERRED`` over idle phases.

    Returns:
        ``"12:34 — 5s ago"`` while the displayed phase is ``RUNNING`` and the
        run start is known (the clock replaces the ``RUNNING`` word),
        ``"ATTN — 5s ago"`` while attention waits for input, otherwise the
        plain ``"DONE — 5s ago"`` body with no timer token.
    """
    phase = _display_phase(status.phase.value, transferred=transferred)
    ago = format_last_activity_ago(status.last_activity_at, now=now)
    timer = _status_timer(status, now=now, transferred=transferred)
    if timer and phase == AgentRunPhase.RUNNING.value:
        return f"{timer} — {ago}"
    prefix = f"{timer} " if timer else ""
    return f"{prefix}{phase} — {ago}"


def format_agent_status_prefix(
    status: AgentRunStatus | None,
    *,
    now: datetime | None = None,
    transferred: bool = False,
) -> str:
    """Return a bracketed agent-status prefix placed ahead of schedule tokens.

    Args:
        status: Derived monitor snapshot for the in-progress note, or ``None``
            when no linked run is visible to the monitor.
        now: Reference clock for elapsed-time rollover; defaults to UTC now.
        transferred: When True, prefer ``TRANSFERRED`` over idle phases.

    Returns:
        A trailing-space suffix such as ``[12:34 — 5s ago] ``, or ``""``.
        The leading token is the live run timer, present only while the run
        is live and its start is known. The word ``RUNNING`` is omitted when
        that timer is shown.
    """
    if status is None:
        if transferred:
            return "[TRANSFERRED] "
        return ""
    return f"[{_status_text(status, now=now, transferred=transferred)}] "


def format_agent_status_badge(
    status: AgentRunStatus | None,
    *,
    now: datetime | None = None,
    transferred: bool = False,
) -> tuple[str, str] | None:
    """Return ``(text, phase_key)`` for the colored browse-row agent badge.

    Same content as :func:`format_agent_status_prefix` minus the brackets;
    the display layer wraps ``text`` in a bold, phase-colored span keyed by
    ``phase_key`` (``RUNNING``, ``ATTN``, ``DONE``, ``DRAFT``, ``STOPPED``,
    ``INTERRUPTED``, or ``TRANSFERRED``).

    Args:
        status: Derived monitor snapshot, or ``None`` when no run is linked.
        now: Reference clock for elapsed-time rollover; defaults to UTC now.
        transferred: When True, prefer ``TRANSFERRED`` over idle phases so
            worktree-transfer source chats keep a light-red TRANSFERRED badge.

    Returns:
        ``("12:34 — 5s ago", "RUNNING")``-style tuple, or ``None`` when no
        badge should be drawn. The whole badge (timer included) is drawn in
        the phase color. The word ``RUNNING`` is omitted when a timer exists;
        other phase words stay.
    """
    if status is None:
        if transferred:
            return "TRANSFERRED", AgentRunPhase.TRANSFERRED.value
        return None
    phase = _display_phase(status.phase.value, transferred=transferred)
    return _status_text(status, now=now, transferred=transferred), phase


def format_agent_status_badge_parts(
    status: AgentRunStatus | None,
    *,
    now: datetime | None = None,
    transferred: bool = False,
) -> tuple[str, str, str] | None:
    """Return ``(timer, body, phase_key)`` so the timer can take its own color.

    Splits the badge :func:`format_agent_status_badge` builds into the leading
    run-timer token and the ``PHASE — Ns ago`` body. Callers draw ``timer`` in
    the purple :data:`GOAL_TIMER_PHASE_KEY` color for goal-driven runs and the
    body in the phase color; joining the two parts with a single space
    reproduces the combined badge text exactly.

    Args:
        status: Derived monitor snapshot, or ``None`` when no run is linked.
        now: Reference clock for elapsed-time rollover; defaults to UTC now.
        transferred: When True, prefer ``TRANSFERRED`` over idle phases.

    Returns:
        ``("12:34", "— 5s ago", "RUNNING")`` when a RUNNING timer is showing,
        ``("", "ATTN — 5s ago", "ATTN")`` for attention, ``("",
        "DONE — 5s ago", "DONE")`` when the run is finished (or its start is
        unknown), or ``None`` when no badge should be drawn at all.
    """
    badge = format_agent_status_badge(status, now=now, transferred=transferred)
    if badge is None or status is None:
        return badge if badge is None else ("", badge[0], badge[1])
    text, phase = badge
    timer = _status_timer(status, now=now, transferred=transferred)
    if not timer:
        return "", text, phase
    return timer, text[len(timer) + 1 :], phase
