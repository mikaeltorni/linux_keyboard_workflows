"""Natural-language date/time parsing for the notes date editor.

The date editor popup normally requires field-by-field arrow adjustment. This
module backs the ``p`` prompt inside that popup: the user types a phrase such
as ``next tuesday 15-17`` and gets a concrete start/end (or a duration for the
notify-before and schedule fields).

Two stages, in order:

1. :func:`parse_local` — a deterministic, offline parser covering the phrases
   people actually type (weekdays, ``tomorrow``, ``in 3 days``, ``26.8.``,
   ``15:00``, ``3pm``, ranges, ``for 2h``, plus the common Finnish aliases).
   It answers instantly and never needs an API key.
2. The model fallback — :class:`DatePhraseService` asks Qwen Flash for a single
   JSON tool call (``set_event_date`` / ``set_duration``) whenever the local
   parser cannot make sense of the phrase. The same JSON-tool-call contract
   used by :mod:`src.notes.goal_refinement` is reused here.

Components:
    - DatePhraseResult: Structured outcome (start/end, duration, or failure).
    - parse_local: Offline phrase parser.
    - DatePhraseService: Local-first parser with the model tool-call fallback.

Usage example:
    from src.notes.date_phrase import DatePhraseService
    result = DatePhraseService().parse("next tuesday at 3pm", kind="event")
    if result.status == "ok":
        print(result.start)
"""

from __future__ import annotations

import calendar
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..base_component import BaseComponent
from ..openrouter_client import DEFAULT_MODEL, STATUS_OK

DATE_PHRASE_MAX_TOKENS = 400
DATE_PHRASE_TEMPERATURE = 0.0

STATUS_OK_RESULT = "ok"
STATUS_EMPTY = "empty"
STATUS_UNPARSED = "unparsed"
STATUS_ERROR = "error"

SOURCE_LOCAL = "local"
SOURCE_MODEL = "model"

#: Kinds whose value is an absolute point in time rather than a duration.
DATETIME_KINDS = frozenset({"event", "deadline"})
#: Kinds whose value is a duration offset.
DURATION_KINDS = frozenset({"notify_before", "schedule"})

_SYSTEM_PROMPT = """
You convert one short natural-language phrase into a calendar value. Reply with
JSON only - no prose, no Markdown, no code fences, no reasoning.

Call exactly one tool:
{"action":"tool_call","tool":"set_event_date","arguments":{"start":"YYYY-MM-DDTHH:MM","end":"YYYY-MM-DDTHH:MM or null"}}
{"action":"tool_call","tool":"set_duration","arguments":{"minutes":120}}
{"action":"error","detail":"short reason"}

Rules:
- Use set_event_date for a point in time, set_duration for a length of time.
- Resolve every relative word against the supplied current local time.
- "next <weekday>" means that weekday in the following week, a bare weekday
  means the next occurrence after today.
- Local wall-clock time, no timezone suffix, minute precision, 24-hour clock.
- end is null unless the phrase states an end or a length.
- minutes must be a positive integer.
- Never invent a value for an unintelligible phrase; return the error action.
""".strip()

_THINK_RE = re.compile(r"<think>.*?</think>|<think>.*$", re.I | re.S)
_FENCE_RE = re.compile(r"```(?:json)?\s*(?P<body>.*?)```", re.I | re.S)
_OBJECT_RE = re.compile(r"\{.*\}", re.S)

_WEEKDAYS: dict[str, int] = {
    "monday": 0, "mon": 0, "ma": 0, "maanantai": 0, "maanantaina": 0,
    "tuesday": 1, "tue": 1, "tues": 1, "ti": 1, "tiistai": 1, "tiistaina": 1,
    "wednesday": 2, "wed": 2, "ke": 2, "keskiviikko": 2, "keskiviikkona": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "to": 3, "torstai": 3,
    "torstaina": 3,
    "friday": 4, "fri": 4, "pe": 4, "perjantai": 4, "perjantaina": 4,
    "saturday": 5, "sat": 5, "la": 5, "lauantai": 5, "lauantaina": 5,
    "sunday": 6, "sun": 6, "su": 6, "sunnuntai": 6, "sunnuntaina": 6,
}

