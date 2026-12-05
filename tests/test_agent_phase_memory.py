"""Tests for sticky agent phase persistence across restarts."""

import json
from datetime import datetime, timedelta, timezone

from src.agent_monitor.phase_memory import PhaseMemory, RememberedPhase
from src.agent_monitor.status import AgentRunPhase, AgentRunStatus

NOW = datetime.now(timezone.utc)


def _status(phase: AgentRunPhase, *, token: str = "tok-1", at: datetime = NOW) -> AgentRunStatus:
    """Return a status fixture for one linked run."""
    return AgentRunStatus(phase=phase, last_activity_at=at, run_token=token, kind="claude")


def test_interrupted_phase_survives_restart(tmp_path):
    """A dead run restores INTERRUPTED instead of falling back to DONE."""
    path = tmp_path / "memory.json"
    live = PhaseMemory(path=path)
    live.record({"n1": _status(AgentRunPhase.INTERRUPTED)}, live_note_ids={"n1"}, now=NOW)

    # Reboot: fresh instance, tmux gone, mapper derives DONE for the dead run.
    rebooted = PhaseMemory(path=path)
    restored = rebooted.restore({"n1": _status(AgentRunPhase.DONE, at=NOW + timedelta(hours=8))})

    assert restored["n1"].phase is AgentRunPhase.INTERRUPTED
    assert restored["n1"].last_activity_at == NOW


def test_draft_text_is_saved_and_restored(tmp_path):
    """DRAFT phases keep the unsent input-box text across a restart."""
    path = tmp_path / "memory.json"
    live = PhaseMemory(path=path)
    live.record(
        {"n1": _status(AgentRunPhase.DRAFT)},
        drafts={"n1": "half written prompt"},
        live_note_ids={"n1"},
        now=NOW,
    )

    rebooted = PhaseMemory(path=path)
    restored = rebooted.restore({"n1": _status(AgentRunPhase.DONE)})

    assert restored["n1"].phase is AgentRunPhase.DRAFT
    assert rebooted.draft_text("n1") == "half written prompt"
    assert rebooted.remembered_phase("n1") is AgentRunPhase.DRAFT


def test_live_run_moving_on_clears_memory(tmp_path):
    """A live pane that leaves the sticky phase drops the remembered entry."""
    path = tmp_path / "memory.json"
    memory = PhaseMemory(path=path)
    memory.record({"n1": _status(AgentRunPhase.INTERRUPTED)}, live_note_ids={"n1"}, now=NOW)
    memory.record({"n1": _status(AgentRunPhase.RUNNING)}, live_note_ids={"n1"}, now=NOW)

    assert memory.remembered_phase("n1") is None
    assert PhaseMemory(path=path).restore({"n1": _status(AgentRunPhase.DONE)})[
        "n1"
    ].phase is AgentRunPhase.DONE


def test_dead_run_does_not_clear_memory(tmp_path):
    """A DONE badge for a pane-less run must not erase the remembered phase."""
    path = tmp_path / "memory.json"
    memory = PhaseMemory(path=path)
    memory.record({"n1": _status(AgentRunPhase.INTERRUPTED)}, live_note_ids={"n1"}, now=NOW)
    memory.record({"n1": _status(AgentRunPhase.DONE)}, live_note_ids=set(), now=NOW)

    assert memory.remembered_phase("n1") is AgentRunPhase.INTERRUPTED


def test_live_pane_phase_wins_over_memory(tmp_path):
    """While the pane is live the derived phase is authoritative."""
    memory = PhaseMemory(path=tmp_path / "memory.json")
    memory.record({"n1": _status(AgentRunPhase.INTERRUPTED)}, live_note_ids={"n1"}, now=NOW)

    restored = memory.restore({"n1": _status(AgentRunPhase.RUNNING)}, live_note_ids={"n1"})

    assert restored["n1"].phase is AgentRunPhase.RUNNING


def test_new_run_token_clears_memory(tmp_path):
    """Relaunching the note under a new run token forgets the old phase."""
    memory = PhaseMemory(path=tmp_path / "memory.json")
    memory.record({"n1": _status(AgentRunPhase.INTERRUPTED, token="old")}, live_note_ids={"n1"})

    restored = memory.restore({"n1": _status(AgentRunPhase.DONE, token="new")})

    assert restored["n1"].phase is AgentRunPhase.DONE
    assert memory.remembered_phase("n1") is None


def test_unknown_notes_are_not_resurrected(tmp_path):
    """Remembered phases never invent statuses for runs the monitor dropped."""
    memory = PhaseMemory(path=tmp_path / "memory.json")
    memory.record({"n1": _status(AgentRunPhase.INTERRUPTED)}, live_note_ids={"n1"})

    assert memory.restore({}) == {}


def test_forget_removes_entry(tmp_path):
    """``forget`` clears the entry and persists the removal."""
    path = tmp_path / "memory.json"
    memory = PhaseMemory(path=path)
    memory.record({"n1": _status(AgentRunPhase.INTERRUPTED)}, live_note_ids={"n1"})

    assert memory.forget("n1") is True
    assert memory.forget("n1") is False
    assert PhaseMemory(path=path).remembered_phase("n1") is None


