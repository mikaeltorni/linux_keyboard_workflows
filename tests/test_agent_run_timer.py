"""Tests for the browse-row agent run timer (elapsed run time next to RUNNING).

Covers the three layers the timer depends on:

* run-only start resolution from tracker ``active_started_at`` in the mapper;
* the rendered timer token in the status prefix/badge;
* the monitor runner wiring that keeps the start populated across polls,
  ACC-published snapshots, and phase-memory replay.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from src.agent_monitor.last_activity import format_run_elapsed, format_run_timer
from src.agent_monitor.mapper import (
    map_tracker_agents_to_note_statuses,
    resolve_run_started_at,
)
from src.agent_monitor.phase_memory import PhaseMemory
from src.agent_monitor.published_status import (
    merge_published_statuses,
    statuses_from_published_snapshot,
)
from src.agent_monitor.runner import AgentMonitorRunner
from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
from src.agent_monitor.status_prefix import (
    format_agent_status_badge,
    format_agent_status_prefix,
)
from src.agent_monitor.tmux_probe import parse_tmux_session_starts

NOW = datetime(2026, 9, 2, 12, 0, 0, tzinfo=timezone.utc)


def test_parse_tmux_session_starts_reads_epoch_for_acc_sessions():
    """``#{session_created}`` epochs become UTC instants for acc-* rows only."""
    starts = parse_tmux_session_starts(
        "acc-claude-alpha\t1788360676\n"
        "acc-codex-beta\t1788360000\n"
        "other-session\t1788360676\n"
        "acc-grok-broken\tnot-an-epoch\n"
        "acc-grok-noepoch\n"
    )

    assert starts == {
        "acc-claude-alpha": datetime.fromtimestamp(1788360676, tz=timezone.utc),
        "acc-codex-beta": datetime.fromtimestamp(1788360000, tz=timezone.utc),
    }


def test_run_started_at_uses_the_active_turn_start():
    """The run clock starts with the turn, not the older agent process."""
    started = NOW - timedelta(seconds=5)

    resolved = resolve_run_started_at(
        {
            "active_turn": True,
            "active_started_at": started.isoformat(),
            "started_at": (NOW - timedelta(minutes=5)).isoformat(),
        },
        session="acc-claude-alpha",
        live_tmux={"acc-claude-alpha"},
        tmux_starts={"acc-claude-alpha": NOW - timedelta(hours=4)},
    )

    assert resolved == started


@pytest.mark.parametrize("kind", ["claude", "codex", "grok", "gemini"])
def test_run_started_at_does_not_time_the_tmux_session(kind):
    """Without a known turn start, a live terminal has no run clock."""
    session = f"acc-{kind}-alpha"
    created = NOW - timedelta(minutes=7)

    resolved = resolve_run_started_at(
        {"kind": kind},
        session=session,
        live_tmux={session},
        tmux_starts={session: created},
    )

    assert resolved is None


def test_completed_turn_does_not_reuse_its_previous_start():
    """A recorded start stops timing once the tracker ends that turn."""
    assert resolve_run_started_at(
        {
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=2)).isoformat(),
        },
        session="acc-codex-alpha",
        live_tmux={"acc-codex-alpha"},
        tmux_starts={"acc-codex-alpha": NOW - timedelta(hours=1)},
    ) is None


def test_run_started_at_is_none_for_a_dead_session():
    """A run whose tmux session is gone shows no timer instead of a frozen one."""
    assert (
        resolve_run_started_at(
            {"active_turn": True, "active_started_at": NOW.isoformat()},
            session="acc-claude-alpha",
            live_tmux=set(),
            tmux_starts={"acc-claude-alpha": NOW},
        )
        is None
    )
    assert (
        resolve_run_started_at(
            {"active_turn": True, "active_started_at": NOW.isoformat()},
            session="",
            live_tmux={"acc-claude-alpha"},
            tmux_starts={},
        )
        is None
    )


def _registry_entry(*, note_id: str, tmux_name: str, kind: str) -> dict:
    return {
        "id": f"sess-{note_id}",
        "kind": kind,
        "project_path": "/home/mk/projects/phrase_automation",
        "tmux_name": tmux_name,
        "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": note_id},
    }


