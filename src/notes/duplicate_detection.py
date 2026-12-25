"""Content-similarity near-duplicate detection for notes.

This spots notes whose content is nearly the same even when the wording is not
byte-identical (typos, reordered words, added punctuation, differing case or
whitespace). It backs the check when a note is created and the manual
``pa find-duplicates`` scan.

``normalize_for_comparison`` and ``tokens`` turn raw text into a canonical form
here. The native ``kbw-similar`` program compares the prepared texts: it takes
the strongest of a character ratio (as ``difflib.SequenceMatcher``), the same
ratio with the words sorted, and the overlap of the word sets.

Callers pass candidate objects and a ``key`` returning each one's text. The
functions never change the candidates. They raise :class:`RuntimeError` when
the native program is missing or fails.
"""

from __future__ import annotations

import json
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence, TypeVar

# Built from rust/ by install.sh.
_SCORER = Path(__file__).resolve().parents[2] / "dist" / "kbw-similar"
# Far above any real scan; only stops a stuck program.
_SCORER_TIMEOUT_SECONDS = 60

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


def _scan(kind: str, texts: Sequence[str], minimum: float) -> list[Any]:
    """Compare texts with the native scorer.

    Parameters: kind - ``rank`` or ``cluster``; texts - raw note texts; minimum - lowest score to report.
    Returns: ``[index, score]`` pairs for ``rank``, or lists of them for ``cluster``.
    """
    prepared = []
    for text in texts:
        # A lone surrogate cannot be sent as UTF-8.
        normalized = normalize_for_comparison(text).encode("utf-8", "replace").decode("utf-8")
        prepared.append((normalized, " ".join(sorted(_WORD_RE.findall(normalized)))))
    try:
        child = subprocess.run(
            [str(_SCORER)],
            input=json.dumps({"scan": kind, "minimum": minimum, "texts": prepared}),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=_SCORER_TIMEOUT_SECONDS,
        )
        if child.returncode:
            raise ValueError(child.stderr.strip() or f"exit status {child.returncode}")
        result = json.loads(child.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        raise RuntimeError(f"Duplicate check failed: {error}") from error
    return result


def similarity(a: str, b: str) -> float:
    """Return a fuzzy content-similarity score for two note texts.

    Parameters: a - first note text; b - second note text.
    Returns: 1.0 for equivalent texts, 0.0 when either is blank, otherwise the strongest signal.
    """
    return _scan("rank", [a, b], 0.0)[0][1]


@dataclass(frozen=True)
class DuplicateMatch:
    """One candidate that scored as a near-duplicate of a query text.

    Attributes:
        item: The original candidate object passed in by the caller.
        score: The similarity in ``[0.0, 1.0]`` for this item.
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

    Parameters: text - query; candidates - objects to score; threshold - lowest score to include;
        key - returns a candidate's text; skip - excludes a candidate, such as the note itself.
    Returns: matches by descending score; ties keep the input order.
    """
    kept = [item for item in candidates if skip is None or not skip(item)]
    if not kept:
        return []
    matches = [
        DuplicateMatch(item=kept[index], score=score)
        for index, score in _scan("rank", [text, *map(key, kept)], threshold)
    ]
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
    """Return the ``limit`` candidates closest to ``text``, however weak.

    Parameters: text - query; candidates - objects to score; limit - most matches to return;
        min_score - lowest score worth showing; key - returns a candidate's text; skip - excludes a candidate.
    Returns: matches by descending score; ties keep the input order.
    """
    if limit <= 0:
        return []
    return find_near_duplicates(text, candidates, threshold=min_score, key=key, skip=skip)[:limit]


def cluster_near_duplicates(
    candidates: Sequence[T],
    *,
    threshold: float = DEFAULT_THRESHOLD,
    key: Callable[[T], str] = lambda item: item,  # type: ignore[return-value]
) -> list[list[DuplicateMatch]]:
    """Group candidates that are near-duplicates, directly or through others.

    Parameters: candidates - objects to compare; threshold - lowest score that links two;
        key - returns a candidate's text.
    Returns: groups of two or more, largest first, scored against their first member.
    """
    return [
        [DuplicateMatch(item=candidates[index], score=score) for index, score in group]
        for group in _scan("cluster", [key(item) for item in candidates], threshold)
    ]
