"""Track when each § command sequence was last used.

Persists a small JSON document mapping a binding's sequence (e.g. ``cm``) to
the Unix timestamp of its most recent execution. The file lives outside the
config (gitignored, runtime-generated) so recency data never pollutes the
committed configuration. The sequence-suggestion overlay uses this data to
show a compact relative age next to each command and to float the most
recently used commands to the top of the list.

Components:
    - format_relative_age: Compact "59s / 59m / 23h / 6d / 4w / 11m / 1y" ages.
    - CommandUsageStore: JSON-backed last-used timestamps keyed by sequence.
"""

import json
import os
import time
from pathlib import Path

from .base_component import BaseComponent
from .service_console import show_message

# Unit thresholds for the compact age label, matching the § suggestion menu
# spec: seconds up to 59s, minutes up to 59m, hours up to 23h, days up to 6d,
# weeks up to 4w, months up to 11m, then years.
_MINUTE = 60
_HOUR = 60 * _MINUTE
_DAY = 24 * _HOUR
_WEEK = 7 * _DAY
_MONTH = 30 * _DAY
_YEAR = 365 * _DAY


def format_relative_age(elapsed_seconds: float) -> str:
    """Return a compact relative age like ``59s``, ``23h``, ``4w`` or ``1y``.

    Each unit rolls over into the next at its natural boundary: 60 seconds
    becomes ``1m`` (minute), 24 hours becomes ``1d``, 7 days becomes ``1w``,
    30 days becomes ``1m`` (month), and 365 days becomes ``1y``. Months are
    clamped to 11 so 360–364 days never renders as ``12m``.

    Args:
        elapsed_seconds: Seconds since the command was last used; negative
            values (clock skew) are treated as zero.

    Returns:
        The age as ``<count><unit>`` using s/m/h/d/w/m/y units.
    """
    seconds = max(int(elapsed_seconds), 0)
    if seconds < _MINUTE:
        return f"{seconds}s"
    if seconds < _HOUR:
        return f"{seconds // _MINUTE}m"
    if seconds < _DAY:
        return f"{seconds // _HOUR}h"
    if seconds < _WEEK:
        return f"{seconds // _DAY}d"
    if seconds < _MONTH:
        return f"{seconds // _WEEK}w"
    if seconds < _YEAR:
        return f"{min(seconds // _MONTH, 11)}m"
    return f"{seconds // _YEAR}y"


class CommandUsageStore(BaseComponent):
    """Persist and query last-used timestamps for § command sequences."""

    def __init__(self, path: Path | str, logger=None):
        """Initialize the store and load any existing usage document.

        Args:
            path: JSON file holding ``{sequence: unix_timestamp}``; created on
                the first recorded use. Must live outside the config and be
                gitignored (runtime state, never committed).
            logger: Debug logger instance used for entry logs.
        """
        self.path = Path(path)
        self._timestamps: dict[str, float] = self._load()
        super().__init__(logger)
        self.log_entry(
            "command_usage_store.py_CommandUsageStore.__init__",
            path=self.path,
            entries=len(self._timestamps),
        )

    def _load(self) -> dict[str, float]:
        """Read the usage document, tolerating a missing or corrupt file.

        Returns:
            The stored sequence-to-timestamp mapping, or an empty mapping when
            the file is absent or unreadable (usage tracking is best-effort and
            must never break sequence handling).
        """
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as error:
            show_message(f"Command usage file {self.path} unreadable, starting fresh: {error}")
            return {}
        if not isinstance(data, dict):
            return {}
        return {
            str(sequence): float(timestamp)
            for sequence, timestamp in data.items()
            if isinstance(timestamp, (int, float))
        }

    def record(self, sequence: str) -> None:
        """Record that *sequence* was executed now and persist the document.

        Args:
            sequence: The completed binding's sequence; empty sequences
                (synthetic bindings) are ignored.
        """
        if not sequence:
            return
        self._timestamps[sequence] = time.time()
        self.log_entry("command_usage_store.py_record", sequence=sequence)
        self._save()

    def last_used_at(self, sequence: str) -> float | None:
        """Return the Unix timestamp of the sequence's last use, if any.

        Args:
            sequence: The binding sequence to look up.

        Returns:
            The stored timestamp, or ``None`` when the sequence was never used.
        """
        return self._timestamps.get(sequence)

    def _save(self) -> None:
        """Atomically write the usage document; failures never raise.

        Writes to a sibling temp file and renames it over the target so a
        crash mid-write cannot corrupt the document. Any OS error is reported
        and swallowed because usage tracking must not break hotkey execution.
        """
        temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(self._timestamps, handle, indent=2, sort_keys=True)
            os.replace(temp_path, self.path)
        except OSError as error:
            show_message(f"Failed to persist command usage to {self.path}: {error}")