_MONTHS: dict[str, int] = {
    "jan": 1, "january": 1, "tammikuu": 1, "tammikuuta": 1,
    "feb": 2, "february": 2, "helmikuu": 2, "helmikuuta": 2,
    "mar": 3, "march": 3, "maaliskuu": 3, "maaliskuuta": 3,
    "apr": 4, "april": 4, "huhtikuu": 4, "huhtikuuta": 4,
    "may": 5, "toukokuu": 5, "toukokuuta": 5,
    "jun": 6, "june": 6, "kesakuu": 6, "kesakuuta": 6,
    "jul": 7, "july": 7, "heinakuu": 7, "heinakuuta": 7,
    "aug": 8, "august": 8, "elokuu": 8, "elokuuta": 8,
    "sep": 9, "sept": 9, "september": 9, "syyskuu": 9, "syyskuuta": 9,
    "oct": 10, "october": 10, "lokakuu": 10, "lokakuuta": 10,
    "nov": 11, "november": 11, "marraskuu": 11, "marraskuuta": 11,
    "dec": 12, "december": 12, "joulukuu": 12, "joulukuuta": 12,
}

#: Words that only add politeness/grammar and never carry date information.
_FILLER = frozenset(
    {"a", "an", "at", "on", "the", "klo", "kello", "please", "set", "to", "of"}
)

_NEXT_WORDS = frozenset({"next", "ensi", "seuraava", "seuraavana"})
_THIS_WORDS = frozenset({"this", "tama", "tana", "taman"})

#: Default wall-clock time for a date without a time, when nothing better is known.
DEFAULT_HOUR = 9

_UNIT_MINUTES: dict[str, int] = {
    "min": 1, "mins": 1, "minute": 1, "minutes": 1, "m": 1,
    "minuutti": 1, "minuuttia": 1,
    "h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60,
    "tunti": 60, "tuntia": 60,
    "d": 1440, "day": 1440, "days": 1440, "paiva": 1440, "paivaa": 1440,
    "w": 10080, "week": 10080, "weeks": 10080, "viikko": 10080, "viikkoa": 10080,
}


@dataclass(frozen=True)
class DatePhraseResult:
    """Outcome of one natural-language date/time parse.

    Args:
        status: ``ok``, ``empty``, ``unparsed``, or ``error``.
        start: Resolved local start datetime for a datetime kind.
        end: Resolved local end datetime, when the phrase implied one.
        duration: Resolved offset for a duration kind.
        detail: Human-readable failure reason, empty on success.
        source: ``local`` when the offline parser answered, ``model`` when the
            tool call did.
    """

    status: str
    start: datetime | None = None
    end: datetime | None = None
    duration: timedelta | None = None
    detail: str = ""
    source: str = ""

    @property
    def ok(self) -> bool:
        """Whether the phrase produced a usable value."""
        return self.status == STATUS_OK_RESULT


def _strip_accents(text: str) -> str:
    """Fold Finnish vowels so ``ä``/``ö`` match the ASCII alias tables."""
    return (
        text.replace("ä", "a")
        .replace("Ä", "a")
        .replace("ö", "o")
        .replace("Ö", "o")
        .replace("å", "a")
        .replace("Å", "a")
    )


def _tokenize(phrase: str) -> list[str]:
    """Split a phrase into lowercase word/number/symbol tokens."""
    folded = _strip_accents(phrase.lower())
    return re.findall(
        r"\d{4}-\d{1,2}-\d{1,2}|\d+(?:[.:/]\d+)*\.?|[a-z]+|[-–—/]", folded
    )


