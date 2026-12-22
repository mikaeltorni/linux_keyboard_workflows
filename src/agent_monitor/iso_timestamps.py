"""Shared parsing of the ISO timestamps stored by the agent tracker."""

from __future__ import annotations

import sys
from datetime import datetime, timezone


def parse_iso_utc(value: object) -> datetime | None:
    """Return one stored ISO timestamp as an aware UTC instant.

    Parameters: value - raw stored value; a missing zone means UTC.
    Returns: the UTC datetime, or ``None`` when blank or malformed.
    """
    # Traces use stderr because command-line callers write data to stdout.
    print(f"value={value!r}", file=sys.stderr)
    result = None
    text = str(value or "").strip()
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
