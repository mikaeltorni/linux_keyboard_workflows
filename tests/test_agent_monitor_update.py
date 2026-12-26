"""Tests for test_agent_monitor: update scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import TmuxPaneActivityState, update_tmux_pane_activity


def test_update_tmux_pane_activity_detects_new_pane_text():
    state = TmuxPaneActivityState()
    first = update_tmux_pane_activity(
        {"acc-codex-demo"},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: "hello from agent\n",
        history_size_for=lambda _session: 10,
    )
    assert first == {}
    second = update_tmux_pane_activity(
        {"acc-codex-demo"},
        state=state,
        now=NOW + timedelta(seconds=4),
        capture_pane_tail=lambda _session: "hello from agent\nmore output\n",
        history_size_for=lambda _session: 11,
    )
    assert second["acc-codex-demo"] == NOW + timedelta(seconds=4)


def test_update_tmux_pane_activity_ignores_status_only_repaint():
    """Fable/Codex status counters must not reset last activity to ``0s``."""
    state = TmuxPaneActivityState()
    session = "acc-claude-idle"
    initial = "Implement the monitor fix\n✻ Baked for 0s\n◎ /goal active (2h)\n"
    repainted = "Implement the monitor fix\n✻ Baked for 1s\n◎ /goal active (2h)\n"

    first = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: initial,
        history_size_for=lambda _session: 10,
    )
    second = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW + timedelta(seconds=1),
        capture_pane_tail=lambda _session: repainted,
        # The status repaint appended a tmux history line. That counter must
        # never be allowed to claim real console activity by itself.
        history_size_for=lambda _session: 11,
    )

    assert first == {}
    assert second == {}


def test_update_tmux_pane_activity_ignores_selection_repaint():
    """Clicking a Grok pane must not flip a DONE agent back to RUNNING."""
    state = TmuxPaneActivityState()
    session = "acc-grok-selected"

    update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: GROK_MESSAGE_UNSELECTED,
        history_size_for=lambda _session: 10,
    )
    after_click = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW + timedelta(seconds=30),
        capture_pane_tail=lambda _session: GROK_MESSAGE_SELECTED,
        history_size_for=lambda _session: 10,
    )

    assert after_click == {}


def test_update_tmux_pane_activity_still_sees_real_output_after_selection():
    """Chrome filtering must not blind the detector to genuine new output."""
    state = TmuxPaneActivityState()
    session = "acc-grok-writing"
    # Real output lands above the input box, and the pane is selected while it
    # arrives - chrome filtering must still let the new sentence through.
    grew = GROK_MESSAGE_SELECTED.replace(
        "◆ session_start  [hooks: 2]█\n",
        "◆ session_start  [hooks: 2]█\nNow running the test suite.\n",
    )

    update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: GROK_MESSAGE_UNSELECTED,
        history_size_for=lambda _session: 10,
    )
    after_write = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW + timedelta(seconds=30),
        capture_pane_tail=lambda _session: grew,
        history_size_for=lambda _session: 11,
    )

    assert after_write == {session: NOW + timedelta(seconds=30)}


def test_update_tmux_pane_activity_ignores_text_box_draft_typing():
    """Typing into the agent input box must not report a pane write."""
    state = TmuxPaneActivityState()
    session = "acc-codex-draft"
    empty = "Implement the monitor fix\n› \n  gpt · Context 80% left\n"
    typed = "Implement the monitor fix\n› hello there\n  gpt · Context 80% left\n"
    first = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: empty,
        history_size_for=lambda _session: 10,
    )
    second = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW + timedelta(seconds=2),
        capture_pane_tail=lambda _session: typed,
        history_size_for=lambda _session: 10,
    )
    assert first == {}
    assert second == {}


def test_update_tmux_pane_activity_prunes_dead_sessions() -> None:
    """What a terminal wrote must not outlive it, since names come and go all day.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    state = TmuxPaneActivityState()
    state.look({"acc-old": "one"}, NOW)
    assert state.look({"acc-old": "two"}, NOW)["writes"]
    assert state.look({"acc-new": "hello"}, NOW)["writes"] == {}
    # The same name later is a new terminal, so its first text is not a write.
    assert state.look({"acc-old": "three"}, NOW)["writes"] == {}
    print(None)
