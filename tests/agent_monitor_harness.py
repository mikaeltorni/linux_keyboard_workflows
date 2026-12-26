"""Drive the native agent monitor with synthetic terminals, records and clocks."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp
from typing import Any
from types import SimpleNamespace
from unittest.mock import MagicMock

from src import native
from src.agent_monitor.runner import DEFAULT_IDLE_SECONDS as DEFAULT_IDLE_DONE_THRESHOLD_SECONDS  # noqa: F401
from src.agent_monitor.runner import AgentMonitorRunner
from src.agent_monitor.status import AgentRunPhase, AgentRunStatus


def times(values: dict[str, datetime] | None) -> dict[str, str]:
    """Write moments as text.

    Parameters: values - moments by name.
    Returns: ISO text by name.
    """
    print(f"values={values}")
    result = {name: value.isoformat() for name, value in (values or {}).items()}
    print(result)
    return result


def note_rows(notes: Iterable[Any] | None) -> list[dict[str, str]]:
    """Convert unfinished notes for the native library.

    Parameters: notes - HandoffNote values.
    Returns: their fields.
    """
    print(f"notes={notes}")
    result = [dict(vars(note)) for note in notes or ()]
    print(result)
    return result


def map_tracker_agents_to_note_statuses(
    agents: list[dict[str, Any]], *, tmux_sessions=None, attention_note_ids=None, attention_pulse_at=None,
    registry=None, handoff_notes=None, tmux_writes=None, tmux_starts=None, pane_texts=None,
    inactive_done_seconds=None, now=None, idle_done_threshold_seconds=0.75,
) -> dict[str, AgentRunStatus]:
    """Describe the agents of all notes at one moment.

    Parameters: agents - tracked agents; the others are the observations to use.
    Returns: statuses by note.
    """
    print(f"agents={agents} tmux_sessions={tmux_sessions} now={now}")
    seen = {
        "notes": note_rows(handoff_notes), "live": sorted(tmux_sessions or ()), "writes": times(tmux_writes),
        "starts": times(tmux_starts), "panes": pane_texts or {}, "attention": sorted(attention_note_ids or ()),
        "pulses": times(attention_pulse_at), "inactive_seconds": inactive_done_seconds,
        "idle_seconds": idle_done_threshold_seconds, **({"now": now.isoformat()} if now else {}),
    }
    found = native.call("note_statuses", records={"agents": agents, "registry": registry or []}, seen=seen)
    result = {note: AgentRunStatus.from_native(row) for note, row in found.items()}
    print(result)
    return result


def link_notes(
    agents: list[dict[str, Any]], registry: list[dict[str, Any]], live: Iterable[str], *,
    notes=None, titles=None, shown=None,
) -> dict[str, Any]:
    """Link notes to sessions.

    Parameters: agents - tracked agents; registry - saved sessions; live - running terminals;
        notes - HandoffNote values; titles - terminal titles; shown - titles shown before.
    Returns: every group of links.
    """
    print(f"agents={agents} registry={registry} live={live} titles={titles}")
    seen = {"notes": note_rows(notes), "live": sorted(live), "titles": titles, "shown": shown or {}}
    result = native.call("note_links", records={"agents": agents, "registry": registry}, seen=seen)
    print(result)
    return result


class Agents:
    """Mutable terminals and records that a test monitor sees."""

    def __init__(self, live=(), *, titles=None, starts=None, text=None, agents=None, registry=None):
        """Describe the agents.

        Parameters: self - description; live - running terminals; titles - their titles;
            starts - when they opened; text - what they show; agents - tracked agents;
            registry - saved sessions.
        Returns: None.
        """
        print(f"live={live} titles={titles} starts={starts} text={text} agents={agents} registry={registry}")
        self.live, self.titles, self.starts = list(live), titles, starts or {}
        self.text, self.agents, self.registry = text or {}, agents or [], registry or []
        print(None)

    def __call__(self) -> dict[str, Any]:
        """Report the current description.

        Parameters: self - description.
        Returns: arguments for one native look.
        """
        print(f"live={self.live}")
        result = {
            "terminals": {"live": self.live, "titles": self.titles, "starts": times(self.starts), "text": self.text},
            "records": {"agents": self.agents, "registry": self.registry},
        }
        print(result)
        return result


class ScriptedMonitor(AgentMonitorRunner):
    """A monitor that can also look at records given directly."""

    def look(
        self, agents: list[dict[str, Any]], registry: list[dict[str, Any]], live: Iterable[str], *,
        handoff_notes: Iterable[Any] = (), tmux_titles: dict[str, str] | None = None,
    ) -> dict[str, AgentRunStatus]:
        """Poll once over these records.

        Parameters: self - monitor; agents - tracked agents; registry - saved sessions;
            live - running terminals; handoff_notes - unfinished notes; tmux_titles - terminal titles.
        Returns: statuses by note.
        """
        print(f"{agents=} {registry=} {live=} {handoff_notes=} {tmux_titles=}")
        self._observe = Agents(sorted(live), titles=tmux_titles, agents=agents, registry=registry)
        self._read_handoff_notes = lambda: list(handoff_notes)
        result = self.poll_once()
        print(result)
        return result


def make_runner(
    *, list_tmux_sessions: Callable = list, list_tmux_window_titles: Callable = dict,
    list_tmux_session_starts: Callable = dict, read_state: Callable = dict, read_registry: Callable = list,
    capture_pane_tail: Callable = lambda session: None, state_dir: Path | None = None, **options: Any,
) -> ScriptedMonitor:
    """Build a monitor whose terminals and records come from callables.

    Parameters: list_tmux_sessions - terminal names; list_tmux_window_titles - their titles;
        list_tmux_session_starts - when they opened; read_state - tracker document;
        read_registry - saved sessions; capture_pane_tail - text of one terminal;
        state_dir - tracker folder, a new one by default; options - other monitor options.
    Returns: the monitor. Nothing outside its folder is read or written.
    """
    print(f"state_dir={state_dir} options={options}")
    folder = Path(state_dir) if state_dir else Path(mkdtemp(prefix="monitor-"))

    def observe() -> dict[str, Any]:
        """Ask every callable once.

        Parameters: none.
        Returns: arguments for one native look.
        """
        print("parameters=none")
        live = list(list_tmux_sessions())
        text = {name: shown for name in live if (shown := capture_pane_tail(name)) is not None}
        result = Agents(
            live, titles=list_tmux_window_titles(), starts=list_tmux_session_starts(), text=text,
            agents=list(read_state().get("agents", {}).values()), registry=read_registry(),
        )()
        print(result)
        return result

    options = {"logger": MagicMock(), "memory_path": folder / "memory.json",
               "record_model": lambda session, model: True, "observe": observe, **options}
    result = ScriptedMonitor(state_dir=folder, **options)
    print(result)
    return result


def pane_fact(name: str, convert: Callable = lambda value: value) -> Callable[[str | None], Any]:
    """Build a reader of one fact about a terminal's text.

    Parameters: name - field of the native answer; convert - change applied to its value.
    Returns: a function from pane text to that fact.
    """
    print(f"name={name}")

    def read(text: str | None) -> Any:
        """Read the fact.

        Parameters: text - captured pane text, None when unavailable.
        Returns: the converted value.
        """
        print(f"{text=}")
        result = convert(native.call("read_pane", text=text or "")[name])
        print(result)
        return result

    print(read)
    return read


live_text_box_draft_text = pane_fact("draft")
live_text_box_has_draft = pane_fact("draft", bool)
live_text_box_present = pane_fact("text_box")
strip_live_text_box_draft = pane_fact("without_draft")
meaningful_pane_lines = pane_fact("meaningful")
pane_write_fingerprint = pane_fact("fingerprint")
pane_has_active_goal = pane_fact("goal")
pane_shows_agent_output = pane_fact("output")
stale_pane_message = pane_fact("stopped")
interrupted_pane_message = pane_fact("interrupted")


def statuses_from_published_snapshot(snapshot: dict[str, Any], *, now: datetime) -> dict[str, AgentRunStatus]:
    """Show a published snapshot in a monitor without agents of its own.

    Parameters: snapshot - document to publish, dated now when undated; now - current moment.
    Returns: statuses by note.
    """
    print(f"{snapshot=} {now=}")
    folder = Path(mkdtemp(prefix="published-"))
    dated = {"updated_at": now.isoformat(), **snapshot}
    (folder / "agent_status_snapshot.json").write_text(json.dumps(dated), encoding="utf-8")
    result = make_runner(state_dir=folder).poll_once(now=now)
    print(result)
    return result


class TmuxPaneActivityState:
    """Remember one native monitor between looks at the same terminals."""

    def __init__(self, **options: Any) -> None:
        """Open a monitor with empty records.

        Parameters: self - state; options - monitor options.
        Returns: None.
        """
        print(f"options={options}")
        self.monitor = native.call("monitor_open", **make_runner(**options)._settings)
        print(None)

    def look(self, texts: dict[str, str], now: datetime, *, refresh: bool = True) -> dict[str, Any]:
        """Look at terminals once.

        Parameters: self - state; texts - text by terminal; now - moment of the look;
            refresh - whether terminal text must be read again.
        Returns: the native report.
        """
        print(f"texts={texts} now={now} refresh={refresh}")
        result = native.call(
            "monitor_poll", monitor=self.monitor, refresh=refresh, notes=[], now=now.isoformat(),
            **Agents(list(texts), text=texts)(),
        )
        print(result)
        return result


def update_tmux_pane_activity(
    live: Iterable[str], *, state: TmuxPaneActivityState, now: datetime, capture_pane_tail: Callable[[str], str],
    history_size_for: Any = None,
) -> dict[str, datetime]:
    """Find when agents last wrote output.

    Parameters: live - terminals; state - earlier looks; now - moment; capture_pane_tail - reads a
        terminal; history_size_for - unused, since only text decides.
    Returns: moments by terminal.
    """
    print(f"live={live} now={now} history_size_for={history_size_for}")
    report = state.look({name: capture_pane_tail(name) for name in live}, now)
    result = {name: datetime.fromisoformat(value) for name, value in report["writes"].items()}
    print(result)
    return result


def resolve_blocked_run_phase(agent: dict[str, Any], pane_text: str = "") -> AgentRunPhase | None:
    """Find what blocks a live agent.

    Parameters: agent - tracked record; pane_text - its terminal text.
    Returns: the blocking stage, or None.
    """
    print(f"agent={agent} pane_text={pane_text}")
    linked = {**agent, "phrase_automation_note_id": "note", "tmux_name": "acc-a"}
    phase = map_tracker_agents_to_note_statuses(
        [linked], tmux_sessions={"acc-a"}, pane_texts={"acc-a": pane_text}
    )["note"].phase
    result = phase if phase in {AgentRunPhase.INTERRUPTED, AgentRunPhase.STOPPED} else None
    print(result)
    return result


def resolve_last_activity_at(
    agent: dict[str, Any], *, now: datetime, tmux_last_write_at: datetime | None = None
) -> datetime:
    """Find the newest activity of a live agent.

    Parameters: agent - tracked record; now - moment; tmux_last_write_at - its last output.
    Returns: the newest activity.
    """
    print(f"agent={agent} now={now} tmux_last_write_at={tmux_last_write_at}")
    result = map_tracker_agents_to_note_statuses(
        [{**agent, "phrase_automation_note_id": "note", "tmux_name": "acc-a"}], tmux_sessions={"acc-a"}, now=now,
        tmux_writes={"acc-a": tmux_last_write_at} if tmux_last_write_at else {},
    )["note"].last_activity_at
    print(result)
    return result


def resolve_tmux_session_for_agent(
    agent: dict[str, Any], registry: list[dict[str, Any]], *, live_tmux: Iterable[str]
) -> str | None:
    """Find the terminal of an agent.

    Parameters: agent - tracked record; registry - saved sessions; live_tmux - running terminals.
    Returns: the terminal name, or None.
    """
    print(f"agent={agent} registry={registry} live_tmux={live_tmux}")
    rows = [{"id": f"session-{index}", **row} for index, row in enumerate(registry)]
    links = link_notes([{**agent, "phrase_automation_note_id": "note"}], rows, live_tmux)
    result = links["terminals"].get("note")
    print(result)
    return result


def active_handoff_agents_by_note_id(
    agents: list[dict[str, Any]], notes: Iterable[Any], *, tmux_sessions: Iterable[str], registry_tmux_by_note: Any = None
) -> dict[str, dict[str, str]]:
    """Match agents to notes without a saved link.

    Parameters: agents - tracked agents; notes - unfinished notes; tmux_sessions - running
        terminals; registry_tmux_by_note - unused, these agents have no saved session.
    Returns: the token of the matched agent by note.
    """
    print(f"agents={agents} notes={notes} tmux_sessions={tmux_sessions} registry_tmux_by_note={registry_tmux_by_note}")
    found = map_tracker_agents_to_note_statuses(agents, tmux_sessions=tmux_sessions, handoff_notes=notes)
    result = {note: {"token": status.run_token} for note, status in found.items()}
    print(result)
    return result


def contested_handoff_note_ids(
    agents: list[dict[str, Any]], notes: Iterable[Any], *, tmux_sessions: Iterable[str], registry_tmux_by_note: Any = None
) -> dict[str, list[str]]:
    """Find agents that several notes claim equally.

    Parameters: agents - tracked agents; notes - unfinished notes; tmux_sessions - running
        terminals; registry_tmux_by_note - unused, these agents have no saved session.
    Returns: note ids by agent.
    """
    print(f"agents={agents} notes={notes} tmux_sessions={tmux_sessions} registry_tmux_by_note={registry_tmux_by_note}")
    result = link_notes(agents, [], tmux_sessions, notes=notes)["contested"]
    print(result)
    return result


def load_published_note_statuses(
    path: Path, *, now: datetime, max_age_seconds: float = 30.0
) -> dict[str, AgentRunStatus]:
    """Read a published snapshot through a monitor without agents.

    Parameters: path - snapshot file; now - moment; max_age_seconds - unused, the age limit is fixed.
    Returns: statuses by note.
    """
    print(f"path={path} now={now} max_age_seconds={max_age_seconds}")
    result = make_runner(state_dir=path.parent).poll_once(now=now)
    print(result)
    return result


def strip_pane_styling(text: str) -> str:
    """Remove styling and faint hints from terminal text.

    Parameters: text - captured text with color codes.
    Returns: plain text.
    """
    print(f"text={text!r}")
    result = native.call("plain_pane", text=text)
    print(result)
    return result


def resolve_run_started_at(
    record: dict[str, Any], *, session: str, live_tmux: Iterable[str], tmux_starts: dict[str, datetime]
) -> datetime | None:
    """Find when the current turn of an agent began.

    Parameters: record - tracked record; session - its terminal; live_tmux - running terminals;
        tmux_starts - when terminals opened.
    Returns: the start of the turn, or None.
    """
    print(f"record={record} session={session} live_tmux={live_tmux} tmux_starts={tmux_starts}")
    result = map_tracker_agents_to_note_statuses(
        [{**record, "phrase_automation_note_id": "note", "tmux_name": session}], tmux_sessions=live_tmux,
        tmux_starts=tmux_starts,
    )["note"].run_started_at
    print(result)
    return result


def observe_agent_model(kind: str, text: str) -> SimpleNamespace | None:
    """Read the model that a terminal shows.

    Parameters: kind - agent program; text - terminal text.
    Returns: its launch and note names, or None.
    """
    print(f"kind={kind} text={text}")
    found = native.call("observe_model", kind=kind, text=text)
    result = SimpleNamespace(**found) if found else None
    print(result)
    return result
