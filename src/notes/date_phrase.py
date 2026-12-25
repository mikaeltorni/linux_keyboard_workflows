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

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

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

# The grammar itself is the native ``kbw-date-phrase`` program.
_PROGRAM = Path(__file__).resolve().parents[2] / "dist" / "kbw-date-phrase"
_TIMEOUT_SECONDS = 10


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


def parse_local(
    phrase: str,
    *,
    now: datetime,
    kind: str = "event",
    current: datetime | None = None,
) -> DatePhraseResult:
    """Read a phrase with the offline English and Finnish grammar.

    Parameters: phrase - what the user typed; now - reference time; kind - field being
        filled; current - value being replaced, whose time of day is kept for a bare date.
    Returns: the start and end in the time zone of ``now``, a duration, or why it failed.
    """
    print(f"phrase={phrase} now={now} kind={kind} current={current}", file=sys.stderr)
    if not (phrase or "").strip():
        result = DatePhraseResult(STATUS_EMPTY, detail="empty phrase", source=SOURCE_LOCAL)
        print(result, file=sys.stderr)
        return result
    request = {
        "phrase": phrase,
        "now": now.isoformat(),
        "current": current.isoformat() if current else None,
        "length": kind in DURATION_KINDS,
    }
    answer = json.loads(subprocess.run(
        [str(_PROGRAM)], input=json.dumps(request), capture_output=True,
        encoding="utf-8", timeout=_TIMEOUT_SECONDS, check=True,
    ).stdout)
    if "error" in answer:
        result = DatePhraseResult(STATUS_UNPARSED, detail=answer["error"], source=SOURCE_LOCAL)
    elif "minutes" in answer:
        result = DatePhraseResult(
            STATUS_OK_RESULT, duration=timedelta(minutes=answer["minutes"]), source=SOURCE_LOCAL,
        )
    else:
        start, end = (
            datetime.fromisoformat(value).replace(tzinfo=now.tzinfo) if value else None
            for value in (answer["start"], answer["end"])
        )
        result = DatePhraseResult(
            STATUS_OK_RESULT, start=start, end=end if kind == "event" else None, source=SOURCE_LOCAL,
        )
    print(result, file=sys.stderr)
    return result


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
