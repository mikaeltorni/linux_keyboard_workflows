"""Public compatibility tests for native note duration operations."""

from datetime import timedelta
from functools import partial
import sys
import unicodedata

import pytest

from src import native
from src.notes.notes_store import _normalize_notify_before, _parse_notify_before


def _legacy_normalize(value):
    """Reproduce the established Python total_seconds() normalization independently.

    Parameters: value - timedelta to normalize.
    Returns: legacy canonical HH:MM:SS text.
    """
    print(f"value={value!r}")
    total = int(value.total_seconds())
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    result = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    print(result)
    return result


def _live_parse_text(value):
    """Run the established pure-Python text parser independently.

    Parameters: value - duration text.
    Returns: parsed timedelta.
    """
    print(f"value=<redacted length {len(value)}>")
    parts = value.split(":")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError("notify_before must be HH:MM:SS")
    hours, minutes, seconds = (int(part) for part in parts)
    if not (0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError("notify_before minutes and seconds must be 0-59")
    result = timedelta(hours=hours, minutes=minutes, seconds=seconds)
    print(result)
    return result


def test_duration_accepts_unicode_decimal_digits():
    """Verify public native and Python forms accept Unicode decimal digits.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    value = "００:００:۰۱"
    assert native.call(
        "notes_duration",
        value=value,
        unicode_version=unicodedata.unidata_version,
    )["canonical"] == "00:00:01"
    assert _parse_notify_before(value) == timedelta(seconds=1)
    assert _normalize_notify_before(value) == "00:00:01"
    print(None)


def test_duration_preserves_unicode_malformed_input_errors():
    """Verify Unicode range errors and non-decimal digit-like input stay rejected.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    with pytest.raises(ValueError, match="minutes and seconds"):
        _normalize_notify_before("００:６０:００")
    with pytest.raises(ValueError):
        _normalize_notify_before("００:００:²0")
    print(None)


def test_large_timedelta_preserves_legacy_float_normalization():
    """Differential-check large values against the established float contract.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    values = (
        timedelta(days=100000),
        timedelta(days=500000, seconds=86399, microseconds=999999),
        timedelta(days=546728521, seconds=20261, microseconds=998396),
        timedelta(days=555175226, seconds=67988, microseconds=992646),
        timedelta(days=999999999, seconds=86399, microseconds=999999),
    )
    for value in values:
        expected = _legacy_normalize(value)
        actual = _normalize_notify_before(value)
        assert actual == expected, (value, expected, actual)
    print(None)


def test_duration_overflow_matches_python_type_and_message():
    """Verify day-magnitude and C-int overflows through both public helpers.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    huge = "1000000000000000000000000000000000000000"
    cases = (
        ("24000000000:00:00", "days=1000000000; must have magnitude <= 999999999"),
        ("51539607552:00:00", "Python int too large to convert to C int"),
        (f"{huge}:00:00", "Python int too large to convert to C int"),
    )
    for operation in (_parse_notify_before, _normalize_notify_before):
        for value, message in cases:
            with pytest.raises(OverflowError) as caught:
                operation(value)
            assert str(caught.value) == message
    print(None)


def test_duration_conversion_and_range_error_priority():
    """Verify all parts convert before range checks and timedelta construction.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    huge = "1000000000000000000000000000000000000000"
    for operation in (_parse_notify_before, _normalize_notify_before):
        for value in (f"{huge}:60:00", f"{huge}:00:60", "24000000000:60:00"):
            with pytest.raises(ValueError, match="minutes and seconds"):
                operation(value)
        with pytest.raises(ValueError) as caught:
            operation(f"{huge}:60:²0")
        assert "minutes and seconds" not in str(caught.value)
    print(None)


def test_duration_preserves_configurable_integer_string_digit_limit():
    """Verify digit-limit errors, leading-zero counting, and disabled-limit behavior.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("integer string conversion limit is disabled")
    value = "1" * (limit + 1)
    message = (
        f"Exceeds the limit ({limit} digits) for integer string conversion: "
        f"value has {limit + 1} digits; use sys.set_int_max_str_digits() to increase the limit"
    )
    for operation in (_parse_notify_before, _normalize_notify_before):
        for candidate in (f"{value}:60:00", f"{'0' * (limit + 1)}:00:00"):
            with pytest.raises(ValueError) as caught:
                operation(candidate)
            assert str(caught.value) == message
    previous = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(0)
        for operation in (_parse_notify_before, _normalize_notify_before):
            with pytest.raises(OverflowError, match="Python int too large to convert to C int"):
                operation(f"{'1' * 5000}:00:00")
    finally:
        sys.set_int_max_str_digits(previous)
    print(None)


def test_timedelta_max_uses_legacy_float_canonical():
    """Verify the maximum timedelta keeps its rounded live-Python canonical form.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert _normalize_notify_before(timedelta.max) == "24000000000:00:00"
    print(None)


def _native_duration(value, unicode_version):
    """Call the native duration operation with an explicit Unicode version.

    Parameters: value - duration text; unicode_version - Unicode data version.
    Returns: native duration fields.
    """
    print(f"value=<redacted length {len(value)}> unicode_version={unicode_version}")
    result = native.call(
        "notes_duration", value=value, unicode_version=unicode_version
    )
    print(result)
    return result


def _capture(operation, value):
    """Capture a public result or exception for cross-version comparison.

    Parameters: operation - public callable; value - duration text.
    Returns: success tuple or exception type and message tuple.
    """
    name = getattr(operation, "__name__", type(operation).__name__)
    print(f"operation={name} value=<redacted length {len(value)}>")
    try:
        result = ("ok", operation(value))
    except Exception as error:
        result = (type(error), str(error))
    print(f"result={result[0]}")
    return result


def test_duration_unicode_version_matches_live_python():
    """Compare changed Unicode 16 digits with the installed runtime contract.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    version = unicodedata.unidata_version
    if version not in ("15.0.0", "15.1.0", "16.0.0"):
        pytest.skip(f"no explicit native table for Unicode {version}")
    for character in ("\U0001CCF0", "\U0001E5F1", "\U00010D40"):
        value = f"{character}:00:00"
        expected = _capture(_live_parse_text, value)
        assert _capture(_parse_notify_before, value) == expected
        if expected[0] == "ok":
            expected_normalized = ("ok", _legacy_normalize(expected[1]))
        else:
            expected_normalized = expected
        assert _capture(_normalize_notify_before, value) == expected_normalized
    print(None)


def test_direct_native_duration_states_unicode_version():
    """Verify direct native calls use the runtime's explicit table version.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    version = unicodedata.unidata_version
    for character in ("\U0001CCF0", "\U0001E5F1", "\U00010D40"):
        value = f"{character}:00:00"
        expected = _capture(_live_parse_text, value)
        if version not in ("15.0.0", "15.1.0", "16.0.0"):
            with pytest.raises(ValueError, match="unsupported Unicode version"):
                native.call("notes_duration", value=value, unicode_version=version)
            continue
        actual = _capture(
            partial(_native_duration, unicode_version=version),
            value,
        )
        if expected[0] == "ok":
            assert actual[0] == "ok"
            assert actual[1]["canonical"] == _legacy_normalize(expected[1])
        else:
            assert actual == expected
    print(None)


def test_duration_rejects_missing_and_unknown_unicode_versions():
    """Verify missing and unsupported versions fail deliberately.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    with pytest.raises(ValueError, match="missing Unicode version"):
        native.call("notes_duration", value="1:00:00")
    with pytest.raises(ValueError, match="unsupported Unicode version"):
        native.call("notes_duration", value="1:00:00", unicode_version="17.0.0")
    print(None)


def test_unicode_printable_only_boundary_control():
    """Document the 15.0/15.1 printable change that does not alter digit tables.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    expected = {"15.0.0": False, "15.1.0": True, "16.0.0": True}
    version = unicodedata.unidata_version
    if version in expected:
        assert "\u2ffc".isprintable() is expected[version]
    assert not "\u2ffc".isdigit()
    print(None)
