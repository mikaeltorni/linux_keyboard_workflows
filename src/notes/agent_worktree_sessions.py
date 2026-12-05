"""Which agent sessions are running in which worktree, from live tmux titles.

The Alt+W breakdown answers "how much uncommitted code sits in each checkout".
The obvious follow-up question is "and who is writing it?" — a worktree with
+400/-12 means something different when an agent is still typing into it than
when it was abandoned last week.

Agent Command Center already publishes that mapping: every ACC tmux session
(``acc-<harness>-<id>``) renames its window to

    ``<AI task description> - <worktree name>``

with the literal ``no worktree`` in the second field when the agent runs in the
project's live checkout. Legacy titles also carry a project field between the
description and worktree. That window title is therefore the single source of
truth for "session X is assigned to worktree Y, working on Z" — it needs no
registry read, no ACC lock, and it is exactly what the user sees in their tmux
status line. This module parses it into records the notes overlay can render
under the matching checkout row.

Components:
    - AgentWorktreeSession: One live agent session and its worktree assignment.
    - parse_session_title: Split one published window title into its fields.
    - worktree_sessions: Parse every live ACC window title into records.
    - AgentWorktreeSessionCache: TTL cache keeping tmux off the evdev thread.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from ..agent_monitor.tmux_probe import default_list_tmux_window_titles
from ..debug_logger import DebugLogger
from .agent_title import split_acc_title

#: Worktree field ACC publishes when the agent runs in the project's checkout.
NO_WORKTREE_TEXT = "no worktree"

#: How long a parsed tmux snapshot stays fresh. Window titles change only when
#: an agent starts, finishes, or is re-titled, so a few seconds is plenty.
_SESSION_TTL_SECONDS = 5.0


@dataclass(frozen=True)
class AgentWorktreeSession:
    """One live ACC agent session and the checkout it was launched in.

    Attributes:
        session: The tmux session name (``acc-claude-1e440687b90f``).
        harness: The agent harness taken from the session name (``claude``,
            ``codex``, ``grok``…), or an empty string when unrecognisable.
        description: The AI-generated task description ACC published.
        project: The legacy project-name field, or an empty string for current
            projectless titles.
        worktree: The worktree directory name, or ``None`` when the session
            runs in the project's live checkout (``no worktree``).
    """

    session: str
    harness: str
    description: str
    project: str
    worktree: str | None


def _harness_of(session: str) -> str:
    """Return the harness segment of an ``acc-<harness>-<id>`` session name.

    Args:
        session: tmux session name.

    Returns:
        The harness word, or an empty string when the name does not match.
    """
    parts = session.split("-")
    return parts[1] if len(parts) >= 3 and parts[0] == "acc" else ""


def parse_session_title(session: str, title: str) -> AgentWorktreeSession | None:
    """Parse one published ACC window title into a session record.

    Current titles use ``"<description> - <worktree>"``; legacy titles use
    ``"<description> - <project> - <worktree>"``. The description itself may
    contain " - ", so trailing fields are split off from the right. Plain
    ``shell`` or ``monitor`` window titles yield ``None``.

    Args:
        session: tmux session name the title belongs to.
        title: The window title text.

    Returns:
        The parsed record, or ``None`` when the title is not an ACC title.
    """
    parts = [part.strip() for part in title.split(" - ")]
    if len(parts) >= 3:
        # Compatibility for early ACC titles whose display project contained
        # spaces. Those titles always dedicate the last two segments to the
        # project and worktree, even when the description also has dashes.
        worktree_text = parts[-1]
        project = parts[-2]
        description = " - ".join(parts[:-2]).strip()
        worktree = worktree_text.split(" [", 1)[0].strip()
    else:
        segments = split_acc_title(title)
        if segments is None:
            return None
        description, project_or_none, worktree = segments
        project = project_or_none or ""
    if not worktree or worktree.lower() == NO_WORKTREE_TEXT:
        worktree = None
    return AgentWorktreeSession(
        session=session,
        harness=_harness_of(session),
        description=description,
        project=project,
        worktree=worktree,
    )


def worktree_name_from_title(title: str | None) -> str | None:
    """Return the worktree directory name a published ACC title carries.

    A note that launched an agent keeps the published title in
    ``NoteEntry.agent_task``, so the title is a *persisted* note→worktree link
    that outlives the tmux session: the row can still report its checkout's lag
    long after the agent exited. Truncated titles (the store may hold an
    ellipsis-clipped copy) yield a name that simply resolves to no directory.

    Args:
        title: A stored current or legacy ACC title.

    Returns:
        The worktree directory name, or ``None`` when the title is absent, not
        an ACC title, or names the project's live checkout.
    """
    text = (title or "").strip()
    if not text:
        return None
    record = parse_session_title("", text)
    return record.worktree if record is not None else None


def worktree_sessions(
    lister: Callable[[], dict[str, str] | None] = default_list_tmux_window_titles,
) -> tuple[AgentWorktreeSession, ...]:
    """Return every live ACC session with a parsed worktree assignment.

    Args:
        lister: Callable returning ``{session_name: window_title}`` for live
            ACC sessions (injectable for tests); ``None`` means tmux is
            unavailable.

    Returns:
        Parsed records in session-name order; empty when tmux is unavailable.
    """
    titles = lister() or {}
    records = []
    for session in sorted(titles):
        record = parse_session_title(session, titles[session])
        if record is not None:
            records.append(record)
    return tuple(records)


def sessions_by_worktree(
    records: tuple[AgentWorktreeSession, ...],
) -> dict[str, tuple[AgentWorktreeSession, ...]]:
    """Group ``records`` by worktree directory name.

    Sessions running in a project's live checkout (no worktree) are dropped:
    the breakdown attaches them by checkout label, and the live checkout's
    label is the repository directory name, which ACC does not publish.

    Args:
        records: Parsed session records.

    Returns:
        Mapping of worktree directory name to the sessions running in it.
    """
    grouped: dict[str, list[AgentWorktreeSession]] = {}
    for record in records:
        if record.worktree:
            grouped.setdefault(record.worktree, []).append(record)
    return {name: tuple(rows) for name, rows in grouped.items()}


class AgentWorktreeSessionCache:
    """TTL cache of the parsed tmux session map.

    Mirrors the per-project indicator caches: a cold read computes once so the
    first paint carries data, fresh reads return with no work, and a stale read
    returns the last snapshot while a daemon thread re-runs ``tmux``. That
    keeps the subprocess off the evdev render thread on every key repeat.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _SESSION_TTL_SECONDS,
        lister: Callable[
            [], dict[str, str] | None
        ] = default_list_tmux_window_titles,
        logger: DebugLogger | None = None,
    ) -> None:
        """Create an empty cache.

        Args:
            ttl_seconds: How long a snapshot stays fresh.
            lister: Window-title lister (injectable for tests).
            logger: Centralized debug logger; defaults to a private instance.
        """
        self._ttl = max(float(ttl_seconds), 0.0)
        self._lister = lister
        self._logger = logger or DebugLogger()
        self._lock = threading.Lock()
        self._records: tuple[AgentWorktreeSession, ...] = ()
        self._captured_at: float | None = None
        self._in_flight = False

    def _refresh(self) -> tuple[AgentWorktreeSession, ...]:
        """Re-read tmux and store the parsed snapshot.

        Returns:
            The freshly parsed records (empty when tmux is unavailable).
        """
        try:
            records = worktree_sessions(self._lister)
        except OSError as error:  # pragma: no cover - tmux vanished mid-read
            self._logger.warn(
                "agent_worktree_sessions.py_refresh", error=str(error)
            )
            records = ()
        with self._lock:
            self._records = records
            self._captured_at = time.monotonic()
            self._in_flight = False
        self._logger.log_entry(
            "agent_worktree_sessions.py_refresh", sessions=len(records)
        )
        return records

    def _spawn_refresh(self) -> None:
        """Start a daemon thread that recomputes the snapshot, at most one."""
        with self._lock:
            if self._in_flight:
                return
            self._in_flight = True
        threading.Thread(target=self._refresh, daemon=True).start()

    def snapshot(self) -> tuple[AgentWorktreeSession, ...]:
        """Return the live session records, refreshing in the background.

        Returns:
            The last known records; computed synchronously on a cold cache.
        """
        with self._lock:
            captured_at = self._captured_at
            records = self._records
        if captured_at is None:
            return self._refresh()
        if time.monotonic() - captured_at >= self._ttl:
            self._spawn_refresh()
        return records

    def by_worktree(self) -> dict[str, tuple[AgentWorktreeSession, ...]]:
        """Return the current snapshot grouped by worktree directory name."""
        return sessions_by_worktree(self.snapshot())