def _combine(date_part: datetime, hour: int, minute: int) -> datetime:
    """Return ``date_part`` with an explicit wall-clock time applied."""
    return date_part.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _add_months(moment: datetime, months: int) -> datetime:
    """Shift a datetime by whole months, clamping to the target month length."""
    total = moment.month - 1 + months
    year = moment.year + total // 12
    month = total % 12 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


def _weekday_date(now: datetime, weekday: int, *, following_week: bool) -> datetime:
    """Resolve a weekday name to a concrete date.

    Args:
        now: Current local time.
        weekday: Target weekday index, Monday is 0.
        following_week: True for ``next <weekday>`` (the occurrence in the week
            after the current one), False for the next occurrence after today.

    Returns:
        Midnight of the resolved date.
    """
    base = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if following_week:
        next_monday = base + timedelta(days=7 - base.weekday())
        return next_monday + timedelta(days=weekday)
    ahead = (weekday - base.weekday()) % 7
    return base + timedelta(days=ahead or 7)


def _parse_clock(token: str, suffix: str = "") -> tuple[int, int] | None:
    """Parse one clock token such as ``15``, ``15:30``, ``9`` with ``pm``.

    Args:
        token: Digit token, optionally containing ``:`` or ``.`` separators.
        suffix: ``am``/``pm`` marker following the token, if any.

    Returns:
        An ``(hour, minute)`` pair, or None when the token is not a clock time.
    """
    parts = re.split(r"[.:]", token)
    if not parts or not all(part.isdigit() for part in parts) or len(parts) > 2:
        return None
    hour = int(parts[0])
    minute = int(parts[1]) if len(parts) == 2 else 0
    if suffix == "pm" and hour < 12:
        hour += 12
    elif suffix == "am" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def _parse_explicit_date(token: str, now: datetime) -> datetime | None:
    """Parse ``26.8.``, ``26.8.2026``, ``2026-08-26``, or ``26/8``."""
    iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", token)
    if iso:
        year, month, day = (int(part) for part in iso.groups())
    else:
        dotted = re.fullmatch(r"(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\.?", token)
        if not dotted:
            return None
        day, month = int(dotted.group(1)), int(dotted.group(2))
        raw_year = dotted.group(3)
        if raw_year is None:
            year = now.year
        else:
            year = int(raw_year)
            if year < 100:
                year += 2000
    try:
        candidate = now.replace(
            year=year, month=month, day=day, hour=0, minute=0, second=0, microsecond=0
        )
    except ValueError:
        return None
    if iso is None and raw_year is None and candidate.date() < now.date():
        # A bare day.month that already passed means the coming year.
        candidate = candidate.replace(year=year + 1)
    return candidate


def _leading_duration(tokens: list[str]) -> tuple[timedelta, int] | None:
    """Consume a duration from the front of ``tokens``.

    Handles ``2 h``, ``2h``, ``1 h 30`` (trailing bare number is minutes) and
    the ``1:30`` clock form.

    Args:
        tokens: Token list whose first element starts the duration.

    Returns:
        The duration and how many tokens it consumed, or None when the tokens
        do not start with a duration.
    """
    total = 0
    index = 0
    last_unit = 0
    while index < len(tokens):
        token = tokens[index]
        compact = re.fullmatch(r"(\d+)([a-z]+)", token)
        if compact and compact.group(2) in _UNIT_MINUTES:
            last_unit = _UNIT_MINUTES[compact.group(2)]
            total += int(compact.group(1)) * last_unit
            index += 1
            continue
        if token.isdigit():
            unit = _UNIT_MINUTES.get(tokens[index + 1]) if index + 1 < len(tokens) else None
            if unit is not None:
                last_unit = unit
                total += int(token) * unit
                index += 2
                continue
            if last_unit >= 60 and int(token) < 60:
                # "1 h 30" — the trailing bare number is the minutes part.
                total += int(token)
                index += 1
                last_unit = 1
                continue
            break
        if ":" in token and index == 0:
            clock = _parse_clock(token)
            if clock is not None:
                return timedelta(minutes=clock[0] * 60 + clock[1]), 1
        break
    if index == 0 or total <= 0:
        return None
    return timedelta(minutes=total), index


