"""Tail TTS notify.log and record attention pulses via classify_attention_payload."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .attention_events import (
    classify_attention_payload,
    is_idle_claude_notification,
    synthesize_cline_clarify_payload,
)
from ..debug_logger import get_logger
from .attention_pulses import (
    DEFAULT_ATTENTION_TTL_SECONDS,
    default_pulses_path,
    record_attention_pulse,
)
from .tracker_state import phrase_automation_link_from_agent

#: notify.log lines emitted by :mod:`tts_announcements.notify` on hook routing.
_CLAUDE_EVENT_RE = re.compile(
    r"\[notify\]\s+Claude event=(?P<event>\S+)(?:\s+project=\S+)?\s+cwd=(?P<cwd>\S+)"
)
_GROK_EVENT_RE = re.compile(
    r"\[notify\]\s+Grok event=(?P<event>\S+)(?:\s+project=\S+)?(?:\s+session_scoped=\S+)?\s+cwd=(?P<cwd>\S+)"
)
_CLINE_EVENT_RE = re.compile(
    r"\[notify\]\s+Cline event=(?P<event>\S+)(?:\s+project=(?P<project>\S+))?"
)
_CODEX_TYPE_RE = re.compile(
    r"\[notify\]\s+(?P<label>\S+)\s+type=(?P<event_type>\S+)\s+cwd=(?P<cwd>\S+)"
)
_IDLE_SKIP_RE = re.compile(r"skip clarify for idle notification:\s+'(?P<message>[^']*)'")
_CLARIFY_OK_RE = re.compile(r"tracker ok for args \['clarify'\]")
_LOG_TIMESTAMP_RE = re.compile(
    r"^(?P<stamp>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"(?:[,.]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
)
logger = get_logger(__name__, "attention_log_watcher.log")


def notify_log_event_at(line: str) -> datetime | None:
    """Parse a notify.log instant; TTS's timezone-free timestamps are local time.

    Replaying an old log with the poll time would turn past questions into new
    attention pulses every time the monitor restarts.
    """
    match = _LOG_TIMESTAMP_RE.match(line)
    if match is None:
        return None
    try:
        parsed = datetime.fromisoformat(match.group("stamp").replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc)


@dataclass
class NotifyLogTailState:
    """Durable notify.log tail cursor and cross-poll clarify pairing state.

    Attributes:
        offsets: Per-log-path byte offsets persisted across daemon polls.
        pending_by_path: Per-log-path ``(payload, cwd, project)`` awaiting a
            following ``tracker ok … clarify`` line (e.g. Cline ``tool_call``).
    """

    offsets: dict[str, int] = field(default_factory=dict)
    pending_by_path: dict[str, tuple[dict[str, Any], str, str]] = field(
        default_factory=dict
    )


def default_notify_log_paths() -> list[Path]:
    """Return candidate notify.log locations (newest existing file wins per poll)."""
    candidates: list[Path] = []
    for env_name in ("ATTS_LOG_DIR", "ACC_LOG_DIR"):
        configured = os.environ.get(env_name, "").strip()
        if configured:
            candidates.append(Path(configured).expanduser() / "notify.log")
    candidates.extend(
        [
            Path.home() / ".local/share/codex-claude-tts-announcements/.log/notify.log",
            Path(__file__).resolve().parents[3]
            / "linux_codex_claude_code_tts_announcements"
            / ".log"
            / "notify.log",
            Path.home() / ".codex/notify.log",
        ]
    )
    seen: set[Path] = set()
    ordered: list[Path] = []
    for path in candidates:
        resolved = path.expanduser()
        if resolved in seen:
            continue
        seen.add(resolved)
        ordered.append(resolved)
    return ordered


def payload_from_notify_log_line(line: str) -> dict[str, Any] | None:
    """Build a hook-shaped payload from one TTS notify.log line.

    Returns:
        A dict suitable for :func:`classify_attention_payload`, or ``None`` when
        the line does not describe a routable hook event.
    """
    if _IDLE_SKIP_RE.search(line):
        return None
    match = _CLAUDE_EVENT_RE.search(line)
    if match:
        return {
            "hook_event_name": match.group("event"),
            "cwd": match.group("cwd"),
        }
    match = _GROK_EVENT_RE.search(line)
    if match:
        return {
            "GROK_EVENT": match.group("event"),
            "cwd": match.group("cwd"),
        }
    match = _CLINE_EVENT_RE.search(line)
    if match:
        payload = {"hookName": match.group("event")}
        project = match.group("project")
        if project:
            payload["project"] = project
        return payload
    match = _CODEX_TYPE_RE.search(line)
    if match:
        event_type = match.group("event_type")
        payload: dict[str, Any] = {"type": event_type, "cwd": match.group("cwd")}
        if event_type == "PermissionRequest":
            payload["hook_event_name"] = "PermissionRequest"
        return payload
    if _CLARIFY_OK_RE.search(line):
        return {"_clarify_fired": True}
    return None


def note_ids_for_cwd(agents: list[dict[str, Any]], cwd: str) -> list[str]:
    """Return linked note ids whose tracker agent cwd/project_path matches ``cwd``."""
    normalized = _normalize_path(cwd)
    if not normalized:
        return []
    matches: list[str] = []
    for agent in agents:
        note_id, _notes_file = phrase_automation_link_from_agent(agent)
        if not note_id:
            continue
        agent_paths = {
            _normalize_path(str(agent.get("cwd") or "")),
            _normalize_path(str(agent.get("project_path") or "")),
        }
        if normalized in agent_paths:
            matches.append(note_id)
    return matches


def note_ids_for_project(agents: list[dict[str, Any]], project: str) -> list[str]:
    """Return linked note ids whose tracker agent project label/path matches."""
    normalized = _normalize_project_identity(project)
    if not normalized:
        return []
    matches: list[str] = []
    for agent in agents:
        note_id, _notes_file = phrase_automation_link_from_agent(agent)
        if not note_id:
            continue
        identities = {
            _normalize_project_identity(str(agent.get("project_name") or "")),
            _normalize_project_identity(str(agent.get("project_path") or "")),
            _normalize_project_identity(Path(str(agent.get("project_path") or "")).name),
        }
        if normalized in identities:
            matches.append(note_id)
    return matches


def _record_attention_for_agents(
    agents: list[dict[str, Any]],
    *,
    cwd: str,
    project: str,
    at: datetime,
    pulses_path: Path | None,
) -> None:
    note_ids = set(note_ids_for_cwd(agents, cwd))
    note_ids.update(note_ids_for_project(agents, project))
    path = pulses_path or default_pulses_path()
    for note_id in note_ids:
        record_attention_pulse(note_id, at=at, run_token="", pulses_path=path)


def ingest_attention_from_notify_logs(
    agents: list[dict[str, Any]],
    *,
    state: NotifyLogTailState,
    now: datetime | None = None,
    log_paths: list[Path] | None = None,
    pulses_path: Path | None = None,
    ttl_seconds: float = DEFAULT_ATTENTION_TTL_SECONDS,
) -> NotifyLogTailState:
    """Tail notify.log files, classify attention events, record pulses.

    Args:
        agents: Linked tracker agents used to map ``cwd`` / project → note id.
        state: Durable tail offsets and per-path clarify pairing state; updated
            in place across daemon polls.
        now: Reference time for accepting recent log events; defaults to UTC now.
        log_paths: Optional explicit notify.log paths for tests.
        pulses_path: Optional attention pulse store path.
        ttl_seconds: Maximum event age eligible to raise attention.

    Returns:
        The same ``state`` object (mutated in place).
    """
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    paths = log_paths if log_paths is not None else default_notify_log_paths()

    for path in paths:
        path_key = str(path)
        if not path.is_file():
            continue
        start = state.offsets.get(path_key, 0)
        try:
            # Read only the new tail: these logs reach many megabytes.
            with path.open("rb") as log:
                if start > log.seek(0, 2):
                    start = 0
                log.seek(start)
                raw = log.read()
        except OSError:
            continue
        chunk = raw.decode("utf-8", errors="replace")
        state.offsets[path_key] = start + len(raw)
        skipped_stale = 0
        skipped_undated = 0
        for line in chunk.splitlines():
            payload = payload_from_notify_log_line(line)
            if payload is None:
                continue
            event_at = notify_log_event_at(line)
            if event_at is None:
                skipped_undated += 1
                continue
            age = (reference - event_at).total_seconds()
            if age > max(float(ttl_seconds), 0.0) or age < -30.0:
                skipped_stale += 1
                continue
            if payload.get("_clarify_fired"):
                pending = state.pending_by_path.get(path_key)
                if pending is not None:
                    pending_payload, pending_cwd, pending_project = pending
                    candidate = synthesize_cline_clarify_payload(pending_payload)
                    if classify_attention_payload(candidate):
                        _record_attention_for_agents(
                            agents,
                            cwd=str(candidate.get("cwd") or pending_cwd),
                            project=str(candidate.get("project") or pending_project),
                            at=event_at,
                            pulses_path=pulses_path,
                        )
                        state.pending_by_path.pop(path_key, None)
                continue
            event = str(payload.get("hook_event_name") or payload.get("type") or "")
            message = str(payload.get("message") or "")
            if event == "Notification" and is_idle_claude_notification(event, message):
                continue
            pending_cwd = str(payload.get("cwd") or "")
            pending_project = str(payload.get("project") or "")
            state.pending_by_path[path_key] = (payload, pending_cwd, pending_project)
            if classify_attention_payload(payload):
                _record_attention_for_agents(
                    agents,
                    cwd=pending_cwd,
                    project=pending_project,
                    at=event_at,
                    pulses_path=pulses_path,
                )
        if skipped_stale or skipped_undated:
            logger.info(
                "notify log replay ignored path=%s stale=%s undated=%s",
                path, skipped_stale, skipped_undated,
            )
    return state


def _normalize_project_identity(value: str) -> str:
    text = (value or "").strip().casefold().replace("_", " ")
    return " ".join(text.split())


def _normalize_path(path: str) -> str:
    text = (path or "").strip()
    if not text:
        return ""
    try:
        return str(Path(text).expanduser().resolve())
    except OSError:
        return text.rstrip("/")
