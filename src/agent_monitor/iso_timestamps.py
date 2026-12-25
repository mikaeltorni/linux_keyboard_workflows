"""Shared parsing of the ISO timestamps stored by the agent tracker."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from functools import lru_cache


def parse_iso_utc(value: object) -> datetime | None:
    """Return one stored ISO timestamp as an aware UTC instant.

    Parameters: value - raw stored value; a missing zone means UTC.
    Returns: the UTC datetime, or ``None`` when blank or malformed.
    """
    # No trace here: status polls parse thousands of mostly repeated values.
    return _parse_text(str(value or "").strip())


@lru_cache(maxsize=8192)
def _parse_text(text: str) -> datetime | None:
    """Parse one distinct timestamp text and remember the result.

    Parameters: text - stripped timestamp text.
    Returns: the UTC datetime, or ``None`` when blank or malformed.
    """
    # Traces use stderr because command-line callers write data to stdout.
    print(f"text={text!r}", file=sys.stderr)
    result = None
    if text:
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            result = parsed.astimezone(timezone.utc)
    print(result, file=sys.stderr)
    return result