def _parse_duration_tokens(tokens: list[str]) -> timedelta | None:
    """Return the duration starting the token list, if any."""
    found = _leading_duration(tokens)
    return None if found is None else found[0]


def _scan_duration(tokens: list[str]) -> timedelta | None:
    """Sum every duration found anywhere in the token list."""
    total = timedelta()
    index = 0
    matched = False
    while index < len(tokens):
        found = _leading_duration(tokens[index:])
        if found is None:
            index += 1
            continue
        total += found[0]
        index += found[1]
        matched = True
    return total if matched and total > timedelta() else None


def parse_duration_phrase(phrase: str) -> timedelta | None:
    """Parse a notify-before/schedule phrase such as ``2h 30min`` or ``90``.

    Args:
        phrase: Raw user text.

    Returns:
        The duration, or None when nothing durational was recognized.
    """
    tokens = [token for token in _tokenize(phrase) if token not in _FILLER]
    # Split apart glued forms like "2h30" so the pair scanner sees both halves.
    expanded: list[str] = []
    for token in tokens:
        expanded.extend(
            part for part in re.findall(r"\d+(?:[.:]\d+)?|[a-z]+", token) if part
        )
    duration = _scan_duration(expanded)
    if duration is not None:
        return duration
    bare = [token for token in expanded if token.isdigit()]
    if len(bare) == 1 and len(expanded) == 1:
        # A lone number is minutes, matching how the field steps by minutes.
        return timedelta(minutes=int(bare[0]))
    return None


def _apply_relative_words(
    tokens: list[str], index: int, now: datetime
) -> tuple[datetime, int] | None:
    """Resolve ``in 3 days``/``2 weeks from now`` starting at ``index``."""
    if tokens[index] not in {"in", "after", "within"}:
        return None
    found = _leading_duration(tokens[index + 1 :])
    if found is None:
        return None
    duration, consumed = found
    return now + duration, index + 1 + consumed


