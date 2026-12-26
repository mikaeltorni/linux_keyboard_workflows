"""Agent sessions that can be reviewed, from Agent Command Center's cached state."""

from __future__ import annotations

from collections.abc import Callable
import os
from pathlib import Path
import re
from typing import Any

from .. import native
from ..notes.agent_title import split_acc_title
from .models import ReviewSession


def _mark(value: Any) -> Any:
    """Copy JSON data, marking path bytes that are not UTF-8 for the native library.

    Parameters: value - JSON data.
    Returns: a copy where each such byte is a zero character and the byte's value.
    """
    # Called for every tracker value, so it does not print.
    if isinstance(value, dict):
        return {name: _mark(item) for name, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_mark(item) for item in value]
    if isinstance(value, str):
        return re.sub("[\udc80-\udcff]", lambda found: "\0" + chr(ord(found[0]) - 0xDC00), value)
    return value


def _unmark(value: Any) -> Any:
    """Restore path bytes marked by ``_mark``.

    Parameters: value - JSON data.
    Returns: the original data.
    """
    # Called for every tracker value, so it does not print.
    if isinstance(value, dict):
        return {name: _unmark(item) for name, item in value.items()}
    if isinstance(value, list):
        return [_unmark(item) for item in value]
    if isinstance(value, str):
        return re.sub("\0([\x80-\xff])", lambda found: chr(ord(found[1]) + 0xDC00), value)
    return value


class ReviewWorktreeResolver:
    """Find the worktree that a running agent works in."""

    def __init__(self, *, logger=None):
        """Remember what was logged.

        Parameters: self - resolver; logger - optional central logger.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} logger={logger}")
        self.logger = logger
        self._logged: dict[str, Path] = {}
        print(None)

    def resolve(self, agent: dict[str, Any]) -> Path:
        """Find one agent's checkout from its window title or Codex session log.

        Parameters: self - resolver; agent - tracker row from ``build_review_sessions``.
        Returns: the task worktree, or the folder the agent started in.
        """
        print(f"self={object.__repr__(self)}, agent={object.__repr__(agent)}")
        found = native.call("review_task_folder", agent=_mark(agent))
        result = Path(os.fsdecode(found["path"].encode("latin-1")))
        token = str(agent.get("token") or "")
        if self.logger is not None and found["source"] and self._logged.get(token) != result:
            self._logged[token] = result
            self.logger.info("code_review/sessions.py:worktree_resolved", token=token,
                             source=found["source"], worktree_path=str(result))
        print(result)
        return result


def build_review_sessions(
    agents: list[dict[str, Any]],
    *,
    registry: list[dict[str, Any]],
    tmux_sessions: list[str],
    resolve_project_path: Callable[[dict[str, Any]], str | Path] | None = None,
    in_progress_note_ids: set[str] | None = None,
    tmux_titles: dict[str, str] | None = None,
    note_session_ids: dict[str, str] | None = None,
) -> list[ReviewSession]:
    """List the sessions that can be reviewed.

    Parameters: agents - tracker rows; registry - started sessions; tmux_sessions - open
        session names; resolve_project_path - finds the checkout of an agent row;
        in_progress_note_ids - current notes; tmux_titles - window titles by session name;
        note_session_ids - sessions by note, as found by the monitor.
    Returns: sessions sorted by project, instance and token.
    """
    print(f"agents={object.__repr__(agents)}, registry={object.__repr__(registry)}, tmux_sessions={tmux_sessions}, resolve_project_path={resolve_project_path}, in_progress_note_ids={in_progress_note_ids}, tmux_titles={tmux_titles}, note_session_ids={note_session_ids}")
    rows = _unmark(native.call("review_sessions", **_mark({
        "agents": agents, "registry": registry, "tmux_sessions": tmux_sessions,
        "note_ids": in_progress_note_ids or set(), "titles": tmux_titles or {},
        "note_sessions": note_session_ids or {},
    })))
    result = []
    for row in rows:
        path = row["session"]["source_project_path"]
        if resolve_project_path is not None:
            path = str(resolve_project_path(row["agent"]))
        result.append(ReviewSession(project_path=path, **row["session"]))
    print(result)
    return result


def match_sessions_for_title(sessions: list[ReviewSession], title: str) -> list[ReviewSession]:
    """Find the one session that a kitty window title belongs to.

    Parameters: sessions - live sessions in display order; title - focused window title.
    Returns: that session, or an empty list when none or several fit.
    """
    print(f"sessions={sessions} title={title}")
    rows = [{"task": item.task_description, "project": item.project_name, "path": item.project_path,
             "owner": item.note_id or item.token} for item in sessions]
    index = native.call("review_match_title", sessions=_mark(rows), title=_mark(title))
    result = [] if index is None else [sessions[index]]
    print(result)
    return result


def match_note_ids_for_agent_title(notes: list[tuple[str, str | None]], title: str) -> list[str]:
    """Find the notes whose saved agent title fits a window title.

    Parameters: notes - note ids and their saved titles; title - focused window title.
    Returns: note ids from the closest kind of match only.
    """
    print(f"notes={notes} title={title}")
    result = _unmark(native.call("review_match_notes", notes=_mark(notes), title=_mark(title or "")))
    print(result)
    return result


def _acc_title_summary(title: str) -> str:
    """Read the task from an agent's window title.

    Parameters: title - window title.
    Returns: the task, or the whole title when it has another form.
    """
    print(f"title={title}")
    text = " ".join((title or "").split())
    segments = split_acc_title(text)
    result = segments[0] if segments is not None else text
    print(result)
    return result
