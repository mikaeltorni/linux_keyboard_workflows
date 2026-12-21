"""Tests for the purple goal timer (run timer of a run with an active /goal).

Covers the whole signal path:

* pane detection of the ``◎ /goal active (…)`` Stop-hook status line;
* the ``goal_active`` flag the mapper stamps onto a linked run's status and the
  ACC-published merge preserves;
* the split badge parts that let the display draw the timer in its own purple
  span while the phase word keeps its phase color.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from src.agent_monitor.mapper import map_tracker_agents_to_note_statuses
from src.agent_monitor.published_status import merge_published_statuses, statuses_from_published_snapshot
from src.agent_monitor.stale_pane import pane_has_active_goal
from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
from src.agent_monitor.status_prefix import (
    GOAL_TIMER_PHASE_KEY,
    format_agent_status_badge,
    format_agent_status_badge_parts,
)
from src.hotkey.notes_mode_agent_monitor import NotesAgentMonitorMixin
from src.overlay.notes_display import AGENT_BADGE_MARKER, AGENT_PHASE_BADGE_COLORS

NOW = datetime(2026, 9, 2, 12, 0, 0, tzinfo=timezone.utc)

# The status line exactly as Claude Code paints it, right-aligned in the pane.
_GOAL_PANE = "some output\n" + " " * 120 + "◎ /goal active (19m)\n"


def _registry_entry(*, note_id: str, tmux_name: str) -> dict:
    """Return a session-registry row linking ``tmux_name`` to ``note_id``."""
    return {
        "id": f"sess-{note_id}",
        "kind": "claude",
        "project_path": "/home/mk/projects/phrase_automation",
        "tmux_name": tmux_name,
        "launch_env": {"KBW_IN_PROGRESS_NOTE_ID": note_id},
    }


def _status(
    phase: AgentRunPhase,
    *,
    started_at: datetime | None,
    goal_active: bool = False,
) -> AgentRunStatus:
    return AgentRunStatus(
        phase=phase,
        last_activity_at=NOW - timedelta(seconds=5),
        run_token="tok-1",
        kind="claude",
        run_started_at=started_at,
        goal_active=goal_active,
    )


def test_pane_with_the_goal_status_line_reads_as_goal_active():
    """The right-aligned ``◎ /goal active (19m)`` line is detected."""
    assert pane_has_active_goal(_GOAL_PANE) is True


@pytest.mark.parametrize(
    "pane_text",
    [
        "",
        "just output\n",
        "the user typed /goal into the box\n",
        "◎ /goal\n",
    ],
)
def test_panes_without_the_goal_status_line_are_not_goal_active(pane_text):
    """Only the rendered status line counts — not chatter mentioning /goal."""
    assert pane_has_active_goal(pane_text) is False


def test_goal_sharing_the_custom_statusline_row_is_detected():
    """Detect the goal glyph beside custom statusline text, but not quoted copies.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    row = "  Opus 5.6 · medium | 107.2k/1.0M (27%) | +0/-0 | $1.91" + " " * 40 + "◎ /goal active (6m)"
    rule = "─" * 60
    footer = "\n  ⏵⏵ bypass permissions on · 1 shell · esc to interrupt\n"
    assert pane_has_active_goal(f"● Working\n{rule}\n❯ \n{rule}\n{row}{footer}") is True
    plain = "  Opus 5.6 · medium | $1.91"
    for label, pane in {
        "transcript": f"{row}\n{rule}\n❯ \n{rule}\n{plain}{footer}",
        "draft": f"{rule}\n❯ {row}\n{rule}\n{plain}{footer}",
        "no input box": f"{row}\n",
    }.items():
        assert pane_has_active_goal(pane) is False, label
    print(None)


def test_mapper_marks_a_goal_pane_run_as_goal_active():
    """A linked run whose pane shows the goal line carries ``goal_active``."""
    session = "acc-claude-goal"

    statuses = map_tracker_agents_to_note_statuses(
        [],
        tmux_sessions=[session],
        registry=[_registry_entry(note_id="note-goal", tmux_name=session)],
        tmux_writes={session: NOW - timedelta(seconds=1)},
        tmux_starts={session: NOW - timedelta(minutes=5)},
        pane_texts={session: _GOAL_PANE},
        now=NOW,
    )

    assert statuses["note-goal"].goal_active is True


def test_mapper_leaves_a_plain_run_without_the_goal_flag():
    """Without the goal line the status keeps the default ``goal_active=False``."""
    session = "acc-claude-plain"

    statuses = map_tracker_agents_to_note_statuses(
        [],
        tmux_sessions=[session],
        registry=[_registry_entry(note_id="note-plain", tmux_name=session)],
        tmux_writes={session: NOW - timedelta(seconds=1)},
        tmux_starts={session: NOW - timedelta(minutes=5)},
        pane_texts={session: "plain output\n"},
        now=NOW,
    )

    assert statuses["note-plain"].goal_active is False


