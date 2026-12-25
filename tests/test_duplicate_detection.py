"""Tests for the content-similarity near-duplicate detection engine."""

import random
from dataclasses import dataclass
from difflib import SequenceMatcher

import pytest

import pytest

from src.notes.duplicate_detection import (
    DEFAULT_THRESHOLD,
    DuplicateMatch,
    cluster_near_duplicates,
    find_near_duplicates,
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
    assert similarity("write the quarterly report", "walk the dog in the park") < DEFAULT_THRESHOLD


def test_punctuation_and_case_only_difference_is_duplicate():
    assert similarity("Deploy the app.", "deploy the app") == 1.0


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
            found = find_near_duplicates(query, texts, threshold=threshold)
            assert [(match.item, match.score) for match in found] == expected, query
    print(None)


def test_clusters_follow_chains_and_put_largest_first():
    """Linked texts share a group even when its ends are not alike.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    texts = ["milk", "abcdefgh", "abcdefxy", "milk", "abcdwvxy", "alone"]
    assert similarity("abcdefgh", "abcdwvxy") < 0.7
    groups = cluster_near_duplicates(texts, threshold=0.7)
    assert [[(match.item, match.score) for match in group] for group in groups] == [
        [("abcdefgh", 1.0), ("abcdefxy", 0.75), ("abcdwvxy", 0.5)],
        [("milk", 1.0), ("milk", 1.0)],
    ]
    assert cluster_near_duplicates([]) == []
    print(None)


def test_lone_surrogate_does_not_break_the_scan():
    """Text that is not valid Unicode is still compared.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert similarity("buy milk \ud800", "buy milk") > DEFAULT_THRESHOLD
    print(None)


def test_missing_scorer_is_reported(monkeypatch, tmp_path):
    """A missing native program raises instead of reporting no duplicates.

    Parameters: monkeypatch - program path override; tmp_path - empty folder.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    monkeypatch.setattr("src.notes.duplicate_detection._SCORER", tmp_path / "kbw-similar")
    with pytest.raises(RuntimeError, match="Duplicate check failed"):
        similarity("a", "b")
    print(None)
