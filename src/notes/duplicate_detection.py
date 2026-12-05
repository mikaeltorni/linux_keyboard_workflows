"""Content-similarity near-duplicate detection for notes.

This module is a small, dependency-free detection engine used to spot notes
whose *content* is nearly the same even when the wording is not byte-identical
(typos, reordered words, added punctuation, differing case/whitespace). It backs
both the automatic check performed when a note is created and the manual
``pa find-duplicates`` scan.

Major components:

* :func:`normalize_for_comparison` / :func:`tokens` — turn raw note text into a
  canonical form (case-folded, accent-stripped, punctuation-dropped) and a word
  token list so that superficial differences do not defeat matching.
* :func:`similarity` — a fuzzy score in ``[0.0, 1.0]`` combining three signals:
  a character-level ratio (:func:`difflib.SequenceMatcher`), a *token-sort*
  ratio (order-insensitive fuzzy match), and Jaccard overlap of the word sets.
  Taking the strongest signal makes the score robust to typos *and* word
  reordering.
* :func:`find_near_duplicates` — rank a pool of candidate items against one text
  and return those at or above a threshold, most similar first.
* :func:`rank_similar` — the threshold-free variant used by the always-on
  on-write check: return the N closest candidates *with their scores* so the
  user can be shown how near the new note is to what already exists.

The engine is intentionally pure (no I/O, no store access): callers pass in the
candidate objects and a ``key`` describing how to read each one's text, so the
same logic serves note dataclasses, plain strings, or CLI input.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Callable, Iterable, Sequence, TypeVar

# Default similarity at or above which two notes are treated as near-duplicates.
# Chosen high enough that only genuinely redundant phrasings match (typos,
# reordering, punctuation/case noise) while distinct tasks that merely share a
# few words stay below it. Callers may override per invocation.
DEFAULT_THRESHOLD = 0.82

# How many "closest match" rows a similarity report shows by default. Enough to
# spot a redundant note without burying the user in a wall of weak matches.
DEFAULT_RANK_LIMIT = 5

# Lowest similarity still worth reporting in a closest-match list: below this
# two notes merely share a stop word or two, so the row is noise.
DEFAULT_MIN_REPORT_SCORE = 0.30

# Word characters across scripts; punctuation and symbols are treated as
# separators so "deploy, the app!" and "deploy the app" tokenize identically.
_WORD_RE = re.compile(r"\w+", re.UNICODE)

T = TypeVar("T")


def normalize_for_comparison(text: str) -> str:
    """Return a canonical comparison form of ``text``.

    The text is Unicode-normalized (NFKD), accent marks are stripped, the result
    is case-folded, and internal whitespace is collapsed to single spaces with
    the ends trimmed. This removes cosmetic differences (case, accents, repeated
    spacing) before any similarity math so equivalent phrasings score as equal.

    Args:
        text: Raw note text (any string; non-strings yield an empty result).

    Returns:
        The normalized single-line string, possibly empty.
    """
    if not isinstance(text, str):
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(without_accents.casefold().split())


def tokens(text: str) -> list[str]:
    """Return the ordered word tokens of ``text`` after normalization.

    Punctuation and symbols act as separators, so only alphanumeric word runs
    survive. Order is preserved for the token-sort ratio, which sorts them.

    Args:
        text: Raw note text.

    Returns:
        A list of lowercase, accent-free word tokens (possibly empty).
    """
    return _WORD_RE.findall(normalize_for_comparison(text))


def _ratio(a: str, b: str) -> float:
    """Return the :class:`difflib.SequenceMatcher` ratio for two strings."""
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _token_sort_ratio(a_tokens: Sequence[str], b_tokens: Sequence[str]) -> float:
    """Return the fuzzy ratio of the two token lists after sorting each.

    Sorting the tokens before comparing makes the score insensitive to word
    order, so "call the bank tomorrow" and "tomorrow call the bank" match.
    """
    if not a_tokens or not b_tokens:
        return 0.0
    return _ratio(" ".join(sorted(a_tokens)), " ".join(sorted(b_tokens)))


def _jaccard(a_tokens: Iterable[str], b_tokens: Iterable[str]) -> float:
    """Return the Jaccard overlap of two token *sets* in ``[0.0, 1.0]``.

    This captures shared vocabulary independent of order or repetition, catching
    reordered or lightly-edited notes that share most of their words.
    """
    a_set, b_set = set(a_tokens), set(b_tokens)
    if not a_set or not b_set:
        return 0.0
    intersection = len(a_set & b_set)
    union = len(a_set | b_set)
    return intersection / union if union else 0.0


def similarity(a: str, b: str) -> float:
    """Return a fuzzy content-similarity score for two note texts.

    The score is the strongest of three complementary signals, each in
    ``[0.0, 1.0]``:

    * character-level :class:`difflib.SequenceMatcher` ratio on the normalized
      strings (sensitive to typos and small edits);
    * a token-sort ratio (order-insensitive fuzzy match);
    * Jaccard overlap of the word sets (shared vocabulary).

    Taking the maximum means a note is flagged when *any* signal is strong,
    which suits duplicate *detection* (surface the candidate; let the user
    decide) rather than strict equality. Identical texts score ``1.0``; a blank
    on either side scores ``0.0``.

    Args:
        a: First note text.
        b: Second note text.

    Returns:
        Similarity in ``[0.0, 1.0]``.
    """
    norm_a = normalize_for_comparison(a)
    norm_b = normalize_for_comparison(b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0
    a_tokens = _WORD_RE.findall(norm_a)
    b_tokens = _WORD_RE.findall(norm_b)
    return max(
        _ratio(norm_a, norm_b),
        _token_sort_ratio(a_tokens, b_tokens),
        _jaccard(a_tokens, b_tokens),
    )


def is_near_duplicate(a: str, b: str, *, threshold: float = DEFAULT_THRESHOLD) -> bool:
    """Return whether two texts are near-duplicates at ``threshold``.

    Args:
        a: First note text.
        b: Second note text.
        threshold: Minimum :func:`similarity` (``0.0``-``1.0``) to count as a
            duplicate.

    Returns:
        ``True`` when ``similarity(a, b) >= threshold``.
    """
    return similarity(a, b) >= threshold


@dataclass(frozen=True)
class DuplicateMatch:
    """One candidate that scored as a near-duplicate of a query text.

    Attributes:
        item: The original candidate object passed in by the caller (a note
            dataclass, a string, etc.), returned untouched so callers can read
            whatever metadata they need.
        score: The :func:`similarity` value in ``[0.0, 1.0]`` for this item.
    """

    item: object
    score: float


def find_near_duplicates(
    text: str,
    candidates: Iterable[T],
    *,
    threshold: float = DEFAULT_THRESHOLD,
    key: Callable[[T], str] = lambda item: item,  # type: ignore[return-value]
    skip: Callable[[T], bool] | None = None,
) -> list[DuplicateMatch]:
    """Return candidates whose text is a near-duplicate of ``text``.

    Args:
        text: The query note text to compare every candidate against.
        candidates: Iterable of candidate objects to score.
        threshold: Minimum :func:`similarity` to include a candidate.
        key: Callable extracting the comparable text from each candidate;
            defaults to the identity (candidates are already strings).
        skip: Optional predicate; when it returns ``True`` for a candidate that
            candidate is excluded before scoring (e.g. to skip the note itself
            by identity when scanning a collection that contains it).

    Returns:
        Matching :class:`DuplicateMatch` objects sorted by descending score;
        ties keep the input order (Python's sort is stable).
    """
    matches: list[DuplicateMatch] = []
    for candidate in candidates:
        if skip is not None and skip(candidate):
            continue
        score = similarity(text, key(candidate))
        if score >= threshold:
            matches.append(DuplicateMatch(item=candidate, score=score))
    matches.sort(key=lambda match: match.score, reverse=True)
    return matches


def rank_similar(
    text: str,
    candidates: Iterable[T],
    *,
    limit: int = DEFAULT_RANK_LIMIT,
    min_score: float = DEFAULT_MIN_REPORT_SCORE,
    key: Callable[[T], str] = lambda item: item,  # type: ignore[return-value]
    skip: Callable[[T], bool] | None = None,
) -> list[DuplicateMatch]:
    """Return the ``limit`` candidates closest to ``text``, scores included.

    Unlike :func:`find_near_duplicates` this never applies the duplicate
    threshold: it always reports *how close* the nearest existing texts are, so
    a caller can show the user a ranked "closest matches" list with the actual
    similarity value even when nothing is an outright duplicate. Candidates
    scoring below ``min_score`` are dropped because a near-zero score carries no
    information for the reader.

    Args:
        text: The query note text to compare every candidate against.
        candidates: Iterable of candidate objects to score.
        limit: Maximum number of matches to return (``<= 0`` returns none).
        min_score: Lowest :func:`similarity` value still worth reporting.
        key: Callable extracting the comparable text from each candidate;
            defaults to the identity (candidates are already strings).
        skip: Optional predicate; when it returns ``True`` the candidate is
            excluded before scoring (e.g. to skip the note itself by identity).

    Returns:
        Up to ``limit`` :class:`DuplicateMatch` objects sorted by descending
        score; ties keep the input order (Python's sort is stable).
    """
    if limit <= 0:
        return []
    scored: list[DuplicateMatch] = []
    for candidate in candidates:
        if skip is not None and skip(candidate):
            continue
        score = similarity(text, key(candidate))
        if score >= min_score:
            scored.append(DuplicateMatch(item=candidate, score=score))
    scored.sort(key=lambda match: match.score, reverse=True)
    return scored[:limit]
