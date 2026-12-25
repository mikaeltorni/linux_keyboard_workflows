"""Live tmux pane write detection for agent last-activity timestamps."""

from __future__ import annotations

import shutil
import sys
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .handoff_notes import normalize_project_path
from .iso_timestamps import parse_iso_utc
from .. import native
from .stale_pane import pane_facts
from .tracker_state import phrase_automation_link_from_agent, phrase_automation_link_from_registry

@dataclass
class TmuxPaneActivityState:
    """Per-session pane fingerprints and last observed write instants."""

    by_session: dict[str, dict[str, Any]] = field(default_factory=dict)


def meaningful_pane_lines(text: str) -> list[str]:
    """Return the lines an agent may have written.

    Counters, legends and selection borders change without agent activity.

    Parameters: text - terminal capture.
    Returns: bare lines without decoration.
    """
    print(f"text=<{len(text)} chars>", file=sys.stderr)
    result = list(pane_facts(text)["meaningful"])
    print(f"result=<{len(result)} lines>", file=sys.stderr)
    return result


def pane_write_fingerprint(*, history_size: int, pane_text: str) -> str:
    """Hash what the agent wrote, without its counters or the typed draft.

    Parameters: history_size - scrollback size, which status lines also grow, so
        it does not count; pane_text - terminal capture.
    Returns: hexadecimal hash.
    """
    print(f"history_size={history_size} pane_text=<{len(pane_text)} chars>", file=sys.stderr)
    result = pane_facts(pane_text)["fingerprint"]
    print(f"result={result}", file=sys.stderr)
    return result


def capture_pane_tails(sessions: list[str], *, line_count: int = 40) -> dict[str, str | None]:
    """Capture the bottom of many sessions with one tmux process.

    Parameters: sessions - session names; line_count - lines of history to add.
    Returns: plain text by session, None for one that cannot be read.
    """
    print(f"sessions={len(sessions)} line_count={line_count}", file=sys.stderr)
    result = native.call("capture_panes", sessions=sessions, line_count=line_count)
    print(f"result={len(result)} captures", file=sys.stderr)
    return result


