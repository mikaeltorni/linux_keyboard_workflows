"""Tests for the natural-language date phrase parser behind the notes editor.

Only the offline grammar is exercised here: the model fallback is a network
call, so every case below passes ``allow_model=False`` and asserts the local
parser already understands the phrase.
"""

from __future__ import annotations

import datetime

import pytest

from src.notes.date_phrase import (
    STATUS_EMPTY,
    STATUS_OK,
    STATUS_UNPARSED,
    DatePhraseService,
    parse_local,
)

# A Wednesday, so "next tuesday" / "friday" have unambiguous expected answers.
NOW = datetime.datetime(2026, 8, 26, 9, 0)


@pytest.fixture()
def service() -> DatePhraseService:
    return DatePhraseService()


def _parse(service: DatePhraseService, phrase: str, kind: str = "event"):
    return service.parse(phrase, kind=kind, now=NOW, allow_model=False)


@pytest.mark.parametrize(
    ("phrase", "start", "end"),
    [
        ("next tuesday 15-17", (2026, 9, 1, 15, 0), (2026, 9, 1, 17, 0)),
        ("tuesday 15-17", (2026, 9, 1, 15, 0), (2026, 9, 1, 17, 0)),
        ("tomorrow 9", (2026, 8, 27, 9, 0), None),
        ("tomorrow at 9am", (2026, 8, 27, 9, 0), None),
        ("in 3 days", (2026, 8, 29, 9, 0), None),
        ("today 14:30", (2026, 8, 26, 14, 30), None),
        ("friday 17:00", (2026, 8, 28, 17, 0), None),
        ("1.9. 12:00", (2026, 9, 1, 12, 0), None),
        ("2026-09-01 12:00", (2026, 9, 1, 12, 0), None),
    ],
)
def test_event_phrases_parse_locally(service, phrase, start, end):
    result = _parse(service, phrase)
    assert result.status == STATUS_OK, result.detail
    assert result.start == datetime.datetime(*start)
    assert result.end == (datetime.datetime(*end) if end else None)


def test_finnish_phrases_parse_locally(service):
    result = _parse(service, "huomenna klo 16", kind="deadline")
    assert result.status == STATUS_OK
    assert result.start == datetime.datetime(2026, 8, 27, 16, 0)


def test_next_weekday_skips_to_the_following_week(service):
    """"next tuesday" on a Wednesday means the Tuesday six days out."""
    result = _parse(service, "next tuesday")
    assert result.start is not None
    assert result.start.date() == datetime.date(2026, 9, 1)


def test_bare_weekday_takes_the_coming_occurrence(service):
    result = _parse(service, "friday")
    assert result.start is not None
    assert result.start.date() == datetime.date(2026, 8, 28)


@pytest.mark.parametrize(
    ("phrase", "duration"),
    [
        ("2h 30min", datetime.timedelta(hours=2, minutes=30)),
        ("90 min", datetime.timedelta(minutes=90)),
        ("1 hour", datetime.timedelta(hours=1)),
        ("15", datetime.timedelta(minutes=15)),
    ],
)
def test_duration_kinds_return_a_timedelta(service, phrase, duration):
    for kind in ("notify_before", "schedule"):
        result = _parse(service, phrase, kind=kind)
        assert result.status == STATUS_OK, result.detail
        assert result.duration == duration
        assert result.start is None


def test_duration_kinds_reject_a_calendar_phrase(service):
    result = _parse(service, "next tuesday", kind="schedule")
    assert result.status == STATUS_UNPARSED


def test_empty_phrase_is_reported_separately(service):
    assert _parse(service, "   ").status == STATUS_EMPTY


def test_unknown_words_are_reported_with_the_offending_token(service):
    result = _parse(service, "asdf qwerty")
    assert result.status == STATUS_UNPARSED
    assert "asdf" in result.detail


def test_impossible_dates_are_rejected(service):
    assert _parse(service, "31.2. 12:00").status == STATUS_UNPARSED


def test_parse_local_is_usable_without_a_service(service):
    result = parse_local("tomorrow 9", kind="event", now=NOW)
    assert result.status == STATUS_OK
    assert result.start == datetime.datetime(2026, 8, 27, 9, 0)


def test_model_is_not_called_when_the_grammar_succeeds(service, monkeypatch):
    def _boom(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("model fallback used for a locally parsable phrase")

    monkeypatch.setattr(service, "_parse_with_model", _boom)
    assert service.parse("tomorrow 9", kind="event", now=NOW).status == STATUS_OK


@pytest.mark.parametrize("phrase", ["29.2.", "feb 29"])
def test_leap_day_that_passed_is_reported(phrase):
    """A date missing from next year is an unreadable phrase, not a crash.

    Parameters: phrase - leap day without a year.
    Returns: None.
    """
    print(f"phrase={phrase}")
    result = parse_local(phrase, now=datetime.datetime(2028, 3, 1, 9, 0))
    assert result.status == STATUS_UNPARSED
    print(None)


@pytest.mark.parametrize(("phrase", "start", "end"), [
    ("tonight for 2 h", (2026, 8, 26, 20, 0), (2026, 8, 26, 22, 0)),
    ("22-2", (2026, 8, 26, 22, 0), (2026, 8, 27, 2, 0)),
    ("next month", (2026, 9, 26, 9, 0), None),
    ("8:00", (2026, 8, 27, 8, 0), None),
    ("1.3.", (2027, 3, 1, 9, 0), None),
    ("12 am 31/12/26", (2026, 12, 31, 0, 0), None),
    ("ylihuomenna keskipäivä", (2026, 8, 28, 12, 0), None),
])
def test_combined_words(phrase, start, end):
    """Dates, times and lengths combine, and past ones move forward.

    Parameters: phrase - what is typed; start, end - expected calendar parts.
    Returns: None.
    """
    print(f"phrase={phrase} start={start} end={end}")
    result = parse_local(phrase, now=datetime.datetime(2026, 8, 26, 9, 30))
    assert (result.start, result.end) == (datetime.datetime(*start), datetime.datetime(*end) if end else None)
    print(None)
