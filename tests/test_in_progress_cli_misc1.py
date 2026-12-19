"""Tests for test_in_progress_cli: misc1 scenarios (moved from tests/test_in_progress_cli.py)."""
from __future__ import annotations

from tests.test_in_progress_cli_support import *  # noqa: F401,F403
from tests.test_in_progress_cli_support import _ReloadLogger, _seed_project  # noqa: F401



def test_mark_in_progress_done_moves_linked_note_and_preserves_metadata(tmp_path):
    """The tracker completion bridge archives exactly the linked note."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    store.add(
        "finish this",
        note_id="note-1",
        project=None,
        agent_harness="ca",
        agent_model="codex-test",
        agent_effort="low",
    )

    assert mark_in_progress_done("note-1", notes_file=notes_file)
    assert NotesStore(path=notes_file, collection="in_progress_notes").read_entries_sorted() == []
    done = NotesStore(path=notes_file, collection="done_notes").read_entries_sorted()
    assert done[0].id == "note-1"
    assert done[0].agent_harness == "ca"
    assert done[0].agent_model == "codex-test"




def test_mark_in_progress_done_rejects_unknown_note(tmp_path):
    """A missing id fails rather than reporting a false completion."""
    assert not mark_in_progress_done("missing", notes_file=tmp_path / "notes.json")




def test_mark_in_progress_done_preserves_additive_note_fields(tmp_path):
    """Moving a note must retain fields written by a newer checkout."""
    notes_file = tmp_path / "notes.json"
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    store.add("future metadata", note_id="note-future")
    document = json.loads(notes_file.read_text(encoding="utf-8"))
    document["in_progress_notes"][0]["future_field"] = {"kept": True}
    notes_file.write_text(json.dumps(document), encoding="utf-8")

    assert mark_in_progress_done("note-future", notes_file=notes_file)
    moved = json.loads(notes_file.read_text(encoding="utf-8"))["done_notes"][0]
    assert moved["future_field"] == {"kept": True}




def test_jump_sequence_from_identifier_strips_to_alnum():
    """§ sequences come from the typed identifier, lowercased alphanumeric."""
    assert in_progress_cli._jump_sequence_from_identifier("Kwad") == "kwad"
    assert in_progress_cli._jump_sequence_from_identifier("  my-app ") == "myapp"
    assert in_progress_cli._jump_sequence_from_identifier("§kwad") == "kwad"




def test_keyboard_passthrough_flag_roundtrip(tmp_path, monkeypatch):
    """Pass-through flag create/remove is visible to the interceptor probe."""
    flag = tmp_path / "keyboard_passthrough"
    monkeypatch.setattr(
        "src.keyboard_passthrough._PASSTHROUGH_FLAG",
        flag,
    )
    from src import keyboard_passthrough as kp

    assert not kp.keyboard_passthrough_enabled()
    kp.enable_keyboard_passthrough()
    assert kp.keyboard_passthrough_enabled()
    assert flag.is_file()
    kp.disable_keyboard_passthrough()
    assert not kp.keyboard_passthrough_enabled()




def test_soft_reload_does_not_respawn_the_interceptor(monkeypatch):
    """Jump-binding reload must not tmux-respawn the live interceptor.

    Each respawn destroys/recreates uinput and starts the NVIDIA DFP loop.
    """
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(in_progress_cli.subprocess, "run", fake_run)
    logger = _ReloadLogger()

    in_progress_cli._soft_reload_app_bindings(logger)

    assert calls == []
    assert logger.events[0][1] == "in_progress_cli.py:soft_reload_app_skipped"