def parse_local(
    phrase: str,
    *,
    now: datetime,
    kind: str = "event",
    current: datetime | None = None,
) -> DatePhraseResult:
    """Parse a phrase offline, without contacting any model.

    Args:
        phrase: Raw user text, e.g. ``next tuesday 15-17``.
        now: Current local time used to resolve relative words.
        kind: ``event``, ``deadline``, ``notify_before``, or ``schedule``.
        current: Existing value for the field; its time of day is reused when
            the phrase names a date but no clock time.

    Returns:
        A :class:`DatePhraseResult`; ``unparsed`` when the phrase needs the
        model fallback.
    """
    text = (phrase or "").strip()
    if not text:
        return DatePhraseResult(STATUS_EMPTY, detail="empty phrase", source=SOURCE_LOCAL)
    if kind in DURATION_KINDS:
        duration = parse_duration_phrase(text)
        if duration is None:
            return DatePhraseResult(
                STATUS_UNPARSED, detail="no duration found", source=SOURCE_LOCAL
            )
        return DatePhraseResult(
            STATUS_OK_RESULT, duration=duration, source=SOURCE_LOCAL
        )

    tokens = _tokenize(text)
    date_part: datetime | None = None
    times: list[tuple[int, int]] = []
    explicit_length: timedelta | None = None
    pending_next = False
    pending_this = False
    pending_day: int | None = None
    pending_year: int | None = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in _FILLER:
            index += 1
            continue
        if token in _NEXT_WORDS:
            pending_next = True
            index += 1
            continue
        if token in _THIS_WORDS:
            pending_this = True
            index += 1
            continue
        if token in {"today", "tanaan", "tonight", "tanaiheen", "iltana"}:
            date_part = now.replace(hour=0, minute=0, second=0, microsecond=0)
            if token in {"tonight", "iltana"}:
                times.append((20, 0))
            index += 1
            continue
        if token in {"tomorrow", "tmr", "huomenna"}:
            date_part = (now + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            index += 1
            continue
        if token in {"ylihuomenna", "overmorrow"}:
            date_part = (now + timedelta(days=2)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            index += 1
            continue
        if token in _WEEKDAYS:
            date_part = _weekday_date(
                now, _WEEKDAYS[token], following_week=pending_next and not pending_this
            )
            pending_next = pending_this = False
            index += 1
            continue
        if token in {"week", "viikolla", "viikko"} and pending_next:
            date_part = (now + timedelta(days=7)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            pending_next = False
            index += 1
            continue
        if token in {"month", "kuussa", "kuukausi"} and pending_next:
            date_part = _add_months(now, 1).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            pending_next = False
            index += 1
            continue
        relative = _apply_relative_words(tokens, index, now)
        if relative is not None:
            moment, index = relative
            date_part = moment.replace(second=0, microsecond=0)
            if moment.date() != now.date() or (
                moment.hour, moment.minute
            ) != (now.hour, now.minute):
                times.append((moment.hour, moment.minute))
            continue
        if token in {"for", "lasting", "kestaa"}:
            found = _leading_duration(tokens[index + 1 :])
            if found is None:
                index += 1
                continue
            explicit_length, consumed = found
            index += 1 + consumed
            continue
        if token in _MONTHS:
            month = _MONTHS[token]
            day = pending_day
            if day is None and index + 1 < len(tokens):
                following = tokens[index + 1].rstrip(".")
                if following.isdigit() and 1 <= int(following) <= 31:
                    day = int(following)
                    index += 1
            if day is None:
                return DatePhraseResult(
                    STATUS_UNPARSED, detail="month without a day", source=SOURCE_LOCAL
                )
            pending_day = None
            try:
                candidate = now.replace(
                    month=month, day=day, hour=0, minute=0, second=0, microsecond=0
                )
            except ValueError:
                return DatePhraseResult(
                    STATUS_UNPARSED, detail="invalid date", source=SOURCE_LOCAL
                )
            if candidate.date() < now.date():
                candidate = candidate.replace(year=candidate.year + 1)
            date_part = candidate
            index += 1
            continue
        if token == "noon" or token == "keskipaiva":
            times.append((12, 0))
            index += 1
            continue
        if token in {"midnight", "keskiyo"}:
            times.append((0, 0))
            index += 1
            continue
        explicit = _parse_explicit_date(token, now)
        if explicit is not None and (
            "." in token or "/" in token or "-" in token
        ) and not re.fullmatch(r"\d{1,2}[.:]\d{2}", token):
            date_part = explicit
            index += 1
            continue
        if re.fullmatch(r"\d+(?:[.:]\d+)?", token):
            suffix = ""
            if index + 1 < len(tokens) and tokens[index + 1] in {"am", "pm"}:
                suffix = tokens[index + 1]
            clock = _parse_clock(token, suffix)
            if clock is not None:
                times.append(clock)
                index += 2 if suffix else 1
                continue
            # Not a clock: a bare 1-31 is a day-of-month waiting for its month
            # name ("31 august"), and a 4-digit number is a year ("aug 31 2026").
            bare = token.rstrip(".")
            if bare.isdigit() and 1 <= int(bare) <= 31:
                pending_day = int(bare)
                index += 1
                continue
            if bare.isdigit() and 1000 <= int(bare) <= 9999:
                pending_year = int(bare)
                index += 1
                continue
        if token in {"-", "–", "—", "/"} or token in {"until", "till", "to"}:
            index += 1
            continue
        if token in {"am", "pm"}:
            index += 1
            continue
        # Unknown word: the phrase is richer than the offline grammar.
        return DatePhraseResult(
            STATUS_UNPARSED, detail=f"unknown word: {token}", source=SOURCE_LOCAL
        )

    if pending_day is not None:
        # A day number that never met its month is too ambiguous to guess.
        return DatePhraseResult(
            STATUS_UNPARSED, detail="day without a month", source=SOURCE_LOCAL
        )
    if date_part is not None and pending_year is not None:
        try:
            date_part = date_part.replace(year=pending_year)
        except ValueError:
            return DatePhraseResult(
                STATUS_UNPARSED, detail="invalid date", source=SOURCE_LOCAL
            )
    if date_part is None and not times:
        return DatePhraseResult(
            STATUS_UNPARSED, detail="no date or time found", source=SOURCE_LOCAL
        )

    fallback = current or now
    if date_part is None:
        date_part = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if times:
        start = _combine(date_part, *times[0])
        if not any(
            token in _WEEKDAYS or token in {"today", "tanaan"} for token in tokens
        ) and start <= now and len(tokens) <= 3 and date_part.date() == now.date():
            # A bare time that already passed today means tomorrow.
            start += timedelta(days=1)
    elif current is not None:
        start = _combine(date_part, fallback.hour, fallback.minute)
    else:
        start = _combine(date_part, DEFAULT_HOUR, 0)

    end: datetime | None = None
    if len(times) > 1:
        end = _combine(start, *times[1])
        if end <= start:
            end += timedelta(days=1)
    elif explicit_length is not None:
        end = start + explicit_length
    if kind != "event":
        end = None
    return DatePhraseResult(STATUS_OK_RESULT, start=start, end=end, source=SOURCE_LOCAL)


def _extract_json(text: str) -> dict | None:
    """Pull the JSON object out of a model reply that may add noise."""
    cleaned = _THINK_RE.sub("", text or "").strip()
    fenced = _FENCE_RE.search(cleaned)
    if fenced:
        cleaned = fenced.group("body").strip()
    match = _OBJECT_RE.search(cleaned)
    if not match:
        return None
    try:
        payload = json.loads(match.group(0))
    except (TypeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _parse_model_datetime(raw: object) -> datetime | None:
    """Parse a model-supplied local timestamp string."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().replace("Z", "").replace(" ", "T", 1)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed.replace(second=0, microsecond=0)


class DatePhraseService(BaseComponent):
    """Resolve typed date phrases locally, falling back to a model tool call."""

    def __init__(self, logger=None, *, client=None):
        """Initialize the parser.

        Args:
            logger: Centralized application logger.
            client: Optional text-generation client exposing ``generate_text``;
                built lazily from the shared OpenRouter selection when omitted.
        """
        super().__init__(logger)
        self._client = client

    @property
    def client(self):
        """Return the text client, building the shared default on first use."""
        if self._client is None:
            from .project_system_prompt import _default_text_client

            self._client = _default_text_client(logger=self.logger)
        return self._client

    def parse(
        self,
        phrase: str,
        *,
        kind: str = "event",
        now: datetime | None = None,
        current: datetime | None = None,
        allow_model: bool = True,
    ) -> DatePhraseResult:
        """Resolve one phrase to a datetime pair or a duration.

        Args:
            phrase: Raw user text typed into the date-editor prompt.
            kind: ``event``, ``deadline``, ``notify_before``, or ``schedule``.
            now: Current local time; defaults to the real clock.
            current: Existing field value, reused for its time of day.
            allow_model: False keeps the parse fully offline (used by tests and
                by callers that must not spend an API call).

        Returns:
            A :class:`DatePhraseResult`.
        """
        moment = (now or datetime.now()).replace(second=0, microsecond=0)
        if moment.tzinfo is not None:
            moment = moment.astimezone()
        naive_current = current
        local = parse_local(phrase, now=moment, kind=kind, current=naive_current)
        if local.status in {STATUS_OK_RESULT, STATUS_EMPTY}:
            self.logger.info(
                "date_phrase.py:parsed_locally",
                kind=kind,
                status=local.status,
            )
            return local
        if not allow_model:
            return local
        return self._parse_with_model(phrase, kind=kind, now=moment, fallback=local)

    def _parse_with_model(
        self,
        phrase: str,
        *,
        kind: str,
        now: datetime,
        fallback: DatePhraseResult,
    ) -> DatePhraseResult:
        """Ask the model for a single JSON tool call describing the phrase."""
        user_prompt = (
            f"Current local time: {now:%Y-%m-%dT%H:%M} ({now:%A})\n"
            f"Field being filled: {kind}\n"
            f"Phrase: {phrase.strip()}"
        )
        try:
            generated = self.client.generate_text(
                system_prompt=_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                max_tokens=DATE_PHRASE_MAX_TOKENS,
                temperature=DATE_PHRASE_TEMPERATURE,
                event="date_phrase",
                model=(os.environ.get("OPENROUTER_DATE_PHRASE_MODEL") or "").strip()
                or DEFAULT_MODEL,
            )
        except Exception as error:  # defensive: never break the popup
            self.logger.error("date_phrase.py:request_failed", error=str(error))
            return DatePhraseResult(
                STATUS_ERROR, detail=str(error), source=SOURCE_MODEL
            )
        if generated.status != STATUS_OK:
            self.logger.warn(
                "date_phrase.py:model_unavailable",
                status=generated.status,
                detail=generated.detail,
            )
            return DatePhraseResult(
                STATUS_ERROR,
                detail=generated.detail or generated.status,
                source=SOURCE_MODEL,
            )
        payload = _extract_json(generated.text)
        if payload is None:
            return DatePhraseResult(
                STATUS_ERROR, detail="model returned no JSON", source=SOURCE_MODEL
            )
        return self._result_from_payload(
            payload, kind=kind, fallback=fallback, tzinfo=now.tzinfo
        )

    def _result_from_payload(
        self,
        payload: dict,
        *,
        kind: str,
        fallback: DatePhraseResult,
        tzinfo=None,
    ) -> DatePhraseResult:
        """Turn one parsed tool-call payload into a result."""
        action = str(payload.get("action") or "").strip()
        if action == "error":
            return DatePhraseResult(
                STATUS_UNPARSED,
                detail=str(payload.get("detail") or fallback.detail or "not understood"),
                source=SOURCE_MODEL,
            )
        arguments = payload.get("arguments")
        if not isinstance(arguments, dict):
            arguments = payload
        tool = str(payload.get("tool") or "").strip()
        if tool == "set_duration" or kind in DURATION_KINDS:
            raw_minutes = arguments.get("minutes")
            try:
                minutes = int(float(raw_minutes))
            except (TypeError, ValueError):
                minutes = 0
            if minutes <= 0:
                return DatePhraseResult(
                    STATUS_ERROR, detail="model returned no duration", source=SOURCE_MODEL
                )
            return DatePhraseResult(
                STATUS_OK_RESULT,
                duration=timedelta(minutes=minutes),
                source=SOURCE_MODEL,
            )
        start = _parse_model_datetime(arguments.get("start"))
        if start is None:
            return DatePhraseResult(
                STATUS_ERROR, detail="model returned no start time", source=SOURCE_MODEL
            )
        end = _parse_model_datetime(arguments.get("end")) if kind == "event" else None
        if end is not None and end <= start:
            end = None
        if tzinfo is not None:
            # The popup stores aware local datetimes; the model answers in local
            # wall-clock time, so it is attached rather than converted.
            start = start.replace(tzinfo=tzinfo)
            end = end.replace(tzinfo=tzinfo) if end is not None else None
        return DatePhraseResult(
            STATUS_OK_RESULT, start=start, end=end, source=SOURCE_MODEL
        )
