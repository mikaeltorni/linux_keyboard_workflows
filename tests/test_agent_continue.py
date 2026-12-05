"""Typing ``continue`` into one finished agent's own tmux window."""

from __future__ import annotations

import subprocess

from src.notes.agent_continue import (
    CONTINUE_TEXT,
    DEFAULT_ENTER_DELAY_SECONDS,
    HARNESS_ENTER_DELAY_SECONDS,
    continue_argv,
    continue_note_agent,
    enter_delay_for_harness,
    resolve_note_tmux_session,
    send_continue_to_session,
)

NOTE_ID = "note-1"


def _row(tmux_name: str, note_id: str = NOTE_ID, **extra: object) -> dict[str, object]:
    """Build one ACC session-registry row linked to a note id."""
    row: dict[str, object] = {
        "id": f"sess-{tmux_name}",
        "tmux_name": tmux_name,
        "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": note_id},
    }
    row.update(extra)
    return row


class _Runner:
    """Record tmux argv lists and return a configurable return code."""

    def __init__(self, returncodes: list[int] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.returncodes = list(returncodes or [])

    def __call__(self, argv, **_kwargs):
        self.calls.append(list(argv))
        code = self.returncodes.pop(0) if self.returncodes else 0
        return subprocess.CompletedProcess(argv, code)


def test_continue_argv_types_literal_text_then_enter():
    typed, submitted = continue_argv("acc-x")
    assert typed == ["tmux", "send-keys", "-t", "acc-x", "-l", "--", CONTINUE_TEXT]
    assert submitted == ["tmux", "send-keys", "-t", "acc-x", "Enter"]


def test_enter_delay_is_harness_aware_with_claude_longest():
    assert enter_delay_for_harness("claude") == HARNESS_ENTER_DELAY_SECONDS["claude"]
    assert enter_delay_for_harness("CLAUDE") == HARNESS_ENTER_DELAY_SECONDS["claude"]
    assert enter_delay_for_harness(None) == DEFAULT_ENTER_DELAY_SECONDS
    assert enter_delay_for_harness("unknown") == DEFAULT_ENTER_DELAY_SECONDS
    # Claude Code debounces fastest input as a paste: it needs the longest wait.
    assert enter_delay_for_harness("claude") == max(
        HARNESS_ENTER_DELAY_SECONDS.values()
    )


def test_send_continue_sends_text_and_enter_separately():
    runner = _Runner()
    slept: list[float] = []
    ok = send_continue_to_session(
        "acc-x",
        harness="claude",
        run=runner,
        sleep=slept.append,
        which=lambda _name: "/usr/bin/tmux",
    )
    assert ok is True
    assert runner.calls == list(continue_argv("acc-x"))
    assert slept == [HARNESS_ENTER_DELAY_SECONDS["claude"]]


def test_send_continue_stops_when_typing_fails():
    runner = _Runner([1])
    ok = send_continue_to_session(
        "acc-x", run=runner, sleep=lambda _s: None, which=lambda _n: "/usr/bin/tmux"
    )
    assert ok is False
    assert len(runner.calls) == 1


def test_send_continue_without_tmux_is_a_soft_failure():
    runner = _Runner()
    assert (
        send_continue_to_session(
            "acc-x", run=runner, sleep=lambda _s: None, which=lambda _n: None
        )
        is False
    )
    assert runner.calls == []


def test_resolve_prefers_the_live_session_over_a_dead_duplicate():
    rows = [_row("acc-dead"), _row("acc-live")]
    session = resolve_note_tmux_session(
        NOTE_ID, session_rows=rows, has_session=lambda name: name == "acc-live"
    )
    assert session == "acc-live"


def test_resolve_returns_none_when_the_window_is_gone():
    rows = [_row("acc-dead")]
    assert (
        resolve_note_tmux_session(
            NOTE_ID, session_rows=rows, has_session=lambda _name: False
        )
        is None
    )


def test_resolve_ignores_other_notes():
    rows = [_row("acc-other", note_id="note-2")]
    assert (
        resolve_note_tmux_session(
            NOTE_ID, session_rows=rows, has_session=lambda _name: True
        )
        is None
    )


def test_continue_note_agent_returns_the_resumed_session():
    runner = _Runner()
    session = continue_note_agent(
        NOTE_ID,
        harness="codex",
        session_rows=[_row("acc-live")],
        has_session=lambda _name: True,
        run=runner,
        sleep=lambda _s: None,
        which=lambda _n: "/usr/bin/tmux",
    )
    assert session == "acc-live"
    assert runner.calls[0][3] == "acc-live"


def test_continue_note_agent_without_a_window_sends_nothing():
    runner = _Runner()
    session = continue_note_agent(
        NOTE_ID,
        session_rows=[_row("acc-dead")],
        has_session=lambda _name: False,
        run=runner,
        sleep=lambda _s: None,
        which=lambda _n: "/usr/bin/tmux",
    )
    assert session is None
    assert runner.calls == []
