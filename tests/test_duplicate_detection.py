"""Tests for the content-similarity near-duplicate detection engine."""

from dataclasses import dataclass

import pytest

from src.notes.duplicate_detection import (
    DEFAULT_THRESHOLD,
    DuplicateMatch,
    find_near_duplicates,
    is_near_duplicate,
    normalize_for_comparison,
    similarity,
    tokens,
)


def test_normalize_collapses_case_accents_and_whitespace():
    assert normalize_for_comparison("  Café   Déjà\tVu  ") == "cafe deja vu"
    assert normalize_for_comparison("RENEW passport") == "renew passport"
    assert normalize_for_comparison("") == ""
    assert normalize_for_comparison(None) == ""  # type: ignore[arg-type]


def test_tokens_drop_punctuation():
    assert tokens("Deploy, the app! (v2)") == ["deploy", "the", "app", "v2"]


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
    assert DEFAULT_THRESHOLD <= score < 1.0


def test_distinct_notes_score_low():
    assert similarity("buy milk at the store", "schedule dentist appointment") < 0.4
    assert not is_near_duplicate(
        "write the quarterly report", "walk the dog in the park"
    )


def test_punctuation_and_case_only_difference_is_duplicate():
    assert is_near_duplicate("Deploy the app.", "deploy the app")


@dataclass(frozen=True)
class _Note:
    id: str
    text: str


def test_find_near_duplicates_ranks_and_filters():
    candidates = [
        _Note("a", "renew my passport before the trip"),
        _Note("b", "buy groceries for the week"),
        _Note("c", "renew passport before trip"),
        _Note("d", "renew the passport before our trip"),
    ]
    matches = find_near_duplicates(
        "renew passport before the trip",
        candidates,
        key=lambda note: note.text,
    )
    assert all(isinstance(match, DuplicateMatch) for match in matches)
    matched_ids = [match.item.id for match in matches]
    # 'b' is unrelated and must be excluded; the near-identical ones are found.
    assert "b" not in matched_ids
    assert {"a", "c", "d"}.issubset(set(matched_ids))
    # Sorted by descending score.
    scores = [match.score for match in matches]
    assert scores == sorted(scores, reverse=True)


def test_find_near_duplicates_skip_predicate_excludes_self():
    me = _Note("self", "finish the report")
    other = _Note("other", "finish the report")
    matches = find_near_duplicates(
        me.text,
        [me, other],
        key=lambda note: note.text,
        skip=lambda note: note.id == "self",
    )
    assert [match.item.id for match in matches] == ["other"]


def test_threshold_is_respected():
    candidates = ["renew the passport soon"]
    query = "renew the passport"
    assert find_near_duplicates(query, candidates, threshold=0.99) == []
    assert find_near_duplicates(query, candidates, threshold=0.5)