def default_tmux_history_sizes() -> dict[str, int]:
    """Return scrollback history sizes for every tmux pane, keyed by session.

    A single ``list-panes -a`` call replaces one ``display-message`` subprocess
    per session. The monitor re-polls the whole agent fleet several times per
    second, so the per-session form spawned dozens of short-lived processes per
    second and dominated the tracker's CPU use.

    Returns:
        Mapping of session name → largest history size across that session's
        panes. Empty when tmux is unavailable or the query fails, which makes
        callers fall back to a ``0`` history size.
    """
    if not shutil.which("tmux"):
        return {}
    try:
        result = subprocess.run(
            ["tmux", "list-panes", "-a", "-F", "#{session_name}\t#{history_size}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return {}
    if result.returncode != 0:
        return {}
    sizes: dict[str, int] = {}
    for line in (result.stdout or "").splitlines():
        name, _, raw_size = line.partition("\t")
        name = name.strip()
        if not name:
            continue
        try:
            size = int(raw_size.strip())
        except ValueError:
            continue
        # A session can own several panes; keep the largest so a write in any
        # pane still moves the session fingerprint.
        sizes[name] = max(size, sizes.get(name, 0))
    return sizes


def update_tmux_pane_activity(
    session_names: set[str] | list[str],
    *,
    state: TmuxPaneActivityState,
    now: datetime | None = None,
    capture_pane_tail: Callable[[str], str | None] | None = None,
    history_size_for: Callable[[str], int | None] | None = None,
    on_pane_capture: Callable[[str, str], None] | None = None,
    logger: Any | None = None,
) -> dict[str, datetime]:
    """Observe pane writes and return last-write instants keyed by session name.

    Args:
        session_names: Live ``acc-*`` tmux sessions to poll.
        state: Mutable fingerprint store persisted across monitor polls.
        now: Reference clock when a write is detected; defaults to UTC now.
        capture_pane_tail: Injectable pane capture for tests.
        history_size_for: Injectable history-size lookup for tests. When None,
            sizes come from one batched tmux query for all live sessions.
        on_pane_capture: Optional observer invoked with each successfully
            captured session name and pane text. It runs in the monitor worker,
            allowing model probes to reuse this capture without another tmux
            subprocess.
        logger: Optional shared debug logger. Detected writes are logged so a
            pane that keeps re-arming RUNNING can be traced to the content that
            changed.

    Returns:
        Mapping of session name → UTC instant of the last detected pane write.
    """
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    live_sessions = sorted({name.strip() for name in session_names if name and name.strip()})
    if history_size_for is not None:
        history_lookup = history_size_for
    elif live_sessions:
        # One batched tmux query per poll instead of one probe per session.
        history_lookup = default_tmux_history_sizes().get
    else:
        history_lookup = lambda _session: None  # noqa: E731 - no sessions, no tmux call
    # Drop fingerprints for sessions that have ended. The monitor polls the whole
    # agent fleet several times per second, so records kept for dead ``acc-*``
    # sessions would grow this store without bound across a long uptime.
    for ended_session in set(state.by_session) - set(live_sessions):
        del state.by_session[ended_session]
    capture = capture_pane_tail
    if capture is None:
        capture = capture_pane_tails(live_sessions).get if live_sessions else {}.get
    last_writes: dict[str, datetime] = {}
    for session_name in live_sessions:
        pane_text = capture(session_name)
        if pane_text is None:
            continue
        if on_pane_capture is not None:
            on_pane_capture(session_name, pane_text)
        history_size = history_lookup(session_name)
        if history_size is None:
            history_size = 0
        fingerprint = pane_write_fingerprint(history_size=history_size, pane_text=pane_text)
        record = state.by_session.setdefault(session_name, {})
        previous = str(record.get("fingerprint") or "")
        if previous and fingerprint != previous:
            record["last_write_at"] = reference.isoformat()
            if logger is not None:
                # Only fires on a real content change, so this cannot spam the
                # sub-second poll loop the way a per-poll trace would.
                logger.debug(
                    "agent_monitor/tmux_activity.py:pane_write",
                    session=session_name,
                    history_size=history_size,
                    fingerprint=fingerprint[:12],
                    previous=previous[:12],
                )
        elif "last_write_at" not in record:
            record["fingerprint"] = fingerprint
            record["history_size"] = history_size
            continue
        record["fingerprint"] = fingerprint
        record["history_size"] = history_size
        parsed = parse_iso_utc(record.get("last_write_at"))
        if parsed is not None:
            last_writes[session_name] = parsed
    return last_writes


def resolve_tmux_session_for_agent(
    agent: dict[str, Any],
    registry: list[dict[str, Any]],
    *,
    note_tmux: str = "",
    live_tmux: set[str],
) -> str | None:
    """Return the live ``acc-*`` tmux session linked to one tracker agent.

    The tracker and ACC registry share ``ACC_FEATURE_KEY`` for each
    launched instance. It is the exact session identity and must win over the
    project fallback. A project-only fallback is accepted only when exactly one
    live registry row remains, because recency is not an instance identity.
    """
    linked = (note_tmux or "").strip()
    if linked and linked in live_tmux:
        return linked
    direct = str(agent.get("tmux_name") or "").strip()
    if direct and direct in live_tmux:
        return direct
    feature_key = str(agent.get("feature_key") or "").strip()
    kind = str(agent.get("kind") or "").strip()
    if feature_key:
        for entry in registry:
            launch_env = entry.get("launch_env") or {}
            if not isinstance(launch_env, dict):
                continue
            if str(launch_env.get("ACC_FEATURE_KEY") or "").strip() != feature_key:
                continue
            if kind and str(entry.get("kind") or "").strip() != kind:
                continue
            tmux_name = str(entry.get("tmux_name") or "").strip()
            if tmux_name in live_tmux:
                return tmux_name
    token = str(agent.get("token") or "").strip()
    if token and kind:
        slug = "".join(ch for ch in token if ch.isalnum())[:12] or "session"
        guessed = f"acc-{kind}-{slug}"
        if guessed in live_tmux:
            return guessed
    project_key = normalize_project_path(
        str(agent.get("project_path") or agent.get("cwd") or "")
    )
    if not project_key or not kind:
        return None
    candidates: list[dict[str, Any]] = []
    for entry in registry:
        if str(entry.get("kind") or "").strip() != kind:
            continue
        entry_project = normalize_project_path(str(entry.get("project_path") or ""))
        if entry_project != project_key:
            continue
        tmux_name = str(entry.get("tmux_name") or "").strip()
        if tmux_name in live_tmux:
            candidates.append(entry)
    if len(candidates) != 1:
        return None
    return str(candidates[0].get("tmux_name") or "").strip() or None


def resolve_tmux_session_for_registry_entry(
    entry: dict[str, Any],
    *,
    live_tmux: set[str],
) -> str | None:
    """Return the tmux session name for one registry row when it is still live."""
    tmux_name = str(entry.get("tmux_name") or "").strip()
    if tmux_name in live_tmux:
        return tmux_name
    return None


def note_tmux_for_agent(
    agent: dict[str, Any],
    tmux_by_note: dict[str, str],
) -> str:
    """Return a handoff-linked tmux session name for one tracker agent."""
    note_id, _notes_file = phrase_automation_link_from_agent(agent)
    if not note_id:
        return ""
    return (tmux_by_note.get(note_id) or "").strip()


def note_tmux_for_registry_entry(
    entry: dict[str, Any],
    tmux_by_note: dict[str, str],
) -> str:
    """Return a handoff-linked tmux session name for one registry row."""
    note_id, _notes_file = phrase_automation_link_from_registry(entry)
    if not note_id:
        return ""
    return (tmux_by_note.get(note_id) or "").strip()