def test_mapper_populates_run_started_at_for_a_tracker_linked_run():
    """A linked live tracker agent carries its start into the status snapshot."""
    started = NOW - timedelta(seconds=2)
    agents = [
        {
            "kind": "claude",
            "token": "claude-1",
            "active_turn": True,
            "started_at": (NOW - timedelta(minutes=12)).isoformat(),
            "active_started_at": started.isoformat(),
            "phrase_automation_note_id": "note-alpha",
            "project_path": "/home/mk/projects/phrase_automation",
        }
    ]

    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-claude-alpha"],
        registry=[
            _registry_entry(
                note_id="note-alpha", tmux_name="acc-claude-alpha", kind="claude"
            )
        ],
        tmux_writes={"acc-claude-alpha": NOW - timedelta(seconds=1)},
        tmux_starts={"acc-claude-alpha": NOW - timedelta(hours=2)},
        now=NOW,
    )

    assert mapped["note-alpha"].run_started_at == started


def test_mapper_does_not_time_a_registry_only_terminal():
    """A live terminal alone does not establish a run start."""
    created = NOW - timedelta(minutes=3)

    mapped = map_tracker_agents_to_note_statuses(
        [],
        tmux_sessions=["acc-codex-beta"],
        registry=[
            _registry_entry(
                note_id="note-beta", tmux_name="acc-codex-beta", kind="codex"
            )
        ],
        tmux_writes={"acc-codex-beta": NOW - timedelta(seconds=1)},
        tmux_starts={"acc-codex-beta": created},
        now=NOW,
    )

    assert mapped["note-beta"].run_started_at is None


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "0:00"),
        (7, "0:07"),
        (65, "1:05"),
        (754, "12:34"),
        (3599, "59:59"),
        (3600, "1:00:00"),
        (7509, "2:05:09"),
        (-5, "0:00"),
    ],
)
def test_format_run_timer_reads_as_a_clock(seconds, expected):
    """Sub-hour runs render ``M:SS``; longer runs grow an hours field."""
    assert format_run_timer(seconds) == expected


def test_format_run_elapsed_without_a_start_is_empty():
    """No known start renders no token at all (never ``0:00`` for a dead run)."""
    assert format_run_elapsed(None, now=NOW) == ""


def test_format_run_elapsed_accepts_naive_starts():
    """A naive start instant is treated as UTC rather than raising."""
    assert format_run_elapsed(
        (NOW - timedelta(seconds=30)).replace(tzinfo=None), now=NOW
    ) == "0:30"


def _status(phase: AgentRunPhase, *, started_at: datetime | None) -> AgentRunStatus:
    return AgentRunStatus(
        phase=phase,
        last_activity_at=NOW - timedelta(seconds=5),
        run_token="tok-1",
        kind="claude",
        run_started_at=started_at,
    )


def test_badge_puts_the_timer_left_of_the_running_indicator():
    """The badge is the yellow clock plus ``— ago``, with no ``RUNNING`` word."""
    badge = format_agent_status_badge(
        _status(AgentRunPhase.RUNNING, started_at=NOW - timedelta(minutes=12, seconds=34)),
        now=NOW,
    )

    assert badge == ("12:34 — 5s ago", "RUNNING")
    assert "RUNNING" not in badge[0]


def test_live_badge_timer_omits_the_running_word():
    """A live run with a known start shows the yellow clock, not the word RUNNING."""
    text, phase = format_agent_status_badge(
        _status(AgentRunPhase.RUNNING, started_at=NOW - timedelta(minutes=12, seconds=34)),
        now=NOW,
    )

    assert phase == "RUNNING"
    assert "RUNNING" not in text
    assert text.startswith("12:34")
    assert "5s ago" in text
    prefix = format_agent_status_prefix(
        _status(AgentRunPhase.RUNNING, started_at=NOW - timedelta(seconds=42)),
        now=NOW,
    )
    assert "RUNNING" not in prefix
    assert prefix.startswith("[0:42")


def test_prefix_puts_the_timer_left_of_the_running_indicator():
    """The bracketed prefix carries the same leading timer token."""
    prefix = format_agent_status_prefix(
        _status(AgentRunPhase.RUNNING, started_at=NOW - timedelta(seconds=42)),
        now=NOW,
    )

    assert prefix == "[0:42 — 5s ago] "
    assert "RUNNING" not in prefix


