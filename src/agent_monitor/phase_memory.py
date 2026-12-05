"""Persist sticky agent phases (INTERRUPTED/STOPPED/DRAFT) across restarts.

The monitor derives browse-row badges from *live* tmux panes and the tracker's
in-memory turn state, so anything that kills the tmux server — most notably a
reboot — erases the fact that a run was interrupted, blocked, or holding unsent
draft text: the dead run falls straight to ``DONE``.

This module keeps a small phrase-automation-owned JSON journal keyed by
in-progress note id so those phases, and the draft text the user typed but never
sent, survive the restart. Entries are refreshed while the run is live, dropped
as soon as the live run moves past the sticky phase, and replayed onto dead runs
so ``INTERRUPTED`` and ``DRAFT`` are as durable as ``DONE``.

Components:
    ``default_phase_memory_path`` — XDG state location of the journal.
    ``RememberedPhase`` — one persisted note phase (plus draft text).
    ``PhaseMemory`` — thread-safe record/restore facade used by the monitor.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..base_component import BaseComponent
from .status import AgentRunPhase, AgentRunStatus

# Phases whose meaning outlives the tmux pane that produced them: a run the user
# interrupted, a run ACC reports as blocked, and a run holding unsent draft text.
STICKY_PHASES: frozenset[AgentRunPhase] = frozenset(
    {
        AgentRunPhase.INTERRUPTED,
        AgentRunPhase.STOPPED,
        AgentRunPhase.DRAFT,
        AgentRunPhase.TRANSFERRED,
    }
)

# Journal entries older than this are dropped on load so the file cannot grow
# without bound as notes are archived.
DEFAULT_MAX_ENTRY_AGE_SECONDS = 30.0 * 24 * 60 * 60


def default_phase_memory_path() -> Path:
    """Return the private XDG file holding remembered agent phases."""
    root = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return root / "phrase-automation" / "agent-phase-memory.json"


def _parse_iso(value: object) -> datetime | None:
    """Return ``value`` parsed as an aware UTC instant, or ``None``."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True)
class RememberedPhase:
    """One persisted sticky phase for an in-progress note.

    Attributes:
        phase: Sticky phase to replay while the run is not live.
        last_activity_at: Activity instant captured with the phase, so the
            restored badge keeps showing the real elapsed time.
        run_token: Tracker/registry token identifying the run that produced the
            phase; a different token means a new run and clears the memory.
        kind: Agent kind label (codex, claude, grok, …) when known.
        draft_text: Unsent input-box text captured for ``DRAFT`` phases.
        saved_at: Instant the entry was last written (used for expiry).
    """

    phase: AgentRunPhase
    last_activity_at: datetime
    run_token: str = ""
    kind: str = ""
    draft_text: str = ""
    saved_at: datetime | None = None

    def to_row(self) -> dict[str, Any]:
        """Return the JSON-serializable form of this entry."""
        return {
            "phase": self.phase.value,
            "last_activity_at": self.last_activity_at.astimezone(timezone.utc).isoformat(),
            "run_token": self.run_token,
            "kind": self.kind,
            "draft_text": self.draft_text,
            "saved_at": (self.saved_at or self.last_activity_at)
            .astimezone(timezone.utc)
            .isoformat(),
        }

    @classmethod
    def from_row(cls, row: object) -> "RememberedPhase | None":
        """Return an entry parsed from one JSON row, or ``None`` when invalid.

        Args:
            row: Candidate mapping loaded from the journal file.

        Returns:
            Parsed :class:`RememberedPhase`, or ``None`` for rows lacking a
            known sticky phase or a usable activity instant.
        """
        if not isinstance(row, Mapping):
            return None
        try:
            phase = AgentRunPhase(str(row.get("phase") or "").strip().upper())
        except ValueError:
            return None
        if phase not in STICKY_PHASES:
            return None
        activity = _parse_iso(row.get("last_activity_at"))
        if activity is None:
            return None
        draft_text = str(row.get("draft_text") or "")
        # A DRAFT badge only means something while unsent text is still in the
        # input box. Older builds journaled text-less DRAFT rows, which replayed
        # a permanent "draft underway" badge onto runs that were long done, so
        # such rows are dropped here instead of being restored.
        if phase is AgentRunPhase.DRAFT and not draft_text.strip():
            return None
        return cls(
            phase=phase,
            last_activity_at=activity,
            run_token=str(row.get("run_token") or "").strip(),
            kind=str(row.get("kind") or "").strip(),
            draft_text=draft_text,
            saved_at=_parse_iso(row.get("saved_at")) or activity,
        )

    def matches(self, other: "RememberedPhase") -> bool:
        """Return whether ``other`` carries the same content (ignoring ``saved_at``)."""
        return (
            self.phase == other.phase
            and self.last_activity_at == other.last_activity_at
            and self.run_token == other.run_token
            and self.kind == other.kind
            and self.draft_text == other.draft_text
        )


