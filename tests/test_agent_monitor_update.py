"""Tests for test_agent_monitor: update scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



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




def test_update_tmux_pane_activity_prunes_dead_sessions():
    """Fingerprints for ended sessions must not accumulate across polls.

    The monitor polls several times per second for the whole agent fleet, so a
    per-session record that is never dropped grows without bound over a long
    uptime as short-lived ``acc-*`` sessions come and go.
    """
    state = TmuxPaneActivityState()
    update_tmux_pane_activity(
        ["acc-claude-old"],
        state=state,
        capture_pane_tail=lambda _session: "hello",
        history_size_for=lambda _session: 1,
    )
    assert "acc-claude-old" in state.by_session

    update_tmux_pane_activity(
        ["acc-claude-new"],
        state=state,
        capture_pane_tail=lambda _session: "hello",
        history_size_for=lambda _session: 1,
    )
    assert "acc-claude-old" not in state.by_session
    assert "acc-claude-new" in state.by_session




def test_update_tmux_pane_activity_uses_one_batched_history_lookup(monkeypatch):
    """The per-session history probe must not spawn one subprocess per session."""
    from src.agent_monitor import tmux_activity

    calls = {"count": 0}

    def fake_sizes() -> dict[str, int]:
        calls["count"] += 1
        return {"acc-a": 1, "acc-b": 2, "acc-c": 3}

    monkeypatch.setattr(tmux_activity, "default_tmux_history_sizes", fake_sizes)
    state = TmuxPaneActivityState()

    update_tmux_pane_activity(
        ["acc-a", "acc-b", "acc-c"],
        state=state,
        capture_pane_tail=lambda _session: "hello",
    )

    assert calls["count"] == 1
    assert state.by_session["acc-a"]["history_size"] == 1
    assert state.by_session["acc-c"]["history_size"] == 3

    # No live sessions must not touch tmux at all.
    update_tmux_pane_activity([], state=state, capture_pane_tail=lambda _session: "hello")
    assert calls["count"] == 1
