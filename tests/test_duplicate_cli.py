"""Tests for the ``pa find-duplicates`` CLI bridge over the notes document."""

import json

import pytest

from src.notes.duplicate_cli import find_duplicate_clusters, format_clusters
from src.notes.notes_store import NotesStore


def _seed_notes(tmp_path):
    store = NotesStore(path=tmp_path / "notes.json", collection="current_notes")
    store.add("Renew my passport before the trip")
    store.add("renew passport before trip")
    store.add("buy groceries for the week")
    return store.path


def test_find_duplicate_clusters_reads_explicit_notes_file(tmp_path):
    notes_file = _seed_notes(tmp_path)

    clusters = find_duplicate_clusters(notes_file=notes_file)

    assert len(clusters) == 1
    texts = {member["text"] for member in clusters[0]["notes"]}
    assert texts == {
        "Renew my passport before the trip",
        "renew passport before trip",
    }
    # Every member carries id, collection, and a rounded score.
    for member in clusters[0]["notes"]:
        assert set(member) == {"id", "text", "collection", "score"}
        assert member["collection"] == "current_notes"


def test_scan_does_not_mutate_notes_file(tmp_path):
    notes_file = _seed_notes(tmp_path)
    before = json.loads(notes_file.read_text(encoding="utf-8"))

    find_duplicate_clusters(notes_file=notes_file)

    after = json.loads(notes_file.read_text(encoding="utf-8"))
    assert before == after


def test_threshold_can_suppress_matches(tmp_path):
    notes_file = _seed_notes(tmp_path)
    assert find_duplicate_clusters(notes_file=notes_file, threshold=0.999) == []


def test_format_clusters_human_report():
    clusters = [
        {
            "size": 2,
            "notes": [
                {"id": "1", "text": "renew passport", "collection": "current_notes", "score": 1.0},
                {"id": "2", "text": "renew the passport", "collection": "current_notes", "score": 0.9},
            ],
        }
    ]
    report = format_clusters(clusters, threshold=0.82)
    assert "Found 1 near-duplicate group(s)" in report
    assert "renew passport" in report
    assert "~0.90" in report


def test_format_clusters_empty():
    assert "No near-duplicate notes found" in format_clusters([], threshold=0.82)


def test_cli_end_to_end_json(tmp_path, monkeypatch, capsys):
    """`pa find-duplicates --json` prints machine-readable clusters."""
    notes_file = _seed_notes(tmp_path)
    from src.cli import CLIArgumentsParser, handle_find_duplicates

    monkeypatch.setattr(
        "sys.argv",
        ["pa", "find-duplicates", "--json", "--notes-file", str(notes_file)],
    )
    args = CLIArgumentsParser().parse()
    handle_find_duplicates(args)

    payload = json.loads(capsys.readouterr().out)
    assert payload["threshold"] == pytest.approx(0.82)
    assert len(payload["clusters"]) == 1


def test_fd_alias_is_accepted_and_behaves_identically(tmp_path, monkeypatch, capsys):
    """`pa fd` is a short alias routed through the same subcommand."""
    notes_file = _seed_notes(tmp_path)
    from src.cli import CLIArgumentsParser, handle_find_duplicates

    monkeypatch.setattr(
        "sys.argv", ["pa", "fd", "--json", "--notes-file", str(notes_file)]
    )
    args = CLIArgumentsParser().parse()
    handle_find_duplicates(args)
    alias_payload = json.loads(capsys.readouterr().out)

    monkeypatch.setattr(
        "sys.argv",
        ["pa", "find-duplicates", "--json", "--notes-file", str(notes_file)],
    )
    handle_find_duplicates(CLIArgumentsParser().parse())
    full_payload = json.loads(capsys.readouterr().out)

    assert alias_payload == full_payload
    assert len(alias_payload["clusters"]) == 1


def test_fd_alias_accepts_every_flag(tmp_path, monkeypatch, capsys):
    """The alias shares the full flag surface, not just the bare form."""
    notes_file = _seed_notes(tmp_path)
    from src.cli import CLIArgumentsParser, handle_find_duplicates

    monkeypatch.setattr(
        "sys.argv",
        ["pa", "fd", "--threshold", "0.999", "--notes-file", str(notes_file)],
    )
    args = CLIArgumentsParser().parse()
    assert args.threshold == pytest.approx(0.999)
    handle_find_duplicates(args)
    assert "No near-duplicate notes found" in capsys.readouterr().out


def test_alias_names_are_recognized_as_machine_commands():
    """Both spellings must resolve storage like the other machine commands."""
    from src.cli import FIND_DUPLICATES_NAMES

    assert set(FIND_DUPLICATES_NAMES) == {"find-duplicates", "fd"}


def test_cli_rejects_out_of_range_threshold(tmp_path, monkeypatch):
    notes_file = _seed_notes(tmp_path)
    from src.cli import CLIArgumentsParser, handle_find_duplicates

    monkeypatch.setattr(
        "sys.argv",
        ["pa", "find-duplicates", "--threshold", "1.5", "--notes-file", str(notes_file)],
    )
    args = CLIArgumentsParser().parse()
    with pytest.raises(SystemExit):
        handle_find_duplicates(args)