class PhaseMemory(BaseComponent):
    """Thread-safe journal of sticky agent phases that survives restarts.

    The monitor calls :meth:`record` with every polled status and then
    :meth:`restore` to replay remembered phases onto runs whose tmux pane is
    gone. Reads and writes are guarded by a lock because the monitor polls on a
    background thread while hotkey threads may query :meth:`draft_text`.
    """

    def __init__(
        self,
        path: Path | None = None,
        logger=None,
        *,
        max_entry_age_seconds: float = DEFAULT_MAX_ENTRY_AGE_SECONDS,
    ):
        """Initialize the journal and load any previously persisted entries.

        Args:
            path: Explicit journal path; defaults to the XDG state file.
            logger: Shared application debug logger.
            max_entry_age_seconds: Entries older than this are dropped on load.
        """
        super().__init__(logger)
        self._path = Path(path) if path is not None else default_phase_memory_path()
        self._max_entry_age_seconds = max(float(max_entry_age_seconds), 0.0)
        self._lock = threading.Lock()
        self._entries: dict[str, RememberedPhase] = self._load()

    @property
    def path(self) -> Path:
        """Return the journal file path."""
        return self._path

    def _load(self) -> dict[str, RememberedPhase]:
        """Return persisted entries, dropping unreadable rows and stale ones."""
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            self.logger.error(
                "agent_monitor/phase_memory.py:load_failed",
                path=str(self._path),
                error=str(error),
            )
            return {}
        rows = raw.get("by_note_id") if isinstance(raw, Mapping) else None
        if not isinstance(rows, Mapping):
            return {}
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=self._max_entry_age_seconds)
        entries: dict[str, RememberedPhase] = {}
        for note_id, row in rows.items():
            nid = str(note_id or "").strip()
            entry = RememberedPhase.from_row(row)
            if not nid or entry is None:
                continue
            if self._max_entry_age_seconds and (entry.saved_at or entry.last_activity_at) < cutoff:
                continue
            entries[nid] = entry
        return entries

    def _save_locked(self) -> None:
        """Write the in-memory journal to disk; failures are logged, not raised."""
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "by_note_id": {nid: entry.to_row() for nid, entry in self._entries.items()},
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(self._path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(self._path)
        except OSError as error:
            self.logger.error(
                "agent_monitor/phase_memory.py:save_failed",
                path=str(self._path),
                error=str(error),
            )

    def record(
        self,
        statuses: Mapping[str, AgentRunStatus],
        *,
        drafts: Mapping[str, str] | None = None,
        live_note_ids: Iterable[str] = (),
        now: datetime | None = None,
    ) -> None:
        """Persist sticky phases and forget notes whose live run moved on.

        Args:
            statuses: note_id → freshly derived status for this poll.
            drafts: note_id → unsent input-box text captured from live panes.
            live_note_ids: Note ids that currently have a live tmux pane; only
                these may clear a remembered phase, so a dead run keeps it.
            now: Reference clock stamped on written entries.
        """
        reference = now or datetime.now(timezone.utc)
        live = {str(nid) for nid in live_note_ids}
        draft_map = dict(drafts or {})
        changed = False
        with self._lock:
            for note_id, status in statuses.items():
                nid = str(note_id or "").strip()
                if not nid:
                    continue
                draft_text = (
                    draft_map.get(nid, "") if status.phase is AgentRunPhase.DRAFT else ""
                )
                # DRAFT is only worth remembering while the input box actually
                # holds unsent text: once the prompt is sent (or the detector
                # reports DRAFT for an empty box) the badge must not outlive the
                # pane, otherwise a finished run keeps advertising a draft.
                sticky = status.phase in STICKY_PHASES and (
                    status.phase is not AgentRunPhase.DRAFT or bool(draft_text.strip())
                )
                if sticky:
                    candidate = RememberedPhase(
                        phase=status.phase,
                        last_activity_at=status.last_activity_at,
                        run_token=status.run_token,
                        kind=status.kind,
                        draft_text=draft_text,
                        saved_at=reference,
                    )
                    previous = self._entries.get(nid)
                    if previous is not None and previous.matches(candidate):
                        continue
                    self._entries[nid] = candidate
                    changed = True
                    self.logger.debug(
                        "agent_monitor/phase_memory.py:remembered",
                        note_id=nid,
                        phase=status.phase.value,
                        has_draft=bool(candidate.draft_text),
                    )
                    continue
                if nid in live and self._entries.pop(nid, None) is not None:
                    changed = True
                    self.logger.debug(
                        "agent_monitor/phase_memory.py:forgot_live",
                        note_id=nid,
                        phase=status.phase.value,
                    )
            if changed:
                self._save_locked()

    def restore(
        self,
        statuses: Mapping[str, AgentRunStatus],
        *,
        live_note_ids: Iterable[str] = (),
    ) -> dict[str, AgentRunStatus]:
        """Return ``statuses`` with remembered phases replayed onto dead runs.

        A note is only overridden when it already has a status (the memory never
        resurrects badges for runs the monitor no longer knows), has no live tmux
        pane, and still belongs to the run that produced the memory.

        Args:
            statuses: note_id → freshly derived status for this poll.
            live_note_ids: Note ids with a live tmux pane; these keep the live
                phase because the pane is the better source of truth.

        Returns:
            A new mapping with remembered ``INTERRUPTED``/``STOPPED``/``DRAFT``
            phases (and their activity instants) applied.
        """
        result = dict(statuses)
        if not self._entries:
            return result
        live = {str(nid) for nid in live_note_ids}
        stale: list[str] = []
        with self._lock:
            for note_id, entry in self._entries.items():
                current = result.get(note_id)
                if current is None or note_id in live:
                    continue
                if entry.run_token and current.run_token and entry.run_token != current.run_token:
                    stale.append(note_id)
                    continue
                if current.phase is entry.phase:
                    continue
                result[note_id] = replace(
                    current,
                    phase=entry.phase,
                    last_activity_at=entry.last_activity_at,
                )
            for note_id in stale:
                self._entries.pop(note_id, None)
            if stale:
                self._save_locked()
        return result

    def draft_text(self, note_id: str) -> str:
        """Return the remembered unsent draft text for ``note_id`` (may be empty)."""
        with self._lock:
            entry = self._entries.get(str(note_id or "").strip())
        return entry.draft_text if entry is not None else ""

    def remembered_phase(self, note_id: str) -> AgentRunPhase | None:
        """Return the remembered phase for ``note_id``, or ``None``."""
        with self._lock:
            entry = self._entries.get(str(note_id or "").strip())
        return entry.phase if entry is not None else None

    def forget(self, note_id: str) -> bool:
        """Drop the remembered phase for ``note_id``.

        Args:
            note_id: In-progress note id to clear.

        Returns:
            True when an entry was removed (and the journal rewritten).
        """
        nid = str(note_id or "").strip()
        with self._lock:
            removed = self._entries.pop(nid, None) is not None
            if removed:
                self._save_locked()
        if removed:
            self.logger.debug("agent_monitor/phase_memory.py:forgot", note_id=nid)
        return removed