def test_running_phase_shows_the_timer():
    """An active run carries ACC's ticking timer."""
    text, _ = format_agent_status_badge(
        _status(AgentRunPhase.RUNNING, started_at=NOW - timedelta(minutes=1)), now=NOW
    )

    assert text == "1:00 — 5s ago"


def test_attn_badge_stops_the_run_timer():
    """An attention request is waiting for input, so ACC stops its timer."""
    text, key = format_agent_status_badge(
        _status(AgentRunPhase.ATTN, started_at=NOW - timedelta(minutes=1)), now=NOW
    )

    assert (text, key) == ("ATTN — 5s ago", "ATTN")


@pytest.mark.parametrize(
    "phase",
    [
        AgentRunPhase.DONE,
        AgentRunPhase.DRAFT,
        AgentRunPhase.STOPPED,
        AgentRunPhase.INTERRUPTED,
        AgentRunPhase.TRANSFERRED,
    ],
)
def test_finished_phases_hide_the_timer(phase):
    """A finished/idle run shows no running time, even with a known start."""
    status = _status(phase, started_at=NOW - timedelta(minutes=1))

    text, _ = format_agent_status_badge(status, now=NOW)
    assert text == f"{phase.value} — 5s ago"
    assert format_agent_status_prefix(status, now=NOW) == f"[{phase.value} — 5s ago] "


def test_transferred_override_hides_the_timer_of_a_live_start():
    """A transferred source chat drops the timer with its overridden phase."""
    status = _status(AgentRunPhase.DONE, started_at=NOW - timedelta(minutes=1))

    assert format_agent_status_badge(status, now=NOW, transferred=True) == (
        "TRANSFERRED — 5s ago",
        "TRANSFERRED",
    )


def test_dead_runs_render_unchanged():
    """Without a start the badge/prefix keep their previous shape exactly."""
    status = _status(AgentRunPhase.DONE, started_at=None)

    assert format_agent_status_badge(status, now=NOW) == ("DONE — 5s ago", "DONE")
    assert format_agent_status_prefix(status, now=NOW) == "[DONE — 5s ago] "


def test_transferred_badge_without_a_status_is_unchanged():
    """The status-less TRANSFERRED badge has no run to time."""
    assert format_agent_status_badge(None, now=NOW, transferred=True) == (
        "TRANSFERRED",
        "TRANSFERRED",
    )


def test_published_rows_do_not_inherit_a_guessed_local_start():
    """An ACC row without a run start must not gain a local session clock."""
    started = NOW - timedelta(minutes=9)
    local = {"note-alpha": _status(AgentRunPhase.RUNNING, started_at=started)}
    published = {"note-alpha": _status(AgentRunPhase.RUNNING, started_at=None)}

    merged = merge_published_statuses(local, published)

    assert merged["note-alpha"].phase is AgentRunPhase.RUNNING
    assert merged["note-alpha"].run_started_at is None
    assert format_agent_status_badge(merged["note-alpha"], now=NOW) == (
        "RUNNING — 5s ago",
        "RUNNING",
    )


def test_published_rows_keep_their_own_run_start_when_acc_publishes_one():
    """ACC's ``run_started_at`` is the clock shown on both surfaces."""
    published_start = NOW - timedelta(minutes=1)
    merged = merge_published_statuses(
        {"note-alpha": _status(AgentRunPhase.RUNNING, started_at=NOW - timedelta(hours=3))},
        {"note-alpha": _status(AgentRunPhase.RUNNING, started_at=published_start)},
    )

    assert merged["note-alpha"].run_started_at == published_start


def test_published_snapshot_parses_run_started_at():
    """The snapshot reader accepts an ACC-published start when present."""
    started = NOW - timedelta(minutes=4)
    statuses = statuses_from_published_snapshot(
        {
            "by_note_id": {
                "note-alpha": {
                    "phase": "RUNNING",
                    "last_activity_at": NOW.isoformat(),
                    "run_started_at": started.isoformat(),
                    "kind": "codex",
                }
            }
        },
        now=NOW,
    )

    assert statuses["note-alpha"].run_started_at == started


