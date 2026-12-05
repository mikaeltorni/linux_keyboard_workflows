"""Tests for the run timer while an agent window is still starting up.

A freshly opened terminal paints a shell prompt, a launcher line, and the
harness splash before the input box exists. None of that is a run, so the
browse row must not show ``RUNNING`` with a ticking timer during that window —
it used to, because the "no live prompt" fallback assumed a run was in flight
whenever the input box was missing.

The guard is deliberately narrow: it only applies while the tmux session is
young *and* the pane shows no agent output, so a real run is unaffected and an
established run that merely lost its pane capture keeps its grace period.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.agent_monitor.mapper import map_tracker_agents_to_note_statuses
from src.agent_monitor.stale_pane import pane_shows_agent_output
from src.agent_monitor.status import AgentRunPhase
from src.agent_monitor.status_prefix import format_agent_status_badge

NOW = datetime(2026, 9, 5, 12, 0, 0, tzinfo=timezone.utc)
SESSION = "acc-claude-boot"

# Panes a window paints on the way up, none of which mean "a run is in flight".
BOOT_PANES = {
    "no capture yet": "",
    "shell prompt only": "mk@box:~/projects/phrase_automation$ ",
    "launcher command": "mk@box:~$ claude --resume\nStarting Claude Code...",
    "splash before the box": " ✻ Welcome to Claude Code!\n\n   /help for help\n",
}

# A live, empty input box: the harness finished booting and waits for the user.
IDLE_BOX = "\n".join(
    [
        "╭──────────────────────────────╮",
        "│ >                            │",
        "╰──────────────────────────────╯",
    ]
)

# A genuinely running turn: agent output above the prompt.
RUNNING_PANE = "\n".join(
    [
        "> refactor the mapper",
        "",
        "✻ Thinking…",
        "• Working on it",
    ]
)


def _registry() -> list[dict]:
    return [
        {
            "id": "sess-1",
            "kind": "claude",
            "project_path": "/home/mk/projects/phrase_automation",
            "tmux_name": SESSION,
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "n1"},
        }
    ]


def _phase(
    pane: str,
    *,
    session_age: float,
    write_age: float = 0.2,
    agents: list[dict] | None = None,
):
    """Map one linked run and return its status."""
    return map_tracker_agents_to_note_statuses(
        agents or [],
        tmux_sessions=[SESSION],
        registry=_registry(),
        tmux_writes={SESSION: NOW - timedelta(seconds=write_age)},
        tmux_starts={SESSION: NOW - timedelta(seconds=session_age)},
        pane_texts={SESSION: pane},
        now=NOW,
    )["n1"]


@pytest.mark.parametrize("label", sorted(BOOT_PANES))
def test_starting_window_is_not_running(label):
    """Every boot-time pane maps to DONE, not RUNNING."""
    status = _phase(BOOT_PANES[label], session_age=3)

    assert status.phase is AgentRunPhase.DONE


@pytest.mark.parametrize("label", sorted(BOOT_PANES))
def test_starting_window_shows_no_timer(label):
    """The badge for a starting window carries no timer token."""
    status = _phase(BOOT_PANES[label], session_age=3)

    text, _phase_key = format_agent_status_badge(status, now=NOW)
    assert not text.startswith("0:0")
    assert text.startswith("DONE")


def test_busy_startup_paint_does_not_count_as_a_run():
    """Continuous splash repainting is still startup, not fresh run activity.

    The pane write is newer than the short idle threshold, which on its own
    used to short-circuit straight to RUNNING.
    """
    status = _phase(BOOT_PANES["splash before the box"], session_age=2, write_age=0.0)

    assert status.phase is AgentRunPhase.DONE


def test_agent_output_in_a_young_window_is_running():
    """A real run stays RUNNING without borrowing the terminal start time."""
    status = _phase(RUNNING_PANE, session_age=3)

    assert status.phase is AgentRunPhase.RUNNING
    assert status.run_started_at is None
    text, _key = format_agent_status_badge(status, now=NOW)
    assert text.startswith("RUNNING")
    assert "0:03" not in text


def test_draft_typed_during_startup_still_reads_as_draft():
    """Typing into the box before the guard expires is DRAFT, not DONE."""
    pane = "\n".join(
        [
            "╭──────────────────────────────╮",
            "│ > please fix the mapper      │",
            "╰──────────────────────────────╯",
        ]
    )

    status = _phase(pane, session_age=3, write_age=2)

    assert status.phase is AgentRunPhase.DRAFT


def test_idle_box_in_a_young_window_is_done():
    """A booted harness waiting at an empty prompt is DONE (unchanged)."""
    status = _phase(IDLE_BOX, session_age=5, write_age=2)

    assert status.phase is AgentRunPhase.DONE


def test_established_run_keeps_the_lost_pane_grace():
    """An older session with no capture still gets the inactive-shell grace.

    This is the case the fallback exists for: the pane probe failed for a run
    that has been going for a while, so it must not be demoted to DONE.
    """
    status = _phase("", session_age=600, write_age=30)

    assert status.phase is AgentRunPhase.RUNNING
    assert status.run_started_at is None


def test_pane_shows_agent_output_detects_output_and_ignores_boot_chrome():
    """The helper separates agent output from shell/splash chrome."""
    assert pane_shows_agent_output(RUNNING_PANE) is True
    for pane in BOOT_PANES.values():
        assert pane_shows_agent_output(pane) is False
    assert pane_shows_agent_output(IDLE_BOX) is False
