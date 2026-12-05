"""Tests for the command usage store and its compact relative-age formatter."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.command_usage_store import CommandUsageStore, format_relative_age  # noqa: E402

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR
WEEK = 7 * DAY
MONTH = 30 * DAY
YEAR = 365 * DAY


def test_format_relative_age_unit_boundaries():
    """Each unit must roll over at its maximum: 59s→1m, 23h→1d, 4w→1m, 11m→1y."""
    cases = [
        (0, "0s"),
        (59, "59s"),
        (60, "1m"),
        (59 * MINUTE + 59, "59m"),
        (HOUR, "1h"),
        (23 * HOUR, "23h"),
        (DAY, "1d"),
        (6 * DAY, "6d"),
        (WEEK, "1w"),
        (4 * WEEK, "4w"),
        (MONTH, "1m"),
        (11 * MONTH, "11m"),
        # 360-364 days exceed 12*30 days but are still under a year: the month
        # count is clamped to the 11m maximum instead of showing 12m.
        (YEAR - 1, "11m"),
        (YEAR, "1y"),
        (3 * YEAR, "3y"),
    ]
    for elapsed, expected in cases:
        assert format_relative_age(elapsed) == expected, f"{elapsed}s -> {expected}"


def test_format_relative_age_negative_elapsed_is_zero():
    """Clock skew (negative elapsed) must render as 0s, not crash."""
    assert format_relative_age(-5) == "0s"


def test_record_and_reload_round_trip(tmp_path):
    """A recorded sequence must persist and reload from the JSON file."""
    path = tmp_path / "usage.json"
    store = CommandUsageStore(path)
    assert store.last_used_at("cm") is None

    store.record("cm")
    first = store.last_used_at("cm")
    assert first is not None

    reloaded = CommandUsageStore(path)
    assert reloaded.last_used_at("cm") == first


def test_record_ignores_empty_sequence(tmp_path):
    """Synthetic bindings (empty sequence) must not be recorded."""
    path = tmp_path / "usage.json"
    store = CommandUsageStore(path)
    store.record("")
    assert not path.exists()


def test_corrupt_file_starts_fresh(tmp_path):
    """A corrupt usage file must not break the store."""
    path = tmp_path / "usage.json"
    path.write_text("{not json", encoding="utf-8")
    store = CommandUsageStore(path)
    assert store.last_used_at("cm") is None
    store.record("cm")
    assert json.loads(path.read_text(encoding="utf-8")).keys() == {"cm"}


def test_non_dict_document_starts_fresh(tmp_path):
    """A valid-JSON but non-object document must be treated as empty."""
    path = tmp_path / "usage.json"
    path.write_text("[1, 2]", encoding="utf-8")
    store = CommandUsageStore(path)
    assert store.last_used_at("cm") is None
