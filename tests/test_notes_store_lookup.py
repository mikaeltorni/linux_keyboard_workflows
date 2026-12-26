"""Public compatibility tests for lazy stable-id note lookup."""

from src.notes.notes_store_lookup import find_note


def _row(note_id):
    """Build one minimal stored note row.

    Parameters: note_id - stable note identifier.
    Returns: raw note dictionary accepted by find_note.
    """
    print(f"note_id={note_id}")
    result = {
        "id": note_id,
        "text": f"text-{note_id}",
        "created_at": "2026-01-01T00:00:00+00:00",
    }
    print(f"result_id={result['id']}")
    return result


def test_find_note_stops_at_first_match_without_consuming_later_items():
    """Verify a later generator failure is never reached after a match.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")

    def rows():
        """Yield one match and then raise if the caller incorrectly continues.

        Parameters: none.
        Returns: iterator that yields one row before raising RuntimeError.
        """
        print("parameters=none")
        yield _row("first")
        raise RuntimeError("later item consumed")

    result = find_note(rows(), "first")
    assert result is not None
    assert result.id == "first"
    assert result.text == "text-first"
    print(None)


def test_find_note_missing_id_exhausts_iterable_and_returns_none():
    """Verify an absent id still consumes the full iterable and returns None.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    consumed = []

    def rows():
        """Yield two rows while recording their consumption.

        Parameters: none.
        Returns: iterator over two raw note rows.
        """
        print("parameters=none")
        for note_id in ("first", "second"):
            consumed.append(note_id)
            yield _row(note_id)
        print(None)

    assert find_note(rows(), "missing") is None
    assert consumed == ["first", "second"]
    print(None)


def test_find_note_is_silent_for_matching_and_missing_lookup(capsys):
    """Verify matching and missing lookups emit no output or row mutations.

    Parameters: capsys - stdout/stderr capture fixture.
    Returns: None.
    """
    print(f"capsys={capsys}")
    rows = [_row("first"), _row("second")]
    before = [dict(row) for row in rows]
    capsys.readouterr()  # Drain test-setup diagnostics, not lookup operations.

    matching = find_note(iter(rows), "first")
    missing = find_note(iter(rows), "missing")
    captured = capsys.readouterr()

    assert matching is not None
    assert matching.id == "first"
    assert matching.text == "text-first"
    assert missing is None
    assert rows == before
    assert captured.out == ""
    assert captured.err == ""
    print(None)
