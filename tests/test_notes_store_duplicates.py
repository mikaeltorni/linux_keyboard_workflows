"""Tests for NotesStore near-duplicate detection scans and the add() hook."""

import json

import pytest

from src.notes.notes_store import NoteDuplicate, NotesStore


def _store(tmp_path, collection="current_notes"):
    return NotesStore(path=tmp_path / "notes.json", collection=collection)


def test_find_near_duplicates_returns_similar_active_notes(tmp_path):
    store = _store(tmp_path)
    store.add("Renew my passport before the trip")
    store.add("Buy groceries for the week")

    matches = store.find_near_duplicates("renew passport before trip")

    assert [match.note.text for match in matches] == ["Renew my passport before the trip"]
    assert all(isinstance(match, NoteDuplicate) for match in matches)
    assert matches[0].collection == "current_notes"
    assert matches[0].score >= 0.82


def test_find_near_duplicates_excludes_unrelated_and_respects_threshold(tmp_path):
    store = _store(tmp_path)
    store.add("Schedule the dentist appointment")

    assert store.find_near_duplicates("write the quarterly report") == []
    # A very strict threshold rejects a close-but-not-exact phrasing.
    assert store.find_near_duplicates(
        "schedule dentist appt", threshold=0.99
    ) == []


def test_find_near_duplicates_can_exclude_self_by_id(tmp_path):
    store = _store(tmp_path)
    store.add("finish the report", note_id="self-id")
    store.add("finish the report today")

    matches = store.find_near_duplicates(
        "finish the report", exclude_id="self-id"
    )

    assert "self-id" not in [match.note.id for match in matches]
    assert [match.note.text for match in matches] == ["finish the report today"]


def test_find_near_duplicates_scans_requested_collections(tmp_path):
    store = _store(tmp_path)
    done = _store(tmp_path, collection="done_notes")
    store.add("call the plumber about the leak")
    # Move the note into done_notes so the default active-only scan skips it.
    store.move_at_to(0, "done_notes")

    assert store.find_near_duplicates("call the plumber about leak") == []
    scoped = store.find_near_duplicates(
        "call the plumber about leak", collections=["done_notes"]
    )
    assert [match.note.text for match in scoped] == ["call the plumber about the leak"]
    assert done.read_newest_first() == ["call the plumber about the leak"]


def test_add_detect_duplicates_is_non_destructive(tmp_path):
    """The automatic check warns but must still store the note (data is sacred)."""
    store = _store(tmp_path)
    store.add("Renew my passport before the trip")

    stored = store.add("renew passport before trip", detect_duplicates=True)

    assert stored is True
    texts = store.read_newest_first()
    assert "renew passport before trip" in texts
    assert "Renew my passport before the trip" in texts
    assert len(texts) == 2


def test_scans_never_mutate_the_document(tmp_path):
    store = _store(tmp_path)
    store.add("Renew my passport before the trip")
    store.add("renew passport before trip")
    before = json.loads(store.path.read_text(encoding="utf-8"))

    store.find_near_duplicates("renew passport before trip")

    after = json.loads(store.path.read_text(encoding="utf-8"))
    assert before == after


def test_unknown_collection_rejected(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(ValueError):
        store.find_near_duplicates("x", collections=["not_a_collection"])


def test_add_succeeds_without_the_scorer(tmp_path, monkeypatch):
    """A saved note is returned even when its duplicate check cannot run.

    Parameters: tmp_path - notes folder; monkeypatch - scorer override.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from unittest.mock import Mock
    from src import native

    real_call = native.call

    def call(op, **kwargs):
        """Fail only duplicate scoring and delegate every other native operation.

        Parameters: op - native operation name; kwargs - operation arguments.
        Returns: the real native result for non-scorer operations.
        """
        print(f"op={op} arguments={sorted(kwargs)}")
        if op == "rank_similar":
            raise OSError("missing scorer")
        result = real_call(op, **kwargs)
        print(f"result={type(result).__name__}")
        return result

    scorer = Mock()
    scorer.call.side_effect = call
    monkeypatch.setattr("src.notes.notes_store_normalize.native", scorer)
    store = _store(tmp_path)
    store.add("Renew my passport", detect_duplicates=True)
    store.add("Renew my passport!", detect_duplicates=True)
    assert len(store.read_newest_first()) == 2
    assert store.last_similar_notes == []
    scorer.call.assert_called()
    print(None)
