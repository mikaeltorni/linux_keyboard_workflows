"""Background worker that follows agents and tells the notes about changes.

The native library reads the records and terminals. This module owns the thread,
the cached answers for the keyboard thread, and the calls into the notes.
"""
from __future__ import annotations

import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import native
from ..base_component import BaseComponent
from ..code_review.models import ReviewSession
from ..code_review.sessions import build_review_sessions, match_note_ids_for_agent_title
from ..code_review.worktree_resolver import ReviewWorktreeResolver
from .auto_shutdown import AutoShutdownController
from .handoff_notes import HandoffNote
from .published_status import (
    edited_worktrees,
    published_snapshot_path,
    published_worktree_features,
    read_published_snapshot,
    snapshot_is_fresh,
)
from .status import AgentRunStatus
from .status_prefix import format_agent_status_prefix
from .terminal_recovery import TerminalRecovery
from .tracker_state import default_memory_path, default_state_dir, notify_logs

# Ages show whole seconds, so a faster cadence only repeats the same work.
DEFAULT_POLL_SECONDS = 1.0
MIN_POLL_SECONDS = 0.5
DEFAULT_IDLE_SECONDS = 0.75
DEFAULT_INACTIVE_SECONDS = 120.0
DEFAULT_ATTENTION_SECONDS = 120.0
LOG_LIMIT = 10


def record_observed_model(session: str, model: str) -> bool:
    """Tell Agent Command Center which model restores a terminal.

    Parameters: session - terminal name; model - model id seen in it.
    Returns: whether the model was saved.
    """
    print(f"session={session} model={model}")
    command = shutil.which("agent-command-center")
    result = False
    if command and session and model:
        try:
            result = subprocess.run(
                [command, "sessions", "record-model", session, "--model", model],
                check=False, capture_output=True, timeout=2,
            ).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            result = False
    print(result)
    return result