def test_published_rows_inherit_the_locally_detected_goal_flag():
    """A locally detected Claude flag still survives an older ACC snapshot."""
    local = {"n1": _status(AgentRunPhase.RUNNING, started_at=NOW, goal_active=True)}
    published = {"n1": _status(AgentRunPhase.ATTN, started_at=NOW)}

    merged = merge_published_statuses(local, published)

    assert merged["n1"].phase is AgentRunPhase.ATTN
    assert merged["n1"].goal_active is True


def test_acc_goal_flag_reaches_phrase_automation_timer():
    """A Codex goal in ACC's snapshot colors the notes timer purple."""
    row = {"note_id": "n1", "kind": "codex", "phase": "RUNNING",
           "last_activity_at": NOW.isoformat(), "run_started_at": NOW.isoformat(),
           "run_active": True, "goal_active": True}
    published = statuses_from_published_snapshot({"entries": [row]}, now=NOW)
    merged = merge_published_statuses({}, published)
    assert merged["n1"].goal_active is True


def test_goal_badge_parts_split_the_timer_from_the_phase_body():
    """A goal run exposes the timer separately so it can take its own color."""
    status = _status(
        AgentRunPhase.RUNNING,
        started_at=NOW - timedelta(minutes=12, seconds=34),
        goal_active=True,
    )

    assert format_agent_status_badge_parts(status, now=NOW) == (
        "12:34",
        "— 5s ago",
        "RUNNING",
    )
    # The combined badge is unchanged, so plain-text consumers keep their shape.
    assert format_agent_status_badge(status, now=NOW) == (
        "12:34 — 5s ago",
        "RUNNING",
    )
    assert "RUNNING" not in format_agent_status_badge(status, now=NOW)[0]


def test_badge_parts_split_structurally_for_non_goal_runs_too():
    """The split is color-agnostic: the caller decides whether to use it.

    Rejoining the parts with one space reproduces the combined badge text, so a
    non-goal run can keep drawing a single phase-colored span.
    """
    status = _status(AgentRunPhase.RUNNING, started_at=NOW - timedelta(seconds=42))

    timer, body, phase = format_agent_status_badge_parts(status, now=NOW)

    assert (timer, body, phase) == ("0:42", "— 5s ago", "RUNNING")
    assert f"{timer} {body}" == format_agent_status_badge(status, now=NOW)[0]


def test_finished_goal_run_has_no_timer_to_color():
    """A DONE goal run keeps the finished-phase shape with no timer token."""
    status = _status(
        AgentRunPhase.DONE, started_at=NOW - timedelta(minutes=1), goal_active=True
    )

    assert format_agent_status_badge_parts(status, now=NOW) == (
        "",
        "DONE — 5s ago",
        "DONE",
    )


def test_goal_timer_has_its_own_purple_badge_color():
    """The goal timer key resolves to a purple distinct from every phase color."""
    purple = AGENT_PHASE_BADGE_COLORS[GOAL_TIMER_PHASE_KEY]

    assert purple == "a855f7"
    assert purple != AGENT_PHASE_BADGE_COLORS["RUNNING"]


class _BadgeRenderer(NotesAgentMonitorMixin):
    """Minimal host for the badge builder: only the status provider is used."""

    def __init__(self, status: AgentRunStatus) -> None:
        self._agent_status_provider = lambda note_id: status


def _entry(note_id: str = "n1") -> SimpleNamespace:
    return SimpleNamespace(id=note_id, agent_transferred=False)


def test_goal_run_renders_only_its_purple_timer_in_the_notes_row():
    """A live goal clock has no stale activity-age text beside it."""
    status = _status(
        AgentRunPhase.RUNNING, started_at=datetime.now(timezone.utc), goal_active=True
    )

    markup = _BadgeRenderer(status)._agent_status_badge_for_entry(_entry())

    purple = AGENT_PHASE_BADGE_COLORS[GOAL_TIMER_PHASE_KEY]
    assert markup.count(AGENT_BADGE_MARKER) == 1
    assert f"{AGENT_BADGE_MARKER}{purple}0:00" in markup
    assert "ago" not in markup
    assert "RUNNING" not in markup


def test_plain_run_still_renders_one_phase_colored_span():
    """A plain live run keeps one phase-colored clock without an age suffix."""
    status = _status(AgentRunPhase.RUNNING, started_at=datetime.now(timezone.utc))

    markup = _BadgeRenderer(status)._agent_status_badge_for_entry(_entry())

    running = AGENT_PHASE_BADGE_COLORS["RUNNING"]
    assert markup.count(AGENT_BADGE_MARKER) == 1
    assert f"{AGENT_BADGE_MARKER}{running}0:00" in markup
    assert "ago" not in markup
    assert "RUNNING" not in markup