def test_corrupt_journal_is_ignored(tmp_path):
    """An unreadable journal degrades to an empty memory instead of raising."""
    path = tmp_path / "memory.json"
    path.write_text("{not json", encoding="utf-8")

    memory = PhaseMemory(path=path)

    assert memory.restore({"n1": _status(AgentRunPhase.DONE)})["n1"].phase is AgentRunPhase.DONE


def test_expired_entries_are_dropped_on_load(tmp_path):
    """Entries older than the retention window are not replayed."""
    path = tmp_path / "memory.json"
    memory = PhaseMemory(path=path, max_entry_age_seconds=60.0)
    memory.record(
        {"n1": _status(AgentRunPhase.INTERRUPTED)},
        live_note_ids={"n1"},
        now=datetime.now(timezone.utc) - timedelta(hours=2),
    )

    reloaded = PhaseMemory(path=path, max_entry_age_seconds=60.0)

    assert reloaded.remembered_phase("n1") is None


def test_remembered_phase_row_round_trip():
    """Rows serialize and parse back into equivalent entries."""
    entry = RememberedPhase(
        phase=AgentRunPhase.DRAFT,
        last_activity_at=NOW,
        run_token="tok",
        kind="codex",
        draft_text="text",
        saved_at=NOW,
    )

    assert RememberedPhase.from_row(entry.to_row()) == entry
    assert RememberedPhase.from_row({"phase": "RUNNING", "last_activity_at": NOW.isoformat()}) is None
    assert RememberedPhase.from_row("nope") is None


def test_draft_without_text_is_not_sticky(tmp_path):
    """A DRAFT phase with no harvested draft text is never remembered.

    Regression: Grok/Claude rows kept a "draft underway" badge for hours after
    the run was done because a DRAFT status whose input box held no text was
    still journaled and replayed onto the dead run.
    """
    path = tmp_path / "memory.json"
    live = PhaseMemory(path=path)
    live.record({"n1": _status(AgentRunPhase.DRAFT)}, live_note_ids={"n1"}, now=NOW)

    assert live.remembered_phase("n1") is None

    rebooted = PhaseMemory(path=path)
    restored = rebooted.restore({"n1": _status(AgentRunPhase.DONE)})

    assert restored["n1"].phase is AgentRunPhase.DONE


def test_sent_draft_clears_the_remembered_draft(tmp_path):
    """Sending the typed prompt drops the sticky DRAFT on the next poll."""
    path = tmp_path / "memory.json"
    memory = PhaseMemory(path=path)
    memory.record(
        {"n1": _status(AgentRunPhase.DRAFT)},
        drafts={"n1": "half written prompt"},
        live_note_ids={"n1"},
        now=NOW,
    )
    assert memory.remembered_phase("n1") is AgentRunPhase.DRAFT

    # The user pressed Enter: the box is empty, the mapper still reports DRAFT
    # for one more cycle, but there is no draft text left to remember.
    memory.record({"n1": _status(AgentRunPhase.DRAFT)}, live_note_ids={"n1"}, now=NOW)

    assert memory.remembered_phase("n1") is None
    assert memory.draft_text("n1") == ""


def test_legacy_empty_draft_entries_are_dropped_on_load(tmp_path):
    """A journal already polluted with empty DRAFT rows heals on the next load."""
    path = tmp_path / "memory.json"
    seeded = PhaseMemory(path=path)
    seeded.record(
        {
            "n1": _status(AgentRunPhase.DRAFT),
            "n2": _status(AgentRunPhase.INTERRUPTED, token="tok-2"),
        },
        drafts={"n1": "typed"},
        live_note_ids={"n1", "n2"},
        now=NOW,
    )
    # Rewrite n1's row the way older builds persisted it: DRAFT, no draft text.
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["by_note_id"]["n1"]["draft_text"] = ""
    path.write_text(json.dumps(raw), encoding="utf-8")

    reloaded = PhaseMemory(path=path)

    assert reloaded.remembered_phase("n1") is None
    assert reloaded.remembered_phase("n2") is AgentRunPhase.INTERRUPTED
    restored = reloaded.restore({"n1": _status(AgentRunPhase.DONE)})
    assert restored["n1"].phase is AgentRunPhase.DONE


def test_other_sticky_phases_do_not_need_draft_text(tmp_path):
    """Only DRAFT requires draft text; INTERRUPTED/STOPPED stay sticky."""
    path = tmp_path / "memory.json"
    memory = PhaseMemory(path=path)
    memory.record(
        {
            "n1": _status(AgentRunPhase.STOPPED),
            "n2": _status(AgentRunPhase.TRANSFERRED, token="tok-2"),
        },
        live_note_ids={"n1", "n2"},
        now=NOW,
    )

    assert memory.remembered_phase("n1") is AgentRunPhase.STOPPED
    assert memory.remembered_phase("n2") is AgentRunPhase.TRANSFERRED