def review_scopes(snapshot: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Find the published row of each terminal that has exactly one.

    Parameters: snapshot - published statuses.
    Returns: rows by terminal name, none when the snapshot is old.
    """
    print(f"snapshot={object.__repr__(snapshot)}")
    rows: dict[str, list[dict[str, Any]]] = {}
    for row in snapshot.get("entries", ()) if snapshot_is_fresh(snapshot) else ():
        name = row.get("tmux_name") if isinstance(row, dict) else None
        if isinstance(name, str) and name:
            rows.setdefault(name, []).append(row)
    result = {name: found[0] for name, found in rows.items() if len(found) == 1}
    print(list(result))
    return result


class AgentMonitorRunner(BaseComponent):
    """Follow agents on a daemon thread and answer from memory.

    Parameters: on_change - called without blocking when rows must repaint;
        read_handoff_notes - lists unfinished notes; record_model - saves a terminal's model;
        sync_note_model, sync_note_task - save a note's model or title;
        auto_shutdown - armed idle shutdown; state_dir - tracker folder;
        memory_path - file for lasting stages; observe - replaces terminals and records in tests;
        poll_seconds - cadence; attention_ttl_seconds, inactive_done_seconds and
        idle_done_threshold_seconds - how long each stage lasts;
        review_worktree_resolver - finds a task's checkout; logger - application log.
    """

    def __init__(
        self,
        *,
        on_change: Callable[[], None] | None = None,
        read_handoff_notes: Callable[[], list[HandoffNote]] | None = None,
        record_model: Callable[[str, str], bool] | None = None,
        sync_note_model: Callable[[str, str], None] | None = None,
        sync_note_task: Callable[[str, str], None] | None = None,
        auto_shutdown: AutoShutdownController | None = None,
        state_dir: Path | None = None,
        memory_path: Path | None = None,
        observe: Callable[[], dict[str, Any]] | None = None,
        poll_seconds: float = DEFAULT_POLL_SECONDS,
        attention_ttl_seconds: float = DEFAULT_ATTENTION_SECONDS,
        inactive_done_seconds: float = DEFAULT_INACTIVE_SECONDS,
        idle_done_threshold_seconds: float = DEFAULT_IDLE_SECONDS,
        review_worktree_resolver: ReviewWorktreeResolver | None = None,
        logger=None,
    ):
        """Prepare the monitor without starting it.

        Parameters: self - monitor; the others are described on the class.
        Returns: None.
        """
        print(f"state_dir={state_dir} memory_path={memory_path} poll_seconds={poll_seconds}")
        super().__init__(logger)
        self._on_change = on_change
        self._read_handoff_notes = read_handoff_notes
        self._record_model = record_model or record_observed_model
        self._sync_note_model = sync_note_model
        self._sync_note_task = sync_note_task
        self._auto_shutdown = auto_shutdown
        self._state_dir = state_dir or default_state_dir()
        self._observe = observe
        self._poll_seconds = max(float(poll_seconds), MIN_POLL_SECONDS)
        self._review_worktree_resolver = review_worktree_resolver or ReviewWorktreeResolver(logger=logger)
        self._settings = {
            "folder": str(self._state_dir),
            "memory": str(memory_path or default_memory_path()),
            "logs": [str(path) for path in notify_logs()],
            "attention_seconds": max(float(attention_ttl_seconds), 1.0),
            "inactive_seconds": max(float(inactive_done_seconds), 0.0),
            "idle_seconds": max(float(idle_done_threshold_seconds), 0.0),
        }
        self._monitor: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._statuses: dict[str, AgentRunStatus] = {}
        self._links: dict[str, dict[str, Any]] = {}
        self._models: dict[str, str] = {}
        self._note_models: dict[str, str] = {}
        self._details: tuple[Any, dict[str, Any]] = (None, {})
        self._review_sessions: list[ReviewSession] = []
        self._terminal_recovery = TerminalRecovery()
        self.review_sessions_ready: threading.Event | None = None
        self.terminal_store = None
        print(None)

    def _link(self, kind: str, note_id: str) -> str | None:
        """Read one cached link without blocking on files or terminals.

        Parameters: self - monitor; kind - group of links; note_id - note.
        Returns: the link, or None.
        """
        print(f"kind={kind} note_id={note_id}")
        with self._lock:
            result = self._links.get(kind, {}).get((note_id or "").strip())
        print(result)
        return result

    def get_status(self, note_id: str) -> AgentRunStatus | None:
        """Read what a note's agent does.

        Parameters: self - monitor; note_id - note.
        Returns: the last status, or None.
        """
        print(f"note_id={note_id}")
        with self._lock:
            result = self._statuses.get((note_id or "").strip())
        print(result)
        return result

    def snapshot_prefixes(self, now: datetime | None = None) -> dict[str, str]:
        """Render every note's status for diagnosis.

        Parameters: self - monitor; now - moment for ages, or None for the last look.
        Returns: prefixes by note.
        """
        print(f"now={now}")
        with self._lock:
            statuses = dict(self._statuses)
        result = {note: format_agent_status_prefix(status, now=now) for note, status in statuses.items()}
        print(result)
        return result

    def get_attachable_session_id(self, note_id: str) -> str | None:
        """Read the saved session that opens from a note.

        Parameters: self - monitor; note_id - note.
        Returns: the session id, or None. Its terminal may be closed.
        """
        print(f"note_id={note_id}")
        result = self._link("sessions", note_id)
        print(result)
        return result

    def get_live_tmux_session(self, note_id: str) -> str | None:
        """Read the running terminal of a note.

        Parameters: self - monitor; note_id - note.
        Returns: the terminal name, or None.
        """
        print(f"note_id={note_id}")
        result = self._link("terminals", note_id)
        print(result)
        return result

    def get_live_title(self, note_id: str) -> str | None:
        """Read the terminal title of a note.

        Parameters: self - monitor; note_id - note.
        Returns: the title, or None.
        """
        print(f"note_id={note_id}")
        result = self._link("titles", note_id)
        print(result)
        return result

    def get_live_model(self, note_id: str) -> str | None:
        """Read the model a note's terminal shows.

        Parameters: self - monitor; note_id - note.
        Returns: the short model name, or None.
        """
        print(f"note_id={note_id}")
        with self._lock:
            result = self._note_models.get((note_id or "").strip())
        print(result)
        return result

    def get_review_sessions(self) -> list[ReviewSession]:
        """Read the sessions that can be reviewed.

        Parameters: self - monitor.
        Returns: a new list.
        """
        print("parameters=none")
        with self._lock:
            result = list(self._review_sessions)
        print(len(result))
        return result

    def note_ids_for_window_title(self, title: str) -> list[str]:
        """Find the notes of a focused window.

        Parameters: self - monitor; title - window title.
        Returns: matching note ids, best match first.
        """
        print(f"title={title}")
        with self._lock:
            pairs = list(self._links.get("titles", {}).items())
        result = match_note_ids_for_agent_title(pairs, title)
        print(result)
        return result

    def start(self) -> None:
        """Start the worker once.

        Parameters: self - monitor.
        Returns: None.
        """
        print("parameters=none")
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="phrase-automation-agent-monitor", daemon=True)
            self._thread.start()
            self.logger.info("agent_monitor/runner.py:start", state_dir=str(self._state_dir))
        print(None)

    def stop(self) -> None:
        """Stop the worker.

        Parameters: self - monitor.
        Returns: None.
        """
        print("parameters=none")
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        print(None)

    def _run(self) -> None:
        """Look at the agents until stopped.

        Parameters: self - monitor.
        Returns: None.
        """
        print("parameters=none")
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception as error:  # noqa: BLE001 - the worker must survive one bad look
                self.logger.error("agent_monitor/runner.py:poll_failed", error=str(error))
            self._stop.wait(self._poll_seconds)
        print(None)

    def poll_once(self, now: datetime | None = None, *, refresh_panes: bool = True) -> dict[str, AgentRunStatus]:
        """Look at every agent once and pass on what changed.

        Parameters: self - monitor; now - moment to use, or None for the clock;
            refresh_panes - False keeps the last terminal texts while no terminal opened or closed.
        Returns: statuses by note.
        """
        print(f"now={now} refresh_panes={refresh_panes}")
        reference = now or datetime.now(timezone.utc)
        reference = reference if reference.tzinfo else reference.replace(tzinfo=timezone.utc)
        notes = self._read_handoff_notes() if self._read_handoff_notes else []
        given = self._observe() if self._observe else {}
        if self._monitor is None:
            self._monitor = native.call("monitor_open", **self._settings)
        request = {"now": reference.isoformat()} if now else {}
        report = native.call(
            "monitor_poll", monitor=self._monitor, refresh=refresh_panes,
            notes=[asdict(note) for note in notes], **request, **given,
        )
        armed = self._watch_shutdown(report, reference)
        repaint = self._store(report)
        self._pass_on_models(report)
        snapshot = read_published_snapshot(published_snapshot_path(self._state_dir))
        details = self._read_details(report, given.get("records"))
        self._find_reviews(report, details, notes, snapshot)
        if self.terminal_store is not None and refresh_panes:
            saved = set(details["session_notes"]) if details["session_count"] else None
            panes = set(report["live"]) if report["titles"] is not None else None
            linked = set(report["links"]["terminals"])
            repaint |= bool(self._terminal_recovery.observe(
                self.terminal_store, snapshot, panes, saved, linked, now or datetime.now(timezone.utc)))
        if (repaint or armed) and self._on_change is not None:
            self._on_change()
        with self._lock:
            result = dict(self._statuses)
        print(list(result))
        return result

    def _watch_shutdown(self, report: dict[str, Any], now: datetime) -> bool:
        """Let an armed shutdown see which agents still work.

        Parameters: self - monitor; report - last look; now - its moment.
        Returns: whether a countdown must repaint.
        """
        print(f"now={now}")
        result = False
        if self._auto_shutdown is not None:
            try:
                self._auto_shutdown.observe(
                    live_sessions=set(report["live"]),
                    last_writes={name: datetime.fromisoformat(at) for name, at in report["writes"].items()},
                    working_sessions=set(report["working"]),
                    now=now,
                )
                result = self._auto_shutdown.is_armed
            except Exception as error:  # noqa: BLE001 - statuses matter more than the countdown
                self.logger.error("agent_monitor/runner.py:auto_shutdown_failed", error=str(error))
        print(result)
        return result

    def _store(self, report: dict[str, Any]) -> bool:
        """Keep the new answers, log changes and save new titles.

        Parameters: self - monitor; report - last look.
        Returns: whether rows must repaint. Shown ages change with every look.
        """
        print(f"notes={list(report['statuses'])}")
        statuses = {note: AgentRunStatus.from_native(row) for note, row in report["statuses"].items()}
        links = report["links"]
        with self._lock:
            before, self._statuses = self._statuses, statuses
            old, self._links = self._links, links
        if report["problem"]:
            self.logger.error("agent_monitor/runner.py:phase_memory_failed", error=report["problem"])
        for note, status in statuses.items():
            previous = before.get(note)
            if previous is None or previous.phase != status.phase:
                self.logger.info(
                    "agent_monitor/runner.py:status_phase_changed", note_id=note,
                    previous_phase=previous.phase.value if previous else None, phase=status.phase.value,
                )
        for kind, found in links.items():
            if found != old.get(kind, {}):
                # An unclear owner hides a note's agent, so it is worth a warning.
                log = self.logger.warn if found and kind in ("ambiguous", "contested", "shared") else self.logger.info
                changed = [(key, value) for key, value in sorted(found.items()) if old.get(kind, {}).get(key) != value]
                log(f"agent_monitor/runner.py:{kind}_changed", count=len(found), changed=dict(changed[:LOG_LIMIT]))
        self._pass_on("note_title", self._sync_note_task, old.get("titles", {}), links["titles"])
        result = bool(statuses or before or links["titles"] != old.get("titles", {}))
        print(result)
        return result

    def _pass_on(self, kind: str, save: Callable[[str, str], Any] | None, old: dict[str, str], new: dict[str, str]) -> None:
        """Save new or changed values one by one. Missing values never clear a saved one.

        Parameters: self - monitor; kind - name for the log; save - receives a key and its value;
            old - values passed on before; new - current values.
        Returns: None.
        """
        print(f"kind={kind} old={old} new={new}")
        for key, value in new.items() if save else ():
            if old.get(key) != value:
                try:
                    saved = save(key, value)
                    self.logger.info(f"agent_monitor/runner.py:{kind}_saved", key=key, value=value, saved=saved)
                except Exception as error:  # noqa: BLE001 - one bad note must not stop the others
                    self.logger.warn(f"agent_monitor/runner.py:{kind}_failed", key=key, value=value, error=str(error))
        print(None)

    def _pass_on_models(self, report: dict[str, Any]) -> None:
        """Save models that changed since the last look.

        Parameters: self - monitor; report - last look.
        Returns: None.
        """
        print(f"models={report['models']} note_models={report['note_models']}")
        with self._lock:
            models, self._models = self._models, report["models"]
            note_models, self._note_models = self._note_models, report["note_models"]
        self._pass_on("model", self._record_model, models, report["models"])
        self._pass_on("note_model", self._sync_note_model, note_models, report["note_models"])
        print(None)

    def _read_details(self, report: dict[str, Any], given: dict[str, Any] | None) -> dict[str, Any]:
        """Read complete records, only again after a file or terminal changed.

        Parameters: self - monitor; report - last look; given - records that replace the files.
        Returns: agents, live sessions, notes that sessions name and the number of sessions.
        """
        print(f"versions={report['versions']} given={given is not None}")
        if given is not None:
            rows = given.get("registry") or []
            links = [(row.get("launch_env") or {}).get("KBW_IN_PROGRESS_NOTE_ID") for row in rows]
            result = {"agents": given.get("agents") or [], "sessions": rows, "session_count": len(rows),
                      "session_notes": [note for note in links if note]}
        else:
            key = (report["versions"], report["live"])
            if self._details[0] != key:
                self._details = (key, native.call("agent_records", folder=str(self._state_dir), live=report["live"]))
            result = self._details[1]
        print(f"agents={len(result['agents'])} sessions={len(result['sessions'])}")
        return result

    def _find_reviews(
        self, report: dict[str, Any], details: dict[str, Any], notes: list[HandoffNote], snapshot: dict[str, Any],
    ) -> None:
        """List the sessions that can be reviewed, with the folders each one edited.

        Parameters: self - monitor; report - last look; details - complete records;
            notes - unfinished notes; snapshot - published statuses.
        Returns: None.
        """
        print(f"notes={len(notes)}")
        sessions = build_review_sessions(
            details["agents"], registry=details["sessions"], tmux_sessions=report["live"],
            resolve_project_path=self._review_worktree_resolver.resolve,
            in_progress_note_ids={note.note_id for note in notes},
            tmux_titles=report["titles"], note_session_ids=dict(report["links"]["sessions"]),
        )
        rows = review_scopes(snapshot)
        # A terminal without one fresh published row has no edited worktrees; None would mean "unknown".
        found = [
            replace(session, review_worktrees=edited_worktrees(row), worktree_features=published_worktree_features(row))
            if (row := rows.get(session.tmux_name)) else replace(session, review_worktrees=(), worktree_features=())
            for session in sessions
        ]
        with self._lock:
            self._review_sessions = found
        if self.review_sessions_ready is not None:
            self.review_sessions_ready.set()
        print(len(found))

