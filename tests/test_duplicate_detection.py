"""Tests for the content-similarity near-duplicate detection engine."""

import random
from difflib import SequenceMatcher

import pytest

import pytest

from src import native
from src.notes.notes_store_constants import DUPLICATE_THRESHOLD
from src.notes.notes_store_NoteDuplicate import NoteDuplicate
from src.notes.notes_store_NoteEntry import NoteEntry
from src.notes.notes_store_normalize import _ranked_duplicates
from tests.text_reference import normalize_for_comparison, tokens


def _find(query: str, notes: list[tuple[str, str]], threshold: float = DUPLICATE_THRESHOLD) -> list[NoteDuplicate]:
    """Find the notes that resemble a text.

    Parameters: query - text to compare; notes - identifier and text of each
        note; threshold - lowest similarity to keep.
    Returns: matches, best first.
    """
    print(f"notes={len(notes)} threshold={threshold}")
    pairs = [("current_notes", NoteEntry(id=name, text=text, created_at="")) for name, text in notes]
    result = _ranked_duplicates(query, pairs, limit=None, min_score=threshold)
    print(f"matches={len(result)}")
    return result


def similarity(a: str, b: str) -> float:
    """Score two texts.

    Parameters: a - first text; b - second text.
    Returns: the score from 0 to 1.
    """
    print(f"a={a!r} b={b!r}")
    result = _find(a, [("b", b)], 0.0)[0].score
    print(result)
    return result


def _words(text: str) -> list[str]:
    """Split a text with the native library.

    Parameters: text - any text.
    Returns: its words.
    """
    print(f"text={text!r}")
    result = native.call("words", text=text)
    print(result)
    return result


def test_words_ignore_case_accents_spacing_and_punctuation():
    """Cosmetic differences leave the same words.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert _words("  Caf\u00e9   D\u00e9j\u00e0\tVu  ") == ["cafe", "deja", "vu"]
    assert _words("RENEW passport") == ["renew", "passport"]
    assert _words("") == []
    assert _words("Deploy, the app! (v2)") == ["deploy", "the", "app", "v2"]
    print(None)


def test_identical_text_scores_one():
    assert similarity("buy milk", "buy milk") == 1.0
    # Cosmetic differences normalize away to an exact match.
    assert similarity("Buy  MILK", "buy milk") == 1.0


def test_blank_side_scores_zero():
    assert similarity("", "buy milk") == 0.0
    assert similarity("buy milk", "   ") == 0.0


def test_word_reordering_is_detected():
    """Token-sort/Jaccard make the score order-insensitive."""
    score = similarity("call the bank tomorrow", "tomorrow call the bank")
    assert score == 1.0


def test_typo_is_near_but_below_exact():
    score = similarity("renew the passport", "renew the passprt")
    assert DUPLICATE_THRESHOLD <= score < 1.0


def test_distinct_notes_score_low():
    assert similarity("buy milk at the store", "schedule dentist appointment") < 0.4
    assert similarity("write the quarterly report", "walk the dog in the park") < DUPLICATE_THRESHOLD


def test_punctuation_and_case_only_difference_is_duplicate():
    assert similarity("Deploy the app.", "deploy the app") == 1.0


def test_ranks_and_filters():
    """Close notes come back best first, without unrelated ones.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    notes = [
        ("a", "renew my passport before the trip"),
        ("b", "buy groceries for the week"),
        ("c", "renew passport before trip"),
        ("d", "renew passport before our trip"),
    ]
    matches = _find("renew my passport before the trip", notes)
    assert all(isinstance(match, NoteDuplicate) for match in matches)
    matched = [match.note.id for match in matches]
    assert "b" not in matched
    assert {"a", "c", "d"}.issubset(matched)
    scores = [match.score for match in matches]
    assert scores == sorted(scores, reverse=True)
    print(None)


def test_limit_and_empty_input_need_no_scan(monkeypatch):
    """A report without notes or with no room is empty.

    Parameters: monkeypatch - makes any native call fail.
    Returns: None.
    """
    print("monkeypatch=set")
    pairs = [("current_notes", NoteEntry(id=str(i), text="buy milk", created_at="")) for i in range(3)]
    best = _ranked_duplicates("buy milk", pairs, limit=2, min_score=0.5)
    assert [match.note.id for match in best] == ["0", "1"]
    monkeypatch.setattr(native, "call", None)
    assert _ranked_duplicates("buy milk", pairs, limit=0, min_score=0.5) == []
    assert _ranked_duplicates("buy milk", [], limit=5, min_score=0.5) == []
    print(None)


def test_threshold_is_respected():
    """A stricter threshold keeps fewer notes.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    notes = [("a", "renew the passport soon")]
    assert _find("renew the passport", notes, 0.99) == []
    assert _find("renew the passport", notes, 0.5)
    print(None)


def _reference_similarity(a: str, b: str) -> float:
    """Score two texts with Python's own matcher.

    Parameters: a - first text; b - second text.
    Returns: the score the native program must reproduce exactly.
    """
    print(f"a={a!r} b={b!r}")
    left, right = normalize_for_comparison(a), normalize_for_comparison(b)
    score = 0.0
    if left and right:
        words = tokens(a), tokens(b)
        joined = [" ".join(sorted(item)) for item in words]
        union = set(words[0]) | set(words[1])
        score = max(
            SequenceMatcher(None, left, right).ratio(),
            SequenceMatcher(None, *joined).ratio() if all(joined) else 0.0,
            len(set(words[0]) & set(words[1])) / len(union) if all(words) else 0.0,
        )
    print(score)
    return score


def _sample_texts() -> list[str]:
    """Build texts that cover long, short, blank, repeated and non-Latin notes.

    Parameters: none.
    Returns: the same texts on every run.
    """
    print("parameters=none")
    rng = random.Random(7)
    words = ["".join(rng.choices("etaoinsäß", k=rng.randint(1, 7))) for _ in range(40)]
    texts = [" ".join(rng.choices(words, k=rng.randint(1, 70))) for _ in range(30)]
    texts += [text[:-3] + "xyz" for text in texts[:8]]
    texts += ["", "  ", "!!!", "?!", "漢字 テスト", "漢字 テスト。", "a" * 250, "a" * 251 + "b", "Straße 😀", "STRASSE 😀"]
    print(texts)
    return texts


def test_ranking_matches_python_matcher_exactly():
    """Scores and order equal Python's matcher, including its long-text rule.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    texts = _sample_texts()
    for query in texts:
        for threshold in (0.0, 0.3, 0.82):
            expected = [(text, _reference_similarity(query, text)) for text in texts]
            expected = sorted((row for row in expected if row[1] >= threshold), key=lambda row: -row[1])
            found = _find(query, [(text, text) for text in texts], threshold)
            assert [(match.note.text, match.score) for match in found] == expected, query
    print(None)


def test_lone_surrogate_does_not_break_the_scan():
    """Text that is not valid Unicode is still compared.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert similarity("buy milk \ud800", "buy milk") > DUPLICATE_THRESHOLD
    print(None)


def test_missing_scorer_is_reported(monkeypatch, tmp_path):
    """A missing native program raises instead of reporting no duplicates.

    Parameters: monkeypatch - program path override; tmp_path - empty folder.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    monkeypatch.setattr("src.native.LIBRARY", tmp_path / "missing.so")
    with pytest.raises(RuntimeError, match="Duplicate check failed"):
        similarity("a", "b")
    print(None)