def _runner_with_sessions(sessions, probes):
    """Build a monitor runner whose session-start probe records its calls."""
    def _probe() -> dict[str, datetime]:
        probes.append(tuple(sessions))
        return {name: NOW - timedelta(minutes=index + 1) for index, name in enumerate(sessions)}

    return AgentMonitorRunner(
        list_tmux_sessions=lambda: list(sessions),
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        list_tmux_window_titles=lambda: {},
        list_tmux_session_starts=_probe,
        capture_pane_tail=lambda _session: "",
        history_size_for=lambda _session: 1,
        logger=MagicMock(),
    )


def test_runner_probes_session_starts_only_for_new_sessions():
    """Creation times never change, so the probe runs only when a session appears."""
    sessions = ["acc-claude-one"]
    probes: list[tuple[str, ...]] = []
    runner = _runner_with_sessions(sessions, probes)

    first = runner._resolve_tmux_session_starts(set(sessions))
    second = runner._resolve_tmux_session_starts(set(sessions))
    sessions.append("acc-codex-two")
    third = runner._resolve_tmux_session_starts(set(sessions))

    assert len(probes) == 2
    assert first == second == {"acc-claude-one": NOW - timedelta(minutes=1)}
    assert set(third) == {"acc-claude-one", "acc-codex-two"}


def test_runner_drops_starts_for_dead_sessions():
    """A recycled session name can never inherit the previous run's start."""
    sessions = ["acc-claude-one"]
    probes: list[tuple[str, ...]] = []
    runner = _runner_with_sessions(sessions, probes)

    runner._resolve_tmux_session_starts({"acc-claude-one"})

    assert runner._resolve_tmux_session_starts(set()) == {}
    assert runner._cached_tmux_starts == {}


def test_runner_survives_a_failing_session_start_probe():
    """A broken probe degrades to the cached map instead of killing the poll."""
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-claude-one"],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        list_tmux_window_titles=lambda: {},
        list_tmux_session_starts=lambda: (_ for _ in ()).throw(OSError("tmux gone")),
        capture_pane_tail=lambda _session: "",
        history_size_for=lambda _session: 1,
        logger=MagicMock(),
    )

    assert runner._resolve_tmux_session_starts({"acc-claude-one"}) == {}
    runner.logger.warn.assert_called()


def test_poll_once_stamps_the_run_start_on_a_live_linked_run(tmp_path):
    """End to end: ACC's active turn renders the same timer in the notes badge."""
    started = NOW - timedelta(seconds=1)
    (tmp_path / "agent_status_snapshot.json").write_text(
        json.dumps(
            {
                "updated_at": NOW.isoformat(),
                "by_note_id": {
                    "note-alpha": {
                        "phase": "RUNNING",
                        "run_active": True,
                        "run_started_at": started.isoformat(),
                        "last_activity_at": NOW.isoformat(),
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    agents = {
        "claude-1": {
            "kind": "claude",
            "token": "claude-1",
            "active_turn": True,
            "started_at": (NOW - timedelta(minutes=2)).isoformat(),
            "active_started_at": started.isoformat(),
            "phrase_automation_note_id": "note-alpha",
            "project_path": "/home/mk/projects/phrase_automation",
        }
    }
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-claude-alpha"],
        read_state=lambda: {"agents": agents},
        read_registry=lambda: [
            _registry_entry(
                note_id="note-alpha", tmux_name="acc-claude-alpha", kind="claude"
            )
        ],
        list_tmux_window_titles=lambda: {},
        list_tmux_session_starts=lambda: {"acc-claude-alpha": NOW - timedelta(hours=1)},
        capture_pane_tail=lambda _session: "working",
        history_size_for=lambda _session: 1,
        state_dir=tmp_path,
        phase_memory=PhaseMemory(path=tmp_path / "phase-memory.json"),
        logger=MagicMock(),
    )

    mapped = runner.poll_once(now=NOW)

    assert mapped["note-alpha"].run_started_at == started
    text, _phase = format_agent_status_badge(mapped["note-alpha"], now=NOW)
    assert text.startswith("0:01 ")
