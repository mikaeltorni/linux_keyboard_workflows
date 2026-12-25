"""Check that matching notes to agents reads each agent and row only once."""
from __future__ import annotations

import pytest

from src.agent_monitor import mapper
from src.agent_monitor.handoff_notes import HandoffNote


def count_calls(monkeypatch: pytest.MonkeyPatch, name: str) -> list[object]:
    """Record each call to one mapper function.

    Parameters: monkeypatch - patch fixture; name - mapper function to count.

    Returns: list that grows by one argument for every call.
    """
    print(f"monkeypatch={monkeypatch} name={name}")
    calls: list[object] = []
    original = getattr(mapper, name)

    def counted(value: object) -> object:
        """Record the argument, then call the original.

        Parameters: value - the function's only argument.

        Returns: the original function's result.
        """
        print(f"value={value}")
        calls.append(value)
        result = original(value)
        print(result)
        return result

    monkeypatch.setattr(mapper, name, counted)
    print(calls)
    return calls


def make_notes(count: int) -> list[HandoffNote]:
    """Build notes that each have their own project and text.

    Parameters: count - number of notes.

    Returns: the notes, with ids starting at n0.
    """
    print(f"count={count}")
    notes = [
        HandoffNote(note_id=f"n{i}", notes_file="/n.json", project_path=f"/p/{i}", text=f"task <{i}>")
        for i in range(count)
    ]
    print(notes)
    return notes


def test_each_agent_project_is_resolved_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """More notes must not mean more path lookups for the same agents.

    Parameters: monkeypatch - patch fixture.

    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    calls = count_calls(monkeypatch, "agent_project_paths")
    agents = [
        {"token": f"t{i}", "cwd": f"/p/{i}", "command": f"task <{i}>", "tmux_name": f"acc-{i}", "active_turn": True}
        for i in range(10)
    ]
    matched = mapper.active_handoff_agents_by_note_id(
        agents,
        make_notes(10),
        tmux_sessions={f"acc-{i}" for i in range(10)},
        registry_tmux_by_note={},
    )
    assert {note: agent["token"] for note, agent in matched.items()} == {f"n{i}": f"t{i}" for i in range(10)}
    assert len(calls) == 10
    print(None)


def test_each_registry_row_link_is_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """More notes must not mean more reads of the same registry rows.

    Parameters: monkeypatch - patch fixture.

    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    calls = count_calls(monkeypatch, "phrase_automation_link_from_registry")
    rows = [{"id": f"s{i}", "project_path": f"/p/{i}", "launch_command": ["claude", f"task <{i}>"]} for i in range(10)]
    matched = mapper.attachable_registry_entries_by_note_id(rows, make_notes(10))
    assert {note: row["id"] for note, row in matched.items()} == {f"n{i}": f"s{i}" for i in range(10)}
    assert len(calls) == 10
    print(None)
