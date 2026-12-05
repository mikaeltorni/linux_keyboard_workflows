"""Resolve task worktrees from live ACC titles or structured Codex calls.

Agents are launched from a repository checkout and may create their dedicated
worktree afterward, including in another repository when resuming a task. The
tracker therefore retains the launch path, while Codex's structured execution
calls record the exact ``workdir`` used for task actions. This module reads only
those tool-call fields, incrementally caches the session log, and ignores prompt,
assistant, and tool-output content.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any

from ..notes.agent_title import ACC_MAIN_CHECKOUT_WORKTREE_LABEL, split_acc_title
from ..notes.project_worktrees import list_worktree_records

_SESSION_ID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_WORKDIR_RE = re.compile(r'["\']workdir["\']\s*:\s*"((?:\\.|[^"\\])*)"')
_EXECUTION_TOOL_NAMES = {"exec", "exec_command", "functions.exec"}


def _review_request(agent: dict[str, Any]) -> tuple[Path, tuple[str, str | None, str] | None]:
    """Parse launch identity and strip only ACC's trailing worktree count badge.

    Parameters: agent - cached metadata including the published window title.
    Returns: launch path and parsed ACC title fields, with display counters removed.
    """
    print(f"agent={object.__repr__(agent)}")
    launch = Path(str(agent.get("project_path") or agent.get("cwd") or ".")).expanduser().resolve()
    title = str(agent.get("review_window_title") or "").strip()
    result = launch, split_acc_title(title)
    print(result)
    return result


@dataclass
class _SessionCursor:
    """Incremental parse state for one tracked agent session file."""

    path: Path | None = None
    offset: int = 0
    carry: bytes = b""
    linked_worktrees: list[Path] = field(default_factory=list)
    resolved: Path | None = None


class ReviewWorktreeResolver:
    """Map tracker launch rows to their most recently used linked worktree."""

    def __init__(self, *, logger=None):
        """Create an empty per-agent session-log cache.

        Args:
            logger: Optional centralized Phrase Automation logger.
        """
        self.logger = logger
        self._sessions: dict[str, _SessionCursor] = {}
        self._published_worktrees: dict[tuple[str, str], Path] = {}

    def resolve(self, agent: dict[str, Any]) -> Path:
        """Resolve one live review request through its owned task metadata.

        Parameters: self - cached resolver; agent - exact tracker/launch metadata.
        Returns: the named task worktree, or the existing launch fallback.
        """
        print(f"self={object.__repr__(self)}, agent={object.__repr__(agent)}")
        launch, segments = _review_request(agent)
        result = self._resolve_worktree(agent, launch, segments)
        print(result)
        return result

    def _resolve_worktree(
        self, agent: dict[str, Any], launch: Path,
        segments: tuple[str, str | None, str] | None,
    ) -> Path:
        """Find a named registered checkout or the exact session's tool history.

        Parameters: self - cached resolver; agent - owned launch metadata;
            launch - parsed launch checkout; segments - parsed ACC title fields.
        Returns: the task checkout; missing metadata retains the launch fallback.
        """
        print(f"self={object.__repr__(self)}, agent={object.__repr__(agent)}, launch={launch}, segments={segments}")
        launch_root = _checkout_root(launch)
        if (
            launch_root is not None
            and segments is not None
            and segments[2] != ACC_MAIN_CHECKOUT_WORKTREE_LABEL
        ):
            name = segments[2]
            cache_key = (str(launch_root), name)
            published = self._published_worktrees.get(cache_key)
            if published is not None and (published / ".git").is_file():
                print(published)
                return published
            for record in list_worktree_records(launch_root):
                candidate = Path(record.path)
                if candidate.name == name and (candidate / ".git").is_file():
                    self._published_worktrees[cache_key] = candidate.resolve()
                    if self.logger is not None:
                        self.logger.info(
                            "code_review/worktree_resolver.py:published_worktree_resolved",
                            token=str(agent.get("token") or ""),
                            worktree_path=str(candidate),
                        )
                    result = candidate.resolve()
                    print(result)
                    return result
        if launch_root is None or str(agent.get("kind") or "").strip() != "codex":
            print(launch)
            return launch
        session_id = _session_id(agent)
        if not session_id:
            print(launch_root)
            return launch_root
        token = str(agent.get("token") or session_id).strip() or session_id
        cursor = self._sessions.setdefault(token, _SessionCursor())
        session_file = (
            cursor.path if cursor.path is not None and session_id in cursor.path.name
            else _find_session_file(agent, session_id)
        )
        if session_file is None:
            print(launch_root)
            return launch_root
        if cursor.path != session_file:
            cursor.path = session_file
            cursor.offset = 0
            cursor.carry = b""
            cursor.linked_worktrees.clear()
        self._consume_new_calls(cursor)
        resolved = self._latest_existing_worktree(
            cursor, launch_root, segments[2] if segments is not None else None
        )
        if resolved != cursor.resolved:
            cursor.resolved = resolved
            if self.logger is not None:
                self.logger.info(
                    "code_review/worktree_resolver.py:resolved",
                    token=token,
                    launch_path=str(launch_root),
                    worktree_path=str(resolved),
                )
        print(resolved)
        return resolved

    def _consume_new_calls(self, cursor: _SessionCursor) -> None:
        """Parse newly appended structured execution calls for one session."""
        assert cursor.path is not None
        try:
            size = cursor.path.stat().st_size
            if size < cursor.offset:
                cursor.offset = 0
                cursor.carry = b""
                cursor.linked_worktrees.clear()
            with cursor.path.open("rb") as handle:
                handle.seek(cursor.offset)
                chunk = handle.read()
                cursor.offset = handle.tell()
        except OSError:
            return
        if not chunk:
            return
        records = (cursor.carry + chunk).split(b"\n")
        cursor.carry = records.pop()
        for raw in records:
            workdir = _structured_execution_workdir(raw)
            if workdir is None:
                continue
            checkout = _checkout_root(workdir)
            if checkout is None or not (checkout / ".git").is_file():
                continue
            if not cursor.linked_worktrees or cursor.linked_worktrees[-1] != checkout:
                cursor.linked_worktrees.append(checkout)

    @staticmethod
    def _latest_existing_worktree(
        cursor: _SessionCursor, launch_root: Path, worktree_name: str | None = None,
    ) -> Path:
        """Select the named checkout even after later unrelated diagnostic calls.

        Parameters: cursor - exact session's parsed checkout history;
            launch_root - fallback checkout; worktree_name - optional title identity.
        Returns: newest existing matching checkout, or the launch fallback.
        """
        print(f"cursor={object.__repr__(cursor)}, launch_root={launch_root}, worktree_name={worktree_name}")
        for worktree in reversed(cursor.linked_worktrees):
            if (worktree_name is None or worktree.name == worktree_name) and (
                worktree.is_dir() and (worktree / ".git").is_file()
            ):
                result = worktree.resolve()
                print(result)
                return result
        result = launch_root.resolve()
        print(result)
        return result


def _session_id(agent: dict[str, Any]) -> str:
    """Prefer the exact native runtime UUID over legacy command-based discovery.

    Parameters: agent - copied tracker metadata enriched from its matched launch.
    Returns: native rollout UUID, or an empty string when metadata is missing.
    """
    print(f"agent={object.__repr__(agent)}")
    for key in ("runtime_session_id", "active_turn_id", "task_description", "command"):
        matches = _SESSION_ID_RE.findall(str(agent.get(key) or ""))
        if matches:
            result = matches[-1]
            print(result)
            return result
    print("")
    return ""


def _find_session_file(agent: dict[str, Any], session_id: str) -> Path | None:
    """Locate the rollout JSONL under the agent's recorded Codex home."""
    codex_home = Path(str(agent.get("codex_home") or Path.home() / ".codex")).expanduser()
    sessions = codex_home / "sessions"
    try:
        matches = list(sessions.rglob(f"*{session_id}.jsonl"))
        return max(matches, key=lambda item: item.stat().st_mtime_ns) if matches else None
    except OSError:
        return None


