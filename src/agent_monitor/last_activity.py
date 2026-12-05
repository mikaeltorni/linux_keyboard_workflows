"""Compact last-activity duration formatting for agent-status prefixes."""

from __future__ import annotations

from datetime import datetime, timezone


def format_duration_compact(seconds: int) -> str:
    """Return a compact duration token such as ``5s``, ``1m``, ``3h``, or ``4d``.

    Args:
        seconds: Non-negative elapsed seconds.

    Returns:
        The smallest human unit at or above one minute/hour/day thresholds.
    """
    elapsed = max(int(seconds), 0)
    if elapsed < 60:
        return f"{elapsed}s"
    minutes = elapsed // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h"
    days = hours // 24
    return f"{days}d"


def format_run_timer(seconds: int) -> str:
    """Return a clock-style run timer such as ``0:07``, ``12:34``, or ``2:05:09``.

    A clock reads as a live timer (it visibly ticks every second) and stays
    distinct from the compact ``5s ago`` last-activity token rendered beside it.

    Args:
        seconds: Non-negative elapsed seconds since the run started.

    Returns:
        ``M:SS`` below one hour, otherwise ``H:MM:SS``.
    """
    elapsed = max(int(seconds), 0)
    minutes, secs = divmod(elapsed, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_run_elapsed(
    run_started_at: datetime | None,
    *,
    now: datetime | None = None,
) -> str:
    """Return the ticking run timer for a run start instant.

    Args:
        run_started_at: UTC instant the live run started, or ``None`` when the
            run is not live / has no known start.
        now: Reference clock; defaults to current UTC time.

    Returns:
        A ``M:SS`` / ``H:MM:SS`` timer, or ``""`` when no start is known so
        callers can omit the token entirely.
    """
    if run_started_at is None:
        return ""
    reference = now or datetime.now(timezone.utc)
    started = run_started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    delta = reference - started.astimezone(timezone.utc)
    return format_run_timer(int(max(delta.total_seconds(), 0)))


def format_last_activity_ago(
    last_activity_at: datetime,
    *,
    now: datetime | None = None,
) -> str:
    """Return compact ``5s ago`` text for a UTC activity timestamp.

    Args:
        last_activity_at: Last known user or agent activity instant.
        now: Reference clock; defaults to current UTC time.

    Returns:
        Compact elapsed text such as ``5s ago``, ``1m ago``, or ``3h ago``.
    """
    reference = now or datetime.now(timezone.utc)
    if last_activity_at.tzinfo is None:
        last_activity_at = last_activity_at.replace(tzinfo=timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    delta = reference - last_activity_at.astimezone(timezone.utc)
    seconds = int(max(delta.total_seconds(), 0))
    return f"{format_duration_compact(seconds)} ago"