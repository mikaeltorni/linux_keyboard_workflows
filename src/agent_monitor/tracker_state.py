"""Read codex-agent-tracker state and session registry for monitor correlation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..json_document_cache import read_json_document

KBW_IN_PROGRESS_NOTE_ID_ENV = "KBW_IN_PROGRESS_NOTE_ID"
KBW_NOTES_FILE_ENV = "KBW_NOTES_FILE"
# Sessions launched before the KBW_ rename keep these names in the ACC registry.
LEGACY_LINK_NAMES = {
    KBW_IN_PROGRESS_NOTE_ID_ENV: "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID",
    KBW_NOTES_FILE_ENV: "PHRASE_AUTOMATION_NOTES_FILE",
}
REGISTRY_RELATIVE = "sessions/registry.json"


def default_state_dir() -> Path:
    """Return the tracker state directory (``ACC_TRACKER_STATE_DIR``)."""
    return Path(
        os.environ.get(
            "ACC_TRACKER_STATE_DIR",
            Path.home() / ".local/state/codex-agent-tracker",
        )
    )


def read_tracker_state(state_file: Path | None = None) -> dict[str, Any]:
    """Load tracker ``state.json``; returns ``{"agents": {}}`` when absent."""
    path = state_file or (default_state_dir() / "state.json")
    try:
        raw = read_json_document(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return {"agents": {}}
    if not isinstance(raw, dict):
        return {"agents": {}}
    agents = raw.get("agents")
    if not isinstance(agents, dict):
        return {**raw, "agents": {}}
    return raw


def with_current_link_names(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expose pre-rename note links under their current variable names.

    Parameters: rows - decoded registry rows, left unmodified.
    Returns: rows in order, copying only those that need a current name added.
    """
    print(f"rows={len(rows)}")
    result = []
    for row in rows:
        env = row.get("launch_env")
        if isinstance(env, dict):
            added = {
                current: env[legacy]
                for current, legacy in LEGACY_LINK_NAMES.items()
                if not env.get(current) and env.get(legacy)
            }
            if added:
                row = {**row, "launch_env": {**env, **added}}
        result.append(row)
    print(f"result={len(result)}")
    return result


def read_session_registry(registry_file: Path | None = None) -> list[dict[str, Any]]:
    """Load wrapped ACC session registry rows with current note-link names.

    Parameters: registry_file - registry path; None selects the tracker state directory.
    Returns: session rows, or an empty list when the registry is unusable.
    """
    print(f"registry_file={registry_file}")
    path = registry_file or (default_state_dir() / REGISTRY_RELATIVE)
    try:
        raw = read_json_document(path)
    except (OSError, ValueError, json.JSONDecodeError):
        print([])
        return []
    sessions = raw.get("sessions") if isinstance(raw, dict) else None
    if not isinstance(sessions, dict):
        print([])
        return []
    result = with_current_link_names(
        [dict(item) for item in sessions.values() if isinstance(item, dict)]
    )
    print(f"result=<{len(result)} session rows>")
    return result


def phrase_automation_link_from_agent(agent: dict[str, Any]) -> tuple[str, str]:
    """Return ``(note_id, notes_file)`` stored on a tracker agent record."""
    return (
        str(agent.get("phrase_automation_note_id") or "").strip(),
        str(agent.get("phrase_automation_notes_file") or "").strip(),
    )


def phrase_automation_link_from_registry(entry: dict[str, Any]) -> tuple[str, str]:
    """Return handoff env vars copied into a registry ``launch_env``."""
    launch_env = entry.get("launch_env") or {}
    if not isinstance(launch_env, dict):
        launch_env = {}
    return (
        str(launch_env.get(KBW_IN_PROGRESS_NOTE_ID_ENV) or "").strip(),
        str(launch_env.get(KBW_NOTES_FILE_ENV) or "").strip(),
    )


def registry_rows_with_phrase_automation_link(
    registry: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return registry rows whose launch env still carries a handoff note id."""
    linked: list[dict[str, Any]] = []
    for entry in registry:
        note_id, _notes_file = phrase_automation_link_from_registry(entry)
        if note_id:
            linked.append(entry)
    return linked


def all_tracker_agents(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Return every agent dict from tracker ``state.json`` (linked or not)."""
    agents = state.get("agents") or {}
    if not isinstance(agents, dict):
        return []
    return [dict(agent) for agent in agents.values() if isinstance(agent, dict)]


def default_memory_path() -> Path:
    """Find the file that keeps stages after their terminal closes.

    Parameters: none.
    Returns: its path in the user's state folder.
    """
    print("parameters=none")
    root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    result = root / "phrase-automation" / "agent-phase-memory.json"
    print(result)
    return result


def notify_logs() -> list[Path]:
    """List where the announcement service may write its log.

    Parameters: none.
    Returns: distinct paths that need not exist.
    """
    print("parameters=none")
    configured = [os.environ.get(name, "").strip() for name in ("ATTS_LOG_DIR", "ACC_LOG_DIR")]
    folders = [
        *(Path(folder).expanduser() for folder in configured if folder),
        Path.home() / ".local/share/codex-claude-tts-announcements/.log",
        Path(__file__).resolve().parents[3] / "linux_codex_claude_code_tts_announcements" / ".log",
        Path.home() / ".codex",
    ]
    result = list(dict.fromkeys(folder / "notify.log" for folder in folders))
    print(result)
    return result