def _structured_execution_workdir(raw: bytes) -> Path | None:
    """Extract ``workdir`` only from a structured execution tool-call record."""
    try:
        record = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
        return None
    payload = record.get("payload") if isinstance(record, dict) else None
    if not isinstance(payload, dict) or payload.get("name") not in _EXECUTION_TOOL_NAMES:
        return None
    arguments = payload.get("input")
    if arguments is None:
        arguments = payload.get("arguments")
    if isinstance(arguments, dict):
        value = arguments.get("workdir")
        return Path(str(value)).expanduser() if value else None
    if not isinstance(arguments, str):
        return None
    try:
        decoded = json.loads(arguments)
    except json.JSONDecodeError:
        decoded = None
    if isinstance(decoded, dict) and decoded.get("workdir"):
        return Path(str(decoded["workdir"])).expanduser()
    match = _WORKDIR_RE.search(arguments)
    if not match:
        return None
    try:
        value = json.loads(f'"{match.group(1)}"')
    except json.JSONDecodeError:
        return None
    return Path(value).expanduser() if value else None


def _checkout_root(path: Path) -> Path | None:
    """Return the nearest ancestor containing Git checkout metadata."""
    candidate = path if path.is_dir() else path.parent
    for current in (candidate, *candidate.parents):
        if (current / ".git").exists():
            return current.resolve()
    return None
